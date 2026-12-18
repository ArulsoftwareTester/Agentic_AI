"""LLM fallback prompt standardizer.

Spec: llm-fallback-classifier-rule-resync (Task 6 — prompt standardization)

For each step with ``intent_hint.llm_fallback_eligible=True``, this module
re-writes the step's ``action`` text into a standardized format that is
easier for the runtime LLM to parse and execute.

Why standardization matters:
    The 8 LLM fallback scenarios are synthesized by
    ``scenario_coverage_generator`` with placeholder text (e.g., "Verify
    the dashboard looks correct after loading"). At runtime, the LLM
    receives this text and must generate a Playwright script. Vague
    prompts lead to:
      - LLM hallucinating selectors (e.g., guessing `dashboard` class)
      - LLM omitting required parameters (e.g., drag direction/distance)
      - LLM misinterpreting intent (e.g., "looks correct" → screenshot
        comparison instead of DOM assertion)

    Standardization wraps the placeholder text into a structured format
    with explicit fields: [target], [condition], [expected],
    [selector], [source_step], etc. The LLM extracts these fields and
    generates a more reliable script.

Design:
    - **Pure function** (no side effects) — receives (action_text,
      intent_hint, reason) and returns (standardized_action, change_record).
    - **Non-destructive** — original action is preserved in
      ``change_record.original_action``; the standardized version replaces
      ``step.action`` in ``generated_cases_v2.json``.
    - **Traceable** — each change record has ``reason``, ``original_action``,
      ``standardized_action``, and ``fields`` (extracted from intent_hint).

8 standardization templates (one per LLM fallback reason):
    1. complex_verify              — "Verify [target] meets: [condition]. Expected: [expected]."
    2. template_not_implemented    — "Drag [source] to [target]. Direction: [dir]. Distance: [N]px."
    3. unknown_target_type         — "Click [label] (type=[type]) in [container]."
    4. multi_target                — "Move [item] from [source] to [target]."
    5. iframe_context              — "In iframe [iframe], click [button]."
    6. error_recovery              — "Wait for [condition]. Then [action]. Retry [N]x."
    7. conditional_branch          — "If [condition], then [action]. Otherwise, [alt]."
    8. runtime_variable_dependency  — "Verify [target] equals {var} (from step [src])."

Integration point:
    ``case_semantic_auditor.audit_case`` calls this module for each step
    with ``llm_fallback_eligible=True``. The standardized action replaces
    the original in the case dict. Change records are collected and
    written to ``llm_fallback_prompt_changes.json`` for UI display.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Change Record ──────────────────────────────────────────────────────────

@dataclass
class PromptChangeRecord:
    """A single prompt standardization change.

    Records the before/after of a step's action text after
    standardization. Collected by case_semantic_auditor and written to
    ``llm_fallback_prompt_changes.json`` for UI display.
    """
    case_name: str
    step_no: int
    reason: str                          # complex_verify | template_not_implemented | ...
    original_action: str
    standardized_action: str
    changed: bool                        # False if original already standard
    fields: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Field extractors (from intent_hint) ────────────────────────────────────

def _extract_label(intent_hint: Dict[str, Any]) -> str:
    """Extract target label from intent_hint."""
    target = intent_hint.get("target") or {}
    if isinstance(target, dict):
        return target.get("label") or target.get("text") or ""
    return ""


def _extract_target_type(intent_hint: Dict[str, Any]) -> str:
    """Extract target type from intent_hint."""
    target = intent_hint.get("target") or {}
    if isinstance(target, dict):
        return target.get("type") or ""
    return ""


def _extract_context(intent_hint: Dict[str, Any]) -> str:
    """Extract target context (page/modal/table/form/iframe) from intent_hint."""
    target = intent_hint.get("target") or {}
    if isinstance(target, dict):
        return target.get("context") or ""
    return ""


def _extract_action_verb(intent_hint: Dict[str, Any], action_text: str) -> str:
    """Extract action verb from intent_hint or action text."""
    verb = (intent_hint.get("action") or "").strip().lower()
    if verb:
        return verb
    # Fallback: first word of action text
    return (action_text.split()[0] if action_text else "").lower()


def _extract_assertion(intent_hint: Dict[str, Any]) -> Dict[str, Any]:
    """Extract assertion block from intent_hint."""
    return intent_hint.get("assertion") or {}


def _extract_expected_value(assertion: Dict[str, Any]) -> str:
    """Extract expected value from assertion."""
    return str(assertion.get("expected") or assertion.get("value") or "")


# ── 8 Standardization templates ────────────────────────────────────────────
# Each template function:
#   - Receives (action_text, intent_hint, fields)
#   - Returns standardized action string
#   - Updates fields dict with extracted values (for change record)


def _standardize_complex_verify(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 1: complex_verify → structured verify prompt.

    Template: "Verify [target] meets: [condition]. Expected: [expected]."
    """
    target = _extract_label(intent_hint) or "the page"
    assertion = _extract_assertion(intent_hint)
    expected = _extract_expected_value(assertion)

    # Extract condition from action text (after "verify")
    condition = action_text
    for prefix in ("verify ", "verify that ", "verify the "):
        if condition.lower().startswith(prefix):
            condition = condition[len(prefix):]
            break
    condition = condition.strip().rstrip(".")

    fields["target"] = target
    fields["condition"] = condition
    fields["expected"] = expected

    parts = [f"Verify [{target}] meets: [{condition}]."]
    if expected:
        parts.append(f"Expected: [{expected}].")
    parts.append("Read actual value from DOM.")
    return " ".join(parts)


def _standardize_template_not_implemented(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 2: template_not_implemented (drag/scroll/etc.) → structured action prompt.

    Template: "[Verb] [source] to [target]. Direction: [dir]. Distance: [N]px."
    """
    verb = _extract_action_verb(intent_hint, action_text)
    target_label = _extract_label(intent_hint) or "element"
    target_type = _extract_target_type(intent_hint)

    fields["verb"] = verb
    fields["source"] = target_label
    fields["target_type"] = target_type

    # Extract position/direction from action text if present
    import re
    pos_match = re.search(r"position\s+(\d+)", action_text, re.IGNORECASE)
    target_pos = pos_match.group(1) if pos_match else "target"
    fields["target_position"] = target_pos

    return (
        f"[{verb.capitalize()}] [{target_label}] ({target_type}) to "
        f"[position {target_pos}]. "
        f"Direction: [auto-detect]. Distance: [auto-detect]px."
    )


def _standardize_unknown_target_type(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 3: unknown_target_type → structured click prompt.

    Template: "Click [label] (type=[type]) in [container]."
    """
    verb = _extract_action_verb(intent_hint, action_text)
    label = _extract_label(intent_hint) or "element"
    target_type = _extract_target_type(intent_hint) or "unknown"
    context = _extract_context(intent_hint) or "page"

    fields["verb"] = verb
    fields["label"] = label
    fields["target_type"] = target_type
    fields["container"] = context

    return (
        f"[{verb.capitalize()}] [{label}] (type=[{target_type}]) "
        f"in container [{context}]. "
        f"Target selector: [auto-detect from DOM]."
    )


def _standardize_multi_target(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 4: multi_target → structured move prompt.

    Template: "Move [item] from [source] to [target]."
    """
    import re
    label = _extract_label(intent_hint) or "item"

    # Extract "from X to Y" pattern
    match = re.search(r"from\s+(.+?)\s+to\s+(.+)", action_text, re.IGNORECASE)
    if match:
        source = match.group(1).strip()
        target = match.group(2).strip()
    else:
        source = "source container"
        target = "target container"

    fields["item"] = label
    fields["source"] = source
    fields["target"] = target

    return (
        f"[Move] [{label}] from [{source}] to [{target}]. "
        f"Source selector: [auto-detect]. Target selector: [auto-detect]."
    )


def _standardize_iframe_context(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 5: iframe_context → structured iframe action prompt.

    Template: "In iframe [iframe], [verb] [button]."
    """
    verb = _extract_action_verb(intent_hint, action_text)
    label = _extract_label(intent_hint) or "element"

    fields["verb"] = verb
    fields["button"] = label
    fields["iframe"] = "embedded iframe"

    return (
        f"In iframe [auto-detect selector], "
        f"[{verb}] [{label}] button. "
        f"Iframe selector: [auto-detect]. Button selector: [auto-detect]."
    )


def _standardize_error_recovery(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 6: error_recovery → structured retry prompt.

    Template: "Wait for [condition]. Then [action]. Retry [N]x with [delay]s delay."
    """
    verb = _extract_action_verb(intent_hint, action_text)
    label = _extract_label(intent_hint) or "element"

    # Extract condition from action text
    import re
    cond_match = re.search(r"if\s+(.+)", action_text, re.IGNORECASE)
    condition = cond_match.group(1).strip() if cond_match else "popup appears"

    fields["verb"] = verb
    fields["target"] = label
    fields["condition"] = condition
    fields["max_retries"] = 3
    fields["delay"] = 1

    return (
        f"Wait for [{condition}] (timeout: [10]s). "
        f"Then [{verb}] [{label}]. "
        f"If failed, retry up to [3] times with [1]s delay between retries."
    )


def _standardize_conditional_branch(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 7: conditional_branch → structured if/else prompt.

    Template: "If [condition], then [action]. Otherwise, [alternative]."
    """
    verb = _extract_action_verb(intent_hint, action_text)
    label = _extract_label(intent_hint) or "element"

    # Extract condition from action text
    import re
    cond_match = re.search(r"if\s+(.+)", action_text, re.IGNORECASE)
    condition = cond_match.group(1).strip().rstrip(".") if cond_match else "condition is true"

    fields["verb"] = verb
    fields["target"] = label
    fields["condition"] = condition

    return (
        f"If [{condition}], then [{verb}] [{label}]. "
        f"Otherwise, [skip this step]. "
        f"Condition selector: [auto-detect from DOM]."
    )


def _standardize_runtime_variable_dependency(
    action_text: str, intent_hint: Dict[str, Any], fields: Dict[str, Any]
) -> str:
    """Rule 8: runtime_variable_dependency → structured variable verify prompt.

    Template: "Verify [target] equals {var} (from step [src]). Expected: {var}."
    """
    import re
    label = _extract_label(intent_hint) or "target"
    assertion = _extract_assertion(intent_hint)
    expected = _extract_expected_value(assertion)

    # Guard: only standardize when the expected value carries a real {var}
    # placeholder. Without it there is no cross-step variable to reference
    # (no in/out user variable table exists) — emitting 'equals {}' /
    # 'Expected: []' would reference an undefined variable and corrupt the
    # step semantics. Keep the original action text instead.
    var_match = re.search(r"\{([^}]+)\}", expected)
    if not expected or not var_match:
        fields["skipped"] = (
            "no {var} placeholder in expected value — original action kept"
        )
        return action_text
    var_name = var_match.group(1)

    # Try to extract step number from variable name (e.g., "previous_step.output")
    src_step = "previous"
    step_match = re.search(r"step[_\s]*(\d+)", var_name, re.IGNORECASE)
    if step_match:
        src_step = f"step {step_match.group(1)}"
    elif "previous" in var_name.lower():
        src_step = "previous step"

    fields["target"] = label
    fields["variable"] = var_name
    fields["source_step"] = src_step
    fields["expected"] = expected

    return (
        f"[Verify] [{label}] equals {{{var_name}}} "
        f"(variable from [{src_step}]). "
        f"Expected: [{expected}]. Variable source: [runtime resolution]."
    )


# ── Template registry ──────────────────────────────────────────────────────

# Maps reason → standardization function
_STANDARDIZERS = {
    "complex_verify": _standardize_complex_verify,
    "template_not_implemented": _standardize_template_not_implemented,
    "unknown_target_type": _standardize_unknown_target_type,
    "multi_target": _standardize_multi_target,
    "iframe_context": _standardize_iframe_context,
    "error_recovery": _standardize_error_recovery,
    "conditional_branch": _standardize_conditional_branch,
    "runtime_variable_dependency": _standardize_runtime_variable_dependency,
}


# ── Public API ─────────────────────────────────────────────────────────────

def standardize_step_prompt(
    action_text: str,
    intent_hint: Dict[str, Any],
    reason: str,
    case_name: str = "",
    step_no: int = 0,
) -> Tuple[str, PromptChangeRecord]:
    """Standardize a single step's action text for LLM fallback.

    Args:
        action_text: Original step action text (e.g., "Verify the
            dashboard looks correct after loading").
        intent_hint: Step's intent_hint dict (contains target, assertion,
            etc.).
        reason: LLM fallback reason (one of 8 reasons from
            classify_llm_fallback_eligible).
        case_name: Case name (for change record traceability).
        step_no: Step number (for change record traceability).

    Returns:
        Tuple of (standardized_action, change_record). If the reason
        is not in the 8 known reasons, returns the original action
        unchanged with ``changed=False``.

    Raises:
        Never raises — on error, returns original action with
        ``changed=False`` and an error message in ``fields``.
    """
    standardizer = _STANDARDIZERS.get(reason)

    if standardizer is None:
        # Unknown reason — return original unchanged
        record = PromptChangeRecord(
            case_name=case_name,
            step_no=step_no,
            reason=reason,
            original_action=action_text,
            standardized_action=action_text,
            changed=False,
            fields={"error": f"no standardizer for reason '{reason}'"},
        )
        return action_text, record

    fields: Dict[str, Any] = {}

    try:
        standardized = standardizer(action_text, intent_hint or {}, fields)
        changed = standardized != action_text
    except Exception as exc:
        logger.warning(
            "[PromptStandardizer] failed: case=%s step=%s reason=%s error=%s",
            case_name, step_no, reason, exc,
        )
        standardized = action_text
        changed = False
        fields["error"] = str(exc)

    record = PromptChangeRecord(
        case_name=case_name,
        step_no=step_no,
        reason=reason,
        original_action=action_text,
        standardized_action=standardized,
        changed=changed,
        fields=fields,
    )

    if changed:
        logger.info(
            "[PromptStandardizer] case=%s step=%s reason=%s changed=True\n"
            "  original:  %s\n"
            "  standardized: %s",
            case_name, step_no, reason,
            action_text[:80], standardized[:80],
        )

    return standardized, record


def standardize_case_steps(
    case: Dict[str, Any],
) -> Tuple[Dict[str, Any], list]:
    """Standardize all LLM fallback steps in a case.

    Iterates over case.steps. For each step with
    ``intent_hint.llm_fallback_eligible=True``, calls
    :func:`standardize_step_prompt` and replaces the step's ``action``
    with the standardized version.

    Args:
        case: Case dict (mutated in-place — steps' action text is
            replaced). Must have ``case_name`` and ``steps``.

    Returns:
        Tuple of (case, change_records). The case is the same dict
        (mutated). ``change_records`` is a list of
        :class:`PromptChangeRecord` for all changed steps.
    """
    case_name = case.get("case_name", "<unknown>")
    change_records: list = []

    steps = case.get("steps") or []
    if not isinstance(steps, list):
        return case, change_records

    for step in steps:
        if not isinstance(step, dict):
            continue

        intent_hint = step.get("intent_hint")
        if not intent_hint or not isinstance(intent_hint, dict):
            continue

        # ── Determine llm_fallback_eligible ──────────────────────────────
        # Priority:
        #   1. step.intent_hint.llm_fallback_eligible (set by
        #      scenario_coverage_generator for CoverageCheck cases)
        #   2. Real-time classification via classify_llm_fallback_eligible
        #      (for regular cases where the field is NOT set yet — it's
        #      only set at Stage 7 import_postprocess by classify_case_steps,
        #      which runs AFTER this audit stage. So we must classify here
        #      to avoid a timing bug where standardizer misses regular
        #      cases' LLM fallback steps.)
        # Spec: llm-fallback-classifier-rule-resync (Task 6 — timing fix)
        is_eligible = bool(intent_hint.get("llm_fallback_eligible", False))
        reason = intent_hint.get("llm_fallback_reason") or ""

        if not is_eligible:
            # Field not set — classify in real-time
            try:
                from semantic_harness._75_import.llm_fallback_classifier import (
                    classify_llm_fallback_eligible,
                    _extract_target_type as _cls_target_type,
                    _extract_label as _cls_label,
                )
                _action_text = step.get("action", "")
                _target_type = _cls_target_type(intent_hint)
                _label = _cls_label(intent_hint)
                is_eligible, reason = classify_llm_fallback_eligible(
                    _action_text, _target_type, _label, intent_hint=intent_hint
                )
                # Write back to intent_hint so downstream stages
                # (case_importer, runtime) see the classified flag.
                if is_eligible:
                    intent_hint["llm_fallback_eligible"] = True
                    intent_hint["llm_fallback_reason"] = reason
            except ImportError:
                # classifier not available — can't classify, skip step
                continue
            except Exception:
                # classification failed — skip step (non-blocking)
                continue

        if not is_eligible:
            # Not an LLM fallback step — skip standardization
            continue

        if not reason:
            # Fallback: infer from action text (best-effort)
            reason = _infer_reason_from_action(step.get("action", ""))

        step_no = step.get("step_no", 0)
        original_action = step.get("action", "")

        standardized, record = standardize_step_prompt(
            action_text=original_action,
            intent_hint=intent_hint,
            reason=reason,
            case_name=case_name,
            step_no=step_no,
        )

        if record.changed:
            step["action"] = standardized
            # Also store the standardized prompt in intent_hint for
            # the C# IntentHintLoader to pick up at runtime.
            intent_hint["standardized_prompt"] = standardized

        change_records.append(record)

    return case, change_records


def _infer_reason_from_action(action_text: str) -> str:
    """Best-effort reason inference when llm_fallback_reason is missing.

    This is a fallback for cases where classify_llm_fallback_eligible
    was not run (e.g., manually authored cases with
    llm_fallback_eligible=True but no reason field).

    Priority order (most specific → least specific):
      1. runtime_variable_dependency ({var} in action)
      2. multi_target ("from X to Y" pattern)
      3. iframe_context (iframe keyword)
      4. error_recovery (retry/wait keyword)
      5. conditional_branch (if/when keyword)
      6. complex_verify (verify + vague keyword)
      7. template_not_implemented (drag/etc. — default fallback)
    """
    action_lower = action_text.lower()

    # Check most specific patterns first (before generic verify/drag)
    if "{" in action_lower and "}" in action_lower:
        return "runtime_variable_dependency"
    if "from" in action_lower and " to " in action_lower:
        return "multi_target"
    if "iframe" in action_lower:
        return "iframe_context"
    if "retry" in action_lower or "wait for" in action_lower or "wait until" in action_lower:
        return "error_recovery"
    if action_lower.startswith("if ") or " if " in action_lower or "when " in action_lower:
        return "conditional_branch"
    if "verify" in action_lower and any(
        kw in action_lower for kw in ("correct", "looks", "matches", "shows")
    ):
        return "complex_verify"
    if "drag" in action_lower:
        return "template_not_implemented"
    # Default fallback
    return "template_not_implemented"


__all__ = [
    "PromptChangeRecord",
    "standardize_step_prompt",
    "standardize_case_steps",
]
