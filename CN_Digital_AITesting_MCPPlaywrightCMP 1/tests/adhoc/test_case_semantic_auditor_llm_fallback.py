"""Unit tests for case_semantic_auditor LLM fallback step skip logic.

Spec: llm-fallback-classifier-rule-resync (Task 6)

Verifies that:
  1. Steps with intent_hint.llm_fallback_eligible=True skip ALL intent_hint
     checks (Check 1-13)
  2. The step's action text is standardized by llm_fallback_prompt_standardizer
  3. The change record is stored in case_audit.prompt_changes
  4. The audit report includes llm_fallback_standardization summary
  5. Non-eligible steps still run intent_hint checks as normal
"""
import json
import sys
from pathlib import Path

_scripts_dir = Path(__file__).parent.parent.parent / "scripts"
if str(_scripts_dir) not in sys.path:
    sys.path.insert(0, str(_scripts_dir))

import pytest

from semantic_harness._99_audit.case_semantic_auditor import (
    audit_case,
    audit_cases,
    save_audit_report,
    CaseAudit,
    StepAudit,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def empty_intent_hints():
    """Empty intent_hints (no page intents)."""
    return {}


@pytest.fixture
def empty_route_inventory():
    """Empty route_inventory."""
    return []


@pytest.fixture
def llm_fallback_case():
    """A case with one llm_fallback_eligible step and one regular step."""
    return {
        "case_name": "TestLLMFallbackCase",
        "page_name": "Dashboard",
        "template_type": "page",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Add' button",
                "intent_hint": {"action": "click"},  # NOT eligible
            },
            {
                "step_no": 2,
                "action": "Verify the dashboard looks correct after loading",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "page", "label": "dashboard"},
                    "llm_fallback_eligible": True,
                    "llm_fallback_reason": "complex_verify",
                },
            },
        ],
    }


# ── Test 1: LLM fallback step skips all intent_hint checks ──────────────────

def test_llm_fallback_step_skips_all_checks(empty_intent_hints, empty_route_inventory, llm_fallback_case):
    """Step with llm_fallback_eligible=True → all checks marked as passed (skipped)."""
    audit = audit_case(llm_fallback_case, empty_intent_hints, empty_route_inventory)

    assert len(audit.step_audits) == 2

    # Step 1: regular step → checks run normally
    step1_audit = audit.step_audits[0]
    assert step1_audit.step_no == 1
    # Check 1 may fail (no page_intents), but the step runs checks

    # Step 2: LLM fallback step → all checks skipped (marked as passed)
    step2_audit = audit.step_audits[1]
    assert step2_audit.step_no == 2
    assert step2_audit.passed is True
    # All 13 checks should be marked as True (skipped)
    for check_name in (
        "1_verb_matches_intent", "2_label_matches_intent",
        "3_target_type_matches", "4_menu_path_matches",
        "5_container_anchor_matches", "6_value_matches_variable",
        "7_step_matches_template", "8_verify_target_is_ui",
        "9_navigation_in_route_inventory", "10_action_labels_in_registry",
        "11_action_text_unambiguous", "12_standardize_ambiguity",
        "13_routing_coverage",
    ):
        assert step2_audit.checks.get(check_name) is True, (
            f"Check {check_name} should be True (skipped) for LLM fallback step"
        )
    # Should have a warning indicating the step was skipped
    assert any("LLM_FALLBACK" in w for w in step2_audit.warnings)


# ── Test 2: LLM fallback step action is standardized ────────────────────────

def test_llm_fallback_step_action_standardized(empty_intent_hints, empty_route_inventory, llm_fallback_case):
    """LLM fallback step's action text is replaced with standardized version."""
    original_action = llm_fallback_case["steps"][1]["action"]

    audit_case(llm_fallback_case, empty_intent_hints, empty_route_inventory)

    # Step 2 action should be standardized (changed from original)
    standardized_action = llm_fallback_case["steps"][1]["action"]
    assert standardized_action != original_action
    assert "Verify [dashboard]" in standardized_action
    assert "meets:" in standardized_action


# ── Test 3: Change record stored in case_audit.prompt_changes ───────────────

def test_prompt_change_record_stored(empty_intent_hints, empty_route_inventory, llm_fallback_case):
    """Change record is stored in case_audit.prompt_changes."""
    audit = audit_case(llm_fallback_case, empty_intent_hints, empty_route_inventory)

    assert len(audit.prompt_changes) == 1
    change = audit.prompt_changes[0]
    assert change["case_name"] == "TestLLMFallbackCase"
    assert change["step_no"] == 2
    assert change["reason"] == "complex_verify"
    assert change["changed"] is True
    assert "original_action" in change
    assert "standardized_action" in change


# ── Test 4: Non-eligible step not standardized ───────────────────────────────

def test_non_eligible_step_not_standardized(empty_intent_hints, empty_route_inventory, llm_fallback_case):
    """Regular step (no llm_fallback_eligible) is NOT standardized."""
    original_action = llm_fallback_case["steps"][0]["action"]

    audit_case(llm_fallback_case, empty_intent_hints, empty_route_inventory)

    # Step 1 action should be unchanged
    assert llm_fallback_case["steps"][0]["action"] == original_action


# ── Test 5: Case with no LLM fallback steps → no prompt changes ─────────────

def test_no_llm_fallback_steps_no_prompt_changes(empty_intent_hints, empty_route_inventory):
    """Case with no llm_fallback_eligible steps → prompt_changes is empty."""
    case = {
        "case_name": "RegularCase",
        "page_name": "Dashboard",
        "template_type": "page",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Add' button",
                "intent_hint": {"action": "click"},
            },
        ],
    }

    audit = audit_case(case, empty_intent_hints, empty_route_inventory)

    assert len(audit.prompt_changes) == 0


# ── Test 6: Multiple LLM fallback steps → multiple change records ───────────

def test_multiple_llm_fallback_steps(empty_intent_hints, empty_route_inventory):
    """Case with multiple LLM fallback steps → all standardized."""
    case = {
        "case_name": "MultiLLMFallbackCase",
        "page_name": "Dashboard",
        "template_type": "page",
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
            {
                "step_no": 2,
                "action": "Drag the row to position 5",
                "intent_hint": {
                    "action": "drag",
                    "target": {"type": "row", "label": "data row"},
                    "llm_fallback_eligible": True,
                    "llm_fallback_reason": "template_not_implemented",
                },
            },
            {
                "step_no": 3,
                "action": "Click Save if error dialog appears",
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "button", "label": "Save"},
                    "llm_fallback_eligible": True,
                    "llm_fallback_reason": "conditional_branch",
                },
            },
        ],
    }

    audit = audit_case(case, empty_intent_hints, empty_route_inventory)

    assert len(audit.prompt_changes) == 3
    reasons = [c["reason"] for c in audit.prompt_changes]
    assert "complex_verify" in reasons
    assert "template_not_implemented" in reasons
    assert "conditional_branch" in reasons

    # All 3 steps should pass audit (skipped checks)
    assert len(audit.step_audits) == 3
    for step_audit in audit.step_audits:
        assert step_audit.passed is True


# ── Test 7: save_audit_report includes prompt_changes ───────────────────────

def test_save_audit_report_includes_prompt_changes(
    empty_intent_hints, empty_route_inventory, llm_fallback_case, tmp_path
):
    """save_audit_report writes prompt_changes + llm_fallback_standardization summary."""
    audit = audit_case(llm_fallback_case, empty_intent_hints, empty_route_inventory)
    audits = [audit]

    output_path = tmp_path / "case_semantic_audit.json"
    save_audit_report(audits, output_path)

    report = json.loads(output_path.read_text(encoding="utf-8"))

    # Summary should include llm_fallback_standardization
    assert "llm_fallback_standardization" in report
    summary = report["llm_fallback_standardization"]
    assert summary["total_changes"] == 1
    assert summary["changed_prompts"] == 1
    assert "complex_verify" in summary["reason_counts"]

    # prompt_changes should be a list at top level
    assert "prompt_changes" in report
    assert len(report["prompt_changes"]) == 1


# ── Test 8: Case audit to_dict includes prompt_changes ──────────────────────

def test_case_audit_to_dict_includes_prompt_changes(
    empty_intent_hints, empty_route_inventory, llm_fallback_case
):
    """CaseAudit.to_dict() includes prompt_changes field."""
    audit = audit_case(llm_fallback_case, empty_intent_hints, empty_route_inventory)

    d = audit.to_dict()

    assert "prompt_changes" in d
    assert len(d["prompt_changes"]) == 1


# ── Test 9: LLM fallback step with missing reason → inferred ────────────────

def test_llm_fallback_step_missing_reason_inferred(empty_intent_hints, empty_route_inventory):
    """Step with llm_fallback_eligible=True but no llm_fallback_reason → reason inferred."""
    case = {
        "case_name": "MissingReasonCase",
        "page_name": "Dashboard",
        "template_type": "page",
        "steps": [
            {
                "step_no": 1,
                "action": "Drag the row to position 5",
                "intent_hint": {
                    "action": "drag",
                    "target": {"type": "row", "label": "data row"},
                    "llm_fallback_eligible": True,
                    # No llm_fallback_reason field
                },
            },
        ],
    }

    audit = audit_case(case, empty_intent_hints, empty_route_inventory)

    assert len(audit.prompt_changes) == 1
    change = audit.prompt_changes[0]
    # Reason should be inferred from action text
    assert change["reason"] == "template_not_implemented"


# ── Test 10: TIMING FIX — regular case without llm_fallback_eligible field ──
# Spec: llm-fallback-classifier-rule-resync (Task 6 — timing fix)
# Regular cases generated by case_generator do NOT have the
# llm_fallback_eligible field in intent_hint. The field is only set at
# Stage 7 (import_postprocess → classify_case_steps). But standardizer
# runs at Stage 6 (validation/audit). Without the timing fix, standardizer
# would miss LLM fallback steps in regular cases.


def test_regular_case_without_llm_fallback_field_is_classified_in_realtime(
    empty_intent_hints, empty_route_inventory
):
    """Regular case (no llm_fallback_eligible field) → standardizer classifies
    in real-time via classify_llm_fallback_eligible.

    This is the TIMING FIX test: without it, a drag step in a regular case
    would NOT be standardized (field missing → standardizer skips it).
    With the fix, standardizer calls classify_llm_fallback_eligible to
    determine eligibility in real-time.
    """
    case = {
        "case_name": "RegularCaseWithDragStep",
        "page_name": "Dashboard",
        "template_type": "page",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Add' button",  # Regular step — not eligible
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "button", "label": "Add"},
                    # NO llm_fallback_eligible field
                },
            },
            {
                "step_no": 2,
                "action": "Drag the row to position 5",  # LLM fallback step
                "intent_hint": {
                    "action": "drag",  # drag is NOT in KNOWN_ACTION_VERBS
                    "target": {"type": "row", "label": "data row"},
                    # NO llm_fallback_eligible field — must be classified
                },
            },
        ],
    }

    audit = audit_case(case, empty_intent_hints, empty_route_inventory)

    # Step 2 should be classified as template_not_implemented (drag)
    assert len(audit.prompt_changes) == 1
    change = audit.prompt_changes[0]
    assert change["step_no"] == 2
    assert change["reason"] == "template_not_implemented"
    assert change["changed"] is True

    # The field should be written back to intent_hint (for downstream stages)
    assert case["steps"][1]["intent_hint"]["llm_fallback_eligible"] is True
    assert case["steps"][1]["intent_hint"]["llm_fallback_reason"] == "template_not_implemented"

    # Step 2's action should be standardized
    assert "[Drag]" in case["steps"][1]["action"]

    # Step 2 should also skip intent_hint checks (in step_audits)
    step2_audit = audit.step_audits[1]
    assert step2_audit.passed is True
    assert any("LLM_FALLBACK" in w for w in step2_audit.warnings)


def test_regular_case_without_llm_fallback_field_complex_verify(
    empty_intent_hints, empty_route_inventory
):
    """Regular case with complex_verify step (no field) → classified in real-time."""
    case = {
        "case_name": "RegularCaseWithComplexVerify",
        "page_name": "Dashboard",
        "template_type": "page",
        "steps": [
            {
                "step_no": 1,
                "action": "Verify the dashboard looks correct after loading",
                "intent_hint": {
                    "action": "verify",
                    "target": {"type": "page", "label": "dashboard"},
                    # NO assertion.operator → complex_verify
                    # NO llm_fallback_eligible field
                },
            },
        ],
    }

    audit = audit_case(case, empty_intent_hints, empty_route_inventory)

    assert len(audit.prompt_changes) == 1
    change = audit.prompt_changes[0]
    assert change["reason"] == "complex_verify"
    assert change["changed"] is True
    assert case["steps"][0]["intent_hint"]["llm_fallback_eligible"] is True


def test_regular_case_regular_step_not_classified(
    empty_intent_hints, empty_route_inventory
):
    """Regular case with regular click step (no field) → NOT classified as LLM fallback."""
    case = {
        "case_name": "RegularCaseWithClickStep",
        "page_name": "Dashboard",
        "template_type": "page",
        "steps": [
            {
                "step_no": 1,
                "action": "Click 'Add' button",
                "intent_hint": {
                    "action": "click",  # click IS in KNOWN_ACTION_VERBS
                    "target": {"type": "button", "label": "Add"},
                    # NO llm_fallback_eligible field
                },
            },
        ],
    }

    audit = audit_case(case, empty_intent_hints, empty_route_inventory)

    # click step should NOT be classified as LLM fallback
    assert len(audit.prompt_changes) == 0
    # Field should NOT be set (step is not eligible)
    assert "llm_fallback_eligible" not in case["steps"][0]["intent_hint"]
