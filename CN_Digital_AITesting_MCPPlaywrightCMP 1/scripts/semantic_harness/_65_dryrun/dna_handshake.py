"""DNA Handshake — Stage 7.5 (Phase 3 Task 8).

Makes the case↔semantic↔script handshake EXPLICIT as a separate pipeline
stage. Per spec Phase 3: IntentHint compilation + script generation must
happen BEFORE mock execution so the handshake artifacts (per-step intents +
scripts) are visible as a finite set, not buried inside the mock runner.

This stage consolidates two pieces of logic that previously ran INSIDE
dry_run_engine (Stage 9):
  - IntentHint compilation per case/step (moved from dry_run_engine L211-306).
    Matches each case step to nested StructuredIntent from intent_hints.json.
  - script_builder invocation per step (moved from dry_run_engine Step 3).
    Calls MCP action_codegen.build_sample_code to produce Python script.

Per spec SubTask 8.4: this stage RECORDS template gaps for reporting but
does NOT extend templates — template extension is finalized at Stage 6.5
(semantic_layer_finalize) BEFORE case generation.

Per spec SubTask 8.5: outputs ``dna_handshake_report.json`` with per-case
script compilation result + gap summary. dry_run_engine (Stage 9) reads
this report and mock-executes the pre-compiled scripts — it no longer
compiles intents or builds scripts itself (Phase 3 Task 10).

Outputs (written to ``output_dir`` by :func:`save_handshake_report`):
  - ``dna_handshake_report.json`` — per-case intent_hints + script_results +
    template gap summary. Consumed by dry_run_engine (Stage 9) for mock
    execution + by pre_sediment (Stage 12) for IntentHint merge.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._65_dryrun.script_builder import (
    ScriptBuildResult,
    build_script,
    is_action_supported,
)
from semantic_harness._65_dryrun.gap_reporter import GapRecord, report_template_gap
# precondition_analyzer kept for parity with the pre-Phase-3 dry_run_engine —
# injects precondition steps before intent compilation (4F). The injected
# steps are part of the handshake output so dry_run_engine mock-executes
# the same step sequence the handshake compiled scripts for.
from semantic_harness._65_dryrun.precondition_analyzer import (
    PreconditionInfo,
    analyze_handlers_batch,
    inject_precondition_steps,
)

logger = logging.getLogger(__name__)


# ── Constants (moved from dry_run_engine L203-208) ──────────────────────────
# Maps verbs inferred from step text to valid MCP action verbs.
# (intent_extractor already emits nested intents with aligned actions; this
# map only kicks in when the inferred verb differs and needs normalizing.)
_INFERRED_TO_MCP_ACTION: Dict[str, str] = {
    "fill": "fill", "click": "click", "verify": "verify",
    "select": "select", "navigate": "navigate", "wait": "wait",
    "sort": "scroll",   # sort_asc/desc -> scroll in MCP
    "filter": "fill",   # filter_by -> fill in MCP
}


# Actions generic enough to allow label-only (Priority 3) fallback. For these
# actions the label alone is a strong enough locator — the verb is interchangeable
# (e.g. a "Click 'Save'" step can safely reuse a "navigate" intent for the same
# label since both target the same element). Semantically specific actions
# (verify/select/sort/filter/fill/wait) require an exact (label, action) match
# because their target.type / target.value / container_anchor differ from a
# plain click on the same label — reusing them via label-only fallback caused
# root-cause D (verify intent mismapped to click step).
_GENERIC_ACTIONS_FOR_LABEL_FALLBACK = frozenset({"click", "navigate", "switch_tab"})


def _normalize_page_name(name: str) -> str:
    """Normalize a page name for case↔intent_hints matching (root-cause B fix).

    Removes spaces and underscores, lowercases — so "Test Suite" and "TestSuite"
    both collapse to "testsuite", and "New Project Online" matches
    "NewProjectOnline". Without this normalization ~20% of cases had page
    names that differed from the intent_hints keys only by whitespace/casing
    and silently got empty intent lists.
    """
    if not name:
        return ""
    # Remove spaces and underscores, then lowercase. We deliberately do NOT
    # collapse other separators (dashes/slashes) — those carry semantic meaning
    # (e.g. "Settings - Profile" vs "Settings/Profile" are different pages).
    return name.replace(" ", "").replace("_", "").lower()


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class CaseHandshakeResult:
    """Per-case DNA handshake result (Stage 7.5).

    Carries the pre-compiled IntentHint + script per step so downstream
    dry_run_engine (Stage 9) can mock-execute WITHOUT re-compiling. The
    ``steps`` field holds the post-precondition-injection step sequence
    so mock_runner sees the same steps the scripts were built for.
    """
    case_name: str
    page: str = ""
    # Post-precondition-injection steps — mock_runner iterates these.
    # Included so dry_run_engine does not need to re-run precondition
    # injection (which would duplicate handshake logic).
    steps: List[Dict[str, Any]] = field(default_factory=list)
    intent_hints: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    script_results: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    template_gaps: List[Dict[str, Any]] = field(default_factory=list)
    # Steps that did NOT match any intent_hint (root-cause C/D fix). Each entry
    # is {step_no, action_text, label, reason}. Recorded explicitly instead of
    # being silently dropped so the handshake report surfaces coverage gaps.
    unmatched_steps: List[Dict[str, Any]] = field(default_factory=list)
    failed_stage: str = ""        # "intent_compile" | "script_build" | "template_gap" | ""
    failed_step: Optional[int] = None
    root_cause: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DnaHandshakeReport:
    """Aggregate DNA handshake report for all cases (Stage 7.5)."""
    total_cases: int = 0
    cases_with_intents: int = 0
    cases_with_scripts: int = 0
    rejected_by_template_gap: int = 0
    rejected_by_script_build: int = 0
    # Cases where intent compilation produced zero intents (root-cause B/C fix).
    # Previously these cases were silently marked "passed with empty intents"
    # and proceeded to script_build (which built nothing) — making the failure
    # invisible. Now they fail at intent_compile stage with an explicit root_cause.
    rejected_by_intent_compile: int = 0
    template_gaps: List[Dict[str, Any]] = field(default_factory=list)
    case_results: List[Dict[str, Any]] = field(default_factory=list)
    duration_sec: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── IntentHint Compilation (moved from dry_run_engine L211-306) ─────────────

def _infer_action_from_text(action_text: str) -> str:
    """Infer the action verb from step action text (moved from dry_run_engine)."""
    text_lower = action_text.lower()
    if text_lower.startswith("fill"):
        return "fill"
    # "click header menu" must be checked BEFORE generic "click" — it's a navigate
    if "click header menu" in text_lower or text_lower.startswith("navigate"):
        return "navigate"
    if text_lower.startswith("click"):
        return "click"
    if text_lower.startswith("verify"):
        return "verify"
    if text_lower.startswith("select"):
        return "select"
    if "sort" in text_lower:
        return "sort"
    if "filter" in text_lower:
        return "filter"
    if text_lower.startswith("wait"):
        return "wait"
    return "click"  # default


# ── Runtime Census Probe integration (Stage 1.7 — Task 9) ──────────────────
#
# Per spec ``pipeline-execution-bugs-from-log-analysis`` §8 (Runtime DOM
# Inventory Integration): when ``runtime_dom_inventory.json`` is available,
# _compile_case_intent_hints filters / corrects intents using runtime truth:
#   - Filter out intents whose target element is runtime-invisible (visible=false
#     AND in_modal=false) — element doesn't exist at runtime, so the intent
#     cannot match anything. Recorded as unmatched with reason
#     "element not visible at runtime" so the handshake report surfaces the gap.
#   - For DNA mismatches where label_match=false: parse the runtime label from
#     ``mismatch_detail`` and retry the intent lookup with the runtime label.
#     This corrects stale registry labels (e.g. registry says "User Name" but
#     runtime DOM shows "UserName") so the intent still matches.
#
# When ``runtime_inventory`` is None (probe skipped / file missing), the
# function behaves exactly as before — backward compatible.

_RUNTIME_LABEL_MISMATCH_RE = __import__("re").compile(
    r"label_match:\s*registry=(['\"])(?P<registry>[^'\"]*)\1\s+"
    r"runtime=(['\"])(?P<runtime>[^'\"]*)\3"
)


def _build_runtime_label_lookup(
    runtime_inventory: Optional[Dict[str, Any]],
) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Build a ``(page_lower, label_lower) → runtime_record`` lookup.

    Per spec §8: enables per-step runtime visibility checks in
    :func:`_compile_case_intent_hints`. The lookup is keyed by normalized
    (lowercase) page + label so it's tolerant of case/whitespace drift
    between the case's page/label and the runtime inventory keys.

    Returns an empty dict when ``runtime_inventory`` is None or has no
    usable pages — callers then skip runtime filtering (backward compatible).
    """
    if runtime_inventory is None:
        return {}
    pages = runtime_inventory.get("pages") or {}
    if not isinstance(pages, dict):
        return {}
    lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for page_name, page_record in pages.items():
        if not isinstance(page_record, dict):
            continue
        page_lower = (page_name or "").strip().lower()
        elements = page_record.get("elements") or {}
        if not isinstance(elements, dict):
            continue
        for element_id, rec in elements.items():
            if not isinstance(rec, dict):
                continue
            label = (rec.get("label") or "").strip().lower()
            if not label:
                continue
            lookup.setdefault((page_lower, label), rec)
    return lookup


def _extract_runtime_label_from_mismatch(mismatch_detail: str) -> str:
    """Parse the runtime label from a DNA ``label_match`` mismatch detail.

    The Census probe emits ``mismatch_detail`` strings like:
        ``"label_match: registry='User Name' runtime='UserName'"``

    This helper extracts the ``runtime`` value so dna_handshake can retry the
    intent lookup with the runtime label (correcting stale registry labels).
    Returns an empty string when the detail doesn't match the expected format.
    """
    if not mismatch_detail:
        return ""
    match = _RUNTIME_LABEL_MISMATCH_RE.search(mismatch_detail)
    if match is None:
        return ""
    return match.group("runtime") or ""


def _compile_case_intent_hints(
    case: Dict[str, Any],
    intent_hints_by_page: Dict[str, List[Dict[str, Any]]],
    element_registry: List[Dict[str, Any]],
    normalized_index: Optional[Dict[str, str]] = None,
    runtime_inventory: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[int, Dict[str, Any]], List[Dict[str, Any]]]:
    """Compile IntentHint for each step in a case (moved from dry_run_engine).

    Uses nested StructuredIntent from intent_hints.json directly (single source
    of truth, per spec section I). No flat→nested conversion is needed because
    intent_extractor already emits the nested MCP format.

    Priority order:
      1. Step has embedded ``intent_hint`` (from element_case_builder) → use as-is
      2. Look up nested intent by (label, inferred_action) from intent_hints.json
      3. Fall back to label-only match — ONLY for generic actions
         (click/navigate/switch_tab). Semantically specific actions
         (verify/select/sort/filter/fill/wait) require an exact (label, action)
         match because their target fields differ from a plain click on the
         same label (root-cause D fix).
      4. No match → recorded in ``unmatched_steps`` (no longer silently dropped;
         root-cause C fix).

    Page-name matching (root-cause B fix):
      The case's ``page`` is first looked up exactly in ``intent_hints_by_page``.
      If that fails and ``normalized_index`` is provided, a second lookup is
      attempted via the normalized key (spaces/underscores removed, lowercased)
      so "Test Suite" matches an intent_hints key of "TestSuite".

    Runtime Census Probe integration (Task 9 — spec §8):
      When ``runtime_inventory`` is provided, intents whose target element is
      runtime-invisible (visible=false AND in_modal=false) are filtered out
      (recorded as unmatched with reason "element not visible at runtime").
      When a step's label has a DNA ``label_match`` mismatch, the runtime
      label is parsed from ``mismatch_detail`` and the intent lookup is retried
      with the corrected label.

    Args:
        case: Case dict with `steps` list.
        intent_hints_by_page: Nested intent hints grouped by page (already in
            MCP StructuredIntent format from intent_extractor).
        element_registry: Element registry list (kept for backward compat; no
            longer used for conversion since intents are already nested).
        normalized_index: Pre-built {normalized_page_name: original_page_name}
            index for fuzzy page-name matching. When None, only exact page
            matching is used (preserves pre-fix behavior for direct callers).
        runtime_inventory: Optional runtime_dom_inventory.json dict (Stage 1.7).
            When None, runtime filtering / DNA label correction are skipped
            (backward compatible — preserves pre-Task-9 behavior).

    Returns:
        Tuple of (intent_hints, unmatched_steps):
          - intent_hints: Mapping of step_no → nested StructuredIntent dict.
          - unmatched_steps: List of {step_no, action_text, label, reason} for
            steps that did not match any intent (root-cause C/D fix — explicit
            recording instead of silent drop).
    """
    import re
    # P-Fix-Topic5 (2026-08-06): prefer the canonical ``page_name`` field
    # (per spec arch-debt-paydown-from-phase4-audit) — both case_generator_v2
    # and case_matrix_generators emit ``page_name`` only. Reading the legacy
    # ``page`` field returned empty for ALL 446 case_generator_v2 cases,
    # causing 93% intent_compile failure rate. Only the 33 case_matrix
    # generators cases survived because their steps embed intent_hint
    # (Priority 1 path, bypasses page lookup entirely).
    # Backward-compat fallback: when ``page_name`` is absent (e.g. legacy
    # callers / tests that still emit ``page``), fall back to ``page`` so the
    # (label, action) lookup still works without runtime_inventory filtering.
    page = case.get("page_name") or case.get("page", "")
    # Priority page lookup: exact match first, then normalized-key fallback
    # (root-cause B fix — "Test Suite" must match intent_hints key "TestSuite").
    page_intents = intent_hints_by_page.get(page)
    matched_via_normalized = False
    if page_intents is None:
        page_intents = []
        if normalized_index:
            original_page = normalized_index.get(_normalize_page_name(page))
            if original_page is not None and original_page != page:
                page_intents = intent_hints_by_page.get(original_page, [])
                matched_via_normalized = True
                logger.warning(
                    "Page '%s' matched intent_hints via normalized key '%s' "
                    "(original key '%s') — %d intents available",
                    page, _normalize_page_name(page), original_page, len(page_intents),
                )
        if not matched_via_normalized:
            # Menu-label → route page_name fallback (project-scoped,
            # DealForce fix 2026-09-01): scenario cases carry the nav
            # menu label as page_name (e.g. "Reference Library") while
            # intent_hints is keyed by the route page_name (e.g.
            # "ReferencePage"). nav_menu_config.MENU_TO_ROUTE (populated
            # per-project via configure_for_project) bridges the two.
            _route_page = None
            try:
                from semantic_harness._00_config.nav_menu_config import (
                    MENU_TO_ROUTE,
                )
                _route_page = MENU_TO_ROUTE.get(page)
            except Exception:  # noqa: BLE001 — defensive: config import
                _route_page = None
            if _route_page and _route_page in intent_hints_by_page:
                page_intents = intent_hints_by_page[_route_page]
                matched_via_normalized = True
                logger.info(
                    "Page '%s' matched intent_hints via nav menu label → "
                    "route page_name '%s' — %d intents available",
                    page, _route_page, len(page_intents),
                )
        if not matched_via_normalized:
            logger.warning(
                "No intent_hints for page='%s' (normalized: '%s'), case will "
                "have empty intents. Available pages: %s",
                page, _normalize_page_name(page), list(intent_hints_by_page.keys()),
            )

    # Build (label, action) → intent and label → intent lookup from nested intents.
    # Nested intent shape: {action, target: {label, ...}, ...}
    intent_by_label_action: Dict[tuple, Dict[str, Any]] = {}
    intent_by_label: Dict[str, Dict[str, Any]] = {}
    for intent in page_intents:
        target = intent.get("target", {}) or {}
        label = (target.get("label") or "").lower()
        if not label:
            continue
        action = intent.get("action", "")
        intent_by_label_action.setdefault((label, action), intent)
        # Keep the first intent per label as the label-only fallback
        if label not in intent_by_label:
            intent_by_label[label] = intent

    # Stage 1.7 integration: build a (page_lower, label_lower) → runtime_record
    # lookup so per-step intent compilation can filter out runtime-invisible
    # elements and retry DNA-mismatched labels with the runtime correction.
    runtime_lookup = _build_runtime_label_lookup(runtime_inventory)
    page_lower_for_runtime = (page or "").strip().lower()

    result: Dict[int, Dict[str, Any]] = {}
    unmatched_steps: List[Dict[str, Any]] = []
    for step in case.get("steps", []):
        step_no = step.get("step_no", 0)

        # Priority 1: embedded intent_hint (from element_case_builder)
        embedded = step.get("intent_hint")
        if embedded and isinstance(embedded, dict) and embedded.get("target"):
            result[step_no] = dict(embedded)
            continue

        action_text = step.get("action", "")
        quotes = re.findall(r"'([^']*)'", action_text)
        if not quotes:
            # Navigate / precondition steps — no element label. Recorded so the
            # handshake report shows why these steps have no compiled intent.
            unmatched_steps.append({
                "step_no": step_no,
                "action_text": action_text,
                "label": "",
                "reason": "No element label (navigate/precondition step)",
            })
            continue

        # Extract label (last quote for fill, first for click)
        label = quotes[-1] if len(quotes) > 1 else quotes[0]
        label_lower = label.lower()
        inferred_action = _infer_action_from_text(action_text)

        # Stage 1.7 filter: if runtime_inventory shows this element is
        # runtime-invisible (visible=false AND in_modal=false), the intent
        # cannot match a real DOM element at runtime. Record as unmatched
        # with reason "element not visible at runtime" so the handshake report
        # surfaces the gap. Skipped when runtime_inventory is None (backward
        # compatible).
        if runtime_lookup:
            runtime_rec = runtime_lookup.get(
                (page_lower_for_runtime, label_lower)
            )
            if isinstance(runtime_rec, dict):
                visible = bool(runtime_rec.get("visible", False))
                in_modal = bool(runtime_rec.get("in_modal", False))
                if not visible and not in_modal:
                    unmatched_steps.append({
                        "step_no": step_no,
                        "action_text": action_text,
                        "label": label,
                        "reason": (
                            "element not visible at runtime "
                            "(runtime_visible=false AND runtime_in_modal=false)"
                        ),
                    })
                    logger.info(
                        "Step %d action=%r label=%r filtered out — element not "
                        "visible at runtime (page=%r)",
                        step_no, action_text[:80], label, page,
                    )
                    continue

        # Priority 2: exact (label, action) match
        intent_src = intent_by_label_action.get((label_lower, inferred_action))
        # Priority 3: label-only match — gated by action allowlist (root-cause D fix).
        # A label-only fallback is only safe for generic actions where the verb
        # is interchangeable (click/navigate/switch_tab). For verify/select/sort/
        # filter/fill/wait the intent's target.type/value/container_anchor carry
        # verb-specific meaning, so reusing them via label-only match would
        # miscompile the step (e.g. a verify intent reused for a click step).
        if intent_src is None:
            candidate = intent_by_label.get(label_lower)
            if candidate is not None:
                candidate_action = candidate.get("action", "")
                if candidate_action in _GENERIC_ACTIONS_FOR_LABEL_FALLBACK:
                    intent_src = candidate
                else:
                    # Label matched but action is semantically specific — refuse
                    # the fallback and record the rejection so the report surfaces
                    # the coverage gap (root-cause C/D fix).
                    logger.warning(
                        "Step %d action='%s' label='%s' rejected label-only "
                        "fallback to intent with action='%s' (requires exact "
                        "(label, action) match for semantically specific actions)",
                        step_no, action_text[:80], label, candidate_action,
                    )

        # Stage 1.7 DNA correction: if the runtime probe flagged a label_match
        # mismatch for this element, retry the intent lookup with the runtime
        # label (parsed from mismatch_detail). This corrects stale registry
        # labels (e.g. "User Name" → "UserName") so the intent still matches.
        # Only triggered when the original label lookup failed (intent_src is
        # None) AND runtime_inventory is available.
        if intent_src is None and runtime_lookup:
            runtime_rec = runtime_lookup.get(
                (page_lower_for_runtime, label_lower)
            )
            if isinstance(runtime_rec, dict) and runtime_rec.get("dna_mismatch"):
                mismatch_detail = runtime_rec.get("mismatch_detail", "") or ""
                runtime_label = _extract_runtime_label_from_mismatch(mismatch_detail)
                if runtime_label:
                    runtime_label_lower = runtime_label.lower()
                    # Try (runtime_label, action) match first, then label-only.
                    intent_src = intent_by_label_action.get(
                        (runtime_label_lower, inferred_action)
                    )
                    if intent_src is None:
                        candidate = intent_by_label.get(runtime_label_lower)
                        if candidate is not None:
                            candidate_action = candidate.get("action", "")
                            if (candidate_action in _GENERIC_ACTIONS_FOR_LABEL_FALLBACK
                                    or candidate_action == inferred_action):
                                intent_src = candidate
                    if intent_src is not None:
                        logger.info(
                            "Step %d label=%r matched intent via runtime label "
                            "correction %r (DNA label_match mismatch)",
                            step_no, label, runtime_label,
                        )
        if intent_src is None:
            unmatched_steps.append({
                "step_no": step_no,
                "action_text": action_text,
                "label": label,
                "reason": (
                    f"No intent_hint matched (label='{label}', "
                    f"action='{inferred_action}')"
                ),
            })
            logger.warning(
                "Step %d action='%s' label='%s' did not match any intent_hint",
                step_no, action_text[:80], label,
            )
            continue

        # Use nested intent directly (already MCP StructuredIntent format)
        intent = dict(intent_src)

        # Override action if inferred verb differs and maps to a valid MCP action
        mcp_action = _INFERRED_TO_MCP_ACTION.get(inferred_action, inferred_action)
        if mcp_action and intent.get("action", "") != mcp_action:
            intent["action"] = mcp_action

        # Inject value for fill steps: "Fill 'VALUE' into ... 'LABEL'"
        action_lower = action_text.lower()
        if "fill" in action_lower and len(quotes) >= 2:
            value = quotes[0]
            target = dict(intent.get("target", {}))
            target["value"] = value
            intent["target"] = target

        result[step_no] = intent

    return result, unmatched_steps


# ── Per-case Handshake ──────────────────────────────────────────────────────

def handshake_case(
    case: Dict[str, Any],
    intent_hints_by_page: Dict[str, List[Dict[str, Any]]],
    element_registry: List[Dict[str, Any]],
    semantic_snapshot: Dict[str, Any],
    handler_logic_entries: List[Dict[str, Any]],
    context: str = "page",
    project: str = "testing_coworker",
    template_path: str = "",
    normalized_index: Optional[Dict[str, str]] = None,
    runtime_inventory: Optional[Dict[str, Any]] = None,
) -> CaseHandshakeResult:
    """Run DNA handshake on a single case (Stage 7.5 per-case).

    Compiles IntentHint per step (4A) + builds script per step (4B) + checks
    template gaps (4D). Does NOT mock-execute — that's dry_run_engine's job.

    Args:
        case: Case dict with steps.
        intent_hints_by_page: Intent hints grouped by page.
        element_registry: Element registry list.
        semantic_snapshot: Snapshot dict (from Stage 6.5).
        handler_logic_entries: Handler logic entries for precondition analysis.
        context: Execution context (page | form | table | modal).
        project: Project name.
        template_path: Path to template file (for gap reporting template_name).
        normalized_index: Pre-built {normalized_page_name: original_page_name}
            index for fuzzy page-name matching (root-cause B fix). When None,
            only exact page matching is used.
        runtime_inventory: Optional runtime_dom_inventory.json dict (Stage 1.7).
            When provided, intents whose target element is runtime-invisible
            are filtered out and DNA label_match mismatches are retried with
            the runtime label correction. When None, runtime filtering is
            skipped (backward compatible).

    Returns:
        CaseHandshakeResult with intent_hints + script_results + template_gaps
        + unmatched_steps + the post-precondition-injection ``steps`` (for
        mock execution). When intent compilation yields zero intents the
        result is marked failed_stage="intent_compile" (root-cause C fix —
        no longer silently produces an empty-but-"passed" case).
    """
    case_name = case.get("case_name", "")
    result = CaseHandshakeResult(
        case_name=case_name,
        page=case.get("page_name", ""),  # P-Fix-Topic5: page_name, not legacy page
    )

    # ── Step 1: Inject precondition steps (4F) ──────────────────────────────
    # The injected steps become part of the handshake output so dry_run_engine
    # mock-executes the SAME step sequence the scripts were built for.
    if handler_logic_entries:
        precondition = analyze_handlers_batch(handler_logic_entries)
        if precondition.precondition_steps:
            case = inject_precondition_steps(case, precondition)
    result.steps = list(case.get("steps", []))

    # ── Step 2: Compile IntentHint per step (4A) ────────────────────────────
    intent_hints, unmatched_steps = _compile_case_intent_hints(
        case, intent_hints_by_page, element_registry,
        normalized_index=normalized_index,
        runtime_inventory=runtime_inventory,
    )
    result.intent_hints = intent_hints
    result.unmatched_steps = unmatched_steps

    # Root-cause C fix: empty intent_hints is an explicit failure, not a silent
    # skip. Previously these cases proceeded to Step 3 with an empty loop (built
    # zero scripts) and were reported as "passed" — making the coverage gap
    # invisible. Now we fail fast at intent_compile so the report surfaces the
    # page-name mismatch / missing intent_hints.
    if not intent_hints:
        result.failed_stage = "intent_compile"
        result.root_cause = (
            f"No intent_hints matched for page='{case.get('page_name', '')}' "
            f"({len(unmatched_steps)} unmatched step(s))"
        )
        return result

    # ── Step 3: Build script per step (4B) + check template gaps (4D) ───────
    # Per Phase 2 Task 6 / Phase 3 Task 8.4: handshake RECORDS template gaps
    # for reporting but does NOT extend templates. Template extensions are
    # finalized at Stage 6.5 (semantic_layer_finalize) BEFORE case generation.
    # P-Source-CapGap (Task 6.1): thread case-level boundary markers into
    # each step's intent so action_codegen.detect_and_record_gap can skip
    # CAPABILITY_GAP recording for boundary cases at the source. Without
    # this the fallback path in build_sample_code fires detect_and_record_gap
    # → 6000+ HTTP calls per batch run (root cause of bug #3). Markers are
    # only injected for boundary cases (non-boundary intents are unchanged).
    _case_template_type = case.get("template_type", "")
    _case_source = case.get("source", "")
    _case_variant_type = case.get("variant_type", "")
    _is_boundary_case = (
        _case_template_type == "boundary"
        or _case_source == "boundary_expansion"
        or _case_variant_type == "boundary"
    )

    for step_no, intent in intent_hints.items():
        if _is_boundary_case and isinstance(intent, dict):
            # Shallow-copy so the shared page-level intent_hint dict is not
            # mutated (other cases may reference the same intent object).
            intent = {
                **intent,
                "case_template_type": _case_template_type,
                "case_source": _case_source,
                "case_variant_type": _case_variant_type,
            }
        action = intent.get("action", "")

        # Check if action is supported by template (4D pre-check)
        if not is_action_supported(context, action, intent):
            gap = report_template_gap(
                project=project,
                case_name=case_name,
                missing_action=action,
                template_name=Path(template_path).name if template_path else f"{context}_template.py.tpl",
                context=context,
            )
            result.template_gaps.append(gap.to_dict())
            result.failed_stage = "template_gap"
            result.failed_step = step_no
            result.root_cause = f"Action '{action}' unsupported (template gap — see Stage 6.5)"
            return result

        # Build script (4B)
        script_result = build_script(
            intent_hint=intent,
            semantic_snapshot=semantic_snapshot,
            context=context,
            project=project,
        )
        # Persist a COMPACT summary (no full script source) — the full
        # script is regenerable from intent_hints via build_script() and is
        # NOT consumed by downstream stages. Including it ballooned the
        # report to 244MB (2026-08-09 run: 283 cases × N steps × ~150KB).
        # The compact form keeps script_length + sha1 + 200-char preview
        # for auditability. See ScriptBuildResult.to_dict(include_script=).
        result.script_results[step_no] = script_result.to_dict(include_script=False)

        if script_result.error:
            result.failed_stage = "script_build"
            result.failed_step = step_no
            result.root_cause = script_result.error
            return result

    return result


# ── Top-level Entry ────────────────────────────────────────────────────────

def handshake(
    cases: List[Dict[str, Any]],
    intent_hints: Dict[str, List[Dict[str, Any]]],
    templates: str,
    snapshot: Dict[str, Any],
    *,
    element_registry: Optional[List[Dict[str, Any]]] = None,
    handler_logic_entries: Optional[List[Dict[str, Any]]] = None,
    context: str = "page",
    project: str = "testing_coworker",
    runtime_inventory: Optional[Dict[str, Any]] = None,
) -> DnaHandshakeReport:
    """Run DNA handshake on a batch of cases (Stage 7.5 orchestrator entry).

    Per spec Phase 3 Task 8: compiles IntentHint per case/step + builds
    Python script per step + records template gaps. Outputs
    ``dna_handshake_report.json`` (via :func:`save_handshake_report`) for
    downstream consumption — dry_run_engine (Stage 9) reads pre-compiled
    scripts from this report and mock-executes them.

    Args:
        cases: List of case dicts.
        intent_hints: Intent hints grouped by page (Phase 4A). Maps page
            name → list of nested StructuredIntent dicts.
        templates: Path to the template file (for gap reporting template_name).
            Named ``templates`` per spec SubTask 8.1 to reflect that it's the
            template artifact being handshaked against.
        snapshot: Semantic snapshot dict (from Stage 6.5 ``snapshot.json``).
        element_registry: Element registry list (Phase 2A). Optional — kept
            for backward compat (no longer used for intent conversion since
            intents are already nested).
        handler_logic_entries: Handler logic entries (Phase 1C) for
            precondition analysis. Optional — when omitted, no precondition
            steps are injected.
        context: Execution context (page | form | table | modal).
        project: Project name.
        runtime_inventory: Optional runtime_dom_inventory.json dict (Stage 1.7).
            When provided, intents whose target element is runtime-invisible
            are filtered out and DNA label_match mismatches are retried with
            the runtime label correction. When None, runtime filtering is
            skipped (backward compatible — preserves pre-Task-9 behavior).

    Returns:
        DnaHandshakeReport with per-case intent_hints + script_results +
        template gap summary.
    """
    t0 = time.time()
    report = DnaHandshakeReport(total_cases=len(cases))

    # Normalize optional list args (None → []) so per-case calls can iterate
    element_registry_list = element_registry or []
    handler_logic_list = handler_logic_entries or []

    # Root-cause B fix: build a normalized page-name index ONCE per batch so
    # each case's page (e.g. "Test Suite") can match an intent_hints key that
    # differs only by whitespace/casing (e.g. "TestSuite"). Building it here
    # (not inside _compile_case_intent_hints) avoids re-deriving the index
    # for every case — the intent_hints dict is the same across the whole batch.
    normalized_index = {
        _normalize_page_name(k): k for k in intent_hints.keys()
    }

    for case in cases:
        case_result = handshake_case(
            case=case,
            intent_hints_by_page=intent_hints,
            element_registry=element_registry_list,
            semantic_snapshot=snapshot,
            handler_logic_entries=handler_logic_list,
            context=context,
            project=project,
            template_path=templates,
            normalized_index=normalized_index,
            runtime_inventory=runtime_inventory,
        )
        report.case_results.append(case_result.to_dict())

        if case_result.intent_hints:
            report.cases_with_intents += 1
        if case_result.script_results:
            report.cases_with_scripts += 1
        if case_result.failed_stage == "template_gap":
            report.rejected_by_template_gap += 1
            report.template_gaps.append({
                "case_name": case_result.case_name,
                "missing_action": case_result.root_cause,
                "failed_step": case_result.failed_step,
            })
        elif case_result.failed_stage == "script_build":
            report.rejected_by_script_build += 1
        elif case_result.failed_stage == "intent_compile":
            # Root-cause C fix: count cases that produced zero intents so the
            # aggregate report surfaces coverage gaps (previously invisible).
            report.rejected_by_intent_compile += 1

    report.duration_sec = time.time() - t0
    avg_ms = (report.duration_sec * 1000 / max(1, report.total_cases))
    logger.info(
        "DNA handshake complete: %d cases, %d with intents, %d with scripts, "
        "%d template gaps, %d script_build failures, %d intent_compile failures "
        "(%.1fs, %.2fms/case)",
        report.total_cases, report.cases_with_intents, report.cases_with_scripts,
        report.rejected_by_template_gap, report.rejected_by_script_build,
        report.rejected_by_intent_compile,
        report.duration_sec, avg_ms,
    )
    return report


def save_handshake_report(report: DnaHandshakeReport, output_path: Path) -> None:
    """Save DNA handshake report to JSON file.

    Args:
        report: DnaHandshakeReport to save.
        output_path: Path to write (parent dirs auto-created).
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    logger.info("DNA handshake report saved to %s", output_path)


def load_handshake_report(input_path: Path) -> Dict[str, Any]:
    """Load a previously-saved DNA handshake report from JSON.

    Used by dry_run_engine (Stage 9) to read pre-compiled intents + scripts.

    Args:
        input_path: Path to ``dna_handshake_report.json``.

    Returns:
        Parsed report dict (empty dict if file missing/unreadable).
    """
    if not input_path.exists():
        return {}
    try:
        return json.loads(input_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to load dna_handshake_report.json: %s", e)
        return {}
