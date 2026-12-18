"""LLM fallback eligibility classifier — Spec: llm-fallback-classifier-rule-resync.

Classifies whether a case step needs ``llm_fallback_eligible=True`` based on
the step's action text, target type, label, and intent_hint structure.

Rules (per spec, v2 — 2026-08-14):
  1. complex_verify — verify + free-text compound condition (NOT handled by
     new compound operators at_least/at_most/between/all_of/any_of).
  2. template_not_implemented — action verb has no IntentDirect template
     (e.g., drag / right-click / scroll-to / double-click).
  3. unknown_target_type — target type not in KNOWN_TARGET_TYPES (e.g., tree,
     timeline, breadcrumb, transfer, cascader).
  4. multi_target — action text matches "from ... to ..." (drag-and-drop,
     move between containers).
  5. iframe_context — intent_hint.target.context == "iframe".
  6. error_recovery — action text contains "retry" / "wait" / "recover".
  7. conditional_branch — action text contains " if " / " when " /
     "depending on" / "in case".
  8. runtime_variable_dependency — expected/value/selector contains "{...}"
     placeholder (cross-step variable reference).
  9. default_static → eligible=False (IntentDirect + DNA handle these).

Removed in v2 (was Rule 4 in v1):
  - menu_not_in_config — IntentResolver (DNA) now handles menu label drift
    via resolved_url / resolved_menu_path injection at build_sample_code.

Configuration:
  ``ENABLE_LLM_FALLBACK_AUTOTAG=1`` env var enables auto-tagging at harness
  standardize stage. Default OFF (legacy behavior: all steps eligible=False).
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_config.project_config import resolve_platform_value

logger = logging.getLogger(__name__)


# ── Rule configuration (module-level constants — editable, not hardcoded in fn) ──

# Free-text compound-condition keywords that make a verify step "complex".
# Note: at_least/at_most/between are now NATIVE operators in OperatorLiteral
# (Task 2), so a step like "Verify at least 5 rows" with assertion.operator=
# "at_least" does NOT trigger Rule 1. Rule 1 only fires for free-text compound
# conditions (e.g., "Verify the dashboard looks correct") that lack a
# structured operator.
# Source: spec Task 1 — "free-text compound verify".
COMPLEX_VERIFY_KEYWORDS: Tuple[str, ...] = (
    "looks correct",
    "looks good",
    "appears correct",
    "is valid",
    "is correct",
    "is as expected",
    "all of the following",
    "any of the following",
    "matches the pattern",
    "matches the regex",
    "satisfies the condition",
    "meets the criteria",
    "passes validation",
    "is properly formatted",
    "is well-formed",
)

# Action verbs that IntentDirect + project templates handle WITHOUT LLM.
# If the step's action verb is NOT in this set, Rule 2 fires.
# Source: intent_models.py ActionLiteral + project template scan.
# Note: "navigate" is included because IntentDirect handles it via
# nav_menu_config lookup (DNA / IntentResolver).
KNOWN_ACTION_VERBS: Tuple[str, ...] = (
    "click",
    "fill",
    "select",
    "verify",
    "navigate",
    "wait",
    "hover",
    "submit",
    "toggle",
    "upload",
    "clear",
    "scroll",
    "check",
    "uncheck",
)

# Action-text keywords indicating an error-recovery step.
ERROR_RECOVERY_KEYWORDS: Tuple[str, ...] = (
    "retry",
    "recover",
    "wait for",
    "wait until",
)

# Action-text keywords/phrases indicating a conditional branch step.
# Multi-word phrases must be space-bounded to avoid false positives
# (e.g., "if" should match "Click Save if error" but not "specification").
CONDITIONAL_KEYWORDS: Tuple[str, ...] = (
    " if ",
    " when ",
    "depending on",
    "in case",
    "otherwise",
)

# Regex for runtime variable placeholders ({var_name}).
# Used by Rule 8 to detect cross-step variable references.
RUNTIME_VAR_PATTERN = re.compile(r"\{[^}]+\}")

# Mock-value tokens ({timestamp} / {prefix}) — e.g. 'AutoTest-{timestamp}'.
# These are substituted natively by the executor's mock-value resolution;
# they do NOT reference the (non-existent) cross-step variable table, so
# Rule 8 must not treat them as runtime variable dependencies.
# Source: ontology_applier.py naming fill_value ({prefix}-{timestamp}).
MOCK_TOKEN_PATTERN = re.compile(r"\{(timestamp|prefix)\}")

# "from ... to ..." pattern for multi-target detection (Rule 4).
# Must have at least 1 word between from/to (avoid "from to" false positives).
MULTI_TARGET_PATTERN = re.compile(
    r"\bfrom\b\s+\w[^.]*?\s+\bto\b\s+\w",
    re.IGNORECASE,
)

# Canonical target types that IntentDirect + templates handle without LLM.
# When target_type is NOT in this set (and is non-empty), Rule 3 fires.
# Source: intent_models.py TargetTypeLiteral + recorded types.
KNOWN_TARGET_TYPES: Tuple[str, ...] = (
    "link",
    "button",
    "icon",
    "input",
    "dropdown",
    "checkbox",
    "tab",
    "cell",
    "menu",
    "menu_item",
    "body",
    "text",
    "switch",
    "table",
    "page",
    "dialog",
    "checkbox_group",
    "radio",
    "field",
    "element",
    "row",
    "column",
    "container",
    "card",
    "section",
    "fieldset",
    "form_field",
    "table_column",
    "modal_trigger",
    "search_input",
    "label",
    "heading",
    "pagination",
    "stepper",
)


def _env_flag(name: str, default: str = "0") -> bool:
    """Read a 0/1 env var as bool (case-insensitive)."""
    return os.environ.get(name, default).strip().lower() == "1"


def is_autotag_enabled() -> bool:
    """Check whether harness auto-tagging is enabled.

    Default OFF (legacy behavior: all steps get LlmFallbackEligible=False).
    Set ``ENABLE_LLM_FALLBACK_AUTOTAG=1`` to enable Task 2.1 classification.
    """
    return _env_flag("ENABLE_LLM_FALLBACK_AUTOTAG", "0")


def _extract_target_type(intent_hint: Dict[str, Any]) -> str:
    """Extract the canonical target type from an intent_hint dict.

    Handles both flat (``target_type``) and nested
    (``target.type`` / ``target.semantic_locator``) shapes. Returns "" when
    no type is present.
    """
    if not isinstance(intent_hint, dict):
        return ""

    flat_type = intent_hint.get("target_type")
    if isinstance(flat_type, str) and flat_type:
        return flat_type.strip().lower()

    target = intent_hint.get("target")
    if isinstance(target, dict):
        nested_type = target.get("type")
        if isinstance(nested_type, str) and nested_type:
            return nested_type.strip().lower()

    return ""


def _extract_label(intent_hint: Dict[str, Any]) -> str:
    """Extract the element label from an intent_hint dict.

    Handles both flat (``label``) and nested
    (``target.label`` / ``target.semantic_locator.label``) shapes. Returns ""
    when no label is present.
    """
    if not isinstance(intent_hint, dict):
        return ""

    flat_label = intent_hint.get("label")
    if isinstance(flat_label, str) and flat_label:
        return flat_label.strip()

    target = intent_hint.get("target")
    if isinstance(target, dict):
        nested_label = target.get("label")
        if isinstance(nested_label, str) and nested_label:
            return nested_label.strip()
        sem = target.get("semantic_locator")
        if isinstance(sem, dict):
            sem_label = sem.get("label")
            if isinstance(sem_label, str) and sem_label:
                return sem_label.strip()

    return ""


def _extract_target_context(intent_hint: Dict[str, Any]) -> str:
    """Extract the target context (e.g., "iframe") from an intent_hint dict.

    Used by Rule 5 (iframe_context) to detect cross-frame operations.
    Returns "" when no context is present.
    """
    if not isinstance(intent_hint, dict):
        return ""

    target = intent_hint.get("target")
    if isinstance(target, dict):
        ctx = target.get("context")
        if isinstance(ctx, str) and ctx:
            return ctx.strip().lower()

    # Flat form fallback
    flat_ctx = intent_hint.get("target_context")
    if isinstance(flat_ctx, str) and flat_ctx:
        return flat_ctx.strip().lower()

    return ""


def _extract_action_verb(intent_hint: Dict[str, Any], action_text: str) -> str:
    """Extract the canonical action verb from intent_hint or action text.

    Priority:
      1. intent_hint.action (if present, lowercase)
      2. First word of action_text (lowercase)
    """
    if isinstance(intent_hint, dict):
        hint_action = intent_hint.get("action")
        if isinstance(hint_action, str) and hint_action.strip():
            return hint_action.strip().lower()

    # Fallback: first word of action_text
    action_lower = (action_text or "").lower().strip()
    if not action_lower:
        return ""
    # Take first word (strip non-alpha)
    first_word = re.split(r"\s+", action_lower)[0]
    return re.sub(r"[^a-z_]", "", first_word)


def _extract_assertion_values(intent_hint: Dict[str, Any]) -> str:
    """Extract all assertion-related string values that may contain {var}.

    Used by Rule 8 to detect runtime variable dependencies.
    Concatenates expected/value/selector/text fields into one string for
    regex matching.
    """
    if not isinstance(intent_hint, dict):
        return ""

    parts: List[str] = []

    # Nested assertion block
    assertion = intent_hint.get("assertion")
    if isinstance(assertion, dict):
        for key in ("expected", "value", "actual", "selector", "text"):
            val = assertion.get(key)
            if isinstance(val, str):
                parts.append(val)
            elif val is not None:
                parts.append(str(val))

    # Nested target.value
    target = intent_hint.get("target")
    if isinstance(target, dict):
        val = target.get("value")
        if isinstance(val, str):
            parts.append(val)
        elif val is not None:
            parts.append(str(val))

    # Flat form fallbacks
    for key in ("expected", "value", "selector"):
        val = intent_hint.get(key)
        if isinstance(val, str):
            parts.append(val)

    # semantic_locator.text
    target = intent_hint.get("target")
    if isinstance(target, dict):
        sem = target.get("semantic_locator")
        if isinstance(sem, dict):
            sem_text = sem.get("text")
            if isinstance(sem_text, str):
                parts.append(sem_text)

    return " ".join(parts)


def _has_structured_operator(intent_hint: Dict[str, Any]) -> bool:
    """Check if the intent_hint has a structured assertion operator.

    Used by Rule 1 to distinguish structured compound operators
    (at_least/at_most/between/all_of/any_of — handled by verify_runtime)
    from free-text compound conditions (e.g., "looks correct" — needs LLM).

    Returns True if assertion.operator is one of the new compound operators
    OR a simple operator (equals/contains/etc.).
    """
    if not isinstance(intent_hint, dict):
        return False

    assertion = intent_hint.get("assertion")
    if not isinstance(assertion, dict):
        return False

    op = assertion.get("operator")
    if not isinstance(op, str) or not op.strip():
        return False

    # Any non-empty operator means the assertion is structured (Task 2 adds
    # at_least/at_most/between/all_of/any_of to OperatorLiteral).
    return True


def classify_llm_fallback_eligible(
    step_action: str,
    target_type: str,
    label: str,
    intent_hint: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """Classify whether a step needs LLM fallback eligibility.

    Pure function — no side effects, no logging. Returns a (eligible, reason)
    tuple. Caller is responsible for logging with case_id/step_no context.

    Args:
        step_action: The step's action text (e.g., "Click 'Save' button").
        target_type: Lowercased target type (e.g., "button", "menu"). "" if
            the intent_hint has no target type.
        label: The element label (e.g., "Save", "Test Suite"). "" if the
            intent_hint has no label.
        intent_hint: Optional full intent_hint dict. Required for Rule 5
            (iframe_context) and Rule 8 (runtime_variable_dependency) and
            Rule 1 operator check. When None, those rules are skipped.

    Returns:
        Tuple of (eligible: bool, reason: str). Reason is one of:
          - ``complex_verify`` — free-text compound verify (no structured op)
          - ``template_not_implemented`` — action verb not in KNOWN_ACTION_VERBS
          - ``unknown_target_type`` — target type not in KNOWN_TARGET_TYPES
          - ``multi_target`` — action matches "from ... to ..." pattern
          - ``iframe_context`` — intent_hint.target.context == "iframe"
          - ``error_recovery`` — action text contains recovery keyword
          - ``conditional_branch`` — action text contains conditional keyword
          - ``runtime_variable_dependency`` — expected/value contains {var}
          - ``default_static`` — regular step, no LLM fallback needed
    """
    action_lower = (step_action or "").lower()
    target_lower = (target_type or "").strip().lower()
    label_stripped = (label or "").strip()

    # Extract action verb for Rule 2
    action_verb = _extract_action_verb(intent_hint or {}, step_action)

    # Rule 1: Complex verify (free-text compound condition, no structured op)
    # Only fires for verify steps WITHOUT a structured operator. If the
    # intent_hint has assertion.operator (e.g., "at_least"), verify_runtime
    # handles it natively — no LLM needed.
    has_structured_op = _has_structured_operator(intent_hint) if intent_hint else False
    if "verify" in action_lower and not has_structured_op:
        if any(kw in action_lower for kw in COMPLEX_VERIFY_KEYWORDS):
            return True, "complex_verify"

    # Rule 2: Action verb not implemented in IntentDirect templates
    # Why: drag / right-click / scroll-to / double-click have no template.
    if action_verb and action_verb not in KNOWN_ACTION_VERBS:
        return True, "template_not_implemented"

    # Rule 3: Unknown target type (recorded new component without canonical mapping)
    if target_lower and target_lower not in KNOWN_TARGET_TYPES:
        return True, "unknown_target_type"

    # Rule 4: Multi-target (drag-and-drop, move between containers)
    # Why: IntentHint schema only supports single target; multi-target
    # needs LLM to generate a script with two locators.
    if MULTI_TARGET_PATTERN.search(action_lower):
        return True, "multi_target"

    # Rule 5: iframe context (target.context == "iframe")
    # Why: project templates don't inject frame_locator(); LLM can generate
    # iframe-aware scripts.
    if intent_hint:
        ctx = _extract_target_context(intent_hint)
        if ctx == "iframe":
            return True, "iframe_context"

    # Rule 6: Error recovery (retry / recover / wait for / wait until)
    if any(kw in action_lower for kw in ERROR_RECOVERY_KEYWORDS):
        return True, "error_recovery"

    # Rule 7: Conditional branch (if / when / depending on / in case / otherwise)
    # Why: IntentDirect generates linear scripts; conditional branches need
    # LLM to generate if/else logic.
    if any(kw in action_lower for kw in CONDITIONAL_KEYWORDS):
        return True, "conditional_branch"

    # Rule 8: Runtime variable dependency (expected/value contains {var})
    # Why: cross-step variable references need LLM to resolve at runtime.
    # Mock tokens ({timestamp}/{prefix}) are stripped first — they are
    # executor-native substitutions, not cross-step variable references.
    if intent_hint:
        values_str = _extract_assertion_values(intent_hint)
        values_str = MOCK_TOKEN_PATTERN.sub("", values_str)
        if RUNTIME_VAR_PATTERN.search(values_str):
            return True, "runtime_variable_dependency"

    # Rule 9: Default — regular step, IntentDirect + DNA handle it
    return False, "default_static"


def _case_is_app(case: Dict[str, Any]) -> bool:
    """True when the case targets the mobile app (Appium execution channel).

    adapt-appium-to-harness Task 7 (design doc 决策 8 / G10) — delegates to
    ``case_importer.is_app_case`` (single source of truth for the case-level
    platform judgment; deferred import so this classifier stays importable
    without the DB-heavy _90_pipeline package, same pattern as
    batch_standardizer). If that import is unavailable the two-channel
    judgment is inlined as a defensive fallback — resolved through
    ``resolve_platform_value`` (unified platform alias contract): explicit
    "web" short-circuits False; "app"/"android"/"mobile"/"ios" → True;
    empty/unknown falls through to the ``app://`` start_url fallback
    (same semantics as case_importer.is_app_case).
    """
    try:
        from semantic_harness._90_pipeline.case_importer import is_app_case
        return bool(is_app_case(case))
    except Exception:  # noqa: BLE001 — defensive: never crash classification
        resolved = resolve_platform_value((case or {}).get("platform"))
        if resolved in ("app", "ios"):
            return True
        if resolved == "web":
            return False
        return str((case or {}).get("start_url") or "").strip().lower().startswith("app://")


def classify_case_steps(
    case: Dict[str, Any],
    case_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Classify all steps in a case and return IntentHintEntry-like dicts.

    For each step with an intent_hint, this function:
      1. Extracts target_type + label from the intent_hint.
      2. Calls :func:`classify_llm_fallback_eligible` to get (eligible, reason).
      3. Builds an IntentHintEntry-shaped dict (PascalCase keys).
      4. Emits a ``[HarnessAutoTag]`` log line per step.

    App-case short-circuit (adapt-appium-to-harness Task 7, design doc
    决策 8): when the case is an app case (:func:`_case_is_app`), every step
    is classified ``(False, "mobile_appium_executor")`` WITHOUT running the
    Web 9 rules. The 9 rules assume the Playwright IntentDirect template
    chain (KNOWN_ACTION_VERBS / KNOWN_TARGET_TYPES / iframe context), which
    would misjudge mobile steps (e.g. deep_link / scroll_to_element read as
    template_not_implemented). App execution failures self-heal through the
    execution-side appium chain (engine_self_healing_appium + llm_locator),
    NOT the Web LLM fallback — so marking app steps Web-eligible would be a
    lie. The entry shape (envelope keys) is unchanged.

    Args:
        case: Case dict with ``steps`` list. Each step should have an
            ``intent_hint`` dict and ``action`` text.
        case_id: Optional TestCaseEntity.Id for logging.

    Returns:
        List of IntentHintEntry-shaped dicts.
    """
    case_id_str = str(case_id) if case_id is not None else "?"
    entries: List[Dict[str, Any]] = []

    steps = case.get("steps") or []
    if not isinstance(steps, list):
        return entries

    if _case_is_app(case):
        for step in steps:
            if not isinstance(step, dict):
                continue
            intent_hint = step.get("intent_hint")
            if not intent_hint or not isinstance(intent_hint, dict):
                continue
            action_text = step.get("action", "")
            entries.append({
                "StepNo": step.get("step_no", 0),
                "Action": _extract_action_verb(intent_hint, action_text),
                "Target": intent_hint,
                "LlmFallbackEligible": False,
                "Source": "harness_standardize",
                "LlmFallbackReason": "mobile_appium_executor",
            })
            logger.info(
                "[HarnessAutoTag] case_id=%s step=%s llm_fallback_eligible=False "
                "(reason: mobile_appium_executor)",
                case_id_str,
                step.get("step_no", 0),
            )
        return entries

    for step in steps:
        if not isinstance(step, dict):
            continue
        intent_hint = step.get("intent_hint")
        if not intent_hint or not isinstance(intent_hint, dict):
            continue

        step_no = step.get("step_no", 0)
        action_text = step.get("action", "")

        target_type = _extract_target_type(intent_hint)
        label = _extract_label(intent_hint)

        eligible, reason = classify_llm_fallback_eligible(
            action_text, target_type, label, intent_hint=intent_hint
        )

        action_verb = _extract_action_verb(intent_hint, action_text)

        entries.append({
            "StepNo": step_no,
            "Action": action_verb,
            "Target": intent_hint,
            "LlmFallbackEligible": eligible,
            "Source": "harness_standardize",
            "LlmFallbackReason": reason,
        })

        logger.info(
            "[HarnessAutoTag] case_id=%s step=%s llm_fallback_eligible=%s "
            "(reason: %s)",
            case_id_str,
            step_no,
            eligible,
            reason,
        )

    return entries


def aggregate_case_level_eligible(entries: List[Dict[str, Any]]) -> bool:
    """Aggregate per-step eligible flags into a case-level flag.

    Per spec "标记同步规则": case-level LlmFallbackEligible = ANY step
    eligible=True. Used by IntentHintBLL.UpdateIntentHintsAsync to set
    TestCaseEntity.LlmFallbackEligible (the case-level UI filter).
    """
    if not entries:
        return False
    return any(bool(e.get("LlmFallbackEligible")) for e in entries)


__all__ = [
    "COMPLEX_VERIFY_KEYWORDS",
    "CONDITIONAL_KEYWORDS",
    "ERROR_RECOVERY_KEYWORDS",
    "KNOWN_ACTION_VERBS",
    "KNOWN_TARGET_TYPES",
    "MULTI_TARGET_PATTERN",
    "RUNTIME_VAR_PATTERN",
    "aggregate_case_level_eligible",
    "classify_case_steps",
    "classify_llm_fallback_eligible",
    "is_autotag_enabled",
]
