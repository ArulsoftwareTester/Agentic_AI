"""Unit tests for flow_context_resolver.py — G7 (2026-08-02).

Tests cover:
  1. resolve_flow_for_page — picks highest-priority flow when page is in
     multiple flows; returns None when page is in no flow.
  2. apply_flow_context — P1 prepends navigate + appends verify + renames;
     P2-P5 only annotates; no-flow unchanged; idempotent.
  3. Step inspection helpers — _has_navigate_step / _has_flow_verify_step.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from semantic_harness._05_ontology.flow_context_resolver import (
    apply_flow_context,
    resolve_flow_for_page,
    _has_flow_verify_step,
    _has_navigate_step,
)
from semantic_harness._05_ontology.ontology_schema import (
    CoreFlow,
    EntityDef,
    EntityHierarchy,
    Ontology,
    TestDataNaming,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

def _make_ontology(flows: List[CoreFlow]) -> Ontology:
    """Build a minimal Ontology with just core_flows populated."""
    return Ontology(
        project="test_project",
        entity_hierarchy=EntityHierarchy(
            page_dependencies=[],
            entities=[EntityDef(name="X", id_field="Id", label_field="Name")],
        ),
        test_data_naming=TestDataNaming(
            prefix="AutoTest", unique_strategy="timestamp",
            format="{prefix}-{timestamp}",
        ),
        core_flows=flows,
    )


# Test ontology: TestCasePage is in 4 flows (P1 wins), SuitePage in 1 (P3),
# UnknownPage in none.
_TEST_FLOWS = [
    CoreFlow(name="CreateTestCase", pages=["TestCasePage"], priority="P1"),
    CoreFlow(name="RecordCase", pages=["TestCasePage"], priority="P1"),
    CoreFlow(name="EditTestCase", pages=["TestCasePage"], priority="P2"),
    CoreFlow(name="DeleteTestCase", pages=["TestCasePage"], priority="P4"),
    CoreFlow(name="CreateSuite", pages=["SuitePage"], priority="P3"),
    CoreFlow(name="ViewDetails", pages=["ProjectHostDetail"], priority="P5"),
]


def _make_case(
    page: str = "TestCasePage",
    case_name: str = "TestCasePage - 'Name' field behavior",
    steps: List[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a minimal case dict for testing."""
    if steps is None:
        # Default: a case with no navigate step (so P1 will prepend)
        steps = [
            {"step_no": 1, "action": "Fill 'test' into 'Name' field",
             "expected": "Field is filled", "scenario_id": "P1",
             "scenario_name": "Create Entity"},
        ]
    return {
        "case_name": case_name,
        "page": page,
        "steps": steps,
        "scenario_id": "P1",
        "scenario_name": "Create Entity",
    }


# ── resolve_flow_for_page Tests ────────────────────────────────────────────

class TestResolveFlowForPage:
    """Test flow resolution: which flow wins when page is in multiple."""

    def test_returns_none_for_no_flow_page(self):
        onto = _make_ontology(_TEST_FLOWS)
        assert resolve_flow_for_page(onto, "UnknownPage") is None

    def test_returns_none_for_empty_page(self):
        onto = _make_ontology(_TEST_FLOWS)
        assert resolve_flow_for_page(onto, "") is None

    def test_returns_none_for_none_ontology(self):
        assert resolve_flow_for_page(None, "TestCasePage") is None

    def test_p1_wins_over_p2_p4(self):
        onto = _make_ontology(_TEST_FLOWS)
        # TestCasePage is in CreateTestCase P1, RecordCase P1, EditTestCase P2,
        # DeleteTestCase P4 → P1 wins. First P1 declared wins ties.
        flow = resolve_flow_for_page(onto, "TestCasePage")
        assert flow is not None
        assert flow.priority == "P1"
        assert flow.name in ("CreateTestCase", "RecordCase")

    def test_p3_returned_for_suite_page(self):
        onto = _make_ontology(_TEST_FLOWS)
        flow = resolve_flow_for_page(onto, "SuitePage")
        assert flow is not None
        assert flow.priority == "P3"
        assert flow.name == "CreateSuite"

    def test_p5_returned_for_viewdetails_page(self):
        onto = _make_ontology(_TEST_FLOWS)
        flow = resolve_flow_for_page(onto, "ProjectHostDetail")
        assert flow is not None
        assert flow.priority == "P5"
        assert flow.name == "ViewDetails"


# ── Step Inspection Helper Tests ───────────────────────────────────────────

class TestStepInspectionHelpers:
    """Test _has_navigate_step and _has_flow_verify_step."""

    def test_has_navigate_step_click_header_menu(self):
        steps = [{"action": "Click header menu 'Home'"}]
        assert _has_navigate_step(steps) is True

    def test_has_navigate_step_access_page_url(self):
        steps = [{"action": "Access page url '/test'"}]
        assert _has_navigate_step(steps) is True

    def test_has_navigate_step_navigate_prefix(self):
        steps = [{"action": "Navigate to the project page"}]
        assert _has_navigate_step(steps) is True

    def test_no_navigate_step_for_fill(self):
        steps = [{"action": "Fill 'test' into 'Name' field"}]
        assert _has_navigate_step(steps) is False

    def test_has_flow_verify_step_matches_flow_name(self):
        steps = [{"action": "Verify the CreateTestCase flow context is preserved"}]
        assert _has_flow_verify_step(steps, "CreateTestCase") is True

    def test_no_flow_verify_step_for_different_flow(self):
        steps = [{"action": "Verify the field is filled"}]
        assert _has_flow_verify_step(steps, "CreateTestCase") is False

    def test_no_flow_verify_step_for_empty_flow_name(self):
        steps = [{"action": "Verify the page is loaded"}]
        assert _has_flow_verify_step(steps, "") is False


# ── apply_flow_context: P1 Tests ───────────────────────────────────────────

class TestApplyFlowContextP1:
    """P1 flow: prepend navigate + append verify + rename case_name."""

    def test_p1_prepends_navigate_when_missing(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="TestCasePage", steps=[
            {"step_no": 1, "action": "Fill 'test' into 'Name' field",
             "expected": "filled", "scenario_id": "P1", "scenario_name": "Create"},
        ])
        apply_flow_context(case, onto)
        steps = case["steps"]
        # Should be: prepended navigate + original fill + appended verify
        assert len(steps) == 3, "P1 should prepend 1 navigate + append 1 verify"
        assert "Enter the" in steps[0]["action"]
        assert "flow" in steps[0]["action"].lower()
        assert steps[0]["source"] == "ontology.flow_context"
        # Original fill is now at index 1
        assert "Fill" in steps[1]["action"]
        # Appended verify at index 2
        assert steps[2]["action"].startswith("Verify the")
        assert "flow context" in steps[2]["action"]

    def test_p1_skips_navigate_when_already_present(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="TestCasePage", steps=[
            {"step_no": 1, "action": "Click header menu 'Test Suite'",
             "expected": "page loaded", "scenario_id": "P1", "scenario_name": "Create"},
            {"step_no": 2, "action": "Fill 'test' into 'Name' field",
             "expected": "filled", "scenario_id": "P1", "scenario_name": "Create"},
        ])
        apply_flow_context(case, onto)
        steps = case["steps"]
        # Should be: original navigate + original fill + appended verify (no prepend)
        assert len(steps) == 3, "P1 should append 1 verify but NOT prepend (navigate already present)"
        assert "Click header menu" in steps[0]["action"]
        assert "Fill" in steps[1]["action"]
        assert steps[2]["action"].startswith("Verify the")

    def test_p1_skips_verify_when_already_present(self):
        onto = _make_ontology(_TEST_FLOWS)
        flow = resolve_flow_for_page(onto, "TestCasePage")
        case = _make_case(page="TestCasePage", steps=[
            {"step_no": 1, "action": "Fill 'test' into 'Name' field",
             "expected": "filled", "scenario_id": "P1", "scenario_name": "Create"},
            {"step_no": 2, "action": f"Verify the {flow.name} flow is preserved",
             "expected": "ok", "scenario_id": "P1", "scenario_name": "Create"},
        ])
        apply_flow_context(case, onto)
        steps = case["steps"]
        # Should be: prepended navigate + original fill + original verify (no append)
        assert len(steps) == 3, "P1 should prepend 1 navigate but NOT append (verify already present)"
        assert "Enter the" in steps[0]["action"]
        assert "Fill" in steps[1]["action"]

    def test_p1_renames_case_name_with_flow_prefix(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="TestCasePage", case_name="TestCasePage - 'Name' field behavior")
        apply_flow_context(case, onto)
        # case_name should now start with [FlowName]
        assert case["case_name"].startswith("[")
        assert "]" in case["case_name"]
        # Original name preserved after the prefix
        assert "TestCasePage - 'Name' field behavior" in case["case_name"]

    def test_p1_does_not_double_rename_on_idempotent_call(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="TestCasePage")
        apply_flow_context(case, onto)
        name_after_first = case["case_name"]
        # Second call — should be idempotent
        apply_flow_context(case, onto)
        assert case["case_name"] == name_after_first, "Idempotent call must not double-rename"

    def test_p1_step_no_renumbered_sequentially(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="TestCasePage")
        apply_flow_context(case, onto)
        step_nos = [s["step_no"] for s in case["steps"]]
        assert step_nos == list(range(1, len(step_nos) + 1)), "step_no must be 1, 2, 3, ... (no gaps)"

    def test_p1_sets_flow_attribution(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="TestCasePage")
        apply_flow_context(case, onto)
        assert case.get("flow_attribution") is not None
        assert case["flow_attribution"]["priority"] == "P1"


# ── apply_flow_context: P2-P5 Tests ────────────────────────────────────────

class TestApplyFlowContextP2ToP5:
    """P2-P5 flow: only annotate flow_attribution + description; no step changes."""

    def test_p3_does_not_modify_steps(self):
        onto = _make_ontology(_TEST_FLOWS)
        original_steps = [
            {"step_no": 1, "action": "Fill 'x' into 'Y' field",
             "expected": "ok", "scenario_id": "P1", "scenario_name": "Create"},
        ]
        case = _make_case(page="SuitePage", steps=list(original_steps))
        apply_flow_context(case, onto)
        # Steps must be unchanged (same count, same actions, same step_no)
        assert len(case["steps"]) == 1
        assert case["steps"][0]["action"] == original_steps[0]["action"]
        assert case["steps"][0]["step_no"] == 1

    def test_p3_does_not_rename_case(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="SuitePage", case_name="SuitePage - 'X' field behavior")
        original_name = case["case_name"]
        apply_flow_context(case, onto)
        assert case["case_name"] == original_name, "P2-P5 must NOT rename case_name"

    def test_p3_sets_flow_attribution_with_priority(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="SuitePage")
        apply_flow_context(case, onto)
        assert case.get("flow_attribution") == {"name": "CreateSuite", "priority": "P3"}

    def test_p3_adds_description_when_missing(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="SuitePage")
        apply_flow_context(case, onto)
        assert case.get("description"), "P2-P5 should add a description"
        assert "CreateSuite" in case["description"]
        assert "P3" in case["description"]

    def test_p5_view_details_annotates_without_steps_change(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="ProjectHostDetail")
        apply_flow_context(case, onto)
        assert case["flow_attribution"] == {"name": "ViewDetails", "priority": "P5"}
        # Steps unchanged
        assert len(case["steps"]) == 1


# ── apply_flow_context: No-Flow Tests ──────────────────────────────────────

class TestApplyFlowContextNoFlow:
    """Cases whose page is in no flow must be unchanged."""

    def test_no_flow_page_unchanged(self):
        onto = _make_ontology(_TEST_FLOWS)
        original_case = _make_case(page="UnknownPage")
        original_name = original_case["case_name"]
        original_steps = list(original_case["steps"])
        apply_flow_context(original_case, onto)
        assert original_case["case_name"] == original_name
        assert original_case["steps"] == original_steps
        assert "flow_attribution" not in original_case

    def test_empty_page_unchanged(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="")
        apply_flow_context(case, onto)
        assert "flow_attribution" not in case

    def test_non_dict_case_returned_as_is(self):
        onto = _make_ontology(_TEST_FLOWS)
        result = apply_flow_context("not a dict", onto)  # type: ignore
        assert result == "not a dict"


# ── apply_flow_context: Idempotency Tests ──────────────────────────────────

class TestApplyFlowContextIdempotency:
    """Calling apply_flow_context twice must not double-apply."""

    def test_p1_idempotent(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="TestCasePage")
        apply_flow_context(case, onto)
        first_steps_count = len(case["steps"])
        first_name = case["case_name"]
        # Second call
        apply_flow_context(case, onto)
        assert len(case["steps"]) == first_steps_count, "Second call must not add more steps"
        assert case["case_name"] == first_name, "Second call must not rename again"

    def test_p3_idempotent(self):
        onto = _make_ontology(_TEST_FLOWS)
        case = _make_case(page="SuitePage")
        apply_flow_context(case, onto)
        first_description = case.get("description", "")
        # Second call
        apply_flow_context(case, onto)
        # Description should not change (idempotent via flow_attribution presence)
        assert case.get("description", "") == first_description


# ── Integration: ontology_applier.apply_to_case_generator ──────────────────

class TestApplyToCaseGeneratorIntegration:
    """End-to-end: apply_to_case_generator routes through apply_flow_context."""

    def test_p1_case_gets_flow_context_via_applier(self):
        from semantic_harness._05_ontology.ontology_applier import (
            apply_to_case_generator,
        )
        onto = _make_ontology(_TEST_FLOWS)
        cases = [_make_case(page="TestCasePage")]
        result = apply_to_case_generator(onto, cases)
        assert len(result) == 1
        case = result[0]
        # P1 → flow_attribution set + case_name renamed
        assert case.get("flow_attribution", {}).get("priority") == "P1"
        assert case["case_name"].startswith("[")

    def test_no_flow_case_unchanged_via_applier(self):
        from semantic_harness._05_ontology.ontology_applier import (
            apply_to_case_generator,
        )
        onto = _make_ontology(_TEST_FLOWS)
        original_name = "UnknownPage - 'X' field behavior"
        cases = [_make_case(page="UnknownPage", case_name=original_name)]
        result = apply_to_case_generator(onto, cases)
        case = result[0]
        assert case["case_name"] == original_name
        assert "flow_attribution" not in case
