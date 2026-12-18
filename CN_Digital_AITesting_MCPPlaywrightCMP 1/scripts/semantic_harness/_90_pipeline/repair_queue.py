"""Repair queue — closed loop for advisory-stage flags (subtask 5.3).

Spec: repair-cases-only-pipeline-drop-gates — "repair_queue 消费路径闭环".

The queue is a落盘 artifact at ``notes/<project>/harness/repair_queue.json``.
Advisory stages (whole_case_validation / validation / capabilitygap_processing
/ precheck) FLAG outputs; this module collects those flags into queue entries
and consumes the PREVIOUS run's queue at report finalization:

Entry schema (per spec — exact keys):
    {
      "case_id", "step_no", "root_cause", "stage",
      "evidence",        # structured — NEVER a bare log dump
      "suggested_fix",
      "fixable",         # "cases_only" | "requires_source_driven"
      ... bookkeeping: entry_key / first_seen / last_verified / ...
    }

``evidence`` is structured:
    static: {type: "static", file, lines, excerpt<=20 lines/500 chars}
    probe:  {type: "probe", probe, target, expected, actual, timestamp,
             screenshot?}

``fixable`` is AUTO-JUDGED BY THE WRITER from the suggested_fix ACTION OBJECT
(never mapped from root_cause):
    action object = case content itself (step / assertion / text / split-merge)
        → cases_only
    action object = registry/census repair, template extension, login
        credentials, environment config → requires_source_driven

Consumption (spec — two consumers: human via existing PrecheckResult display,
and the next run):
    cases_only entries          → reproduce → fixed (no longer flagged) →
                                  REMOVE + record in consumption_log;
                                  still reproduced → keep + update last_verified
    requires_source_driven      → reproduction-confirm ONLY: keep + update
                                  last_verified (cleared by source-driven
                                  entry or ops, not by a cases-only rerun)

Idempotent: re-running the collection merges on
``(stage, case_id, step_no, root_cause)`` — no duplicate entries.

Legacy format compat: old repair_queue.json ({"flagged_cases": [...]}) is
converted into entries so nothing is silently dropped.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

QUEUE_FILENAME = "repair_queue.json"

FIXABLE_CASES_ONLY = "cases_only"
FIXABLE_SOURCE_DRIVEN = "requires_source_driven"

# fixable judgment — by suggested_fix ACTION OBJECT keywords (spec reference
# table; NOT a root_cause mapping).
_SOURCE_DRIVEN_ACTION_MARKERS = (
    "element_registry", "element registry", "registry", "census",
    "runtime census", "nav_menu_inventory", "ontology",
    "template", "credential", "password", "login", "log in", "sut",
    "environment", "service reachable", "config", "rebuild", "source-driven",
    "source driven", "ops",
)
_CASES_ONLY_ACTION_MARKERS = (
    "case step", "case_step", "step text", "step action", "action text",
    "assertion", "split", "merge", "rewrite", "edit case", "case content",
    "expected value", "expectation", "test data",
)

_EXCERPT_MAX_CHARS = 500
_EXCERPT_MAX_LINES = 20


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def judge_fixable(suggested_fix: Any) -> str:
    """Judge fixable from the suggested_fix ACTION OBJECT (spec 5.3).

    Cases-content actions (step/assertion/text/split-merge) → cases_only;
    registry/census repair, template extension, login credentials,
    environment config → requires_source_driven. Unknown action objects
    default to requires_source_driven (conservative — the entry stays in the
    queue until a source-driven action or explicit human triage clears it).
    """
    if isinstance(suggested_fix, dict):
        text = json.dumps(suggested_fix, ensure_ascii=False, default=str)
    else:
        text = str(suggested_fix or "")
    text = text.lower()
    if any(marker in text for marker in _SOURCE_DRIVEN_ACTION_MARKERS):
        return FIXABLE_SOURCE_DRIVEN
    if any(marker in text for marker in _CASES_ONLY_ACTION_MARKERS):
        return FIXABLE_CASES_ONLY
    return FIXABLE_SOURCE_DRIVEN


def static_evidence(file: str, lines: Optional[List[int]], excerpt: str) -> Dict[str, Any]:
    """Build a structured static evidence object ({file, lines, excerpt}).

    excerpt is truncated to ≤20 lines / ≤500 chars (spec minimum schema —
    never a bare log dump).
    """
    if not isinstance(excerpt, str):
        try:
            excerpt = json.dumps(excerpt, ensure_ascii=False, default=str)
        except Exception:
            excerpt = str(excerpt)
    excerpt_lines = excerpt.splitlines() or [excerpt]
    excerpt_lines = excerpt_lines[:_EXCERPT_MAX_LINES]
    trimmed = "\n".join(excerpt_lines)[:_EXCERPT_MAX_CHARS]
    return {
        "type": "static",
        "file": str(file),
        "lines": [int(l) for l in (lines or []) if isinstance(l, (int, float))],
        "excerpt": trimmed,
    }


def probe_evidence(
    probe: str,
    target: str,
    expected: str,
    actual: str,
    timestamp: Optional[str] = None,
    screenshot: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a structured probe evidence object (spec minimum schema)."""
    ev: Dict[str, Any] = {
        "type": "probe",
        "probe": str(probe or ""),
        "target": str(target or ""),
        "expected": str(expected or ""),
        "actual": str(actual or "")[:_EXCERPT_MAX_CHARS],
        "timestamp": timestamp or _utc_now_iso(),
    }
    if screenshot:
        ev["screenshot"] = str(screenshot)
    return ev


def entry_key(stage: str, case_id: str, step_no: Any, root_cause: str) -> str:
    """Stable idempotency key: (stage, case_id, step_no, root_cause)."""
    raw = f"{stage}|{case_id}|{int(step_no or 0)}|{root_cause}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _make_entry(
    stage: str,
    case_id: str,
    step_no: Any,
    root_cause: str,
    evidence: Dict[str, Any],
    suggested_fix: Any,
) -> Dict[str, Any]:
    return {
        "case_id": str(case_id or "(unknown)"),
        "step_no": int(step_no or 0),
        "root_cause": str(root_cause or "unknown"),
        "stage": str(stage),
        "evidence": evidence,
        "suggested_fix": suggested_fix,
        "fixable": judge_fixable(suggested_fix),
        "entry_key": entry_key(stage, case_id, step_no, root_cause),
    }


# ── Collectors (one per advisory stage artifact) ────────────────────────────

def _collect_whole_case_validation(output_dir: Path) -> List[Dict[str, Any]]:
    """whole_case_validation_report.json → entries (stage=whole_case_validation).

    One entry per flagged case (should_fail=True). Evidence = static excerpt
    of the first warnings; suggested_fix comes from the validator's
    fix_suggestion so fixable is judged from the ACTION OBJECT.
    """
    path = output_dir / "whole_case_validation_report.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("repair_queue: cannot read %s: %s", path.name, exc)
        return []
    entries: List[Dict[str, Any]] = []
    for case in data.get("cases", []) or []:
        if not isinstance(case, dict):
            continue
        warnings = [w for w in (case.get("warnings") or []) if isinstance(w, dict)]
        flagged = bool(case.get("should_fail")) or bool(warnings)
        if not flagged:
            continue
        first_w = warnings[0] if warnings else {}
        messages = [
            f"[{w.get('category','?')}] step {w.get('step_no','?')}: {w.get('message','')}"
            for w in warnings[:3]
        ]
        excerpt = "\n".join(m for m in messages if m) or "whole_case_validation flagged"
        # Prefer the validator's own fix suggestion; fall back to a
        # case-content action so genuinely static issues route to cases_only.
        suggested_fix = first_w.get("fix_suggestion") or (
            "Edit case steps/assertions flagged by whole_case_validation"
        )
        root_cause = f"whole_case_validation:{first_w.get('category', 'warning')}"
        entries.append(_make_entry(
            stage="whole_case_validation",
            case_id=str(case.get("case_id") or case.get("case_name") or "(unknown)"),
            step_no=first_w.get("step_no", 0),
            root_cause=root_cause,
            evidence=static_evidence(
                file="notes/<project>/harness/whole_case_validation_report.json",
                lines=[],
                excerpt=excerpt,
            ),
            suggested_fix=suggested_fix,
        ))
    return entries


def _collect_validation(output_dir: Path) -> List[Dict[str, Any]]:
    """dry_run_report.json → entries (stage=validation).

    Failed dry-run cases are advisory flags (keep-and-mark). Evidence =
    bounded excerpt of the case's failure payload; the suggested_fix targets
    case content (steps/assertions) so the action object routes to
    cases_only.
    """
    path = output_dir / "dry_run_report.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("repair_queue: cannot read %s: %s", path.name, exc)
        return []
    entries: List[Dict[str, Any]] = []
    for case_result in data.get("case_results", []) or []:
        if not isinstance(case_result, dict) or case_result.get("passed", True):
            continue
        case_name = str(
            case_result.get("case_name")
            or case_result.get("case_id")
            or "(unknown)"
        )
        step_no = case_result.get("failed_step") or 0
        failure_payload: Dict[str, Any] = {
            k: v for k, v in case_result.items()
            if k in ("error", "message", "failure_category", "failed_step", "reason")
        }
        excerpt = (
            json.dumps(failure_payload, ensure_ascii=False, default=str)
            if failure_payload else str(case_result.get("error", "dry_run failed"))
        )
        entries.append(_make_entry(
            stage="validation",
            case_id=case_name,
            step_no=step_no,
            root_cause=str(case_result.get("failure_category") or "validation_failed"),
            evidence=static_evidence(
                file="notes/<project>/harness/dry_run_report.json",
                lines=[],
                excerpt=excerpt,
            ),
            suggested_fix=(
                "Edit case steps/assertions that failed the mock dry-run "
                "(check step text, expected values, step split/merge)"
            ),
        ))
    return entries


def _collect_capabilitygap(output_dir: Path) -> List[Dict[str, Any]]:
    """capabilitygap_resolution_report.json → entries (stage=capabilitygap_processing).

    Unresolved capability gaps are template/source-side work → the suggested
    fix action object is template extension → requires_source_driven.
    """
    path = output_dir / "capabilitygap_resolution_report.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("repair_queue: cannot read %s: %s", path.name, exc)
        return []
    gaps: List[Any] = []
    for key in ("unresolved_gaps", "unresolved", "gaps", "gap_records"):
        val = data.get(key)
        if isinstance(val, list):
            gaps.extend(v for v in val if isinstance(v, dict))
    entries: List[Dict[str, Any]] = []
    for gap in gaps:
        suggested_fix = (
            "Extend the executor template / source-driven capability layer "
            f"for capability '{gap.get('capability', gap.get('gap_id', ''))}'"
        )
        entries.append(_make_entry(
            stage="capabilitygap_processing",
            case_id=str(gap.get("case_name") or gap.get("case_id") or "(capability_gap)"),
            step_no=gap.get("step_no", 0),
            root_cause="capability_gap",
            evidence=static_evidence(
                file="notes/<project>/harness/capabilitygap_resolution_report.json",
                lines=[],
                excerpt=json.dumps(gap, ensure_ascii=False, default=str),
            ),
            suggested_fix=suggested_fix,
        ))
    return entries


_PRECHECK_NAV_ROOT_CAUSES = ("menu_path", "menu-path", "nav-target", "nav_target")


def _precheck_suggested_fix(root_cause: str) -> str:
    """Suggested fix by precheck root cause (spec Evidence #2 ordering).

    Navigation-family failures are FIRST an ops action (SUT credentials —
    dual-entry gap #11), then case/registry fixes. element failures keep
    root_cause=element and route to registry repair (source-driven).
    wait-timeout is a case-content adjustment (cases_only).
    """
    rc = (root_cause or "").lower()
    if "element" in rc:
        return (
            "Repair the element_registry entry for the failed element "
            "(source-driven), then re-probe"
        )
    if any(marker in rc for marker in _PRECHECK_NAV_ROOT_CAUSES) or rc in (
        "auth_unavailable", "navigation",
    ):
        return (
            "Provide SUT login credentials (auth chain — ops action), then "
            "re-run precheck; if menus still mismatch, fix menu_path"
        )
    if "wait" in rc or "timeout" in rc:
        return "Adjust the step wait/timeout values in the case steps"
    return (
        "Provide SUT login credentials (auth chain — ops action), then "
        "re-run precheck"
    )


def _collect_precheck(output_dir: Path) -> List[Dict[str, Any]]:
    """precheck_results.json → entries (stage=precheck), probe evidence.

    Also picks up the ENVIRONMENT-LEVEL entry (root_cause=auth_unavailable,
    environment_level=true — emitted by the precheck stage into its result
    artifact when the login smoke fails): one environment entry instead of
    per-case noise.
    """
    path = output_dir / "precheck_results.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("repair_queue: cannot read %s: %s", path.name, exc)
        return []
    if not isinstance(data, dict):
        return []
    generated_at = data.get("generated_at")
    entries: List[Dict[str, Any]] = []

    def _env_entry(root_cause: str, actual: str, evidence_ts: Optional[str]) -> None:
        suggested_fix = (
            "Provide SUT login credentials (auth chain — ops action); "
            "unauthenticated precheck results are not trustworthy"
        )
        entries.append(_make_entry(
            stage="precheck",
            case_id="(environment)",
            step_no=0,
            root_cause=root_cause or "auth_unavailable",
            evidence=probe_evidence(
                probe="runtime_executability_precheck.login_smoke",
                target="SUT login/session",
                expected="authenticated session (login smoke passes)",
                actual=actual or "authentication unavailable",
                timestamp=evidence_ts or generated_at,
            ),
            suggested_fix=suggested_fix,
        ))

    # Shape A: top-level environment-level flags.
    if data.get("environment_level") or data.get("not_run_reason") == "auth_unavailable":
        _env_entry(
            str(data.get("root_cause") or "auth_unavailable"),
            str(data.get("environment_reason") or data.get("error") or ""),
            generated_at,
        )

    # Shape B: environment entry inside results[].
    for entry in data.get("results", []) or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("environment_level"):
            _env_entry(
                str(entry.get("root_cause") or entry.get("not_run_reason") or "auth_unavailable"),
                str(entry.get("precheck_failed_reason") or entry.get("reason") or ""),
                generated_at,
            )
            continue
        if entry.get("precheck_result") != "failed":
            continue
        root_cause = str(entry.get("root_cause") or "precheck_failed")
        evidence = probe_evidence(
            probe="runtime_executability_precheck",
            target=str(
                entry.get("menu_path")
                or entry.get("target")
                or entry.get("case_name")
                or ""
            ),
            expected=str(entry.get("expected") or "step navigates and elements resolve"),
            actual=str(entry.get("precheck_failed_reason") or "precheck failed"),
            timestamp=generated_at,
            screenshot=entry.get("screenshot"),
        )
        entries.append(_make_entry(
            stage="precheck",
            case_id=str(entry.get("case_name") or "(unknown)"),
            step_no=entry.get("precheck_failed_step", 0),
            root_cause=root_cause,
            evidence=evidence,
            suggested_fix=_precheck_suggested_fix(root_cause),
        ))
    return entries


def collect_queue_entries(output_dir: Any) -> List[Dict[str, Any]]:
    """Collect flagged outputs from ALL advisory-stage artifacts (subtask 5.3)."""
    output_dir = Path(output_dir)
    entries: List[Dict[str, Any]] = []
    entries.extend(_collect_whole_case_validation(output_dir))
    entries.extend(_collect_validation(output_dir))
    entries.extend(_collect_capabilitygap(output_dir))
    entries.extend(_collect_precheck(output_dir))
    return entries


def import_flagged_to_entries(
    flagged_cases: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Convert import_postprocess flagged entries ({case_id, reason}) to queue entries.

    The import stage flags gate-failed-but-imported cases; their suggested
    fix action object is case content triage → usually cases_only (judged
    per reason).
    """
    entries: List[Dict[str, Any]] = []
    for flagged in flagged_cases or []:
        if not isinstance(flagged, dict):
            continue
        reason = str(flagged.get("reason", "pre_import:unknown_failure"))
        suggested_fix = (
            "Triage the flagged case: if the case content is wrong, edit "
            "case steps/assertions; if the executor misbehaves, escalate to "
            "source-driven"
        )
        entries.append(_make_entry(
            stage="import_postprocess",
            case_id=str(flagged.get("case_id", "(unknown)")),
            step_no=0,
            root_cause=reason,
            evidence=static_evidence(
                file="notes/<project>/harness/case_import_report.json",
                lines=[],
                excerpt=reason,
            ),
            suggested_fix=suggested_fix,
        ))
    return entries


# ── Queue load / write / consumption ────────────────────────────────────────

def _load_existing_queue(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"entries": [], "consumption_log": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("repair_queue: cannot read existing %s: %s", path.name, exc)
        return {"entries": [], "consumption_log": []}
    if not isinstance(data, dict):
        return {"entries": [], "consumption_log": []}
    # Legacy format: {"flagged_cases": [...]} — convert so old entries
    # participate in consumption instead of being silently dropped.
    if "entries" not in data and isinstance(data.get("flagged_cases"), list):
        data["entries"] = import_flagged_to_entries(data["flagged_cases"])
        for e in data["entries"]:
            e["first_seen"] = data.get("generated_at") or "(legacy)"
    data.setdefault("entries", [])
    data.setdefault("consumption_log", [])
    return data


def update_repair_queue(
    output_dir: Any,
    extra_entries: Optional[List[Dict[str, Any]]] = None,
    project: Optional[str] = None,
) -> Dict[str, Any]:
    """Consume the existing queue + merge this run's flags (closed loop).

    1. Read the existing ``repair_queue.json`` (previous run's queue).
    2. Collect this run's advisory-stage flags (+ any extra entries, e.g.
       import_postprocess keep-and-mark flags).
    3. Consume: entries reproduced this run stay (last_verified updated);
       cases_only entries NOT reproduced are removed + recorded in
       consumption_log; requires_source_driven entries are always kept with
       last_verified updated (reproduction-confirm only).
    4. Write the merged queue (idempotent — keyed by entry_key).

    Non-blocking: all exceptions are caught and logged.
    """
    output_dir = Path(output_dir)
    path = output_dir / QUEUE_FILENAME
    ts = _utc_now_iso()
    try:
        existing = _load_existing_queue(path)
        fresh = collect_queue_entries(output_dir)
        fresh.extend(extra_entries or [])
        fresh_by_key: Dict[str, Dict[str, Any]] = {}
        for e in fresh:
            # De-dup within this run too (same flag from two artifacts).
            fresh_by_key[e["entry_key"]] = e

        kept: List[Dict[str, Any]] = []
        consumption_log: List[Dict[str, Any]] = list(existing.get("consumption_log", []))
        for old in existing.get("entries", []):
            key = old.get("entry_key") or entry_key(
                old.get("stage", ""), old.get("case_id", ""),
                old.get("step_no", 0), old.get("root_cause", ""),
            )
            reproduced = fresh_by_key.pop(key, None)
            fixable = judge_fixable(old.get("suggested_fix"))
            if reproduced:
                # Reproduced this run → keep with refreshed evidence + verdict.
                merged = dict(old)
                for field in ("case_id", "step_no", "root_cause", "stage",
                              "evidence", "suggested_fix"):
                    if reproduced.get(field) is not None:
                        merged[field] = reproduced[field]
                merged["fixable"] = judge_fixable(merged.get("suggested_fix"))
                merged["entry_key"] = key
                merged.setdefault("first_seen", old.get("first_seen", ts))
                merged["last_verified"] = ts
                merged["last_verification_outcome"] = "reproduced"
                kept.append(merged)
            elif fixable == FIXABLE_CASES_ONLY:
                # Reproduce → NOT reproduced → fixed between runs → remove + record.
                consumption_log.append({
                    "removed_at": ts,
                    "entry_key": key,
                    "case_id": old.get("case_id"),
                    "stage": old.get("stage"),
                    "root_cause": old.get("root_cause"),
                    "outcome": "not_reproduced_removed",
                    "summary": (
                        "cases_only entry no longer flagged this run — "
                        "considered fixed, removed from queue"
                    ),
                })
                logger.info(
                    "repair_queue: cases_only entry removed (not reproduced): "
                    "%s / %s / %s", old.get("stage"), old.get("case_id"),
                    old.get("root_cause"),
                )
            else:
                # requires_source_driven → reproduction-confirm only: KEEP +
                # update last_verified.
                merged = dict(old)
                merged["fixable"] = fixable
                merged["entry_key"] = key
                merged["last_verified"] = ts
                merged["last_verification_outcome"] = "still_pending_source_driven"
                kept.append(merged)

        # New entries this run.
        for key, e in fresh_by_key.items():
            e = dict(e)
            e["first_seen"] = ts
            e["last_verified"] = ts
            e["last_verification_outcome"] = "new"
            kept.append(e)

        queue: Dict[str, Any] = {
            "generated_at": ts,
            "spec": "repair-cases-only-pipeline-drop-gates (subtask 5.3)",
            "project": project or "",
            "consumption": {
                "cases_only": "reproduce → fix → remove + record; still reproduced → keep",
                "requires_source_driven": (
                    "reproduction-confirm only — keep + update last_verified; "
                    "cleared by source-driven entry or ops"
                ),
            },
            "counts": {
                "total": len(kept),
                "cases_only": sum(
                    1 for e in kept if e.get("fixable") == FIXABLE_CASES_ONLY
                ),
                "requires_source_driven": sum(
                    1 for e in kept if e.get("fixable") == FIXABLE_SOURCE_DRIVEN
                ),
            },
            "entries": kept,
            "consumption_log": consumption_log,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8",
        )
        logger.info(
            "repair_queue: %d entries (%d cases_only / %d requires_source_driven), "
            "%d lifetime consumption record(s) → %s",
            queue["counts"]["total"], queue["counts"]["cases_only"],
            queue["counts"]["requires_source_driven"],
            len(consumption_log), path,
        )
        return queue
    except Exception as exc:  # noqa: BLE001 — observability must not raise
        logger.warning("update_repair_queue failed (non-blocking): %s", exc)
        return {"entries": [], "consumption_log": [], "counts": {"total": 0}}


__all__ = [
    "FIXABLE_CASES_ONLY",
    "FIXABLE_SOURCE_DRIVEN",
    "QUEUE_FILENAME",
    "collect_queue_entries",
    "entry_key",
    "import_flagged_to_entries",
    "judge_fixable",
    "probe_evidence",
    "static_evidence",
    "update_repair_queue",
]
