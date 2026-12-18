"""Import pre-sediment — Phase 5E + 5F + 5G.

Per spec §5E (Import + IntentHintJson write):
    After supervision passes, write case to DB TestCaseEntity:
      - TestStepComplete: case steps with intent_hint per step (pre-filled
        from Phase 4A dry_run_report)
      - LockedStepScript: NOT written (preserves case modification flexibility)

Per spec §5F (Pre-sediment CapabilityLearned):
    For each harness case with IntentHintJson filled:
      - Call CapabilityLearnedBLL.UpsertAsync (we write directly to DB table)
      - Confidence = 0.7 (above FastPath threshold 0.5)
      - Source = "harness_pre_sediment"

    NOTE: This is a DATA WRITE only. Whether runtime FastPath actually HITS
    these records is a runtime-side concern (runtime decides query logic,
    template_hash filtering, context matching). Harness does NOT measure
    success by FastPath hit rate. See `boundary-clarification.md` Section 1.

Per spec §5G (Task 7.5 — Persist IntentHints to TestCaseEntity):
    After merging intent_hints into cases (5E), call backend API
    POST /TestCase/UpdateIntentHints?caseId={id} to persist the IntentHintEntry[]
    JSON to TestCaseEntity.IntentHints + IntentHintObtainedAt + LlmFallbackEligible.
    This is the storage foundation for Task 8 (runtime reads IntentHints from DB
    instead of TestStepComplete) and Task 1 (LLM fallback eligibility flag).

This module is the Layer 5 Import stage. It runs AFTER case_importer
(which writes the base TestCaseEntity rows) and:
  1. Reads dry_run_report.json to get compiled intent_hints per case/step.
     Fallback: when dry_run_report.json is missing, reads operation_registry.json
     and injects intent_hint using _build_intent_hint_from_operation (reuses
     the same flat→nested conversion as element_case_builder).
  2. Updates TestCaseEntity.TestStepComplete to include intent_hint per step.
  3. Persists IntentHintEntry[] JSON to TestCaseEntity.IntentHints via backend
     API (Task 7.5 — POST /TestCase/UpdateIntentHints).
  4. Pre-sediments CapabilityLearnedEntity records per spec §5F (data write).

Closed-loop (spec §5F) — runtime-driven, not harness-driven:
    Pre-sediment (harness write) → FastPath HIT (runtime query) → step passes
        → runtime strengthens (Confidence ↑)
    Pre-sediment (harness write) → FastPath HIT (runtime query) → step fails
        → runtime DeleteAsync → next run LLM re-routes → re-sediment on success

    Harness only writes the data. Runtime owns the closed-loop logic.

See also: notes/testing_coworker/harness/boundary-clarification.md
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._90_pipeline.case_importer import (
    DEFAULT_CONN_STR,
    _execute,
    _get_connection,
    _project_display_name,
    find_existing_case_id,
)
from semantic_harness._00_config.project_config import normalize_project_name
# Auth helper for backend API calls — reuses the cached login token from
# batch_standardizer so we only log in once per pipeline run.
from semantic_harness._65_dryrun.batch_standardizer import (
    _get_backend_auth_headers as _get_auth_headers,
)

logger = logging.getLogger(__name__)

# ── Task 7.5: Backend API config for IntentHints persistence ────────────────
try:
    import requests
    _HAS_REQUESTS = True
except ImportError:  # pragma: no cover
    _HAS_REQUESTS = False
    requests = None  # type: ignore[assignment]

_DEFAULT_BACKEND_API_BASE = "http://localhost:5001"
_REQUEST_TIMEOUT_SEC = 10
# POST /TestCase/UpdateIntentHints?caseId={caseId} — Task 7.6 endpoint.
_INTENT_HINTS_UPDATE_PATH = "/TestCase/UpdateIntentHints"


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class IntentMergeResult:
    """Result of merging intent_hints into a case's steps."""
    case_name: str
    steps_updated: int = 0
    skipped: bool = False
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SedimentResult:
    """Result of pre-sedimenting a single CapabilityLearned record."""
    case_name: str
    step_no: int
    action: str = ""
    target_type: str = ""
    context: str = ""
    label: str = ""
    sedimented: bool = False
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class IntentHintPersistResult:
    """Result of persisting IntentHints for one case via backend API (Task 7.5)."""
    case_name: str
    case_id: int = 0
    steps_persisted: int = 0
    persisted: bool = False
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PreSedimentReport:
    """Aggregate report for the pre_sediment stage."""
    total_cases: int = 0
    cases_with_intents_merged: int = 0
    total_steps_updated: int = 0
    capabilities_sedimented: int = 0
    capabilities_skipped: int = 0
    errors: int = 0
    case_results: List[Dict[str, Any]] = field(default_factory=list)
    sediment_results: List[Dict[str, Any]] = field(default_factory=list)
    duration_sec: float = 0.0
    # Task 7.5: IntentHints persistence results (POST /TestCase/UpdateIntentHints).
    intent_hint_persist_results: List[Dict[str, Any]] = field(default_factory=list)
    cases_with_intent_hints_persisted: int = 0
    total_intent_hint_steps_persisted: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Phase 5E: Merge IntentHints into cases ──────────────────────────────────

# P-Fix-HintVerbMismatch (2026-08-30): verb → compatible intent_hint actions.
# A step is better off with NO hint (full LLM inference at runtime) than a
# hint that contradicts its action verb — a wrong hint is executed verbatim
# by IntentDirect and inherited by LLM fallback (SELECT_NO_EFFECT evidence).
_STEP_VERB_COMPAT: Dict[str, set] = {
    "fill": {"fill", "input", "type"},
    "click": {"click", "select", "check", "toggle", "submit"},
    "select": {"select", "click", "choose", "pick"},
    "verify": {"verify", "assert", "check"},
    "clear": {"clear", "reset"},
    "type": {"type", "fill", "input"},
    "check": {"check", "click", "verify"},
    "uncheck": {"uncheck", "click"},
    "upload": {"upload"},
    "download": {"download"},
    "hover": {"hover", "move"},
    "scroll": {"scroll"},
    "wait": {"wait"},
    "press": {"press", "type"},
    "navigate": {"navigate", "click", "goto"},
}

# Verbs whose hint must additionally carry a non-empty target (fill/clear on
# a named element are meaningless without one — the "Input not found" trail
# showed collect=0 exactly because target context was absent).
_VERB_REQUIRES_TARGET: set = {"fill", "clear", "type", "upload", "press"}


def _hint_verb_compatible(step_action: str, hint: Dict[str, Any]) -> bool:
    """True when the hint's action is compatible with the step's verb.

    Fail-open by design: unknown verbs or unknown hint actions are accepted —
    this check only rejects clear contradictions (verb known AND hint action
    outside its compatible set) and degenerate hints (no action at all, or
    element-verb with no target context).
    """
    if not isinstance(hint, dict):
        return False
    hint_action = (hint.get("action") or "").strip().lower()
    if not hint_action:
        return False  # degenerate — a hint with no action carries no signal

    verb = (step_action or "").strip().split(" ", 1)[0].strip().lower()
    if not verb:
        return False

    compat = _STEP_VERB_COMPAT.get(verb)
    if compat is not None and hint_action not in compat:
        return False

    if verb in _VERB_REQUIRES_TARGET:
        target = hint.get("target")
        has_target = (
            isinstance(target, dict)
            and bool(target.get("label") or target.get("type") or target.get("value"))
        ) or bool(hint.get("dna_id"))
        if not has_target:
            return False

    return True


def merge_intent_hints_into_cases(
    cases: List[Dict[str, Any]],
    dry_run_report: Dict[str, Any],
) -> List[IntentMergeResult]:
    """Merge compiled intent_hints from dry_run_report into case steps.

    The dry_run_report contains case_results[].intent_hints which maps
    step_no → IntentHint dict. This function adds an `intent_hint` field
    to each matching step in the case.

    Args:
        cases: List of case dicts (will be modified in place).
        dry_run_report: dry_run_report.json content.

    Returns:
        List of IntentMergeResult, one per case.
    """
    # Build case_name → intent_hints lookup from dry_run_report
    case_intents: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for case_result in dry_run_report.get("case_results", []):
        case_name = case_result.get("case_name", "")
        intents = case_result.get("intent_hints", {})
        if case_name and intents:
            # Convert string keys (JSON) back to int
            int_intents: Dict[int, Dict[str, Any]] = {}
            for k, v in intents.items():
                try:
                    int_intents[int(k)] = v
                except (ValueError, TypeError):
                    continue
            case_intents[case_name] = int_intents

    results: List[IntentMergeResult] = []
    for case in cases:
        case_name = case.get("case_name", "")
        intents = case_intents.get(case_name, {})

        if not intents:
            results.append(IntentMergeResult(
                case_name=case_name,
                skipped=True,
                reason="No intent_hints in dry_run_report for this case",
            ))
            continue

        steps_updated = 0
        hints_rejected = 0
        for step in case.get("steps", []):
            step_no = step.get("step_no", 0)
            if step_no in intents:
                hint = intents[step_no]
                # P-Fix-HintVerbMismatch (2026-08-30): skip hints that
                # contradict the step's action verb (e.g. {"action":"click"}
                # on a "Fill ..." step). Evidence: 2026-08-30 15:03 batch,
                # 3 boundary cases ran SELECT_NO_EFFECT because LLM fallback
                # inherited the wrong verb from a degenerate merged hint.
                if not _hint_verb_compatible(step.get("action", ""), hint):
                    hints_rejected += 1
                    logger.warning(
                        "[hint-verb-mismatch] case=%s step_no=%s action=%r "
                        "rejected hint action=%r — step will use full LLM routing",
                        case_name, step_no, step.get("action", ""),
                        (hint or {}).get("action"),
                    )
                    continue
                step["intent_hint"] = hint
                steps_updated += 1

        results.append(IntentMergeResult(
            case_name=case_name,
            steps_updated=steps_updated,
        ))
        if hints_rejected:
            logger.info(
                "[hint-verb-mismatch] case=%s: %d hint(s) rejected, %d merged",
                case_name, hints_rejected, steps_updated,
            )

    return results


def update_test_step_complete_with_intents(
    conn,
    case_id: int,
    case: Dict[str, Any],
    project_id: int = 0,
) -> int:
    """Update TestCaseEntity.TestStepComplete to include intent_hint per step.

    Rebuilds TestStepComplete from the case (which now has intent_hint per
    step) and writes it back to the DB.

    Args:
        conn: DB connection.
        case_id: TestCaseEntity.Id.
        case: Case dict with steps (steps may have intent_hint field).
        project_id: Project ID (for project switch step prepend logic).

    Returns:
        Number of steps with intent_hint written.
    """
    from semantic_harness._90_pipeline.case_importer import build_test_step_complete

    # build_test_step_complete already preserves intent_hint if present in step dict
    new_test_step_complete = build_test_step_complete(case, project_id=project_id)

    cursor = conn.cursor()
    sql = "UPDATE TestCaseEntity SET TestStepComplete = %s WHERE Id = %s"
    _execute(cursor, sql, (new_test_step_complete, case_id), conn)
    conn.commit()

    # Count steps with intent_hint
    count = sum(1 for s in case.get("steps", []) if "intent_hint" in s)
    return count


# ── Phase 5F: Pre-sediment CapabilityLearned ────────────────────────────────

def _make_selector_hash(
    label: str,
    context: str,
    action: str,
    case_name: str = "",
    step_no: int = 0,
) -> str:
    """Generate a SelectorHash for pre-sediment records.

    Since pre-sediment records don't have a real CSS selector (it's filled
    at runtime), we use a synthetic hash based on (case_name, step_no, label,
    context, action) to ensure uniqueness in the (Project, Context, Action,
    TargetType, SelectorHash) unique index.

    Including case_name + step_no ensures each case-step pair produces a
    distinct record (per spec §5F: "1363 cases × N steps with intent_hint").
    Without this, multiple cases sharing the same capability (e.g., all cases
    navigating to "Home") would collide on SelectorHash and only the first
    would be INSERTed (rest idempotent-skipped). FastPath queries by
    (Project, Context, Action, TargetType) and returns topN=1, so duplicate
    capability records are harmless — the closed-loop delete cleans up any
    that fail at runtime.

    Args:
        label: Element label.
        context: Execution context (page/form/table/modal).
        action: Action verb (click/fill/verify/...).
        case_name: Case name (for per-case uniqueness).
        step_no: Step number (for per-step uniqueness within a case).

    Returns:
        8-character hex hash (md5 truncated, matching C# SelectorHash format).
    """
    raw = f"{case_name}|{step_no}|{label}|{context}|{action}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:8]


def _infer_context(action: str, target_type: str) -> str:
    """Infer execution context from (action, target_type).

    Mirrors what the runtime LLM generates for the ``context`` field in
    intent_hint. The LLM uses these conventions (verified from
    OrchestratorStepExecutor logs for runGuid=1abfbd59, 2026-08-09):
      - fill + input/search_input/textarea -> 'form'
      - click + button -> 'page' (direct action) or 'modal' (modal trigger)
      - select/navigate + menu_item -> 'menu'
      - verify + row/cell/table -> 'table'
      - verify + other -> 'page'

    Used by ``_extract_sediment_key`` when the intent_hint doesn't have an
    explicit context field (e.g., MCP StructuredIntent without
    ``semantic_locator.context``, or flat format without top-level context).

    Without this inference, pre-sedimented records default to context='page'
    but runtime queries with the LLM-generated context (e.g., 'form' for
    fill/input) -> 0 FastPath hits. The runtime then logs a misleading
    "template_hash mismatch" message (actual cause: Context mismatch).

    Evidence: 2026-08-09 runGuid=1abfbd59, all FastPath SKIP — DB records had
    Context='page' (default) but runtime queried with Context='form'.
    """
    action_lower = (action or "").lower()
    tt_lower = (target_type or "").lower()

    if action_lower in ("fill", "clear") and tt_lower in ("input", "search_input", "textarea"):
        return "form"
    if action_lower in ("select", "navigate") and tt_lower == "menu_item":
        return "menu"
    if action_lower == "verify":
        if tt_lower in ("row", "cell", "table"):
            return "table"
        return "page"
    if action_lower == "click" and tt_lower in ("button", "link"):
        return "page"
    # Default fallback (matches runtime LLM's most common default)
    return "page"


def _extract_sediment_key(
    intent_hint: Dict[str, Any],
) -> Dict[str, str]:
    """Extract the (Project, Context, Action, TargetType, Label) tuple from an IntentHint.

    Supports two intent_hint formats (P-Fix-ContextInference):
      1. MCP StructuredIntent (nested):
         ``{"action":"fill","target":{"type":"input","semantic_locator":{"context":"form","label":"..."}}}``
      2. Flat/Standardized (top-level context, used in TestStepComplete):
         ``{"action":"fill","target_type":"input","context":"form","label":"..."}``

    When context is missing in both formats, infer it from (action, target_type)
    via ``_infer_context`` to match what the runtime LLM generates. Without
    this, pre-sedimented records default to context='page' but runtime queries
    with context='form' for fill/input -> 0 FastPath hits.

    Args:
        intent_hint: IntentHint dict in MCP StructuredIntent OR flat format.

    Returns:
        Dict with context, action, target_type, label.
    """
    action = intent_hint.get("action", "")
    # Support both nested (MCP) and flat (TestStepComplete) formats
    target = intent_hint.get("target", {}) or {}
    target_type = target.get("type", "") or intent_hint.get("target_type", "")
    semantic_locator = target.get("semantic_locator", {}) or {}
    context = semantic_locator.get("context", "") or intent_hint.get("context", "")
    label = (semantic_locator.get("label", "")
             or target.get("label", "")
             or target.get("text", "")
             or intent_hint.get("label", "")
             or intent_hint.get("text", ""))

    # P-Fix-ContextInference: infer context from (action, target_type) when
    # missing. Mirrors runtime LLM context generation so pre-sedimented
    # records match FastPath queries.
    if not context:
        context = _infer_context(action, target_type)

    return {
        "context": context,
        "action": action,
        "target_type": target_type,
        "label": label,
    }


def pre_sediment_capability_learned(
    cases: List[Dict[str, Any]],
    project_name: str,
    conn_str: str,
    project_id: int = 0,
) -> List[SedimentResult]:
    """Pre-sediment CapabilityLearned records for all cases.

    Per spec §5F: for each case with intent_hint per step, write a
    CapabilityLearnedEntity record with:
      - Source = "harness_pre_sediment"
      - Confidence = 0.7 (above FastPath threshold 0.5)
      - IntentHintJson = the compiled intent hint

    Args:
        cases: List of case dicts with intent_hint per step.
        project_name: Project name (e.g., "testing_coworker").
        conn_str: DB connection string.
        project_id: Project ID (for logging only).

    Returns:
        List of SedimentResult, one per (case, step) with intent_hint.
    """
    results: List[SedimentResult] = []
    conn = _get_connection(conn_str)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # P0-Fix-ProjectKey: normalize project_name to match runtime's
    # NormalizeProjectName rule. Without this, harness writes
    # Project='testing_coworker' but runtime queries with
    # NormalizeProjectName('Testing Coworker')='testing' → 0 FastPath hits.
    # Evidence: 2026-08-09 runGuid=d0f9d255, 821 records 0-hit.
    project_key = normalize_project_name(project_name)
    if project_key != project_name:
        logger.info(
            "[PreSediment] Normalized project_name '%s' → project_key '%s' "
            "(matches runtime NormalizeProjectName)",
            project_name, project_key,
        )

    try:
        cursor = conn.cursor()

        for case in cases:
            case_name = case.get("case_name", "")
            for step in case.get("steps", []):
                intent_hint = step.get("intent_hint")
                if not intent_hint or not isinstance(intent_hint, dict):
                    continue

                step_no = step.get("step_no", 0)
                key = _extract_sediment_key(intent_hint)
                if not key["action"] or not key["target_type"]:
                    results.append(SedimentResult(
                        case_name=case_name,
                        step_no=step_no,
                        action=key["action"],
                        target_type=key["target_type"],
                        context=key["context"],
                        label=key["label"],
                        sedimented=False,
                        reason="Missing action or target_type in intent_hint",
                    ))
                    continue

                selector_hash = _make_selector_hash(
                    key["label"], key["context"], key["action"],
                    case_name=case_name, step_no=step_no,
                )
                intent_json = json.dumps(intent_hint, ensure_ascii=False)

                # Check if record already exists (idempotent)
                # P-Fix-ProjectKeyMismatch: use project_key (normalized) not
                # project_name (raw slug) — the INSERT at L447 uses
                # project_key, and the unique index UX_CapabilityLearnedEntity_Key
                # is on the normalized value. Without this fix, the check
                # finds 0 rows (queries "testing_coworker", DB has "testing"),
                # so the code INSERTs again → duplicate key violation.
                check_sql = (
                    "SELECT TOP 1 Id FROM CapabilityLearnedEntity "
                    "WHERE Project = %s AND Context = %s AND Action = %s "
                    "AND TargetType = %s AND SelectorHash = %s AND BaseIsDelete = 0"
                )
                _execute(cursor, check_sql, (
                    project_key, key["context"], key["action"],
                    key["target_type"], selector_hash,
                ), conn)
                existing = cursor.fetchone()

                if existing:
                    results.append(SedimentResult(
                        case_name=case_name,
                        step_no=step_no,
                        action=key["action"],
                        target_type=key["target_type"],
                        context=key["context"],
                        label=key["label"],
                        sedimented=False,
                        reason="Already exists (idempotent skip)",
                    ))
                    continue

                # Insert new CapabilityLearned record
                # Snowflake ID from case_importer for consistency
                from semantic_harness._90_pipeline.case_importer import generate_id
                new_id = generate_id()

                insert_sql = (
                    "INSERT INTO CapabilityLearnedEntity "
                    "(Id, Project, Context, Action, TargetType, Selector, SelectorHash, "
                    " IntentHintJson, ElementFeatures, TemplateSnippet, Confidence, Source, "
                    " HitCount, OccurrenceCount, LastUsedAt, Status, TemplateHash, "
                    " BaseCreateTime, BaseCreatorId, BaseModifyTime, BaseModifierId, "
                    " BaseVersion, BaseIsDelete) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                    " %s, %s, %s, %s, %s, %s)"
                )
                params = (
                    new_id,
                    project_key,            # Project (normalized to match runtime NormalizeProjectName)
                    key["context"],         # Context
                    key["action"],          # Action
                    key["target_type"],     # TargetType
                    "",                     # Selector (empty — filled at runtime)
                    selector_hash,          # SelectorHash
                    intent_json,            # IntentHintJson
                    "",                     # ElementFeatures
                    "",                     # TemplateSnippet
                    0.7,                    # Confidence (above FastPath threshold 0.5)
                    "harness_pre_sediment", # Source
                    0,                      # HitCount
                    1,                      # OccurrenceCount
                    now,                    # LastUsedAt
                    "active",               # Status
                    "",                     # TemplateHash (filled at runtime)
                    now, 0, now, 0,         # BaseCreateTime/Creator/Modify/Modifier
                    0, 0,                   # BaseVersion, BaseIsDelete
                )
                _execute(cursor, insert_sql, params, conn)
                conn.commit()

                results.append(SedimentResult(
                    case_name=case_name,
                    step_no=step_no,
                    action=key["action"],
                    target_type=key["target_type"],
                    context=key["context"],
                    label=key["label"],
                    sedimented=True,
                ))

    finally:
        conn.close()

    return results


def pre_sediment_from_operation_registry(
    output_dir: Path,
    project_name: str,
    conn_str: str,
) -> List[SedimentResult]:
    """Pre-sediment CapabilityLearned records for ALL applicable operations.

    Per spec §5F: the goal is "0 LLM calls via pre-sediment". Pre-sedimenting
    ALL applicable operations (not just those with cases) ensures FastPath
    has a complete capability database, enabling 0 LLM calls even for
    operations that don't have cases yet.

    Each applicable operation produces ONE CapabilityLearned record:
      - case_name = "op_registry" (distinguishes from case-step records)
      - step_no = 0
      - SelectorHash includes operation_id for uniqueness
      - IntentHintJson = nested StructuredIntent from _build_intent_hint_from_operation

    Args:
        output_dir: Project output directory containing operation_registry.json.
        project_name: Project name (e.g., "testing_coworker").
        conn_str: DB connection string.

    Returns:
        List of SedimentResult, one per applicable operation.
    """
    op_registry_path = output_dir / "operation_registry.json"
    if not op_registry_path.exists():
        logger.warning("operation_registry.json not found at %s — skipping operation pre-sediment", op_registry_path)
        return []

    operations = json.loads(op_registry_path.read_text(encoding="utf-8"))
    if not isinstance(operations, list):
        return []

    # Lazy import to avoid circular dependency
    from semantic_harness._60_generator.element_case_builder import (
        _build_intent_hint_from_operation,
    )

    results: List[SedimentResult] = []
    conn = _get_connection(conn_str)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # P0-Fix-ProjectKey: same normalization as pre_sediment_capability_learned.
    project_key = normalize_project_name(project_name)
    if project_key != project_name:
        logger.info(
            "[PreSediment-Ops] Normalized project_name '%s' → project_key '%s' "
            "(matches runtime NormalizeProjectName)",
            project_name, project_key,
        )

    try:
        cursor = conn.cursor()

        # P-Fix-DuplicateOpId: operation_registry.json may contain duplicate
        # operation_id entries (e.g., 'de9aa414bee4' appears twice when the
        # same element is registered under multiple modal containers). Without
        # dedup, the second iteration computes the same SelectorHash and
        # triggers UX_CapabilityLearnedEntity_Key violation. Track seen op_ids
        # and skip duplicates (the first occurrence wins; duplicates have
        # identical label/action/element_type so produce the same record).
        seen_op_ids: set = set()

        for op in operations:
            if not op.get("applicable", True):
                continue

            op_id = op.get("operation_id", "")
            if op_id in seen_op_ids:
                continue
            seen_op_ids.add(op_id)

            intent_hint = _build_intent_hint_from_operation(op)
            if not intent_hint:
                continue

            key = _extract_sediment_key(intent_hint)
            if not key["action"] or not key["target_type"]:
                results.append(SedimentResult(
                    case_name=f"op_registry:{op_id}",
                    step_no=0,
                    action=key["action"],
                    target_type=key["target_type"],
                    context=key["context"],
                    label=key["label"],
                    sedimented=False,
                    reason="Missing action or target_type in operation intent_hint",
                ))
                continue

            # Use op_id as case_name for uniqueness (distinct from case-step records)
            selector_hash = _make_selector_hash(
                key["label"], key["context"], key["action"],
                case_name=f"op_registry:{op_id}", step_no=0,
            )
            intent_json = json.dumps(intent_hint, ensure_ascii=False)

            # Check if record already exists (idempotent)
            # P-Fix-ProjectKeyMismatch: use project_key (normalized) not
            # project_name (raw slug) — the INSERT at L631 uses project_key,
            # and the unique index UX_CapabilityLearnedEntity_Key is on the
            # normalized value. Without this fix, the check finds 0 rows
            # (queries "testing_coworker", DB has "testing"), so the code
            # INSERTs again → duplicate key violation.
            check_sql = (
                "SELECT TOP 1 Id FROM CapabilityLearnedEntity "
                "WHERE Project = %s AND Context = %s AND Action = %s "
                "AND TargetType = %s AND SelectorHash = %s AND BaseIsDelete = 0"
            )
            _execute(cursor, check_sql, (
                project_key, key["context"], key["action"],
                key["target_type"], selector_hash,
            ), conn)
            existing = cursor.fetchone()

            if existing:
                results.append(SedimentResult(
                    case_name=f"op_registry:{op_id}",
                    step_no=0,
                    action=key["action"],
                    target_type=key["target_type"],
                    context=key["context"],
                    label=key["label"],
                    sedimented=False,
                    reason="Already exists (idempotent skip)",
                ))
                continue

            # Insert new record
            from semantic_harness._90_pipeline.case_importer import generate_id
            new_id = generate_id()

            insert_sql = (
                "INSERT INTO CapabilityLearnedEntity "
                "(Id, Project, Context, Action, TargetType, Selector, SelectorHash, "
                " IntentHintJson, ElementFeatures, TemplateSnippet, Confidence, Source, "
                " HitCount, OccurrenceCount, LastUsedAt, Status, TemplateHash, "
                " BaseCreateTime, BaseCreatorId, BaseModifyTime, BaseModifierId, "
                " BaseVersion, BaseIsDelete) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                " %s, %s, %s, %s, %s, %s)"
            )
            params = (
                new_id,
                project_key,            # Project (normalized)
                key["context"],
                key["action"],
                key["target_type"],
                "",
                selector_hash,
                intent_json,
                "", "",
                0.7,
                "harness_pre_sediment",
                0, 1, now, "active", "",
                now, 0, now, 0, 0, 0,
            )
            _execute(cursor, insert_sql, params, conn)
            conn.commit()

            results.append(SedimentResult(
                case_name=f"op_registry:{op_id}",
                step_no=0,
                action=key["action"],
                target_type=key["target_type"],
                context=key["context"],
                label=key["label"],
                sedimented=True,
            ))

    finally:
        conn.close()

    return results


# ── Phase 5G: Persist IntentHints to TestCaseEntity via backend API (Task 7.5) ─

# Action verb synonyms that map to IntentHint.Action enum values.
# Keys are lowercase; values are the canonical IntentHint.Action strings.
_ACTION_VERB_MAP = {
    "click": "click",
    "fill": "fill",
    "input": "fill",
    "type": "fill",
    "enter": "fill",
    "clear": "clear",
    "select": "select",
    "choose": "select",
    "pick": "select",
    "verify": "verify",
    "check": "verify",
    "validate": "verify",
    "assert": "verify",
    "navigate": "navigate",
    "go": "navigate",
    "open": "navigate",
    "access": "navigate",
    "toggle": "toggle",
    "switch": "toggle",
    "scroll": "scroll",
    "upload": "upload",
    "wait": "wait",
    "keyboard": "keyboard",
    "press": "keyboard",
    "sort": "click",  # sort is a click on a column header
    "hover": "hover",
}


def _extract_action_verb(intent_hint: Dict[str, Any], step_action_text: str) -> str:
    """Extract the canonical IntentHint.Action verb from an intent_hint or step text.

    Order of preference:
      1. intent_hint.get("action") — present in both flat and MCP StructuredIntent formats
      2. First alphabetic word of step_action_text, lowercased and mapped via _ACTION_VERB_MAP
      3. "" (empty string) — caller treats as "missing action"

    Args:
        intent_hint: IntentHint dict (flat OR MCP StructuredIntent format).
        step_action_text: Step's action text (e.g., "Click 'OK' button" or "1. Click 'OK' button").

    Returns:
        Canonical action verb (e.g., "click", "fill") or "".
    """
    # 1. Try intent_hint.action (top-level in both formats)
    action = (intent_hint.get("action") or "").strip().lower()
    if action and action in _ACTION_VERB_MAP:
        return _ACTION_VERB_MAP[action]
    if action:
        # Pass through unknown action verbs as-is (lowercased) — the C# side
        # accepts free-form strings, and unknown verbs are useful for debugging.
        return action

    # 2. Fall back to parsing the step's action text.
    # Find the first ALPHABETIC word (skip leading numbers/punctuation like "1.").
    if not step_action_text:
        return ""
    for word in step_action_text.strip().split():
        # Strip non-alpha chars (e.g., "Click" → "click", "1." → "")
        clean = re.sub(r"[^a-zA-Z_]", "", word).lower()
        if not clean:
            continue  # skip numeric/punctuation-only words (e.g., "1.")
        if clean in _ACTION_VERB_MAP:
            return _ACTION_VERB_MAP[clean]
        return clean  # unknown alphabetic verb — passthrough
    return ""


def _prepend_project_nav_step(
    entries: List[Dict[str, Any]], project_id: int
) -> List[Dict[str, Any]]:
    """Prepend project navigator step entry and shift StepNo when project_id is set.

    Mirrors case_importer.build_intent_hints_json: when project_id is
    provided, a Step 1 "project switch" entry is prepended (dna_id=project_selector),
    and all user-authored step StepNo values are shifted by +1 to match
    TestStepComplete numbering.

    Without this, IntentHints StepNo would start at 1 for user-authored steps
    while TestStepComplete step_no=1 is the project navigator step — causing
    IntentHintLoader to join by StepNo and overwrite correct intent_hints with
    wrong-step data (pass rate=0% root cause, 2026-08-18).

    P-Fix-PlatformStepLeak (2026-09-01): platform-only entry — callers pass
    project_id=0 for external SUT projects (see _is_platform_case) so no
    navigator entry is prepended for them.
    """
    if not project_id:
        return entries
    _proj_name = _project_display_name(project_id)
    nav_entry = {
        "StepNo": 1,
        "Action": "select",
        "Target": {
            "action": "select",
            "dna_id": "project_selector",
            "dna_params": {
                "project_name": _proj_name,
                "project_id": str(project_id),
            },
            "fallback_ead_alias": "project_navigator",
        },
        "LlmFallbackEligible": False,
        "Source": "harness_dna",
    }
    # Shift existing entries' StepNo by +1 (they are user-authored steps
    # that follow the project navigator step in TestStepComplete).
    shifted = [
        {**e, "StepNo": int(e.get("StepNo", 0)) + 1}
        for e in entries
    ]
    return [nav_entry] + shifted


def _build_intent_hint_entries_for_case(
    case: Dict[str, Any], project_id: int = 0,
) -> List[Dict[str, Any]]:
    """Build IntentHintEntry[] JSON-serializable list for one case (Task 7.5).

    Mirrors the C# IntentHintEntry class shape (PascalCase keys to match
    Newtonsoft.Json DefaultContractResolver — see Startup.cs L82).

    Output schema:
        [
          {
            "StepNo": 1,
            "Action": "click",
            "Target": { ...raw intent_hint dict... },
            "LlmFallbackEligible": false,
            "Source": "harness_standardize",
            "LlmFallbackReason": "default_static"  # Task 2.1 (when autotag enabled)
          }, ...
        ]

    The "Target" field stores the entire intent_hint dict as raw JSON. This
    preserves both flat format (top-level target_type/label/context) and
    MCP StructuredIntent format (nested target.semantic_locator). The C#
    IntentHintParser.Parse(Target.ToString()) handles the flat extraction.

    Steps without intent_hint are skipped (they don't produce an entry).

    LLM fallback eligibility (Task 2.1):
      - When ``ENABLE_LLM_FALLBACK_AUTOTAG=1`` env var is set, calls
        :func:`classify_case_steps` from ``llm_fallback_classifier`` to set
        per-step ``LlmFallbackEligible`` based on the 5 classification rules
        (complex verify / unknown target type / error recovery / menu not in
        config / default static). Each step also gets a ``LlmFallbackReason``
        field for diagnostics.
      - When the env var is OFF (default), all steps get
        ``LlmFallbackEligible=False`` (legacy behavior) — preserving
        backward compatibility with existing harness pipelines.

    Project navigator step (2026-08-18 fix):
      - When ``project_id`` is non-zero, a Step 1 "project navigator" entry
        is prepended (dna_id=project_selector) and user-authored step StepNo
        values are shifted by +1 to match TestStepComplete numbering. This
        prevents IntentHintLoader from joining by StepNo and overwriting
        correct intent_hints with wrong-step data (pass rate=0% root cause).

    Args:
        case: Case dict with steps (steps may have intent_hint field).
        project_id: When non-zero, prepend project navigator Step 1 and
            shift user-authored step StepNo by +1.

    Returns:
        List of IntentHintEntry dicts (JSON-serializable). Empty list if no
        steps have intent_hint.
    """
    # Task 2.1: When auto-tagging is enabled, delegate to the classifier.
    # The classifier produces the same IntentHintEntry shape with per-step
    # LlmFallbackEligible + LlmFallbackReason fields populated.
    #
    # P-Fix-PlatformStepLeak: the project navigator Step 1 is a Testing
    # Coworker platform concept — never prepend it for external SUT projects
    # (e.g. dealforce), or the executor navigates the browser to the platform.
    from semantic_harness._90_pipeline.case_importer import _is_platform_case
    _effective_project_id = project_id if _is_platform_case(case) else 0
    try:
        from semantic_harness._75_import.llm_fallback_classifier import (
            is_autotag_enabled,
            classify_case_steps,
        )
        if is_autotag_enabled():
            entries = classify_case_steps(case)
            return _prepend_project_nav_step(entries, _effective_project_id)
    except ImportError:
        # Classifier module not available (shouldn't happen, but defensive) —
        # fall through to the legacy path below.
        logger.debug(
            "[HarnessAutoTag] llm_fallback_classifier not importable — "
            "using legacy LlmFallbackEligible=False for all steps"
        )

    # Legacy path: all steps get LlmFallbackEligible=False
    # NOTE: do NOT shift step_no here — _prepend_project_nav_step handles the
    # +1 shift uniformly (shifting here would cause double-shift → StepNo 1,3,4,5).
    entries: List[Dict[str, Any]] = []
    for step in case.get("steps", []):
        intent_hint = step.get("intent_hint")
        if not intent_hint or not isinstance(intent_hint, dict):
            continue

        step_no = step.get("step_no", 0)
        action_text = step.get("action", "")
        action_verb = _extract_action_verb(intent_hint, action_text)

        entries.append({
            "StepNo": step_no,
            "Action": action_verb,
            "Target": intent_hint,  # raw dict — preserves full nested/flat shape
            "LlmFallbackEligible": False,  # default; Task 2.1 sets this later
            "Source": "harness_standardize",
        })
    return _prepend_project_nav_step(entries, _effective_project_id)


def persist_intent_hints_via_api(
    cases: List[Dict[str, Any]],
    project_id: int,
    conn_str: str,
    backend_api_url: str = "",
) -> List[IntentHintPersistResult]:
    """Persist IntentHintEntry[] JSON to TestCaseEntity.IntentHints via backend API.

    Spec Task 7.5 — for each case with intent_hint per step:
      1. Find case_id via DB lookup (ProjectId, TestName).
      2. Build IntentHintEntry[] JSON from case.steps[].intent_hint.
      3. POST /TestCase/UpdateIntentHints?caseId={caseId} with body
         {"IntentHints": "<json>", "ObtainedAtIso": "<iso>", "Source": "harness_standardize"}.
      4. Log [HarnessDB] result.

    The backend IntentHintBLL.UpdateIntentHintsAsync atomically updates:
      - TestCaseEntity.IntentHints (the JSON)
      - TestCaseEntity.IntentHintObtainedAt (case-level harness timestamp)
      - TestCaseEntity.LlmFallbackEligible (aggregate of per-step flags)

    Failure handling (fire-and-forget):
      - HTTP errors / network errors are logged at WARNING level and the loop
        continues. Never raises.
      - Case not found in DB (case_id is None) → skipped, logged at DEBUG.
      - Empty IntentHintEntry[] (no steps with intent_hint) → skipped silently.

    Args:
        cases: List of case dicts with intent_hint per step.
        project_id: Project ID (for case_id lookup).
        conn_str: DB connection string (for find_existing_case_id).
        backend_api_url: Backend API base URL (e.g., "http://localhost:5001").
            Empty string → uses _DEFAULT_BACKEND_API_BASE.

    Returns:
        List of IntentHintPersistResult, one per case with intent_hint.
    """
    results: List[IntentHintPersistResult] = []
    if not _HAS_REQUESTS:
        logger.warning(
            "[HarnessDB] requests not installed — IntentHints API persistence skipped"
        )
        return results

    api_base = (backend_api_url or _DEFAULT_BACKEND_API_BASE).rstrip("/")
    url = f"{api_base}{_INTENT_HINTS_UPDATE_PATH}"
    # Acquire cached auth token (logs in via HARNESS_LOGIN_USER/PASSWORD).
    auth_headers = _get_auth_headers(api_base)
    # Use timezone-aware UTC to avoid Python 3.12+ DeprecationWarning on utcnow().
    obtained_at_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # DB connection for case_id lookup (reuses existing helper).
    try:
        conn = _get_connection(conn_str)
    except Exception as e:
        logger.error(
            "[HarnessDB] DB connection failed for case_id lookup: %s — "
            "skipping IntentHints API persistence", e,
        )
        return results

    try:
        for case in cases:
            case_name = case.get("case_name", "")
            entries = _build_intent_hint_entries_for_case(case, project_id=project_id)
            if not entries:
                # No steps with intent_hint — skip silently (not an error).
                continue

            case_id = find_existing_case_id(conn, project_id, case_name)
            if case_id is None:
                results.append(IntentHintPersistResult(
                    case_name=case_name,
                    case_id=0,
                    steps_persisted=len(entries),
                    persisted=False,
                    reason="Case not found in DB (case_id lookup returned None)",
                ))
                logger.debug(
                    "[HarnessDB] Case not found in DB (skipping IntentHints persist): %s",
                    case_name,
                )
                continue

            # Build request body. IntentHints is pre-serialized JSON string
            # (matches C# UpdateIntentHintsRequest.IntentHints field).
            intent_hints_json = json.dumps(entries, ensure_ascii=False)
            payload = {
                "IntentHints": intent_hints_json,
                "ObtainedAtIso": obtained_at_iso,
                "Source": "harness_standardize",
            }

            try:
                resp = requests.post(
                    url,
                    params={"caseId": case_id},
                    json=payload,
                    headers=auth_headers,
                    timeout=_REQUEST_TIMEOUT_SEC,
                )
                if resp.status_code == 200:
                    # Try to parse response for confirmation
                    try:
                        resp_data = resp.json()
                        tag = resp_data.get("Tag", 0)
                        if tag == 1:
                            results.append(IntentHintPersistResult(
                                case_name=case_name,
                                case_id=case_id,
                                steps_persisted=len(entries),
                                persisted=True,
                            ))
                            logger.info(
                                "[HarnessDB] Updated IntentHints for case %s (caseId=%d), "
                                "steps=%d, obtained_at=%s",
                                case_name, case_id, len(entries), obtained_at_iso,
                            )
                        else:
                            msg = resp_data.get("Message", "unknown error")
                            results.append(IntentHintPersistResult(
                                case_name=case_name,
                                case_id=case_id,
                                steps_persisted=len(entries),
                                persisted=False,
                                reason=f"Backend returned Tag=0: {msg}",
                            ))
                            logger.warning(
                                "[HarnessDB] Backend rejected IntentHints update for case %s "
                                "(caseId=%d): %s", case_name, case_id, msg,
                            )
                    except ValueError:
                        # HTTP 200 but non-JSON response — treat as success
                        results.append(IntentHintPersistResult(
                            case_name=case_name,
                            case_id=case_id,
                            steps_persisted=len(entries),
                            persisted=True,
                            reason="HTTP 200 (non-JSON response, assumed success)",
                        ))
                        logger.info(
                            "[HarnessDB] Updated IntentHints for case %s (caseId=%d), "
                            "steps=%d (HTTP 200 non-JSON response)",
                            case_name, case_id, len(entries),
                        )
                else:
                    body_snippet = resp.text[:200] if resp.text else ""
                    results.append(IntentHintPersistResult(
                        case_name=case_name,
                        case_id=case_id,
                        steps_persisted=len(entries),
                        persisted=False,
                        reason=f"HTTP {resp.status_code}: {body_snippet}",
                    ))
                    logger.warning(
                        "[HarnessDB] POST %s?caseId=%d returned HTTP %s: %s",
                        url, case_id, resp.status_code, body_snippet,
                    )
            except Exception as exc:
                # Network error / timeout — fire-and-forget, never raise
                results.append(IntentHintPersistResult(
                    case_name=case_name,
                    case_id=case_id,
                    steps_persisted=len(entries),
                    persisted=False,
                    reason=f"Exception: {exc}",
                ))
                logger.warning(
                    "[HarnessDB] POST %s?caseId=%d failed: %s",
                    url, case_id, exc,
                )
    finally:
        conn.close()

    return results


# ── Top-level orchestrator (continued) ──────────────────────────────────────

def _parse_label_from_action_text(action_text: str) -> str:
    """Parse the element label from a step's action text.

    Step action texts follow predictable patterns:
      - "Fill 'value' into the input field with label or placeholder 'Label'" → Label
      - "Click 'Label' button" → Label
      - "Click 'Label' button on the first row" → Label
      - "Clear the 'Label' input field" → Label
      - "Verify the row's 'Label' field equals 'value'" → Label
      - "Click 'Label' tab" → Label
      - "Select 'value' from the 'Label' dropdown" → Label

    Args:
        action_text: The step's action text.

    Returns:
        Parsed label, or empty string if not found.
    """
    if not action_text:
        return ""

    # Pattern 1: "label or placeholder 'Label'" (fill steps)
    m = re.search(r"label or placeholder\s+'([^']+)'", action_text)
    if m:
        return m.group(1)

    # Pattern 2: "row's 'Label' field" (verify steps)
    m = re.search(r"row's\s+'([^']+)'", action_text)
    if m:
        return m.group(1)

    # Pattern 3: "the 'Label' input field" / "the 'Label' dropdown" (clear/select steps)
    m = re.search(r"the\s+'([^']+)'(?:\s+input|\s+dropdown|\s+field|\s+select)", action_text, re.IGNORECASE)
    if m:
        return m.group(1)

    # Pattern 4: "from the 'Label' dropdown" (select steps)
    m = re.search(r"from the\s+'([^']+)'", action_text)
    if m:
        return m.group(1)

    # Pattern 5: "Click 'Label' button" / "Click 'Label' tab" / "Click 'Label' link"
    # This is the FIRST quoted string in click actions
    if action_text.lower().startswith("click "):
        m = re.search(r"click\s+'([^']+)'", action_text, re.IGNORECASE)
        if m:
            return m.group(1)

    # Pattern 6: Fallback — first quoted string that's not a value
    # For fill steps, the first quoted string is the value, not the label
    quotes = re.findall(r"'([^']+)'", action_text)
    if not quotes:
        return ""

    # For fill/select steps, skip the first quote (it's the value)
    action_lower = action_text.lower()
    if action_lower.startswith(("fill ", "select ")) and len(quotes) > 1:
        return quotes[1]
    elif action_lower.startswith(("click ", "clear ", "verify ")):
        return quotes[0]

    return quotes[-1] if quotes else ""


def _build_step_specific_intent(
    op_intent: Dict[str, Any],
    step_action_text: str,
    page: str,
) -> Dict[str, Any]:
    """Build a step-specific intent_hint by overriding the label from action text.

    The operation's intent_hint has the correct structure (action, target.type,
    semantic_locator.context) but may have the wrong label. This function
    parses the actual label from the step's action text and overrides the
    label in the intent.

    Args:
        op_intent: The operation's intent_hint (template structure).
        step_action_text: The step's action text (to parse label from).
        page: Page name for the intent.

    Returns:
        Step-specific intent_hint with correct label.
    """
    import copy
    intent = copy.deepcopy(op_intent)

    # Parse label from the step's action text
    parsed_label = _parse_label_from_action_text(step_action_text)

    if parsed_label:
        # Override the label in the intent
        target = intent.get("target", {})
        semantic_locator = target.get("semantic_locator", {})
        semantic_locator["label"] = parsed_label
        target["semantic_locator"] = semantic_locator
        intent["target"] = target

    # Always set the page
    intent["page"] = page

    return intent


def inject_intent_hints_from_operation_registry(
    cases: List[Dict[str, Any]],
    output_dir: Path,
) -> int:
    """Fallback: inject intent_hint into case steps from operation_registry.json.

    When dry_run_report.json is missing (dry_run_engine stage didn't run),
    this function reads operation_registry.json (Phase 2B output) and injects
    a per-step intent_hint into every step of each case. The intent_hint is
    differentiated by step type so each step produces a unique SelectorHash
    (and thus a unique CapabilityLearned record):

      - Navigation step (Click header menu / Navigate to / Access page url):
            action="navigate", target_type="page", label=page_name
      - Verify step (action text starts with "Verify"):
            action="verify", target_type=element_type, label=element_label
      - Action step (the actual operation — click/fill/sort/etc.):
            uses _build_intent_hint_from_operation (the operation's intent)
            BUT overrides the label with the parsed label from step action text

    CRITICAL FIX (2026-07-30): Previously, ALL action steps in a case got the
    SAME intent_hint (from the first operation_id found). This caused FastPath
    label mismatch because the cached label didn't match the step's actual
    label. Now each action step gets a step-specific intent with the label
    parsed from its own action text.

    Args:
        cases: List of case dicts (will be modified in place).
        output_dir: Project output directory containing operation_registry.json.

    Returns:
        Number of steps updated with intent_hint.
    """
    op_registry_path = output_dir / "operation_registry.json"
    if not op_registry_path.exists():
        logger.warning(
            "operation_registry.json not found at %s — cannot inject intent_hints",
            op_registry_path,
        )
        return 0

    operations = json.loads(op_registry_path.read_text(encoding="utf-8"))
    if not isinstance(operations, list):
        logger.warning("operation_registry.json is not a list — skipping intent injection")
        return 0

    # Build operation_id → operation dict lookup
    ops_by_id: Dict[str, Dict[str, Any]] = {}
    for op in operations:
        op_id = op.get("operation_id", "")
        if op_id:
            ops_by_id[op_id] = op

    # Lazy import to avoid circular dependency
    from semantic_harness._60_generator.element_case_builder import (
        _build_intent_hint_from_operation,
        _CONTEXT_MAP,
    )

    steps_updated = 0
    cases_injected = 0
    for case in cases:
        # Find the operation_id from any step (usually step 1)
        op_id = ""
        for step in case.get("steps", []):
            op_id = step.get("operation_id", "")
            if op_id and op_id in ops_by_id:
                break
        if not op_id or op_id not in ops_by_id:
            continue

        operation = ops_by_id[op_id]
        page = operation.get("page", "")
        element_type = operation.get("element_type", "")
        label = operation.get("label", "")
        context = _CONTEXT_MAP.get(element_type, "page")

        # Build the operation's intent_hint (for action steps — template only)
        op_intent = _build_intent_hint_from_operation(operation)

        case_had_injection = False
        for step in case.get("steps", []):
            # Skip steps that already have intent_hint
            if step.get("intent_hint"):
                continue

            action_text = step.get("action", "").strip()
            action_lower = action_text.lower()

            # Determine step type and inject appropriate intent_hint
            if action_lower.startswith(("click header menu", "navigate", "access page url")):
                # Navigation step — action="navigate", target_type="page"
                step["intent_hint"] = {
                    "action": "navigate",
                    "target": {
                        "type": "page",
                        "semantic_locator": {
                            "context": "page",
                            "label": page,
                        },
                    },
                    "page": page,
                }
            elif action_lower.startswith("verify"):
                # Verify step — parse label from action text, fall back to operation label
                verify_label = _parse_label_from_action_text(action_text) or label
                step["intent_hint"] = {
                    "action": "verify",
                    "target": {
                        "type": element_type,
                        "semantic_locator": {
                            "context": context,
                            "label": verify_label,
                        },
                    },
                    "page": page,
                }
            else:
                # Action step (click/fill/sort/etc.) — use step-specific intent
                # CRITICAL: parse label from action text, NOT from operation
                step["intent_hint"] = _build_step_specific_intent(
                    op_intent, action_text, page,
                )

            steps_updated += 1
            case_had_injection = True

        if case_had_injection:
            cases_injected += 1

    logger.info(
        "Injected intent_hint from operation_registry.json: %d steps updated "
        "across %d cases (out of %d operations)",
        steps_updated, cases_injected, len(ops_by_id),
    )
    return steps_updated


def run_import_pre_sediment(
    cases: List[Dict[str, Any]],
    project_name: str,
    project_id: int,
    conn_str: str,
    dry_run_report: Optional[Dict[str, Any]] = None,
    output_dir: Optional[Path] = None,
    backend_api_url: str = "",
    skip_intent_persistence: bool = False,
) -> PreSedimentReport:
    """Run Phase 5E + 5G + 5F: merge intents → persist to DB API → pre-sediment.

    Phase 5E: merge intent_hints into cases + update TestStepComplete.
    Phase 5G (Task 7.5): persist IntentHintEntry[] to TestCaseEntity.IntentHints
        via POST /TestCase/UpdateIntentHints API.
    Phase 5F: pre-sediment CapabilityLearned records.

    Spec: unify-harness-update-flow-and-promote-intenthint (Task 2.3).

    When ``skip_intent_persistence=True``, Phase 5E's DB update of
    TestStepComplete and Phase 5G's API persistence of IntentHints are SKIPPED.
    The import_postprocess stage passes this flag because IntentHints/TSC
    persistence is now owned by ``batch_standardize_cases`` (the harness
    standardize stage) via ``_persist_to_db``. This stage only inserts
    TestCaseEntity rows (case_importer's core function, which sets the
    IntentHints + TestStepComplete columns as part of the INSERT). The
    in-memory merge (Phase 5E merge_intent_hints_into_cases) and pre-sediment
    (Phase 5F CapabilityLearned) still run.

    Args:
        cases: List of case dicts (from generated_cases_v2.json).
        project_name: Project name (e.g., "testing_coworker").
        project_id: Project ID (for TestCaseEntity lookup).
        conn_str: DB connection string.
        dry_run_report: dry_run_report.json content. If None, falls back to
            operation_registry.json for intent_hint injection (requires
            output_dir).
        output_dir: Project output directory. Used for fallback intent
            injection when dry_run_report is None.
        backend_api_url: Backend API base URL for IntentHints persistence
            (Task 7.5). Empty string → uses _DEFAULT_BACKEND_API_BASE.
            When the URL is unreachable or ``requests`` is not installed,
            persistence is skipped (fire-and-forget, non-fatal).
        skip_intent_persistence: When True, skip Phase 5E DB update of
            TestStepComplete AND Phase 5G API persistence of IntentHints.
            Used by import_postprocess (Task 2.3) because IntentHints/TSC
            persistence is now owned by batch_standardize_cases.

    Returns:
        PreSedimentReport with merge + persist + sediment results.
    """
    t0 = time.time()
    report = PreSedimentReport(total_cases=len(cases))

    # ── Phase 5E: Merge intent_hints into cases ────────────────────────────
    if dry_run_report:
        merge_results = merge_intent_hints_into_cases(cases, dry_run_report)
        for r in merge_results:
            report.case_results.append(r.to_dict())
            if not r.skipped:
                report.cases_with_intents_merged += 1
                report.total_steps_updated += r.steps_updated
    elif output_dir is not None:
        # Fallback: inject intent_hint from operation_registry.json when
        # dry_run_report.json is missing (dry_run_engine didn't run).
        logger.warning(
            "dry_run_report not provided — falling back to operation_registry.json "
            "for intent_hint injection"
        )
        steps_updated = inject_intent_hints_from_operation_registry(cases, output_dir)
        report.total_steps_updated = steps_updated
        if steps_updated > 0:
            report.cases_with_intents_merged = sum(
                1 for c in cases
                if any(s.get("intent_hint") for s in c.get("steps", []))
            )

    # ── Phase 5E: Update TestCaseEntity.TestStepComplete with intents ──────
    # Spec unify-harness-update-flow Task 2.3: when skip_intent_persistence is
    # set, IntentHints/TSC persistence is owned by batch_standardize_cases
    # (harness standardize stage). This stage only inserts TestCaseEntity rows.
    # The in-memory merge above still runs so cases carry intent_hint for the
    # downstream pre-sediment phase; we just skip the DB write-back here.
    persist_results: list = []
    if skip_intent_persistence:
        logger.info(
            "[PreSediment] skip_intent_persistence=True — Phase 5E DB update "
            "of TestStepComplete + Phase 5G API persistence of IntentHints "
            "SKIPPED (owned by batch_standardize_cases / _persist_to_db)."
        )
    else:
        # DB failure is non-fatal: log error, continue to pre-sediment.
        try:
            conn = _get_connection(conn_str)
        except Exception as e:
            logger.error(
                "DB connection failed for TestStepComplete update: %s — "
                "skipping TestCaseEntity update, proceeding to pre-sediment",
                e,
            )
            report.errors += 1
            conn = None

        if conn is not None:
            try:
                for case in cases:
                    case_name = case.get("case_name", "")
                    case_id = find_existing_case_id(conn, project_id, case_name)
                    if case_id is None:
                        logger.debug("Case not found in DB (skipping intent update): %s", case_name)
                        continue
                    try:
                        update_test_step_complete_with_intents(conn, case_id, case, project_id)
                    except Exception as e:
                        logger.warning("Failed to update TestStepComplete for case %s: %s", case_name, e)
                        report.errors += 1
            finally:
                conn.close()

        # ── Phase 5G (Task 7.5): Persist IntentHints via backend API ──────
        # Persists IntentHintEntry[] JSON to TestCaseEntity.IntentHints +
        # IntentHintObtainedAt + LlmFallbackEligible (atomic update via BLL).
        # Fire-and-forget: API failures are logged and skipped (non-fatal).
        # This is the storage foundation for Task 8 (runtime reads from DB) and
        # Task 1 (LLM fallback eligibility flag).
        try:
            persist_results = persist_intent_hints_via_api(
                cases=cases,
                project_id=project_id,
                conn_str=conn_str,
                backend_api_url=backend_api_url,
            )
        except Exception as e:
            logger.error(
                "persist_intent_hints_via_api failed (non-fatal): %s — "
                "continuing to pre-sediment", e,
            )
            report.errors += 1
            persist_results = []

        for r in persist_results:
            report.intent_hint_persist_results.append(r.to_dict())
            if r.persisted:
                report.cases_with_intent_hints_persisted += 1
                report.total_intent_hint_steps_persisted += r.steps_persisted

    # ── Phase 5F: Pre-sediment CapabilityLearned ───────────────────────────
    # DB failure is non-fatal: log error, generate empty report.
    try:
        sediment_results = pre_sediment_capability_learned(
            cases, project_name, conn_str, project_id,
        )
    except Exception as e:
        logger.error(
            "pre_sediment_capability_learned failed (DB error): %s — "
            "generating empty sediment report", e,
        )
        report.errors += 1
        sediment_results = []

    for r in sediment_results:
        report.sediment_results.append(r.to_dict())
        if r.sedimented:
            report.capabilities_sedimented += 1
        else:
            report.capabilities_skipped += 1

    # ── Phase 5F-2: Pre-sediment from operation_registry ───────────────────
    # Pre-sediment ALL applicable operations (not just those with cases).
    # This ensures FastPath has a complete capability database for "0 LLM
    # calls" even for operations that don't have cases yet. Each operation
    # produces ONE record with case_name="op_registry:<op_id>" (distinct from
    # case-step records above). DB failure is non-fatal.
    if output_dir is not None:
        try:
            op_sediment_results = pre_sediment_from_operation_registry(
                output_dir, project_name, conn_str,
            )
        except Exception as e:
            logger.error(
                "pre_sediment_from_operation_registry failed (DB error): %s — "
                "skipping operation pre-sediment", e,
            )
            report.errors += 1
            op_sediment_results = []

        for r in op_sediment_results:
            report.sediment_results.append(r.to_dict())
            if r.sedimented:
                report.capabilities_sedimented += 1
            else:
                report.capabilities_skipped += 1

    report.duration_sec = time.time() - t0
    logger.info(
        "Pre-sediment complete: %d cases, %d intents merged, %d steps updated, "
        "%d IntentHint cases persisted (%d steps), %d capabilities sedimented, "
        "%d skipped (%.1fs)",
        report.total_cases, report.cases_with_intents_merged,
        report.total_steps_updated, report.cases_with_intent_hints_persisted,
        report.total_intent_hint_steps_persisted,
        report.capabilities_sedimented,
        report.capabilities_skipped, report.duration_sec,
    )
    return report


def save_pre_sediment_report(
    report: PreSedimentReport,
    output_path: Path,
) -> None:
    """Save pre-sediment report to JSON file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    logger.info("Pre-sediment report saved to %s", output_path)
