"""Unit tests for llm_fallback_prompt_standardizer.

Spec: llm-fallback-classifier-rule-resync (Task 6 — prompt standardization)

Tests cover:
  1. All 8 LLM fallback reasons produce standardized prompts
  2. Original action is preserved in change record
  3. Fields are extracted correctly from intent_hint
  4. Unknown reason returns original unchanged (no crash)
  5. standardize_case_steps iterates all eligible steps
  6. Non-eligible steps are skipped (no change)
  7. _infer_reason_from_action covers common patterns
"""
import sys
from pathlib import Path

# Add scripts dir to path for imports
_scripts_dir = Path(__file__).parent.parent.parent / "scripts"
if str(_scripts_dir) not in sys.path:
    sys.path.insert(0, str(_scripts_dir))

import pytest

from semantic_harness._99_audit.llm_fallback_prompt_standardizer import (
    PromptChangeRecord,
    standardize_step_prompt,
    standardize_case_steps,
    _infer_reason_from_action,
)


# ── Test 1-8: Each reason produces a standardized prompt ───────────────────

def test_complex_verify_standardization():
    """Rule 1: complex_verify → structured verify prompt."""
    action = "Verify the dashboard looks correct after loading"
    intent_hint = {
        "action": "verify",
        "target": {"type": "page", "label": "dashboard"},
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "complex_verify",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "complex_verify", "TestCase-1", 1
    )

    assert record.changed is True
    assert record.reason == "complex_verify"
    assert record.original_action == action
    assert "Verify [dashboard]" in standardized
    assert "meets:" in standardized
    assert "Expected:" in standardized or "Read actual" in standardized
    assert record.fields.get("target") == "dashboard"


def test_template_not_implemented_standardization():
    """Rule 2: template_not_implemented (drag) → structured drag prompt."""
    action = "Drag the row to position 5"
    intent_hint = {
        "action": "drag",
        "target": {"type": "row", "label": "data row"},
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "template_not_implemented",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "template_not_implemented", "TestCase-2", 1
    )

    assert record.changed is True
    assert "[Drag]" in standardized
    assert "Direction:" in standardized
    assert "Distance:" in standardized
    assert record.fields.get("verb") == "drag"
    assert record.fields.get("source") == "data row"


def test_unknown_target_type_standardization():
    """Rule 3: unknown_target_type → structured click prompt."""
    action = "Click node in the organization tree"
    intent_hint = {
        "action": "click",
        "target": {"type": "tree", "label": "organization tree"},
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "unknown_target_type",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "unknown_target_type", "TestCase-3", 1
    )

    assert record.changed is True
    assert "[Click]" in standardized
    assert "type=[tree]" in standardized
    assert "container" in standardized
    assert record.fields.get("label") == "organization tree"
    assert record.fields.get("target_type") == "tree"


def test_multi_target_standardization():
    """Rule 4: multi_target → structured move prompt."""
    action = "Drag item from list A to list B"
    intent_hint = {
        "action": "drag",
        "target": {"type": "row", "label": "list item"},
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "multi_target",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "multi_target", "TestCase-4", 1
    )

    assert record.changed is True
    assert "[Move]" in standardized
    assert "from" in standardized
    assert "to" in standardized
    assert record.fields.get("source") == "list A"
    assert record.fields.get("target") == "list B"


def test_iframe_context_standardization():
    """Rule 5: iframe_context → structured iframe prompt."""
    action = "Click Save button inside the embedded iframe"
    intent_hint = {
        "action": "click",
        "target": {
            "type": "button",
            "label": "Save",
            "context": "iframe",
        },
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "iframe_context",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "iframe_context", "TestCase-5", 1
    )

    assert record.changed is True
    assert "iframe" in standardized.lower()
    assert "[click]" in standardized.lower()
    assert record.fields.get("button") == "Save"


def test_error_recovery_standardization():
    """Rule 6: error_recovery → structured retry prompt."""
    action = "Retry clicking the button if popup appears"
    intent_hint = {
        "action": "click",
        "target": {"type": "button", "label": "Submit"},
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "error_recovery",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "error_recovery", "TestCase-6", 1
    )

    assert record.changed is True
    assert "Wait for" in standardized
    assert "retry" in standardized.lower()
    assert record.fields.get("max_retries") == 3


def test_conditional_branch_standardization():
    """Rule 7: conditional_branch → structured if/else prompt."""
    action = "Click Save if error dialog appears"
    intent_hint = {
        "action": "click",
        "target": {"type": "button", "label": "Save"},
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "conditional_branch",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "conditional_branch", "TestCase-7", 1
    )

    assert record.changed is True
    assert "If [" in standardized
    assert "then" in standardized.lower()
    assert "Otherwise" in standardized


def test_runtime_variable_dependency_standardization():
    """Rule 8: runtime_variable_dependency → structured variable verify prompt."""
    action = "Verify the cell value matches {previous_step.output}"
    intent_hint = {
        "action": "verify",
        "target": {"type": "cell", "label": "result cell"},
        "assertion": {
            "type": "text",
            "operator": "equals",
            "expected": "{previous_step.output}",
        },
        "llm_fallback_eligible": True,
        "llm_fallback_reason": "runtime_variable_dependency",
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "runtime_variable_dependency", "TestCase-8", 1
    )

    assert record.changed is True
    assert "[Verify]" in standardized
    assert "{previous_step.output}" in standardized
    assert "variable from" in standardized.lower()


def test_rule8_no_expected_keeps_original():
    """Rule 8 guard: no assertion/expected → original action kept.

    Without a real {var} there is no cross-step variable to reference (no
    in/out user variable table exists) — emitting 'equals {}' / 'Expected: []'
    would reference an undefined variable and corrupt the step semantics.
    """
    action = "Verify Deal created, visible in the pipeline for entity 'AutoTest-{timestamp}'"
    intent_hint = {"action": "verify", "target": {"type": "cell"}}

    standardized, record = standardize_step_prompt(
        action, intent_hint, "runtime_variable_dependency", "TestCase-8b", 3
    )

    assert record.changed is False
    assert standardized == action
    assert "{}" not in standardized
    assert "skipped" in record.fields


def test_rule8_literal_expected_keeps_original():
    """Rule 8 guard: literal expected (no {var} placeholder) → original kept."""
    action = "Verify the cell value equals 5"
    intent_hint = {
        "action": "verify",
        "target": {"type": "cell", "label": "count cell"},
        "assertion": {"type": "numeric", "operator": "equals", "expected": "5"},
    }

    standardized, record = standardize_step_prompt(
        action, intent_hint, "runtime_variable_dependency", "TestCase-8c", 4
    )

    assert record.changed is False
    assert standardized == action
    assert "skipped" in record.fields


# ── Test 9: Unknown reason returns original unchanged ──────────────────────

def test_unknown_reason_returns_original_unchanged():
    """Unknown reason (not in 8 rules) → return original, changed=False."""
    action = "Do something unusual"
    intent_hint = {"action": "unknown", "llm_fallback_eligible": True}

    standardized, record = standardize_step_prompt(
        action, intent_hint, "unknown_reason_xyz", "TestCase-9", 1
    )

    assert record.changed is False
    assert standardized == action
    assert "error" in record.fields


# ── Test 10: standardize_case_steps iterates all eligible steps ─────────────

def test_standardize_case_steps_multiple_eligible_steps():
    """Case with multiple llm_fallback_eligible steps → all standardized."""
    case = {
        "case_name": "MultiStepCase",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Add' button",
                "intent_hint": {"action": "click"},  # NOT eligible
            },
            {
                "step_no": 2,
                "action": "Verify the dashboard looks correct",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "page", "label": "dashboard"},
                    "llm_fallback_eligible": True,
                    "llm_fallback_reason": "complex_verify",
                },
            },
            {
                "step_no": 3,
                "action": "Drag the row to position 5",
                "intent_hint": {
                    "action": "drag",
                    "target": {"type": "row", "label": "data row"},
                    "llm_fallback_eligible": True,
                    "llm_fallback_reason": "template_not_implemented",
                },
            },
        ],
    }

    standardized_case, records = standardize_case_steps(case)

    # Step 1 not eligible → unchanged
    assert case["steps"][0]["action"] == "Click 'Add' button"
    # Step 2 eligible → standardized
    assert "Verify [dashboard]" in case["steps"][1]["action"]
    # Step 3 eligible → standardized
    assert "[Drag]" in case["steps"][2]["action"]
    # 2 change records (steps 2 and 3)
    assert len(records) == 2
    assert records[0].step_no == 2
    assert records[1].step_no == 3


def test_standardize_case_steps_skips_non_eligible():
    """Case with no llm_fallback_eligible steps → no changes."""
    case = {
        "case_name": "RegularCase",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Add' button",
                "intent_hint": {"action": "click"},
            },
            {
                "step_no": 2,
                "action": "Fill 'Name' input",
                "intent_hint": {"action": "fill"},
            },
        ],
    }

    _, records = standardize_case_steps(case)

    assert len(records) == 0
    # Actions unchanged
    assert case["steps"][0]["action"] == "Click 'Add' button"
    assert case["steps"][1]["action"] == "Fill 'Name' input"


def test_standardize_case_steps_empty_case():
    """Empty case (no steps) → no crash, no records."""
    case = {"case_name": "EmptyCase", "steps": []}

    _, records = standardize_case_steps(case)

    assert len(records) == 0


def test_standardize_case_steps_no_steps_field():
    """Case without 'steps' field → no crash, no records."""
    case = {"case_name": "NoStepsCase"}

    _, records = standardize_case_steps(case)

    assert len(records) == 0


# ── Test 11: _infer_reason_from_action ─────────────────────────────────────

def test_infer_reason_complex_verify():
    """Infer complex_verify from action text."""
    assert _infer_reason_from_action("Verify the dashboard looks correct") == "complex_verify"


def test_infer_reason_template_not_implemented():
    """Infer template_not_implemented from drag action."""
    assert _infer_reason_from_action("Drag the row to position 5") == "template_not_implemented"


def test_infer_reason_multi_target():
    """Infer multi_target from 'from X to Y' pattern."""
    assert _infer_reason_from_action("Drag item from list A to list B") == "multi_target"


def test_infer_reason_iframe_context():
    """Infer iframe_context from iframe keyword."""
    assert _infer_reason_from_action("Click button inside iframe") == "iframe_context"


def test_infer_reason_error_recovery():
    """Infer error_recovery from retry/wait keyword."""
    assert _infer_reason_from_action("Retry clicking the button") == "error_recovery"


def test_infer_reason_conditional_branch():
    """Infer conditional_branch from if keyword."""
    assert _infer_reason_from_action("Click Save if dialog appears") == "conditional_branch"


def test_infer_reason_runtime_variable_dependency():
    """Infer runtime_variable_dependency from {var} pattern."""
    assert _infer_reason_from_action("Verify cell matches {step.output}") == "runtime_variable_dependency"


def test_infer_reason_default():
    """Default reason when no pattern matches."""
    # Unknown action → defaults to template_not_implemented
    assert _infer_reason_from_action("Do something unusual") == "template_not_implemented"


# ── Test 12: Change record structure ────────────────────────────────────────

def test_change_record_to_dict():
    """PromptChangeRecord.to_dict() returns all fields."""
    record = PromptChangeRecord(
        case_name="TestCase",
        step_no=1,
        reason="complex_verify",
        original_action="Verify the dashboard",
        standardized_action="Verify [dashboard] meets: [...]",
        changed=True,
        fields={"target": "dashboard"},
    )

    d = record.to_dict()
    assert d["case_name"] == "TestCase"
    assert d["step_no"] == 1
    assert d["reason"] == "complex_verify"
    assert d["original_action"] == "Verify the dashboard"
    assert d["standardized_action"] == "Verify [dashboard] meets: [...]"
    assert d["changed"] is True
    assert d["fields"]["target"] == "dashboard"


def test_standardize_case_steps_stores_standardized_prompt_in_intent_hint():
    """When a step is standardized, the standardized prompt is also stored
    in intent_hint.standardized_prompt for C# IntentHintLoader to pick up."""
    case = {
        "case_name": "TestStorePrompt",
        "steps": [
            {
                "step_no": 1,
                "action": "Verify the dashboard looks correct",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "page", "label": "dashboard"},
                    "llm_fallback_eligible": True,
                    "llm_fallback_reason": "complex_verify",
                },
            },
        ],
    }

    standardize_case_steps(case)

    assert "standardized_prompt" in case["steps"][0]["intent_hint"]
    assert case["steps"][0]["intent_hint"]["standardized_prompt"] == case["steps"][0]["action"]


# ── Test 13: Error resilience ───────────────────────────────────────────────

def test_standardize_step_prompt_handles_missing_intent_hint():
    """Missing intent_hint → no crash, returns original."""
    action = "Verify something"
    standardized, record = standardize_step_prompt(
        action, None, "complex_verify", "Test", 1
    )
    # Should not crash — None intent_hint is handled gracefully
    # (standardizer functions use `or {}` for missing fields)


def test_standardize_step_prompt_handles_empty_action():
    """Empty action text → no crash."""
    standardized, record = standardize_step_prompt(
        "", {}, "complex_verify", "Test", 1
    )
    # Should not crash — empty string is handled


def test_standardize_case_steps_handles_missing_intent_hint():
    """Step with missing intent_hint → skipped (no crash)."""
    case = {
        "case_name": "TestMissingHint",
        "steps": [
            {
                "step_no": 1,
                "action": "Click button",
                # No intent_hint field
            },
        ],
    }

    _, records = standardize_case_steps(case)

    assert len(records) == 0
