"""One-click UI drift recovery orchestrator (spec task 3).

Closes the loop opened by :mod:`semantic_harness._12_runtime_probe.drift_detector`:
after drift is DETECTED and cases are MARKED drifted, this module RECOVERS the
affected cases in one command:

  1. DETECT  — ``run_drift_detection(project, ...)`` (SCAN → IMPORT → FETCH →
               DIFF → REPORT → MARK → SMOKE) and load ``report_items`` from
               ``notes/<project>/harness/ui_drift_detection_report.json``.
  2. TRIAGE  — pure function :func:`triage_recovery` classifies every drifted
               case into recovery buckets using the detector's own matching
               primitives (``extract_case_labels`` + ``_pages_match``):
                 - ALL matched items Changed            → RERUN bucket
                 - ANY matched item Removed             → REGENERATE bucket
                   (+ the affected page set)
                 - no matched items (shouldn't happen)  → conservative RERUN
               Added-type items belong to the detector's smoke stage and are
               only surfaced as ``smoke_review`` (never executed here).
  3. ACT     — RERUN bucket: ONE ``POST /TestCase/EnqueueAllForProject`` call
               with all changed case ids. REGENERATE bucket:
               ``case_generator_v2.generate_cases(target_pages=...)`` →
               ``save_cases(generated_cases_v2_recovery.json)`` →
               ``case_importer.import_cases(mode="incremental")`` (upsert by
               TestName — same-name cases updated in place, nothing deleted)
               → resolve updated case ids by name → enqueue (one call).
               SKIPPED ENTIRELY in dry-run (no enqueue/import/generation).
  4. POLL    — ``TestCaseRunHistoryEntity`` (via case_importer's DB access,
               same pattern as ``_rc6_sample_rerun.py``) every 20 s with a
               10-minute cap PER CASE, until every enqueued id reaches a
               terminal result. A pre-enqueue baseline watermark (history
               Id + BaseModifyTime) per case prevents stale pre-rerun rows
               from being mistaken for the rerun outcome; the modify-time
               watermark is required because EnqueueAllForProject REUSES
               the existing history row in place (same Id) when one exists.
  5. REPORT  — ``notes/<project>/harness/drift_recovery_report.json`` with
               per-case rows ``{case_id, case_name, before, action, after,
               detail}`` and totals ``{rerun_passed, rerun_failed,
               regenerated, smoke_review}``. In dry-run every would-be action
               row is written with ``action="planned"`` and NO side effects
               happen.

Every action is logged with a structured ``[DriftRecovery] stage=...``
prefix so the Harness job log stream shows progress.

Usage (standalone)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._90_pipeline.drift_recovery --project dealforce \
        --environment-id 1013449654450266112
    # plan only — no enqueue/import/generation side effects:
    python -m semantic_harness._90_pipeline.drift_recovery --project dealforce --dry-run

Pipeline integration::

    from semantic_harness._90_pipeline.drift_recovery import run_drift_recovery
    report = run_drift_recovery("dealforce", environment_id=env_id)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe import drift_api_client
from semantic_harness._12_runtime_probe.drift_api_client import (
    DriftApiClient,
    DriftApiError,
)
from semantic_harness._12_runtime_probe.drift_detector import (
    CHANGE_ADDED,
    CHANGE_CHANGED,
    CHANGE_REMOVED,
    REPORT_FILENAME as DRIFT_REPORT_FILENAME,
    STATUS_CHANGED,
    STATUS_DRIFTED,
    _pages_match,
    _resolve_project_id,
    _row_field,
    extract_case_labels,
    run_drift_detection,
    sync_recovery_suite,
)

logger = logging.getLogger(__name__)

# ── Constants ───────────────────────────────────────────────────────────────

# Local recovery report artifact (written to notes/<project>/harness/).
REPORT_FILENAME = "drift_recovery_report.json"

# Regenerated case set artifact (feed for the incremental re-import).
RECOVERY_CASES_FILENAME = "generated_cases_v2_recovery.json"

# Batch rerun endpoint (TestCaseController.EnqueueAllForProject — input:
# {ProjectId, EnvironmentId, SuiteId optional, TestCaseIds optional}; when
# TestCaseIds is non-empty exactly those cases are enqueued).
ENDPOINT_ENQUEUE_ALL = "/TestCase/EnqueueAllForProject"

# Run-history polling (same conventions as notes/dealforce/harness/
# _rc6_sample_rerun.py: 20 s interval, 10-min cap per case — a run step may
# take up to 2 min, so 10 min covers a short queue).
POLL_INTERVAL_SEC = 20
POLL_TIMEOUT_SEC = 600

# TestCaseRunHistoryEntity RunStatus/RunResult are int C# enums, not strings:
#   TestCaseRunStatus:  0=NoRun 1=NoStart 2=Running 3=Finished 4=Deferred
#   TestCaseRunResult:  0=NotRun 1=Success 2=Failure 3=Cancelled 4=Blocked
_RUN_STATUS_MAP = {
    0: "no_run", 1: "no_start", 2: "running", 3: "finished", 4: "deferred",
}
_RUN_RESULT_MAP = {
    0: "not_run", 1: "passed", 2: "failed", 3: "cancelled", 4: "blocked",
}
# A case counts as settled when its result is one of these (blocked is a
# verdict too — the executor refused to run it).
TERMINAL_RESULTS = ("passed", "failed", "blocked")


# ── Pure triage (unit-testable, no I/O) ─────────────────────────────────────

@dataclass
class TriageResult:
    """Recovery buckets for the drifted cases (see :func:`triage_recovery`)."""

    # Cases whose matched drift items are ALL ChangeType=Changed → rerun.
    changed_ids: List[int] = field(default_factory=list)
    # Cases with at least one matched ChangeType=Removed item → regenerate.
    removed_case_ids: List[int] = field(default_factory=list)
    # Pages (report PageName space) whose elements were Removed and matched
    # at least one case in the regenerate bucket — the regeneration targets.
    removed_pages: List[str] = field(default_factory=list)
    # Added-type report items — surfaced for smoke-case review only, never
    # executed here (the detector's smoke stage already imported them).
    smoke_review_items: List[Dict[str, Any]] = field(default_factory=list)
    # Subset of changed_ids that had NO matched items (shouldn't happen —
    # conservative rerun; noted in the report).
    unmatched_case_ids: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "changed_ids": list(self.changed_ids),
            "removed_case_ids": list(self.removed_case_ids),
            "removed_pages": list(self.removed_pages),
            "smoke_review_count": len(self.smoke_review_items),
            "unmatched_case_ids": list(self.unmatched_case_ids),
        }


def _item_change_type(item: Dict[str, Any]) -> str:
    return str(_row_field(item, "ChangeType", "") or "")


def triage_recovery(
    drift_items: List[Dict[str, Any]],
    case_matches: Dict[int, List[Dict[str, Any]]],
) -> TriageResult:
    """Classify drifted cases into recovery buckets (pure — no I/O).

    Args:
        drift_items: ``report_items`` from the drift detection report
            (``{PageName, ElementLabel, ChangeType, Detail}`` rows; Added
            rows feed the smoke_review surface only).
        case_matches: mapping case_id → matched drift items for that case
            (built by :func:`compute_case_matches` with the detector's own
            matching logic). A case_id mapping to an empty list means the
            backend marked it drifted but no item matched locally —
            conservatively rerun.

    Classification per case:
      - ALL matched items ``Changed``          → ``changed_ids`` (rerun)
      - ANY matched item ``Removed``           → ``removed_case_ids`` and the
        item's pages join ``removed_pages`` (regenerate)
      - no (non-Added) matched items           → conservative ``changed_ids``
        + ``unmatched_case_ids``
    Added-type items never classify a case for execution.
    """
    changed_ids: List[int] = []
    removed_case_ids: List[int] = []
    removed_pages: set = set()
    unmatched_case_ids: List[int] = []

    for case_id in sorted(case_matches):
        items = [
            i for i in (case_matches.get(case_id) or [])
            if isinstance(i, dict) and _item_change_type(i) != CHANGE_ADDED
        ]
        if not items:
            # Backend said drifted but nothing matched locally — conservative
            # rerun (a rerun is always safe; regeneration is page-scoped).
            changed_ids.append(case_id)
            unmatched_case_ids.append(case_id)
            continue
        if any(_item_change_type(i) == CHANGE_REMOVED for i in items):
            removed_case_ids.append(case_id)
            removed_pages.update(
                str(_row_field(i, "PageName", "") or "")
                for i in items
                if _item_change_type(i) == CHANGE_REMOVED
                and _row_field(i, "PageName", "")
            )
        else:
            changed_ids.append(case_id)

    smoke_review_items = [
        dict(i) for i in (drift_items or [])
        if isinstance(i, dict) and _item_change_type(i) == CHANGE_ADDED
    ]
    return TriageResult(
        changed_ids=changed_ids,
        removed_case_ids=removed_case_ids,
        removed_pages=sorted(removed_pages),
        smoke_review_items=smoke_review_items,
        unmatched_case_ids=unmatched_case_ids,
    )


def compute_case_matches(
    report_items: List[Dict[str, Any]],
    cases: List[Dict[str, Any]],
) -> Dict[int, List[Dict[str, Any]]]:
    """Map each affected case_id to its matched Removed/Changed drift items.

    REUSES the detector's matching logic (exact label match on the same page,
    suffix-insensitive — identical to ``drift_detector.match_cases_to_drift``)
    via its pure primitives: ``extract_case_labels`` + ``_pages_match``.

    A case_id is present in the result when at least one item matched OR the
    backend's MARK step flagged it ``drifted`` (empty list then — triage
    reruns it conservatively). Added items never match a case.
    """
    # (page, label) → drift report row — Removed/Changed only, exactly the
    # same drifted-element index match_cases_to_drift builds.
    drifted_elements: Dict[Any, Dict[str, Any]] = {}
    for item in report_items or []:
        if not isinstance(item, dict):
            continue
        if _item_change_type(item) not in (CHANGE_ADDED, "Changed") and \
                _item_change_type(item) != CHANGE_REMOVED:
            continue
        if _item_change_type(item) == CHANGE_ADDED:
            continue
        page = str(_row_field(item, "PageName", "") or "")
        label = str(_row_field(item, "ElementLabel", "") or "")
        if page and label:
            drifted_elements[(page, label)] = item

    matches: Dict[int, List[Dict[str, Any]]] = {}
    for case in cases or []:
        if not isinstance(case, dict):
            continue
        try:
            case_id = int(str(case.get("Id") or "").strip())
        except (TypeError, ValueError):
            continue
        if case_id <= 0:
            continue
        backend_status = str(case.get("UiDriftStatus") or "").strip().lower()
        case_page = str(case.get("Module") or "")
        labels = set(extract_case_labels(case))
        matched = [
            item
            for (page, label), item in drifted_elements.items()
            if label in labels and _pages_match(case_page, page)
        ]
        # "drifted" = legacy MARK status; "changed" = versioned-baseline
        # status (spec: versioned-baseline-drift-triage) — same semantics,
        # so both count as backend-flagged for the conservative triage.
        if matched or backend_status in (STATUS_DRIFTED, STATUS_CHANGED):
            matches[case_id] = matched
    return matches


# ── Small helpers ───────────────────────────────────────────────────────────

def _to_int(value: Any) -> int:
    """Best-effort int coercion (0 on failure)."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def _load_drift_report_items(
    project: str, summary: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Load ``report_items`` from the detector's local report JSON."""
    path = Path(str(summary.get("report_path") or ""))
    if not path.is_file():
        try:
            path = ProjectConfig.load(project).output_dir / DRIFT_REPORT_FILENAME
        except Exception as exc:  # noqa: BLE001 — config problems are non-fatal
            logger.warning(
                "[DriftRecovery] stage=load_report cannot resolve the "
                "detection report path: %s", exc,
            )
            return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        items = payload.get("report_items") or []
        logger.info(
            "[DriftRecovery] stage=load_report loaded %d report item(s) "
            "from %s", len(items), path,
        )
        return [i for i in items if isinstance(i, dict)]
    except (OSError, ValueError) as exc:
        logger.warning(
            "[DriftRecovery] stage=load_report failed to read %s: %s",
            path, exc,
        )
        return []


def _matched_detail(items: List[Dict[str, Any]]) -> str:
    """Human-readable one-line summary of a case's matched drift items."""
    parts = [
        f"{_item_change_type(i)} '{_row_field(i, 'ElementLabel', '')}' "
        f"on {_row_field(i, 'PageName', '')}"
        for i in items if isinstance(i, dict)
    ]
    return "; ".join(p for p in parts if p.strip("'\" ") )


# ── Backend actions (enqueue / poll) ────────────────────────────────────────

def _enqueue_cases(
    client: DriftApiClient,
    project_id: int,
    environment_id: str,
    case_ids: List[int],
    stage: str,
) -> Dict[str, int]:
    """Enqueue case ids via ``POST /TestCase/EnqueueAllForProject``.

    One call per bucket (all ids in a single request). Reuses the
    DriftApiClient transport (auth headers + Tag==1 envelope handling).

    Returns ``{"requested", "enqueued", "failed"}`` from BatchEnqueueResult.
    """
    if not case_ids:
        return {"requested": 0, "enqueued": 0, "failed": 0}
    body = {
        "ProjectId": str(project_id),
        "EnvironmentId": str(environment_id),
        "SuiteId": "0",
        "TestCaseIds": [str(_to_int(c)) for c in case_ids],
    }
    payload = client._request("POST", ENDPOINT_ENQUEUE_ALL, json_body=body)
    data = drift_api_client._pick(payload, "Data", {}) or {}
    result = {
        "requested": len(case_ids),
        "enqueued": int(drift_api_client._pick(data, "TotalEnqueued", 0) or 0),
        "failed": int(drift_api_client._pick(data, "TotalFailed", 0) or 0),
    }
    logger.info(
        "[DriftRecovery] stage=%s enqueue requested=%d enqueued=%d failed=%d",
        stage, result["requested"], result["enqueued"], result["failed"],
    )
    return result


def _map_run_status(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, int):
        return _RUN_STATUS_MAP.get(value, str(value))
    return str(value).lower()


def _map_run_result(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, int):
        return _RUN_RESULT_MAP.get(value, str(value))
    return str(value).lower()


def _fetch_run_results_once(case_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """One snapshot of the latest TestCaseRunHistoryEntity row per case.

    Reads the DB directly (no per-case RunHistory API) — same pattern as
    ``notes/dealforce/harness/_rc6_sample_rerun.py`` via case_importer's
    connection helpers. Each record carries ``history_id`` AND
    ``modify_time`` (BaseModifyTime) — the pair forms the freshness
    watermark used by :func:`_poll_run_results`.
    """
    from semantic_harness._90_pipeline import case_importer

    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT TestCaseId, RunStatus, RunResult, Id, BaseModifyTime "
            "FROM TestCaseRunHistoryEntity "
            "WHERE TestCaseId IN %s ORDER BY Id DESC",
            (tuple(case_ids),),
            conn,
        )
        results: Dict[int, Dict[str, Any]] = {}
        for tc_id, status, result, hid, modify_time in cursor.fetchall():
            key = _to_int(tc_id)
            if key in results:
                continue  # first row per case = latest (ORDER BY Id DESC)
            results[key] = {
                "status": _map_run_status(status),
                "result": _map_run_result(result),
                "history_id": hid,
                "modify_time": modify_time,
            }
        return results
    finally:
        conn.close()


def _baseline_history_ids(
    case_ids: List[int],
) -> Dict[int, Dict[str, Any]]:
    """Latest history row watermark per case captured BEFORE the enqueue.

    ``EnqueueAllForProject`` REUSES the case's existing history row in
    place when one exists (same Id, BaseCreateTime/RunBatchGuid reset —
    verified live), so a freshness check on history Id alone can never
    accept the rerun outcome. The watermark therefore carries both
    ``history_id`` (new-row inserts) and ``modify_time`` (same-row reuse:
    the executor bumps BaseModifyTime to == EndRunTime on completion).
    Must be called before every ``_enqueue_cases`` call.
    """
    try:
        pre = _fetch_run_results_once(case_ids)
        return {
            cid: {
                "history_id": int(rec.get("history_id") or 0),
                "modify_time": rec.get("modify_time"),
            }
            for cid, rec in pre.items()
        }
    except Exception as exc:  # noqa: BLE001 — poll still proceeds
        logger.warning(
            "[DriftRecovery] stage=poll_baseline failed: %s "
            "(poll will accept any row for these cases)", exc,
        )
        return {}


def _poll_run_results(
    case_ids: List[int],
    baseline: Optional[Dict[int, Dict[str, Any]]] = None,
    interval_sec: int = POLL_INTERVAL_SEC,
    per_case_timeout_sec: int = POLL_TIMEOUT_SEC,
) -> Dict[int, Dict[str, Any]]:
    """Poll TestCaseRunHistoryEntity until every case settles (batch poll).

    A row counts as FRESH — i.e. produced by THIS run, not a stale
    terminal row from before the rerun — when it beats the pre-enqueue
    baseline (``{case_id: {history_id, modify_time}}``) on either
    watermark:

      - history Id strictly greater  → the enqueue inserted a NEW row;
      - BaseModifyTime strictly greater → the enqueue REUSED the existing
        row in place (same Id) and the executor bumped BaseModifyTime to
        == EndRunTime on completion (verified live behavior of
        EnqueueAllForProject).

    Per-case cap: ``per_case_timeout_sec`` (10 min); a case whose cap
    expires without a fresh terminal row is reported as not_run.

    Returns ``{case_id: {"status", "result", "history_id", "modify_time"}}``
    (missing case = no fresh row seen).
    """
    pending = [_to_int(c) for c in case_ids if _to_int(c) > 0]
    base_marks: Dict[int, Dict[str, Any]] = {
        int(k): (v if isinstance(v, dict) else {"history_id": v})
        for k, v in (baseline or {}).items()
    }
    if not pending:
        return {}
    deadlines = {cid: time.monotonic() + per_case_timeout_sec for cid in pending}
    latest: Dict[int, Dict[str, Any]] = {}
    while True:
        try:
            snapshot = _fetch_run_results_once(pending)
        except Exception as exc:  # noqa: BLE001 — a bad poll round is retried
            logger.warning(
                "[DriftRecovery] stage=poll history query failed (will "
                "retry): %s", exc,
            )
            snapshot = {}
        for cid in pending:
            rec = snapshot.get(cid)
            if not rec:
                continue
            if _is_fresh_row(rec, base_marks.get(cid)):
                latest[cid] = rec
        still_pending = [
            cid for cid in pending
            if (latest.get(cid, {}).get("result") not in TERMINAL_RESULTS)
            and time.monotonic() < deadlines[cid]
        ]
        if not still_pending:
            break
        logger.info(
            "[DriftRecovery] stage=poll waiting on %d case(s): %s",
            len(still_pending), still_pending,
        )
        time.sleep(interval_sec)
    return latest


def _is_fresh_row(
    rec: Dict[str, Any], base: Optional[Dict[str, Any]]
) -> bool:
    """True when ``rec`` beats the pre-enqueue baseline watermark."""
    if not base:
        return True
    if int(rec.get("history_id") or 0) > int(base.get("history_id") or 0):
        return True
    mark = base.get("modify_time")
    now = rec.get("modify_time")
    if mark is None or now is None:
        return False  # same Id, no comparable modify-time → stale
    try:
        return now > mark
    except TypeError:  # mixed str/datetime — fall back to string compare
        return str(now) > str(mark)


def _after_from_result(rec: Optional[Dict[str, Any]]) -> str:
    """Map a poll record to the report's ``after`` verdict."""
    result = str((rec or {}).get("result") or "")
    if result == "passed":
        return "passed"
    if result in ("failed", "blocked"):
        return "failed"
    return "not_run"


# ── Regeneration (Removed bucket) ───────────────────────────────────────────

def _regenerate_cases(
    project: str,
    pages: List[str],
    project_id: int,
    output_dir: Path,
    client: DriftApiClient,
) -> List[Dict[str, Any]]:
    """Regenerate the affected pages' case set and import it (upsert).

    generate_cases(target_pages=...) → save_cases(generated_cases_v2_recovery
    .json) → case_importer.import_cases(mode="incremental") — incremental mode
    WITHOUT a change impact report upserts the incoming cases by TestName
    (same-name cases are updated IN PLACE, keeping their snowflake Id) and
    deletes nothing, so all unaffected cases and their run history survive.

    Returns per-case rows: ``{case_name, case_id, import_action, detail}``
    (case_id resolved via the ImportResult, cross-checked against a fresh
    backend fetch by TestName).
    """
    from semantic_harness._60_generator import case_generator_v2
    from semantic_harness._90_pipeline import case_importer

    target_pages = {str(p) for p in pages if str(p)}
    cases = case_generator_v2.generate_cases(project, target_pages=target_pages)
    logger.info(
        "[DriftRecovery] stage=regenerate generated=%d case(s) for page(s) %s",
        len(cases), sorted(target_pages),
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    cases_path = output_dir / RECOVERY_CASES_FILENAME
    case_generator_v2.save_cases(cases, cases_path, project=project)
    logger.info(
        "[DriftRecovery] stage=regenerate saved %s", cases_path,
    )

    import_results = case_importer.import_cases(
        cases=cases,
        project_id=project_id,
        mode="incremental",
        conn_str=case_importer.DEFAULT_CONN_STR,
        project_name=project or None,
    )

    # Resolve updated case ids by name (prefer the importer's own result;
    # fall back to a fresh backend fetch keyed by TestName).
    name_to_id: Dict[str, int] = {}
    try:
        for case in client.get_project_test_cases(project_id):
            name = str(case.get("TestName") or "")
            cid = _to_int(case.get("Id"))
            if name and cid > 0:
                name_to_id[name] = cid
    except DriftApiError as exc:
        logger.warning(
            "[DriftRecovery] stage=regenerate id-resolution fetch failed: %s",
            exc,
        )

    rows: List[Dict[str, Any]] = []
    for r in import_results or []:
        case_name = getattr(r, "case_name", "")
        action = getattr(r, "action", "")
        case_id = _to_int(getattr(r, "case_id", 0)) or name_to_id.get(case_name, 0)
        detail = str(getattr(r, "reason", "") or "")
        if action == "error":
            logger.error(
                "[DriftRecovery] stage=regenerate import failed for '%s': %s",
                case_name, detail,
            )
        rows.append({
            "case_name": case_name,
            "case_id": case_id if case_id > 0 else None,
            "import_action": action,
            "detail": f"regenerated for page(s) {sorted(target_pages)}; "
                      f"import={action or 'unknown'}"
                      + (f": {detail}" if action == "error" and detail else ""),
        })
    return rows


# ── Main flow ───────────────────────────────────────────────────────────────

def run_drift_recovery(
    project: str,
    environment_id: str = "",
    dry_run: bool = False,
    generate_smoke_cases: bool = True,
    api_base: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the full one-click drift recovery for ``project``.

    Args:
        project: Project name (e.g. "dealforce").
        environment_id: Backend EnvironmentId for the batch rerun (required
            unless ``dry_run``).
        dry_run: Run detection + triage only — print the buckets and planned
            actions, write the report with ``action="planned"``, and perform
            NO enqueue/import/generation side effects.
        generate_smoke_cases: Passed to the detector's smoke stage (Added
            elements → review-required smoke cases). Forced OFF in dry-run
            (smoke generation imports cases — a side effect).
        api_base: Optional backend base URL override.

    Returns:
        The recovery report dict (also written to
        ``notes/<project>/harness/drift_recovery_report.json``).
    """
    environment_id = str(environment_id or "").strip()
    if not dry_run and not environment_id:
        raise ValueError(
            "environment_id is required when dry_run=False (batch rerun "
            "target environment)"
        )

    # ── Step 1: drift detection + case fetch + matching ──────────────────
    smoke_enabled = generate_smoke_cases and not dry_run
    logger.info(
        "[DriftRecovery] stage=drift_detect project=%s dry_run=%s "
        "generate_smoke_cases=%s", project, dry_run, smoke_enabled,
    )
    summary = run_drift_detection(
        project, api_base=api_base, generate_smoke_cases=smoke_enabled,
    )
    report_items = _load_drift_report_items(project, summary)
    project_id = _resolve_project_id(project)
    if project_id <= 0:
        raise RuntimeError(
            f"cannot resolve project_id for '{project}' — set project_id in "
            "the project config or the HARNESS_PROJECT_ID env var"
        )
    client = DriftApiClient(api_base=api_base)
    cases = client.get_project_test_cases(project_id)
    case_matches = compute_case_matches(report_items, cases)
    before_status = {
        _to_int(c.get("Id")): str(c.get("UiDriftStatus") or "")
        for c in cases if isinstance(c, dict) and _to_int(c.get("Id")) > 0
    }
    case_names = {
        _to_int(c.get("Id")): str(c.get("TestName") or "")
        for c in cases if isinstance(c, dict) and _to_int(c.get("Id")) > 0
    }

    # ── Step 2: triage ────────────────────────────────────────────────────
    triage = triage_recovery(report_items, case_matches)
    logger.info(
        "[DriftRecovery] triage buckets — rerun(changed)=%d %s | "
        "regenerate(removed)=%d %s pages=%s | smoke_review=%d | "
        "conservative_rerun(no match)=%s",
        len(triage.changed_ids), triage.changed_ids,
        len(triage.removed_case_ids), triage.removed_case_ids,
        triage.removed_pages, len(triage.smoke_review_items),
        triage.unmatched_case_ids,
    )

    report: Dict[str, Any] = {
        "project": project,
        "project_id": project_id,
        "generated_at": datetime.now().astimezone().isoformat(),
        "dry_run": dry_run,
        "drift_detection": {
            "ok": summary.get("ok"),
            "batch_id_latest": summary.get("batch_id_latest", ""),
            "report_rows": summary.get("report_rows", 0),
            "cases_drifted": summary.get("cases_drifted", 0),
            "cases_clean": summary.get("cases_clean", 0),
            "smoke_cases_generated": summary.get("smoke_cases_generated", 0),
            "smoke_cases_imported": summary.get("smoke_cases_imported", 0),
            "detection_report_path": summary.get("report_path", ""),
        },
        "triage": triage.to_dict(),
        "cases": [],
        "totals": {
            "rerun_passed": 0, "rerun_failed": 0, "regenerated": 0,
            "smoke_review": 0,
        },
        "report_path": "",
    }
    rows: List[Dict[str, Any]] = report["cases"]

    enqueued_ids: List[int] = []
    baseline: Dict[int, int] = {}

    if dry_run:
        # ── Dry-run: NO enqueue/import/generation — plan only ────────────
        for case_id in triage.changed_ids:
            rows.append({
                "case_id": case_id,
                "case_name": case_names.get(case_id, ""),
                "before": before_status.get(case_id, ""),
                "action": "planned",
                "after": "not_run",
                "detail": (
                    _matched_detail(case_matches.get(case_id) or [])
                    or "no matched drift items — conservative rerun"
                ),
            })
        for case_id in triage.removed_case_ids:
            rows.append({
                "case_id": case_id,
                "case_name": case_names.get(case_id, ""),
                "before": before_status.get(case_id, ""),
                "action": "planned",
                "after": "not_run",
                "detail": (
                    f"matched Removed drift item(s) — page case set for "
                    f"{triage.removed_pages} would be regenerated"
                ),
            })
        for item in triage.smoke_review_items:
            rows.append({
                "case_id": None,
                "case_name": _smoke_case_name(item),
                "before": "",
                "action": "planned",
                "after": "not_run",
                "detail": (
                    f"[smoke_review] Added element on "
                    f"{_row_field(item, 'PageName', '')}: "
                    f"{_row_field(item, 'Detail', '')}"
                ),
            })
        report["totals"]["regenerated"] = len(triage.removed_case_ids)
        report["totals"]["smoke_review"] = len(triage.smoke_review_items)
        logger.info(
            "[DriftRecovery] stage=plan DRY-RUN — %d rerun + %d regenerate "
            "(pages %s) + %d smoke_review; no side effects performed",
            len(triage.changed_ids), len(triage.removed_case_ids),
            triage.removed_pages, len(triage.smoke_review_items),
        )
    else:
        # ── Step 3a: rerun the Changed bucket (ONE enqueue call) ─────────
        if triage.changed_ids:
            baseline.update(_baseline_history_ids(triage.changed_ids))
            _enqueue_cases(
                client, project_id, environment_id, triage.changed_ids,
                stage="rerun_changed",
            )
            enqueued_ids.extend(triage.changed_ids)
            for case_id in triage.changed_ids:
                rows.append({
                    "case_id": case_id,
                    "case_name": case_names.get(case_id, ""),
                    "before": before_status.get(case_id, ""),
                    "action": "rerun",
                    "after": "not_run",
                    "detail": (
                        _matched_detail(case_matches.get(case_id) or [])
                        or "no matched drift items — conservative rerun"
                    ),
                })
        else:
            logger.info(
                "[DriftRecovery] stage=rerun_changed nothing to rerun "
                "(empty Changed bucket)",
            )

        # ── Step 3b: regenerate the Removed bucket ───────────────────────
        enqueued_regenerated: List[int] = []
        if triage.removed_case_ids or triage.removed_pages:
            for case_id in triage.removed_case_ids:
                rows.append({
                    "case_id": case_id,
                    "case_name": case_names.get(case_id, ""),
                    "before": before_status.get(case_id, ""),
                    "action": "regenerated",
                    "after": "not_run",
                    "detail": (
                        f"matched Removed drift item(s) — superseded by the "
                        f"regenerated case set for page(s) "
                        f"{triage.removed_pages}"
                    ),
                })
            try:
                regen_rows = _regenerate_cases(
                    project, triage.removed_pages, project_id,
                    ProjectConfig.load(project).output_dir, client,
                )
            except Exception as exc:  # noqa: BLE001 — record, don't crash
                logger.error(
                    "[DriftRecovery] stage=regenerate failed: %s "
                    "(rerun bucket results are unaffected)", exc,
                )
                regen_rows = []
            for regen in regen_rows:
                rows.append({
                    "case_id": regen["case_id"],
                    "case_name": regen["case_name"],
                    "before": "",
                    "action": "regenerated",
                    "after": "not_run",
                    "detail": regen["detail"],
                })
                if regen["case_id"]:
                    enqueued_regenerated.append(regen["case_id"])
            if enqueued_regenerated:
                baseline.update(_baseline_history_ids(enqueued_regenerated))
                _enqueue_cases(
                    client, project_id, environment_id,
                    enqueued_regenerated, stage="enqueue_regenerated",
                )
                enqueued_ids.extend(enqueued_regenerated)
            else:
                logger.warning(
                    "[DriftRecovery] stage=enqueue_regenerated no resolvable "
                    "regenerated case ids — nothing enqueued",
                )
        else:
            logger.info(
                "[DriftRecovery] stage=regenerate nothing to regenerate "
                "(empty Removed bucket)",
            )

        # Baselines were captured pre-enqueue by _baseline_history_ids —
        # only rows created by THIS run (higher history Id) may count as
        # the rerun outcome.

        # ── Step 4: poll until every enqueued id settles ─────────────────
        if enqueued_ids:
            logger.info(
                "[DriftRecovery] stage=poll polling %d enqueued case(s) "
                "every %ds (cap %ds per case)",
                len(enqueued_ids), POLL_INTERVAL_SEC, POLL_TIMEOUT_SEC,
            )
            results = _poll_run_results(enqueued_ids, baseline=baseline)
            for row in rows:
                if row["action"] not in ("rerun", "regenerated"):
                    continue
                if not row["case_id"]:
                    continue  # unresolved regenerated case — never enqueued
                row["after"] = _after_from_result(results.get(row["case_id"]))
                rec = results.get(row["case_id"]) or {}
                if rec:
                    row["detail"] = (
                        f"{row['detail']} | run result={rec.get('result')} "
                        f"status={rec.get('status')}"
                    )
        else:
            logger.info(
                "[DriftRecovery] stage=poll nothing was enqueued — skipping",
            )

        # ── Step 4b: reconcile UiDriftStatus with the rerun outcomes ─────
        # Rerun-passed cases ARE healthy against the live app — flip them
        # back to clean so the Suite page's one-click button dims right
        # after the recovery ends. Failed/timed-out cases stay drifted for
        # attention. Best-effort: failures only warn, never fail the run.
        rerun_pass_ids = sorted({
            r["case_id"] for r in rows
            if r["action"] in ("rerun", "regenerated") and r["case_id"]
            and r["after"] == "passed"
        })
        rerun_fail_ids = sorted({
            r["case_id"] for r in rows
            if r["action"] in ("rerun", "regenerated") and r["case_id"]
            and r["after"] == "failed"
        })
        if rerun_pass_ids or rerun_fail_ids:
            updates = (
                [{"TestCaseId": cid, "UiDriftStatus": "clean",
                  "UiDriftDetail": "recovery rerun passed"}
                 for cid in rerun_pass_ids]
                + [{"TestCaseId": cid, "UiDriftStatus": STATUS_DRIFTED,
                    "UiDriftDetail": "recovery rerun failed"}
                   for cid in rerun_fail_ids]
            )
            try:
                client.update_ui_drift_status(updates)
                logger.info(
                    "[DriftRecovery] stage=status_reconcile clean=%s "
                    "drifted_kept=%s", rerun_pass_ids, rerun_fail_ids,
                )
            except Exception as exc:  # noqa: BLE001 — non-blocking
                logger.warning(
                    "[DriftRecovery] stage=status_reconcile failed: %s "
                    "(non-blocking)", exc,
                )
        # Suite membership mirrors the still-drifted set: everything that
        # was drifted before the rerun and did not pass (best-effort).
        drifted_before = {
            cid for cid, st in before_status.items() if st == STATUS_DRIFTED
        }
        still_drifted = drifted_before - set(rerun_pass_ids)
        try:
            synced = sync_recovery_suite(project_id, still_drifted)
            logger.info(
                "[DriftRecovery] stage=suite_resync members=%d "
                "(still_drifted=%s)", synced, sorted(still_drifted),
            )
            report["status_reconcile"] = {
                "rerun_passed_to_clean": len(rerun_pass_ids),
                "rerun_failed_kept_drifted": len(rerun_fail_ids),
                "suite_members_after": synced,
            }
        except Exception as exc:  # noqa: BLE001 — non-blocking
            logger.warning(
                "[DriftRecovery] stage=suite_resync failed: %s (non-blocking)",
                exc,
            )

        # Smoke rows (never executed) + totals.
        for item in triage.smoke_review_items:
            rows.append({
                "case_id": None,
                "case_name": _smoke_case_name(item),
                "before": "",
                "action": "smoke_review",
                "after": "not_run",
                "detail": (
                    f"[smoke_review] Added element on "
                    f"{_row_field(item, 'PageName', '')}: "
                    f"{_row_field(item, 'Detail', '')}"
                ),
            })
        report["totals"]["rerun_passed"] = sum(
            1 for r in rows
            if r["action"] == "rerun" and r["after"] == "passed"
        )
        report["totals"]["rerun_failed"] = sum(
            1 for r in rows
            if r["action"] == "rerun" and r["after"] == "failed"
        )
        report["totals"]["regenerated"] = sum(
            1 for r in rows if r["action"] == "regenerated"
        )
        report["totals"]["smoke_review"] = len(triage.smoke_review_items)

    # ── Step 5: write the report + final summary ─────────────────────────
    _write_recovery_report(project, report)
    logger.info(
        "[DriftRecovery] DONE — totals=%s rows=%d report=%s",
        json.dumps(report["totals"], ensure_ascii=False), len(rows),
        report["report_path"] or "(unresolved)",
    )
    return report


def _smoke_case_name(item: Dict[str, Any]) -> str:
    """Case name of the smoke case the detector generated for an Added item
    (same convention as drift_smoke_casegen.smoke_case_name)."""
    try:
        from semantic_harness._12_runtime_probe.drift_smoke_casegen import (
            smoke_case_name,
        )
        return smoke_case_name(
            str(_row_field(item, "PageName", "") or ""),
            str(_row_field(item, "ElementLabel", "") or ""),
        )
    except Exception:  # noqa: BLE001 — naming is cosmetic
        return (
            f"[UI-Drift] {_row_field(item, 'PageName', '')} - "
            f"{_row_field(item, 'ElementLabel', '')}"
        )


def _write_recovery_report(project: str, report: Dict[str, Any]) -> None:
    """Write drift_recovery_report.json (best-effort, never fails the run)."""
    try:
        harness_dir = ProjectConfig.load(project).output_dir
        harness_dir.mkdir(parents=True, exist_ok=True)
        path = harness_dir / REPORT_FILENAME
        path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        report["report_path"] = str(path)
    except Exception as exc:  # noqa: BLE001 — non-blocking artifact
        logger.warning(
            "[DriftRecovery] failed to write %s: %s (non-blocking)",
            REPORT_FILENAME, exc,
        )


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> int:
    """CLI entry point (see module docstring for usage)."""
    parser = argparse.ArgumentParser(
        description="One-click UI drift recovery — detect, triage, rerun "
                    "Changed-affected cases, regenerate Removed-affected "
                    "pages, poll run results and write a recovery report.",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. dealforce)",
    )
    parser.add_argument(
        "--environment-id", default="",
        help="Backend EnvironmentId for the batch rerun (required unless "
             "--dry-run; dealforce: 1013449654450266112)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", default=False,
        help="Run detection + triage only — print buckets and planned "
             "actions, write the report with action='planned', perform NO "
             "enqueue/import/generation side effects",
    )
    parser.add_argument(
        "--no-smoke", action="store_true", default=False,
        help="Skip the detector's smoke-case generation for Added elements",
    )
    parser.add_argument(
        "--api-base", default="",
        help="Backend API base URL override "
             "(default: HARNESS_API_BASE_URL env → http://localhost:5001)",
    )
    args = parser.parse_args()

    if not args.dry_run and not args.environment_id:
        parser.error("--environment-id is required unless --dry-run")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    try:
        run_drift_recovery(
            args.project,
            environment_id=args.environment_id,
            dry_run=args.dry_run,
            generate_smoke_cases=not args.no_smoke,
            api_base=args.api_base or None,
        )
    except (DriftApiError, RuntimeError, ValueError) as exc:
        logger.error("[DriftRecovery] run failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
