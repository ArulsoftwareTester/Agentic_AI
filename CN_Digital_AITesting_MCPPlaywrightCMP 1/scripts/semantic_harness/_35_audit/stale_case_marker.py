"""Stale Case Marker — P3 census-drift-triggered selective regeneration.

Spec: close-quality-loop-hint-gate-and-ontology-freshness / Requirement:
"census 漂移触发选择性再生成（P3）".

When the ontology freshness audit (P2-A) detects element drift, generated
cases that REFERENCE a drifted (missing) element are no longer trustworthy —
the element they click/fill/verify is gone from the live DOM. This module:

  1. ``mark_stale_cases(cases, drift)`` — pure marking pass: scans each
     case's step action text + intent_hint labels for references to any
     missing element label from the drift result and stamps
     ``stale=true`` + ``stale_reason`` on the case.
  2. ``run_stale_marking(harness_dir)`` — file-based runner: loads
     generated_cases_v2.json + the drift evidence (ontology_freshness_
     report.json, or element_registry vs runtime_dom_inventory when the
     report is absent), marks cases, and writes the file back.
  3. ``merge_regen_output(old_cases, new_cases, stale_names)`` — pure merge
     used by the pipeline's ``--regen-stale-only`` mode: after a fresh
     generation run, non-stale old cases pass through byte-identical while
     stale ones are replaced by their regenerated counterparts.
  4. ``load_stale_snapshot(cases_path)`` — loads an existing
     generated_cases_v2.json payload + its stale case names (pipeline hook).

Label matching is deliberately CONSERVATIVE to avoid false positives:
  - intent_hint ``target.label``: exact string equality (it IS the label);
  - action text: exact QUOTED match (``'Label'`` / ``"Label"``) always
    counts — a quoted token in "Click 'New Deal' button" is a strong signal;
  - action text: bare substring match ONLY when the label is >= 4 chars
    (short labels like "Add" would match unrelated words like "Additional").

Note: only ``missing`` elements (registry entries the census could not
confirm — removed/renamed) invalidate cases. ``new_unregistered`` elements
are additions no existing case can reference.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

GENERATED_CASES_FILENAME = "generated_cases_v2.json"

# Substring matching in action text is only allowed for labels at least
# this long (avoid false hits like "Add" matching "Additional").
MIN_SUBSTRING_LABEL_LEN = 4


# ── Stale marking (pure) ─────────────────────────────────────────────────────

def _drifted_missing_labels(drift: Any) -> List[Dict[str, str]]:
    """Normalize the drift payload's ``missing`` list.

    Accepts either a compute_freshness() result or an
    ontology_freshness_report.json payload (both carry ``missing`` as
    [{"page", "label", ...}, ...]). Entries with empty/blank labels are
    dropped (an empty label would substring-match everything).
    """
    if not isinstance(drift, dict):
        return []
    missing = drift.get("missing")
    if not isinstance(missing, list):
        return []
    return [
        {"page": str(m.get("page", "")), "label": str(m.get("label", ""))}
        for m in missing
        if isinstance(m, dict) and str(m.get("label", "")).strip()
    ]


def _step_references_label(step: Any, label: str) -> bool:
    """True when a single step references ``label`` (see module docstring)."""
    if not isinstance(step, dict):
        return False

    # 1. intent_hint target label — exact match (this IS the element label).
    hint = step.get("intent_hint")
    if isinstance(hint, dict):
        target = hint.get("target")
        if isinstance(target, dict) and target.get("label") == label:
            return True

    # 2. action text — quoted exact match always counts.
    action = str(step.get("action", "") or "")
    if f"'{label}'" in action or f'"{label}"' in action:
        return True

    # 3. action text — bare substring, only for labels long enough to be
    #    distinctive (short labels would false-positive on unrelated words).
    if len(label) >= MIN_SUBSTRING_LABEL_LEN and label in action:
        return True

    return False


def mark_stale_cases(cases: List[Dict[str, Any]], drift: Dict[str, Any]) -> Dict[str, Any]:
    """Mark cases that reference drifted (missing) elements as stale.

    MUTATES ``cases`` IN PLACE (documented contract — mirrors
    refresh_last_seen_census in ontology_freshness_audit): for every case,

      - if any step's action text or intent_hint label references a missing
        element label → ``case["stale"] = True`` and
        ``case["stale_reason"] = "references drifted element '<label>' (page=<page>)"``
        (first reference in step order wins);
      - otherwise → any pre-existing ``stale`` / ``stale_reason`` keys are
        REMOVED, so re-running the marker against a fresh drift result
        re-evaluates flags idempotently (drift resolved → flag cleared).

    Args:
        cases: list of generated case dicts ({"case_name", "steps": [...]}).
        drift: compute_freshness() result or ontology_freshness_report.json
            payload — only its ``missing`` list is consulted.

    Returns:
        {"total": total cases scanned, "stale": stale case count,
         "stale_case_names": [case_name, ...] in input order}.
    """
    missing = _drifted_missing_labels(drift)
    stale_case_names: List[str] = []

    for case in cases:
        if not isinstance(case, dict):
            continue
        reason: Optional[str] = None
        if missing:
            steps = case.get("steps")
            if isinstance(steps, list):
                for step in steps:
                    for entry in missing:
                        if _step_references_label(step, entry["label"]):
                            reason = (
                                f"references drifted element "
                                f"'{entry['label']}' (page={entry['page']})"
                            )
                            break
                    if reason:
                        break
        if reason:
            case["stale"] = True
            case["stale_reason"] = reason
            stale_case_names.append(str(case.get("case_name", "")))
        else:
            case.pop("stale", None)
            case.pop("stale_reason", None)

    return {
        "total": len(cases),
        "stale": len(stale_case_names),
        "stale_case_names": stale_case_names,
    }


# ── Regeneration merge (pure) ────────────────────────────────────────────────

def merge_regen_output(
    old_cases: List[Dict[str, Any]],
    new_cases: List[Dict[str, Any]],
    stale_names: List[str],
) -> List[Dict[str, Any]]:
    """Merge a fresh generation run into the previous case list (P3).

    Chosen integration approach (see also the --regen-stale-only block in
    run_pipeline._run_case_generator): case_generator_v2 has NO case-filter
    mechanism — ``generate_cases()`` always rebuilds the full case set from
    the semantic layers. So the pipeline runs the normal full generation and
    merges OUTSIDE the generator with this pure function:

      - non-stale old cases pass through BYTE-IDENTICAL (the very same dict
        objects, in the original order — they are not re-hinted, not
        re-DNA-enriched, not re-supervised);
      - a stale old case is dropped;
      - a fresh case whose case_name matches a stale old case REPLACES it at
        that position in the list;
      - a fresh case with a case_name NOT present among the old cases is
        APPENDED (covers both "stale case regenerated under a new name" —
        the stale original is dropped and the renamed replacement appended —
        and genuinely new cases);
      - a fresh case whose case_name matches a NON-stale old case is
        DISCARDED (the preserved old version wins — that case was not stale,
        so it must not change).

    Args:
        old_cases: previous generated_cases_v2.json "cases" list.
        new_cases: freshly generated (and supervision-filtered) case list —
            typically the FULL fresh set; irrelevant entries are dropped.
        stale_names: case_names marked stale in the old payload.

    Returns:
        The merged case list (new list; old/new dicts are reused, not
        copied — callers must not mutate shared dicts afterwards).
    """
    stale = {str(n) for n in stale_names if n}
    old_names = {
        str(c.get("case_name", ""))
        for c in old_cases
        if isinstance(c, dict) and c.get("case_name")
    }

    # First fresh case per case_name wins (case names are unique in
    # practice; this keeps the merge deterministic if they are not).
    fresh_by_name: Dict[str, Dict[str, Any]] = {}
    for c in new_cases:
        if not isinstance(c, dict):
            continue
        name = str(c.get("case_name", "") or "")
        if name and name not in fresh_by_name:
            fresh_by_name[name] = c

    merged: List[Dict[str, Any]] = []
    consumed: set = set()
    for case in old_cases:
        if not isinstance(case, dict):
            merged.append(case)
            continue
        name = str(case.get("case_name", "") or "")
        if name and name in stale:
            if name in fresh_by_name:
                merged.append(fresh_by_name[name])
                consumed.add(name)
            # else: stale case dropped — no fresh replacement arrived
            # (element removed entirely / replacement rejected by the
            # supervision gate).
            continue
        merged.append(case)

    # Append fresh cases with names that did not exist in the old payload.
    for c in new_cases:
        if not isinstance(c, dict):
            continue
        name = str(c.get("case_name", "") or "")
        if not name or name in old_names or name in consumed:
            continue
        merged.append(c)
        consumed.add(name)

    return merged


# ── File-based helpers ───────────────────────────────────────────────────────

def _load_json(path: Path) -> Optional[Any]:
    if not Path(path).is_file():
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(f"[StaleCaseMarker] read {path} failed: {exc}")
        return None


def load_stale_snapshot(
    cases_path: Path,
) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Load an existing generated_cases_v2.json payload + its stale names.

    Pipeline hook for ``--regen-stale-only``: called BEFORE generation so
    the pre-regeneration case set can be preserved and later merged.

    Returns:
        (payload, stale_case_names). ``payload`` is the full JSON object
        ({"generated_at", "case_count", "cases", ...}) or None when the
        file is missing/unreadable/malformed (caller decides how to
        degrade — the pipeline falls back to full generation).
    """
    payload = _load_json(Path(cases_path))
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        if payload is not None:
            logger.warning(
                f"[StaleCaseMarker] {Path(cases_path).name} has no 'cases' list"
            )
        return None, []
    stale_names = [
        str(c.get("case_name", "") or "")
        for c in payload["cases"]
        if isinstance(c, dict) and c.get("stale") and c.get("case_name")
    ]
    return payload, stale_names


def run_stale_marking(harness_dir: Path) -> Optional[Dict[str, Any]]:
    """Mark stale cases in a project harness dir (file-based runner).

    Loads ``<harness_dir>/generated_cases_v2.json`` plus the drift evidence:

      - ontology_freshness_report.json (written by run_ontology_audit) when
        present, else
      - computed on the fly from element_registry.json +
        runtime_dom_inventory.json via compute_freshness.

    Marks the cases in place (see mark_stale_cases) and writes the payload
    back with json.dumps(indent=2, ensure_ascii=False), preserving the
    top-level structure. Best-effort: missing files → skip with a log line
    (never raises).

    Args:
        harness_dir: the project harness dir (e.g. ``notes/dealforce/harness``)
            — i.e. ProjectConfig.output_dir.

    Returns:
        mark_stale_cases stats dict, or None when there was nothing to do
        (no cases file / no drift evidence / malformed payload).
    """
    harness_dir = Path(harness_dir)
    cases_path = harness_dir / GENERATED_CASES_FILENAME
    payload = _load_json(cases_path)
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        logger.info(
            f"[StaleCaseMarker] {cases_path.name} not found or has no 'cases' "
            f"list — nothing to mark"
        )
        return None

    # Lazy import: ontology_freshness_audit imports this module lazily in
    # run_ontology_audit, so importing it back at module level here would
    # be circular at call time from that direction.
    from semantic_harness._35_audit.ontology_freshness_audit import (
        CENSUS_FILENAME,
        REGISTRY_FILENAME,
        REPORT_FILENAME,
        compute_freshness,
    )

    drift: Optional[Dict[str, Any]] = _load_json(harness_dir / REPORT_FILENAME)
    if not isinstance(drift, dict) or not isinstance(drift.get("missing"), list):
        registry = _load_json(harness_dir / REGISTRY_FILENAME)
        census = _load_json(harness_dir / CENSUS_FILENAME)
        if registry is None or census is None:
            logger.info(
                "[StaleCaseMarker] no drift evidence (missing "
                f"{REPORT_FILENAME} and registry/census unavailable) — skip"
            )
            return None
        drift = compute_freshness(registry, census)

    stats = mark_stale_cases(payload["cases"], drift)
    payload["case_count"] = len(payload["cases"])
    cases_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    if stats["stale"]:
        logger.warning(
            f"[StaleCaseMarker] {stats['stale']}/{stats['total']} case(s) "
            f"marked stale (reference drifted elements): "
            f"{stats['stale_case_names'][:20]}"
        )
    else:
        logger.info(
            f"[StaleCaseMarker] 0/{stats['total']} case(s) reference drifted "
            f"elements — no stale marks written"
        )
    return stats


# ── Standalone CLI ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "P3 stale case marker: mark generated cases that reference "
            "drifted (missing) elements in generated_cases_v2.json"
        ),
    )
    parser.add_argument(
        "--notes-dir",
        required=True,
        help=(
            "Project harness dir containing generated_cases_v2.json and the "
            "drift evidence (ontology_freshness_report.json or "
            "element_registry.json + runtime_dom_inventory.json), "
            "e.g. notes/dealforce/harness"
        ),
    )
    cli_args = parser.parse_args()

    result = run_stale_marking(Path(cli_args.notes_dir))
    if result is None:
        print(f"[StaleCaseMarker] nothing to mark in {cli_args.notes_dir}")
    else:
        print(
            f"[StaleCaseMarker] total={result['total']} "
            f"stale={result['stale']} "
            f"stale_case_names={result['stale_case_names']}"
        )
