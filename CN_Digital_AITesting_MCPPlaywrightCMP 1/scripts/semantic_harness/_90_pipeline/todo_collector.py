"""TodoCollector — collect actionable items from pipeline gap reports.

Reads 4 gap-report JSON files produced by the harness pipeline (under
``notes/{project}/harness/``) and POSTs each entry to the backend
CapabilityGap API (``POST /api/capabilitygap/record``) so it surfaces as an
Action Item in the developer dashboard.

Report files (all optional — missing files are skipped gracefully):
  1. ``failure_classification_report.json`` — array of
     ``{case_name, classification_name, fix_target, fix_layer, evidence,
     suggested_action}`` → GapType 5 (FailureClassification)
  2. ``coverage_gap_report.json`` —
     ``{gaps: [{page, component_coverage, scenario_coverage, case_count}]}``
     → GapType 4 (CoverageGap) for entries with ``component_coverage < 0.5``
  3. ``ontology_gap_report.json`` —
     ``{summary: {...}, gaps: [{type, detail, ...}]}``
     → GapType 6 (OntologyGap)
  4. ``dry_run_report.json`` —
     ``{total_cases, passed, failed, failures: [{case_name, error, ...}]}``
     → GapType 7 (DryRunFailure)

Design:
  - **Fire-and-forget**: HTTP calls use a short timeout and never raise —
    failures are logged as warnings and the loop continues (per spec §13.8).
  - **Graceful degradation**: missing files, malformed JSON, and HTTP errors
    are all logged at WARNING level and skipped. ``collect_todos`` NEVER raises.
  - **Field truncation**: payload fields are truncated to respect the
    CapabilityGapEntity column MaxLength constraints (Context/Action/TargetType
    = 64, ErrorPattern = 256, RunGuid = 64).
  - **Upsert semantics**: the backend upserts by ``(Project, Context, Action)``
    so repeated runs accumulate ``OccurrenceCount`` rather than duplicating rows.

GapType mapping (must match ``CapabilityGapEntity.GapType`` in C#):
  1 = NoBuilder              (existing — set by action_codegen.py)
  2 = BuilderFailure         (existing)
  3 = RecordingDiscovered    (existing)
  4 = CoverageGap            (NEW — this module)
  5 = FailureClassification  (NEW — this module)
  6 = OntologyGap            (NEW — this module)
  7 = DryRunFailure          (NEW — this module)
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:  # pragma: no cover
    _HAS_REQUESTS = False
    requests = None  # type: ignore[assignment]

# ── GapType codes (mirror CapabilityGapEntity.GapType in C#) ───────────────
GAP_TYPE_NO_BUILDER = 1
GAP_TYPE_BUILDER_FAILURE = 2
GAP_TYPE_RECORDING_DISCOVERED = 3
GAP_TYPE_COVERAGE_GAP = 4
GAP_TYPE_FAILURE_CLASSIFICATION = 5
GAP_TYPE_ONTOLOGY_GAP = 6
GAP_TYPE_DRY_RUN_FAILURE = 7
GAP_TYPE_LLM_FALLBACK = 8  # Spec: llm-fallback-classifier-rule-resync (Task 6)

# ── Report file names (under notes/{project}/harness/) ────────────────────
_FAILURE_CLASSIFICATION_REPORT = "failure_classification_report.json"
_COVERAGE_GAP_REPORT = "coverage_gap_report.json"
_ONTOLOGY_GAP_REPORT = "ontology_gap_report.json"
_DRY_RUN_REPORT = "dry_run_report.json"

# Pages with component_coverage below this threshold become CoverageGap items.
_COVERAGE_THRESHOLD = 0.5

# Backend CapabilityGap API path (relative to backend_url).
_RECORD_PATH = "/api/capabilitygap/record"
_LIST_PATH = "/api/capabilitygap/list"
_RESOLVE_PATH = "/api/capabilitygap/resolve"

# Gap types managed by this collector (stale auto-resolution scope).
# Types 1/2/3/8 are reported by OTHER sources (MCP runtime, recording
# discovery, case_semantic_auditor) — the collector never re-measures
# them, so it MUST NOT auto-resolve them.
_COLLECTOR_MANAGED_GAP_TYPES = frozenset({
    GAP_TYPE_COVERAGE_GAP,
    GAP_TYPE_FAILURE_CLASSIFICATION,
    GAP_TYPE_ONTOLOGY_GAP,
    GAP_TYPE_DRY_RUN_FAILURE,
})

# HTTP request timeout (seconds) — fire-and-forget, non-blocking.
_REQUEST_TIMEOUT = 5.0

# DB column MaxLength constraints (CapabilityGapEntity).
_MAX_CONTEXT = 64
_MAX_ACTION = 64
_MAX_TARGET_TYPE = 64
_MAX_RUN_GUID = 64
_MAX_ERROR_PATTERN = 256


def _truncate(value: Any, max_len: int) -> str:
    """Convert ``value`` to str and truncate to ``max_len`` characters.

    Respects the CapabilityGapEntity column MaxLength constraints so the
    backend INSERT does not fail on over-length strings.
    """
    if value is None:
        return ""
    s = str(value)
    if len(s) > max_len:
        return s[:max_len]
    return s


def _post_record(backend_url: str, payload: Dict[str, Any]) -> bool:
    """POST one CapabilityGap record to the backend.

    Returns ``True`` on HTTP 200, ``False`` otherwise. NEVER raises — all
    exceptions (network errors, timeouts, JSON decode errors) are caught
    and logged at WARNING level so the caller's loop continues.
    """
    if not _HAS_REQUESTS:
        logger.warning(
            "[TodoCollector] requests not installed — POST to backend skipped"
        )
        return False
    url = f"{backend_url.rstrip('/')}{_RECORD_PATH}"
    try:
        resp = requests.post(url, json=payload, timeout=_REQUEST_TIMEOUT)
        if resp.status_code == 200:
            return True
        body_snippet = ""
        try:
            body_snippet = resp.text[:200] if resp.text else ""
        except Exception:  # noqa: BLE001 — defensive, never re-raise
            pass
        logger.warning(
            "[TodoCollector] POST %s returned HTTP %s: %s",
            url, resp.status_code, body_snippet,
        )
        return False
    except Exception as exc:  # noqa: BLE001 — fire-and-forget must never raise
        logger.warning("[TodoCollector] POST %s failed: %s", url, exc)
        return False


def record_gap(
    project: str,
    gap_type: int,
    context: str,
    action: str,
    error_pattern: str = "",
    suggested_fix: str = "",
    target_type: str = "",
    run_guid: str = "",
    backend_url: str = "http://localhost:5001",
) -> bool:
    """Post a single gap record to the CapabilityGap API.

    Unified entry point for harness modules to report gaps WITHOUT writing
    intermediate JSON files. Fire-and-forget: never raises, returns False
    on any error.

    Spec: llm-fallback-classifier-rule-resync (Task 6 — unified gap reporting)

    Args:
        project: Project name (e.g., "testing_coworker").
        gap_type: One of GAP_TYPE_* constants (1-8).
        context: Execution context (e.g., "page", "dry_run", "llm_fallback").
        action: Action name or case identifier.
        error_pattern: Human-readable error description (truncated to 256).
        suggested_fix: Fix suggestion for the developer.
        target_type: Target type (e.g., "button", "iframe").
        run_guid: Pipeline run identifier.
        backend_url: Backend base URL.

    Returns:
        True if POST succeeded (HTTP 200), False otherwise.
    """
    payload = {
        "Project": _truncate(project, _MAX_ACTION),
        "Context": _truncate(context, _MAX_CONTEXT),
        "Action": _truncate(action, _MAX_ACTION),
        "TargetType": _truncate(target_type, _MAX_TARGET_TYPE),
        "GapType": gap_type,
        "ErrorPattern": _truncate(error_pattern, _MAX_ERROR_PATTERN),
        "SuggestedFix": suggested_fix,
        "RunGuid": _truncate(run_guid, _MAX_RUN_GUID),
        "OccurrenceCount": 1,
    }
    return _post_record(backend_url, payload)


def record_llm_fallback_gap(
    project: str,
    case_name: str,
    step_no: int,
    reason: str,
    original_action: str,
    standardized_action: str,
    run_guid: str = "",
    backend_url: str = "http://localhost:5001",
) -> bool:
    """Post a GapType=8 (LlmFallbackEligible) record to CapabilityGap API.

    Convenience wrapper around :func:`record_gap` for LLM fallback steps.
    Called by case_semantic_auditor when a step has
    ``intent_hint.llm_fallback_eligible=True``.

    Spec: llm-fallback-classifier-rule-resync (Task 6)

    Args:
        project: Project name.
        case_name: Case name containing the LLM fallback step.
        step_no: Step number.
        reason: LLM fallback reason (one of 8 reasons from
            classify_llm_fallback_eligible).
        original_action: Original step action text (before standardization).
        standardized_action: Standardized action text (after standardization).
        run_guid: Pipeline run identifier.
        backend_url: Backend base URL.

    Returns:
        True if POST succeeded, False otherwise.
    """
    error_pattern = (
        f"LLM fallback step (reason={reason}): "
        f"{original_action[:100]} → {standardized_action[:100]}"
    )
    suggested_fix = (
        f"Step {step_no} is pending LLM fallback at runtime. "
        f"Reason: {reason}. The step has been standardized for better "
        f"LLM parsing. Monitor runtime execution to verify LLM handles it."
    )
    return record_gap(
        project=project,
        gap_type=GAP_TYPE_LLM_FALLBACK,
        context="llm_fallback",
        action=f"{case_name}#step{step_no}",
        error_pattern=error_pattern,
        suggested_fix=suggested_fix,
        target_type=reason,
        run_guid=run_guid,
        backend_url=backend_url,
    )


def _collect_failure_classification(
    project: str,
    run_guid: str,
    items: List[Dict[str, Any]],
    backend_url: str,
    keys_out: Optional[set] = None,
) -> int:
    """POST each failure-classification row as GapType 5.

    Field mapping:
      - Context = "case"
      - Action  = classification_name + "#" + case_hash (unique per case)
      - TargetType = fix_target
      - ErrorPattern = classification_name + ": " + evidence
      - SuggestedFix = suggested_action
    """
    import hashlib
    count = 0
    for item in items:
        classification = item.get("classification_name") or ""
        case_name = item.get("case_name") or ""
        evidence = item.get("evidence") or ""
        fix_target = item.get("fix_target") or ""
        suggested_action = item.get("suggested_action") or ""
        # Make Action unique per case — the backend dedup key is
        # (Project, Context, Action). If Action=classification_name only,
        # all 11 "button_not_found" rows collapse into 1. Include a short
        # hash of case_name to make each row unique.
        case_hash = hashlib.md5(case_name.encode("utf-8")).hexdigest()[:8]
        unique_action = f"{classification}#{case_hash}"
        action_key = _truncate(unique_action, _MAX_ACTION)
        payload = {
            "Project": project,
            "Context": "case",
            "Action": action_key,
            "TargetType": _truncate(fix_target, _MAX_TARGET_TYPE),
            "GapType": GAP_TYPE_FAILURE_CLASSIFICATION,
            "ErrorPattern": _truncate(
                f"{classification}: {evidence}", _MAX_ERROR_PATTERN
            ),
            "SuggestedFix": suggested_action,
            "RunGuid": _truncate(run_guid, _MAX_RUN_GUID),
            "OccurrenceCount": 1,
        }
        _post_record(backend_url, payload)
        if keys_out is not None:
            keys_out.add((GAP_TYPE_FAILURE_CLASSIFICATION, "case", action_key))
        count += 1
    return count


def _collect_coverage_gap(
    project: str,
    run_guid: str,
    report: Dict[str, Any],
    backend_url: str,
    keys_out: Optional[set] = None,
) -> int:
    """POST coverage-gap entries (component_coverage < 0.5) as GapType 4.

    Field mapping:
      - Context = "coverage"
      - Action  = page_name
      - TargetType = "page"
      - ErrorPattern = f"coverage={component_coverage}"
      - SuggestedFix = f"Add test cases for page '{page_name}' — current coverage {N}%"
    """
    gaps = report.get("gaps") or []
    count = 0
    for gap in gaps:
        page_name = gap.get("page") or gap.get("page_name") or ""
        component_coverage = gap.get("component_coverage")
        if component_coverage is None:
            continue
        try:
            cov_val = float(component_coverage)
        except (TypeError, ValueError):
            continue
        if cov_val >= _COVERAGE_THRESHOLD:
            continue
        suggested = (
            f"Add test cases for page '{page_name}' — "
            f"current coverage {cov_val * 100:.0f}%"
        )
        action_key = _truncate(page_name, _MAX_ACTION)
        payload = {
            "Project": project,
            "Context": "coverage",
            "Action": action_key,
            "TargetType": "page",
            "GapType": GAP_TYPE_COVERAGE_GAP,
            "ErrorPattern": _truncate(f"coverage={cov_val}", _MAX_ERROR_PATTERN),
            "SuggestedFix": suggested,
            "RunGuid": _truncate(run_guid, _MAX_RUN_GUID),
            "OccurrenceCount": 1,
        }
        _post_record(backend_url, payload)
        if keys_out is not None:
            keys_out.add((GAP_TYPE_COVERAGE_GAP, "coverage", action_key))
        count += 1
    return count


def _collect_ontology_gap(
    project: str,
    run_guid: str,
    report: Dict[str, Any],
    backend_url: str,
    keys_out: Optional[set] = None,
) -> int:
    """POST ontology-gap entries as GapType 6.

    Field mapping:
      - Context = "ontology"
      - Action  = gap_type (category for grouping in UI)
      - TargetType = "ontology"
      - ErrorPattern = gap_type + ": " + detail (unique per gap — prevents
        backend dedup from collapsing 127 gaps into 3 rows)
      - SuggestedFix = detail
    """
    gaps = report.get("gaps") or []
    count = 0
    for gap in gaps:
        gap_type = gap.get("type") or ""
        detail = gap.get("detail") or ""
        # ErrorPattern must be unique per gap — include detail so the backend
        # upsert (Project, Context, Action) doesn't collapse 127 gaps into 3.
        # The backend dedup key is (Project, Context, Action), but Action is
        # the category. The detail goes into ErrorPattern to make each row
        # distinguishable in the UI. However, since the backend upserts by
        # (Project, Context, Action) and Action=gap_type (only 3 values),
        # we MUST make Action unique by including a short hash of detail.
        # This way each ontology gap gets its own row in the DB.
        import hashlib
        detail_hash = hashlib.md5(detail.encode("utf-8")).hexdigest()[:8]
        unique_action = f"{gap_type}#{detail_hash}"
        action_key = _truncate(unique_action, _MAX_ACTION)
        payload = {
            "Project": project,
            "Context": "ontology",
            "Action": action_key,
            "TargetType": "ontology",
            "GapType": GAP_TYPE_ONTOLOGY_GAP,
            "ErrorPattern": _truncate(f"{gap_type}: {detail}", _MAX_ERROR_PATTERN),
            "SuggestedFix": detail,
            "RunGuid": _truncate(run_guid, _MAX_RUN_GUID),
            "OccurrenceCount": 1,
        }
        _post_record(backend_url, payload)
        if keys_out is not None:
            keys_out.add((GAP_TYPE_ONTOLOGY_GAP, "ontology", action_key))
        count += 1
    return count


def _collect_dry_run_failure(
    project: str,
    run_guid: str,
    report: Dict[str, Any],
    backend_url: str,
    keys_out: Optional[set] = None,
) -> int:
    """POST dry-run failure entries as GapType 7.

    Field mapping:
      - Context = "dry_run"
      - Action  = case_name[:64]
      - TargetType = "case"
      - ErrorPattern = error[:256]
      - SuggestedFix = ""
    """
    failures = report.get("failures") or []
    count = 0
    for failure in failures:
        case_name = failure.get("case_name") or ""
        error = failure.get("error") or ""
        action_key = _truncate(case_name, _MAX_ACTION)
        payload = {
            "Project": project,
            "Context": "dry_run",
            "Action": action_key,
            "TargetType": "case",
            "GapType": GAP_TYPE_DRY_RUN_FAILURE,
            "ErrorPattern": _truncate(error, _MAX_ERROR_PATTERN),
            "SuggestedFix": "",
            "RunGuid": _truncate(run_guid, _MAX_RUN_GUID),
            "OccurrenceCount": 1,
        }
        _post_record(backend_url, payload)
        if keys_out is not None:
            keys_out.add((GAP_TYPE_DRY_RUN_FAILURE, "dry_run", action_key))
        count += 1
    return count


def _get_field(row: Dict[str, Any], name: str) -> Any:
    """Read a field from a backend row, tolerating PascalCase/camelCase.

    The backend serializes C# entities — depending on the JSON options the
    same field arrives as ``GapType`` or ``gapType``. This helper checks
    PascalCase first (the backend's current shape) then camelCase.
    """
    if not isinstance(row, dict):
        return None
    if name in row:
        return row[name]
    lowered = name[0].lower() + name[1:]
    return row.get(lowered)


def _list_open_gaps(
    project: str,
    backend_url: str,
) -> Optional[List[Dict[str, Any]]]:
    """GET the project's open CapabilityGap rows from the backend.

    Returns a list of row dicts, or ``None`` when the call fails (backend
    offline, non-200, malformed JSON). ``None`` means "unknown" — the
    caller MUST skip auto-resolution in that case (never assume empty).
    """
    if not _HAS_REQUESTS:
        logger.warning(
            "[TodoCollector] requests not installed — open-gap listing skipped"
        )
        return None
    url = f"{backend_url.rstrip('/')}{_LIST_PATH}"
    try:
        resp = requests.get(
            url,
            params={"project": project, "status": "open"},
            timeout=_REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            logger.warning(
                "[TodoCollector] GET %s returned HTTP %s — stale-gap "
                "auto-resolution skipped",
                url, resp.status_code,
            )
            return None
        data = resp.json()
    except Exception as exc:  # noqa: BLE001 — fire-and-forget must never raise
        logger.warning(
            "[TodoCollector] GET %s failed: %s — stale-gap auto-resolution "
            "skipped", url, exc,
        )
        return None
    # Response shape: TData<List<CapabilityGapEntity>> → {"Tag":1,"Data":[...]}
    # (other harness modules read .get("Data")); tolerate camelCase and a
    # raw list as defensive fallbacks.
    rows: Optional[List[Dict[str, Any]]] = None
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for key in ("Data", "data"):
            candidate = data.get(key)
            if isinstance(candidate, list):
                rows = candidate
                break
    if rows is None:
        logger.warning(
            "[TodoCollector] GET %s returned unexpected JSON shape — "
            "stale-gap auto-resolution skipped", url,
        )
        return None
    return [r for r in rows if isinstance(r, dict)]


def _resolve_gap(
    gap_id: Any,
    backend_url: str,
    resolved_by: str = "todo-collector",
) -> bool:
    """POST a resolve request for one CapabilityGap row (fire-and-forget)."""
    if not _HAS_REQUESTS:
        return False
    url = f"{backend_url.rstrip('/')}{_RESOLVE_PATH}"
    try:
        resp = requests.post(
            url, json={"id": gap_id, "resolvedBy": resolved_by},
            timeout=_REQUEST_TIMEOUT,
        )
        return resp.status_code == 200
    except Exception as exc:  # noqa: BLE001 — fire-and-forget must never raise
        logger.warning("[TodoCollector] POST %s failed: %s", url, exc)
        return False


def _auto_resolve_stale_gaps(
    project: str,
    current_keys: set,
    measured_types: set,
    backend_url: str,
) -> int:
    """Auto-resolve open CapabilityGap rows that no longer re-occur.

    Stale-gap closed loop (spec: harness-console-todo-autoclose):
      1. Each collector-managed gap POSTed this run adds its
         (GapType, Context, Action) key to ``current_keys``.
      2. After collection, fetch the project's OPEN rows.
      3. A row is STALE when its gap type was re-measured this run
         (``measured_types``) but its key is NOT in ``current_keys`` —
         e.g. a page whose coverage rose above the threshold, or a dry-run
         case that now passes.
      4. Stale rows are resolved with resolvedBy="todo-collector".

    Safety rules:
      - Gap types reported by OTHER sources (1/2/3/8: MCP runtime,
        recording discovery, case_semantic_auditor) are NEVER touched —
        the collector never re-measures them.
      - Gap types whose report file was MISSING this run are NOT measured
        → their rows are left untouched (a missing report does not mean
        the gap is gone).
      - If the open-gap listing fails (backend offline), auto-resolution
        is skipped entirely — never resolve blindly.
    """
    if not measured_types:
        return 0
    rows = _list_open_gaps(project, backend_url)
    if rows is None:
        return 0
    resolved = 0
    for row in rows:
        try:
            gap_type = int(_get_field(row, "GapType") or 0)
        except (TypeError, ValueError):
            continue
        if gap_type not in _COLLECTOR_MANAGED_GAP_TYPES:
            continue
        if gap_type not in measured_types:
            continue
        context = str(_get_field(row, "Context") or "")
        action = str(_get_field(row, "Action") or "")
        if (gap_type, context, action) in current_keys:
            continue
        gap_id = _get_field(row, "Id")
        if gap_id is None:
            continue
        if _resolve_gap(gap_id, backend_url):
            resolved += 1
            logger.info(
                "[TodoCollector] auto-resolved stale gap id=%s "
                "(GapType=%d, Context=%s, Action=%s) — not re-reported "
                "this run",
                gap_id, gap_type, context, action[:60],
            )
    if resolved:
        logger.info(
            "[TodoCollector] stale-gap closed loop: %d row(s) auto-resolved "
            "for project '%s'", resolved, project,
        )
    return resolved


def _load_json(path: Path) -> Optional[Any]:
    """Load a JSON file. Returns ``None`` if the file is missing or cannot
    be parsed. NEVER raises — all errors are logged at WARNING level."""
    try:
        if not path.is_file():
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as exc:  # noqa: BLE001 — graceful, never re-raise
        logger.warning("[TodoCollector] failed to load %s: %s", path, exc)
        return None


def collect_todos(
    project: str,
    harness_dir: Path,
    run_guid: str,
    backend_url: str = "http://localhost:5001",
) -> Dict[str, int]:
    """Collect actionable items from pipeline gap-report JSON files and POST
    them to the backend CapabilityGap API.

    Reads 4 optional report files under ``harness_dir``:
      - ``failure_classification_report.json`` → GapType 5
      - ``coverage_gap_report.json``           → GapType 4
      - ``ontology_gap_report.json``           → GapType 6
      - ``dry_run_report.json``                → GapType 7

    Each file is optional — missing files are logged as warnings and skipped.
    NEVER raises: all I/O and HTTP errors are caught and logged.

    Args:
        project: project slug (e.g. ``"testing_coworker"``).
        harness_dir: directory containing the 4 report JSON files.
        run_guid: pipeline run identifier (passed through to backend).
        backend_url: backend base URL (default ``http://localhost:5001``).

    Returns:
        Dict with per-category counts of items attempted:
        ``{"FailureClassification": N, "CoverageGap": N,
        "OntologyGap": N, "DryRunFailure": N, "AutoResolvedStale": N}``.

        ``AutoResolvedStale`` counts OPEN CapabilityGap rows that were
        re-measured this run but no longer re-occur, and were therefore
        auto-resolved (stale-gap closed loop).
    """
    harness_dir = Path(harness_dir)
    counts: Dict[str, int] = {
        "FailureClassification": 0,
        "CoverageGap": 0,
        "OntologyGap": 0,
        "DryRunFailure": 0,
        "AutoResolvedStale": 0,
    }
    # (GapType, Context, Action) keys of every gap POSTed this run — used
    # by the stale-gap closed loop to detect rows that no longer re-occur.
    current_keys: set = set()
    # Gap types whose report file was PRESENT and correctly parsed this
    # run. Only these types may be auto-resolved when stale — a missing
    # report does not mean the gap is gone.
    measured_types: set = set()

    # 1. Failure classification report (top-level JSON array)
    fc_path = harness_dir / _FAILURE_CLASSIFICATION_REPORT
    fc_data = _load_json(fc_path)
    if fc_data is None:
        logger.warning("[TodoCollector] missing %s — skipped", fc_path.name)
    elif isinstance(fc_data, list):
        counts["FailureClassification"] = _collect_failure_classification(
            project, run_guid, fc_data, backend_url, keys_out=current_keys,
        )
        measured_types.add(GAP_TYPE_FAILURE_CLASSIFICATION)
    else:
        logger.warning(
            "[TodoCollector] %s: expected JSON array, got %s — skipped",
            fc_path.name, type(fc_data).__name__,
        )

    # 2. Coverage gap report (top-level JSON object)
    cg_path = harness_dir / _COVERAGE_GAP_REPORT
    cg_data = _load_json(cg_path)
    if cg_data is None:
        logger.warning("[TodoCollector] missing %s — skipped", cg_path.name)
    elif isinstance(cg_data, dict):
        counts["CoverageGap"] = _collect_coverage_gap(
            project, run_guid, cg_data, backend_url, keys_out=current_keys,
        )
        measured_types.add(GAP_TYPE_COVERAGE_GAP)
    else:
        logger.warning(
            "[TodoCollector] %s: expected JSON object, got %s — skipped",
            cg_path.name, type(cg_data).__name__,
        )

    # 3. Ontology gap report (top-level JSON object)
    og_path = harness_dir / _ONTOLOGY_GAP_REPORT
    og_data = _load_json(og_path)
    if og_data is None:
        logger.warning("[TodoCollector] missing %s — skipped", og_path.name)
    elif isinstance(og_data, dict):
        counts["OntologyGap"] = _collect_ontology_gap(
            project, run_guid, og_data, backend_url, keys_out=current_keys,
        )
        measured_types.add(GAP_TYPE_ONTOLOGY_GAP)
    else:
        logger.warning(
            "[TodoCollector] %s: expected JSON object, got %s — skipped",
            og_path.name, type(og_data).__name__,
        )

    # 4. Dry run report (top-level JSON object)
    dr_path = harness_dir / _DRY_RUN_REPORT
    dr_data = _load_json(dr_path)
    if dr_data is None:
        logger.warning("[TodoCollector] missing %s — skipped", dr_path.name)
    elif isinstance(dr_data, dict):
        counts["DryRunFailure"] = _collect_dry_run_failure(
            project, run_guid, dr_data, backend_url, keys_out=current_keys,
        )
        measured_types.add(GAP_TYPE_DRY_RUN_FAILURE)
    else:
        logger.warning(
            "[TodoCollector] %s: expected JSON object, got %s — skipped",
            dr_path.name, type(dr_data).__name__,
        )

    # 5. Stale-gap closed loop: auto-resolve open rows that were
    # re-measured this run but did not re-occur.
    counts["AutoResolvedStale"] = _auto_resolve_stale_gaps(
        project, current_keys, measured_types, backend_url,
    )

    total = sum(counts.values())
    logger.info(
        "TODO collector: collected %d items (FailureClassification=%d, "
        "CoverageGap=%d, OntologyGap=%d, DryRunFailure=%d) and "
        "auto-resolved %d stale gap(s)",
        total - counts["AutoResolvedStale"],
        counts["FailureClassification"],
        counts["CoverageGap"],
        counts["OntologyGap"],
        counts["DryRunFailure"],
        counts["AutoResolvedStale"],
    )
    return counts
