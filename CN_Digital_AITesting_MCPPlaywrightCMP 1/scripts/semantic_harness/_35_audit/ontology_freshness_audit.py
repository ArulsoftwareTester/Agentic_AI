"""Ontology Freshness Audit — P2-A fail-fast gate before case generation.

Spec: close-quality-loop-hint-gate-and-ontology-freshness / Requirement:
"Ontology 新鲜度闸门（P2-A）".

Motivation (dealforce 2026-09-03 retrospective): 206 precheck failures in
one batch traced back to a STALE element_registry — the app UI had drifted
(Dashboard view removed, buttons renamed) while case generation kept
consuming the old ontology. Runtime evidence existed (the census could not
confirm ~44% of registry elements) but nothing gated on it, so the stale
ontology flowed all the way to execution.

This module diffs element_registry.json against the latest
runtime_dom_inventory.json BEFORE case generation:

    drift_rate = (registry elements the census could not confirm
                  + census-confirmed elements absent from the registry)
                 / total registry elements

    drift_rate > threshold (default 10%; --ontology-drift-threshold or
    ONTOLOGY_DRIFT_THRESHOLD env) → StageError → pipeline fail fast with
    the drift list artifact (ontology_freshness_report.json).
    Otherwise → last_seen_census refreshed on confirmed registry elements
    + WARNING listing the drifted elements.

Element identity = (page, label) pairs from both structures:

  - element_registry.json: flat list of {element_id, page, label,
    element_type, ...} (or a dict with an "elements" key holding the list).
  - runtime_dom_inventory.json: {probe_time, login_succeeded, skipped,
    pages: {<page>: {elements: {<element_id>: {label, visible, enabled,
    count, visible_after_interaction, ...}}}}}.

A census record CONFIRMS an element only when the probe actually found it
in the live DOM (count > 0, visible, or visible_after_interaction). A
probed-but-not-found record (count=0, visible=false) means the census did
NOT see the element — per the spec wording "本次 census 未见" it counts as
missing, which is exactly the stale-ontology signal this gate exists to
catch.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from loguru import logger

# Default drift gate: fail when > 10% of registry elements are drifted
# (spec: "漂移率超过阈值（默认 10%）时 pipeline fail fast").
DEFAULT_DRIFT_THRESHOLD = 0.10
DRIFT_THRESHOLD_ENV = "ONTOLOGY_DRIFT_THRESHOLD"

# Canonical not_run reason enum (spec: repair-cases-only-pipeline-drop-gates —
# "not_run 原因枚举统一"). Any stage that outputs not_run MUST carry one of
# these four reasons, kept separate (never merged): missing settled artifact,
# census too old to trust, registry/census identity drift, or the
# environment is unusable (auth unavailable — precheck login smoke only).
# repair_queue root_cause references the same enum so classification and
# write-off routing never conflate distinct trigger paths.
NOT_RUN_REASONS: frozenset = frozenset({
    "artifact_missing",
    "census_stale",
    "registry_drift",
    "auth_unavailable",
})

REGISTRY_FILENAME = "element_registry.json"
CENSUS_FILENAME = "runtime_dom_inventory.json"
REPORT_FILENAME = "ontology_freshness_report.json"

# Element identity: (page, label).
ElementKey = Tuple[str, str]


# ── Registry / census normalization ─────────────────────────────────────────

def _iter_registry_elements(registry: Any) -> List[Dict[str, Any]]:
    """Normalize a registry payload (list | {"elements": [...]}) to a list.

    run_pipeline and census_probe load element_registry.json either as a
    flat list or as a dict with an "elements" key; both shapes must work.
    """
    if isinstance(registry, dict):
        registry = registry.get("elements", [])
    if not isinstance(registry, list):
        return []
    return [e for e in registry if isinstance(e, dict)]


def _element_key(page: Any, label: Any) -> ElementKey:
    return (str(page or ""), str(label or ""))


def registry_keys(registry: Any) -> Set[ElementKey]:
    """Unique (page, label) identity pairs of a registry payload."""
    return {
        _element_key(e.get("page", ""), e.get("label", ""))
        for e in _iter_registry_elements(registry)
    }


def _census_record_confirmed(record: Any) -> bool:
    """True when a census probe record actually found the element in the DOM.

    Confirmed = visible OR visible_after_interaction OR locator count > 0.
    A record with count=0 / visible=False was probed but NOT found — the
    census did not see the element.
    """
    if not isinstance(record, dict):
        return False
    if record.get("visible") or record.get("visible_after_interaction"):
        return True
    try:
        return int(record.get("count") or 0) > 0
    except (TypeError, ValueError):
        return False


def census_confirmed_keys(census: Any) -> Set[ElementKey]:
    """(page, label) pairs the census CONFIRMED present in the live DOM.

    P-LabelLiveWriteback (2026-09-18): when a probe record carries a
    non-empty ``live_label``, the census heals the registry to that live
    label (census_probe._apply_live_label_writeback runs before this gate).
    The confirmation key must therefore use the EFFECTIVE label — the same
    live label the healed registry now holds — otherwise every drifted
    element would falsely report as missing.
    """
    if not isinstance(census, dict):
        return set()
    pages = census.get("pages")
    if not isinstance(pages, dict):
        return set()
    confirmed: Set[ElementKey] = set()
    for page_name, page_rec in pages.items():
        if not isinstance(page_rec, dict):
            continue
        elements = page_rec.get("elements")
        if not isinstance(elements, dict):
            continue
        for record in elements.values():
            if _census_record_confirmed(record):
                label = (
                    record.get("live_label")
                    or record.get("label", "")
                ) if isinstance(record, dict) else ""
                confirmed.add(_element_key(page_name, label))
    return confirmed


def census_label_drifts(census: Any) -> List[Dict[str, str]]:
    """Probe records whose LIVE label contradicts the static registry label.

    P-LabelLiveWriteback: a fuzzy selector match (e.g.
    ``input[placeholder*="search" i]``) can confirm an element while its
    rendered label text has drifted. Such records carry
    ``label_match=False`` + the captured ``live_label``. Surfaced here so
    the freshness report shows label drift explicitly instead of masking it
    behind a bare "confirmed" verdict.
    """
    if not isinstance(census, dict):
        return []
    pages = census.get("pages")
    if not isinstance(pages, dict):
        return []
    drifts: List[Dict[str, str]] = []
    for page_name, page_rec in pages.items():
        if not isinstance(page_rec, dict):
            continue
        elements = page_rec.get("elements")
        if not isinstance(elements, dict):
            continue
        for record in elements.values():
            if not isinstance(record, dict):
                continue
            if record.get("label_match") is not False:
                continue
            drifts.append({
                "page": page_name,
                "registry_label": str(record.get("label") or ""),
                "live_label": str(record.get("live_label") or ""),
            })
    return drifts


# ── Pure diff / refresh logic (unit-testable) ───────────────────────────────

def compute_freshness(registry: Any, census: Any) -> Dict[str, Any]:
    """Diff element_registry vs runtime census by (page, label) identity.

    P-Fix-ExpectedHiddenExempt (2026-09-03): registry entries carrying
    ``runtime_visible=False`` are EXPECTED to be invisible on the base page
    (wizard-step-2+ fields, modal-only buttons, KPI cards rendered after
    data load). The base-page census not seeing them is normal application
    behavior, NOT stale-ontology drift — they are excluded from the drift
    numerator AND denominator. Evidence (dealforce 2026-09-03 full run):
    92/92 drift-flagged elements were already marked runtime_visible=False
    in the registry, blocking the pipeline at a 68.7% phantom drift rate
    before case_generator ever ran. A previously-visible element that goes
    missing (runtime_visible=True or unset) is still caught.

    Returns:
        {
          "drift_rate": float,
              (missing + new_unregistered) / auditable_registry_elements,
          "missing": [{"page", "label", "element_type"}, ...],
              registry elements the census could not confirm — either absent
              from the inventory or probed with count=0 and never visible,
          "new_unregistered": [{"page", "label"}, ...],
              census-confirmed elements absent from the registry,
          "total_registry_elements": int (unique registry identity pairs),
          "expected_hidden_count": int (registry entries exempted via
              runtime_visible=False — informational, not drift),
          "confirmed_count": int (registry elements confirmed by this census),
          "confirmed_keys": set of (page, label) — internal, for refresh;
              NOT JSON-serializable, excluded from the report artifact.
        }
    """
    elements = _iter_registry_elements(registry)
    by_key: Dict[ElementKey, Dict[str, Any]] = {}
    expected_hidden_keys: Set[ElementKey] = set()
    for e in elements:
        key = _element_key(e.get("page", ""), e.get("label", ""))
        by_key.setdefault(key, e)
        if e.get("runtime_visible") is False:
            expected_hidden_keys.add(key)

    confirmed = census_confirmed_keys(census)
    reg_keys = set(by_key)
    auditable_keys = reg_keys - expected_hidden_keys
    missing_keys = sorted(auditable_keys - confirmed)
    new_keys = sorted(confirmed - reg_keys)
    total = len(auditable_keys)
    drift_rate = (len(missing_keys) + len(new_keys)) / total if total else 0.0

    return {
        "drift_rate": round(drift_rate, 6),
        "missing": [
            {
                "page": page,
                "label": label,
                "element_type": by_key[(page, label)].get("element_type", ""),
            }
            for page, label in missing_keys
        ],
        "new_unregistered": [{"page": page, "label": label} for page, label in new_keys],
        "total_registry_elements": total,
        "expected_hidden_count": len(expected_hidden_keys),
        "confirmed_count": len(reg_keys & confirmed),
        "confirmed_keys": reg_keys & confirmed,
        # P-LabelLiveWriteback: explicit label-drift visibility.
        "label_drifts": census_label_drifts(census),
    }


def refresh_last_seen_census(
    registry: Any,
    confirmed: Set[ElementKey],
    timestamp: str,
) -> int:
    """Stamp ``last_seen_census`` on registry elements confirmed by a census.

    Pure in-place helper (no I/O): for every registry element entry whose
    (page, label) identity is in ``confirmed``, set
    ``element["last_seen_census"] = timestamp``. Elements not confirmed are
    left untouched.

    Returns:
        Number of element entries refreshed.
    """
    refreshed = 0
    for element in _iter_registry_elements(registry):
        key = _element_key(element.get("page", ""), element.get("label", ""))
        if key in confirmed:
            element["last_seen_census"] = timestamp
            refreshed += 1
    return refreshed


def refresh_runtime_visible(
    registry: Any,
    confirmed: Set[ElementKey],
) -> int:
    """P-Fix-ExpectedHiddenExempt (2026-09-03): stamp ``runtime_visible`` on
    registry elements from the census's own confirmation result.

    The registry's ``runtime_visible`` field was written once at build time
    (and on DealForce it was False for ALL 135 entries — no information).
    Without live refresh, the freshness gate's expected-hidden exemption
    has nothing reliable to key on. This helper writes the census's
    per-element verdict in place:

      - confirmed (visible / visible_after_interaction / count>0) → True
      - probed-but-not-found → False

    The next census run then drifts only on elements that WERE visible and
    have since disappeared — the true stale-ontology signal.

    Returns:
        Number of element entries stamped.
    """
    stamped = 0
    for element in _iter_registry_elements(registry):
        key = _element_key(element.get("page", ""), element.get("label", ""))
        if key in confirmed:
            if element.get("runtime_visible") is not True:
                element["runtime_visible"] = True
                stamped += 1
        else:
            if element.get("runtime_visible") is not False:
                element["runtime_visible"] = False
                stamped += 1
    return stamped


def drift_exceeds_threshold(freshness: Dict[str, Any], threshold: float) -> bool:
    """Gate decision: fail only when drift STRICTLY exceeds the threshold."""
    return float(freshness.get("drift_rate", 0.0)) > float(threshold)


def build_freshness_report(
    freshness: Dict[str, Any],
    threshold: float,
    project: str = "",
    census_probe_time: str = "",
) -> Dict[str, Any]:
    """Build the ontology_freshness_report.json payload (pure function)."""
    missing = list(freshness.get("missing", []))
    new_unregistered = list(freshness.get("new_unregistered", []))
    drift_rate = float(freshness.get("drift_rate", 0.0))
    label_drifts = list(freshness.get("label_drifts", []))
    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "census_probe_time": census_probe_time,
        "rule": (
            "drift_rate = (census-unseen registry elements + census-new "
            "unregistered elements) / auditable registry total "
            "(entries marked runtime_visible=False are exempt — expected "
            "invisible on the base page); FAIL when drift_rate > threshold. "
            "Label drifts (live label != registry label, healed in-place by "
            "the census) are reported separately via label_drift_count."
        ),
        "threshold": float(threshold),
        "drift_rate": drift_rate,
        "verdict": "fail" if drift_exceeds_threshold(freshness, threshold) else "pass",
        "total_registry_elements": int(freshness.get("total_registry_elements", 0)),
        "expected_hidden_count": int(freshness.get("expected_hidden_count", 0)),
        "confirmed_count": int(freshness.get("confirmed_count", 0)),
        "missing_count": len(missing),
        "new_unregistered_count": len(new_unregistered),
        "missing": missing,
        "new_unregistered": new_unregistered,
        # P-LabelLiveWriteback: label drift surfaced explicitly.
        "label_drift_count": len(label_drifts),
        "label_drifts": label_drifts,
    }


def write_freshness_report(report: Dict[str, Any], harness_dir: Path) -> Path:
    """Write the report artifact to ``<harness_dir>/ontology_freshness_report.json``."""
    path = Path(harness_dir) / REPORT_FILENAME
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    return path


def resolve_drift_threshold(args: Any = None) -> float:
    """Resolve the drift gate threshold: CLI arg > env var > default 0.10.

    ``args.ontology_drift_threshold`` may be None (flag omitted) — then
    ONTOLOGY_DRIFT_THRESHOLD is consulted, falling back to
    DEFAULT_DRIFT_THRESHOLD. Invalid env values warn and fall back.
    """
    value: Optional[float] = None
    if args is not None:
        value = getattr(args, "ontology_drift_threshold", None)
    if value is None:
        env_raw = (os.environ.get(DRIFT_THRESHOLD_ENV) or "").strip()
        if env_raw:
            try:
                value = float(env_raw)
            except ValueError:
                logger.warning(
                    f"[OntologyFreshnessAudit] invalid {DRIFT_THRESHOLD_ENV}="
                    f"{env_raw!r} — using default {DEFAULT_DRIFT_THRESHOLD:.2f}"
                )
    if value is None:
        value = DEFAULT_DRIFT_THRESHOLD
    return float(value)


# ── Census-validity + persistence helpers ───────────────────────────────────

def _load_json(path: Path) -> Optional[Any]:
    if not Path(path).is_file():
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(f"[OntologyFreshnessAudit] read {path} failed: {exc}")
        return None


def _census_is_usable(census: Any) -> Tuple[bool, str]:
    """A census is gate-usable only when it actually produced evidence.

    A skipped census (Playwright missing / login failed / probe crashed)
    must NOT be diffed against the registry — an empty inventory would
    report 100% drift and block the pipeline on absent evidence.
    """
    if not isinstance(census, dict):
        return False, f"{CENSUS_FILENAME} is not a JSON object"
    if census.get("skipped"):
        return False, (
            f"census skipped ({census.get('skip_reason') or 'unknown reason'})"
        )
    if not census.get("login_succeeded"):
        return False, "census login failed — no runtime evidence"
    pages = census.get("pages")
    if not isinstance(pages, dict) or not pages:
        return False, "census has no page records"
    return True, ""


def _save_registry(registry: Any, harness_dir: Path) -> None:
    path = Path(harness_dir) / REGISTRY_FILENAME
    path.write_text(
        json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8",
    )


def apply_census_refresh(harness_dir: Path, inventory: Dict[str, Any]) -> int:
    """Refresh last_seen_census + runtime_visible on elements after a census.

    Hook for census_probe.run_census (spec 5.1): loads element_registry.json
    from ``harness_dir`` (preserving its list/dict shape), stamps every
    element the census confirmed with the census ``probe_time``, and saves
    the registry back. Best-effort — a missing registry yields 0.

    P-Fix-ExpectedHiddenExempt (2026-09-03): also stamps ``runtime_visible``
    (census per-element verdict) so the freshness gate's expected-hidden
    exemption keys on LIVE data instead of the build-time default.

    Returns:
        Number of element entries refreshed (0 when nothing to do).
    """
    harness_dir = Path(harness_dir)
    registry = _load_json(harness_dir / REGISTRY_FILENAME)
    if registry is None or not _iter_registry_elements(registry):
        return 0
    confirmed = census_confirmed_keys(inventory)
    if not confirmed:
        # Still stamp runtime_visible=False — a census that confirmed
        # nothing on some pages is data, not a no-op.
        stamped = refresh_runtime_visible(registry, confirmed)
        if stamped:
            _save_registry(registry, harness_dir)
        return stamped
    timestamp = str(
        (inventory or {}).get("probe_time")
        or datetime.now(timezone.utc).astimezone().isoformat()
    )
    refreshed = refresh_last_seen_census(registry, confirmed, timestamp)
    stamped = refresh_runtime_visible(registry, confirmed)
    if refreshed or stamped:
        _save_registry(registry, harness_dir)
    return refreshed


# ── Pipeline stage runner ───────────────────────────────────────────────────

def _mark_stale_cases_best_effort(harness_dir: Path) -> None:
    """P3 hook: mark generated cases referencing drifted elements.

    Spec: close-quality-loop-hint-gate-and-ontology-freshness / Requirement:
    "census 漂移触发选择性再生成（P3）". Delegates to
    stale_case_marker.run_stale_marking (skips silently with a log line when
    generated_cases_v2.json does not exist — nothing generated yet).

    Best-effort: ANY failure is logged and swallowed — stale marking must
    never break the freshness gate itself.
    """
    try:
        # Lazy import: stale_case_marker.run_stale_marking imports THIS
        # module lazily for compute_freshness, so a module-level import
        # here would create a load-time cycle in that direction.
        from semantic_harness._35_audit.stale_case_marker import (  # noqa: PLC0415
            run_stale_marking,
        )
        run_stale_marking(harness_dir)
    except Exception as exc:  # noqa: BLE001 — marking must never gate
        logger.warning(
            f"[Stage ontology_audit] stale case marking failed "
            f"(non-blocking): {exc}"
        )


def build_cases_only_advisory_report(
    not_run_reason: str,
    project: str = "",
    detail: str = "",
) -> Dict[str, Any]:
    """Cases-only advisory routing-signal report (spec:
    repair-cases-only-pipeline-drop-gates — "无源码环境的沉淀退路").

    In cases-only mode the freshness gate NEVER raises StageError: it
    degrades to an advisory report that carries ``registry_stale=True`` +
    ``not_run_reason`` so precheck can route itself to not_run while every
    other stage keeps running (cases-only availability boundary: never
    delete a case or break the pipeline because of settled-artifact state).

    Args:
        not_run_reason: One of NOT_RUN_REASONS (artifact_missing /
            census_stale / registry_drift).
        project: Project name for the report payload.
        detail: Human-readable trigger description.

    Returns:
        Report payload dict (write with write_freshness_report).
    """
    if not_run_reason not in NOT_RUN_REASONS:
        raise ValueError(
            f"not_run_reason {not_run_reason!r} not in {sorted(NOT_RUN_REASONS)}"
        )
    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "rule": (
            "cases-only advisory routing signal: the freshness gate never "
            "fails the pipeline in cases-only mode — it routes precheck to "
            "not_run via not_run_reason and lets every other stage proceed"
        ),
        "verdict": "advisory_not_run",
        "registry_stale": True,
        "not_run_reason": not_run_reason,
        "detail": detail,
        "threshold": DEFAULT_DRIFT_THRESHOLD,
        "drift_rate": None,
        "total_registry_elements": 0,
        "missing_count": 0,
        "new_unregistered_count": 0,
        "missing": [],
        "new_unregistered": [],
        "label_drift_count": 0,
        "label_drifts": [],
    }


def run_ontology_audit(config: Any, args: Any = None) -> Any:
    """Stage ``ontology_audit`` — registry-vs-census drift gate (P2-A).

    Runs immediately BEFORE case_generator: loads element_registry.json and
    the latest runtime_dom_inventory.json from the project harness dir,
    computes drift, writes ontology_freshness_report.json, and:

      - drift_rate > threshold → log error + raise StageError (the
        orchestrator converts it to a failed stage / exit code 1);
      - otherwise → refresh last_seen_census on confirmed elements, save
        the registry, log a WARNING listing drifted elements.

    Skips (StageStamp status="skipped") when there is nothing to gate on:
    registry missing/empty, census missing, census skipped/login-failed.

    Returns:
        run_pipeline.StageStamp (imported lazily to avoid a circular
        import — run_pipeline imports this module lazily in its wrapper).
    """
    # Lazy import: run_pipeline._run_ontology_audit imports this module at
    # call time, so importing run_pipeline back at module level here would
    # be circular. Both sides are loaded by the time this runs.
    from semantic_harness._90_pipeline.run_pipeline import (  # noqa: PLC0415
        StageError,
        StageStamp,
        _funnel_record,
    )

    started = datetime.now()
    t0 = time.time()
    harness_dir = Path(config.output_dir)
    cases_only = getattr(config, "scenario", "") == "cases_only"
    logger.info(
        "[Stage ontology_audit] running (element_registry vs census drift gate)..."
    )

    def _skip(reason: str) -> Any:
        logger.info(f"[Stage ontology_audit] SKIPPED: {reason}")
        return StageStamp(
            stage="ontology_audit",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            status="skipped",
            error=reason,
        )

    def _advisory(reason: str, detail: str) -> Any:
        """Cases-only routing signal: write the advisory report and let the
        pipeline continue (never fail-fast — spec availability boundary)."""
        report = build_cases_only_advisory_report(
            not_run_reason=reason,
            project=str(getattr(config, "project_name", "") or ""),
            detail=detail,
        )
        report_path = write_freshness_report(report, harness_dir)
        logger.warning(
            f"[Stage ontology_audit] CASES-ONLY ADVISORY — registry_stale "
            f"(not_run_reason={reason}): {detail}. Report: {report_path}. "
            f"Pipeline continues; precheck will degrade to not_run."
        )
        return StageStamp(
            stage="ontology_audit",
            started_at=started.isoformat(),
            finished_at=datetime.now().isoformat(),
            duration_sec=time.time() - t0,
            output_files=[str(report_path)],
            status="ok",
            error=f"advisory registry_stale ({reason}): {detail}",
        )

    registry = _load_json(harness_dir / REGISTRY_FILENAME)
    if not _iter_registry_elements(registry):
        reason = f"{REGISTRY_FILENAME} not found or empty"
        if cases_only:
            return _advisory("artifact_missing", reason)
        return _skip(reason)
    census = _load_json(harness_dir / CENSUS_FILENAME)
    if census is None:
        reason = f"{CENSUS_FILENAME} not found (runtime_census has not run)"
        if cases_only:
            return _advisory("artifact_missing", reason)
        return _skip(reason)
    usable, unusable_reason = _census_is_usable(census)
    if not usable:
        if cases_only:
            return _advisory("census_stale", unusable_reason)
        return _skip(unusable_reason)

    threshold = resolve_drift_threshold(args)
    freshness = compute_freshness(registry, census)
    census_probe_time = str(census.get("probe_time", ""))
    report = build_freshness_report(
        freshness,
        threshold,
        project=str(getattr(config, "project_name", "") or ""),
        census_probe_time=census_probe_time,
    )
    report_path = write_freshness_report(report, harness_dir)

    # Funnel observability (non-blocking): registry elements in, confirmed
    # elements out, drifted elements as dropped items with reasons.
    try:
        _funnel_record(
            "ontology_audit",
            input_count=freshness["total_registry_elements"],
            output_count=freshness["confirmed_count"],
            dropped=(
                [
                    {"page": d["page"], "label": d["label"],
                     "reason": "missing_in_census"}
                    for d in freshness["missing"]
                ]
                + [
                    {"page": d["page"], "label": d["label"],
                     "reason": "new_unregistered"}
                    for d in freshness["new_unregistered"]
                ]
            ),
        )
    except Exception:  # noqa: BLE001 — observability must never gate
        pass

    drift_rate = freshness["drift_rate"]
    drifted = freshness["missing"] + freshness["new_unregistered"]

    if drift_exceeds_threshold(freshness, threshold):
        if cases_only:
            # Cases-only advisory degradation: NEVER fail the pipeline on
            # settled-artifact drift. Stamp the already-written report with
            # the routing signal so precheck degrades to not_run(registry_drift)
            # while every other stage proceeds (spec availability boundary).
            report["verdict"] = "advisory_registry_stale"
            report["registry_stale"] = True
            report["not_run_reason"] = "registry_drift"
            report["detail"] = (
                f"drift {drift_rate:.1%} exceeds threshold {threshold:.1%} "
                f"({len(freshness['missing'])} missing, "
                f"{len(freshness['new_unregistered'])} new unregistered) — "
                f"advisory only in cases-only mode"
            )
            report_path = write_freshness_report(report, harness_dir)
            logger.warning(
                f"[Stage ontology_audit] CASES-ONLY ADVISORY — drift "
                f"{drift_rate:.1%} > threshold {threshold:.1%} "
                f"({len(freshness['missing'])} missing, "
                f"{len(freshness['new_unregistered'])} new unregistered of "
                f"{freshness['total_registry_elements']} elements). Report: "
                f"{report_path}. Pipeline continues; precheck will degrade "
                f"to not_run(registry_drift)."
            )
            _mark_stale_cases_best_effort(harness_dir)
            return StageStamp(
                stage="ontology_audit",
                started_at=started.isoformat(),
                finished_at=datetime.now().isoformat(),
                duration_sec=time.time() - t0,
                output_files=[str(report_path)],
                status="ok",
                error=(
                    f"advisory registry_drift: drift {drift_rate:.1%} exceeds "
                    f"threshold {threshold:.1%}"
                ),
            )
        logger.error(
            f"[Stage ontology_audit] FAIL — drift rate {drift_rate:.1%} exceeds "
            f"threshold {threshold:.1%}: {len(freshness['missing'])} missing + "
            f"{len(freshness['new_unregistered'])} new unregistered of "
            f"{freshness['total_registry_elements']} registry elements. Drift "
            f"list: {report_path}. First drifted: "
            f"{[(d['page'], d['label']) for d in drifted[:20]]}"
        )
        # P3: mark generated cases referencing drifted elements BEFORE the
        # stage aborts. The pipeline fails fast here, but the stale flags
        # give operators an actionable selective-regeneration plan
        # (--regen-stale-only) once the registry/census is repaired.
        _mark_stale_cases_best_effort(harness_dir)
        raise StageError(
            f"ontology_audit: element_registry drift {drift_rate:.1%} exceeds "
            f"threshold {threshold:.1%} "
            f"({len(freshness['missing'])} missing, "
            f"{len(freshness['new_unregistered'])} new unregistered of "
            f"{freshness['total_registry_elements']} elements) — drift list: "
            f"{report_path}"
        )

    # Pass: refresh last_seen_census + runtime_visible on elements + save.
    # P-Fix-ExpectedHiddenExempt: runtime_visible keeps the exemption key on
    # live census data, so the NEXT run drifts only on elements that were
    # previously visible and have since disappeared (true stale signal).
    refreshed = refresh_last_seen_census(
        registry, freshness["confirmed_keys"], census_probe_time,
    )
    stamped = refresh_runtime_visible(registry, freshness["confirmed_keys"])
    if refreshed or stamped:
        try:
            _save_registry(registry, harness_dir)
        except OSError as exc:
            logger.warning(
                f"[Stage ontology_audit] registry save failed "
                f"(last_seen_census refresh lost): {exc}"
            )

    if drifted:
        logger.warning(
            f"[Stage ontology_audit] drift {drift_rate:.1%} below threshold "
            f"{threshold:.1%} — {len(drifted)} drifted element(s): "
            f"{[(d['page'], d['label']) for d in drifted[:20]]}"
        )
    logger.info(
        f"[Stage ontology_audit] OK — drift {drift_rate:.1%} "
        f"(threshold {threshold:.1%}), last_seen_census refreshed on "
        f"{refreshed}/{freshness['total_registry_elements']} element(s), "
        f"report: {report_path}"
    )
    # P3: when drift exists (even below threshold), mark generated cases
    # referencing drifted elements as stale so --regen-stale-only can
    # selectively regenerate them later (spec: census 漂移触发选择性再生成).
    if drifted:
        _mark_stale_cases_best_effort(harness_dir)
    return StageStamp(
        stage="ontology_audit",
        started_at=started.isoformat(),
        finished_at=datetime.now().isoformat(),
        duration_sec=time.time() - t0,
        output_files=[str(report_path)],
        status="ok",
    )
