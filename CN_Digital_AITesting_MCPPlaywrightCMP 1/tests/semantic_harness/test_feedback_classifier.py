"""Unit tests for feedback_classifier.py (Phase F — spec §9, §2.5, §9.1).

Covers all 8 classifications + priority resolution + multi-failure case
classification + fix-layer routing + LLM hallucination detection (the
new 8th classification per DeepSeek suggestion, spec §9.1).
"""
from __future__ import annotations

import pytest

from semantic_harness._70_supervision.feedback_classifier import (
    FailureClassification,
    classify_case_failure,
    classify_failure,
    route_to_fix_layer,
)


# ── Test fixtures ────────────────────────────────────────────────────────────


def _step(step_no: int, action: str) -> dict:
    """Build a minimal step dict for tests."""
    return {
        "step_no": step_no,
        "action": action,
        "expected": "",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "covers_rules": [],
    }


def _case(
    steps: list | None = None,
    *,
    case_name: str = "Test Case",
    page: str = "TestPage",
) -> dict:
    """Build a minimal case dict for tests."""
    if steps is None:
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Verify the form appears"),
            _step(4, "Verify the row appears"),
        ]
    return {
        "case_name": case_name,
        "scenario_id": "P1",
        "scenario_name": "Test",
        "steps": steps,
        "page": page,
        "covers_rules": [],
        "module": "",
    }


def _snapshot_with_labels(page: str, labels: list[str]) -> dict:
    """Build a snapshot dict for a single page with the given labels."""
    return {page: {"labels": list(labels)}}


def _intent_hints_with_labels(page: str, labels: list[str]) -> dict:
    """Build an intent_hints dict for a single page with the given labels."""
    return {
        page: [{"label": label, "action": "click"} for label in labels]
    }


# ── Individual classification tests (Tests 1-8) ─────────────────────────────


class TestClassification1ButtonNotFound:
    """Test 1: button_not_found error → classification 1, fix_target="template"."""

    def test_button_not_found_pattern_matches(self):
        """'button not found' error → button_not_found (id=1), template fix."""
        result = classify_failure("Save button not found on the page")
        assert result.classification_id == 1
        assert result.classification_name == "button_not_found"
        assert result.fix_target == "template"
        assert result.fix_layer == "Layer 2-3"
        assert "button not found" in result.evidence.lower() or "button" in result.evidence.lower()

    def test_locator_not_found_pattern_matches(self):
        """'locator not found' error → button_not_found (id=1)."""
        result = classify_failure("Locator not found: page.locator('button')")
        assert result.classification_id == 1
        assert result.classification_name == "button_not_found"

    def test_element_not_visible_pattern_matches(self):
        """'element not visible' error → button_not_found (id=1)."""
        result = classify_failure("Element not visible after waiting")
        assert result.classification_id == 1
        assert result.classification_name == "button_not_found"


class TestClassification2ValidationNotTriggered:
    """Test 2: validation_not_triggered → classification 2, fix_target="ast"."""

    def test_validation_not_triggered_pattern_matches(self):
        """'validation not triggered' error → classification 2 (ast)."""
        result = classify_failure("Validation not triggered after submitting empty form")
        assert result.classification_id == 2
        assert result.classification_name == "validation_not_triggered"
        assert result.fix_target == "ast"
        assert result.fix_layer == "Layer 0"

    def test_expected_error_not_shown_pattern_matches(self):
        """'expected error not shown' → classification 2."""
        result = classify_failure("Expected error message not shown on form")
        assert result.classification_id == 2

    def test_error_message_missing_pattern_matches(self):
        """'error message missing' → classification 2."""
        result = classify_failure("Error message missing after invalid input")
        assert result.classification_id == 2


class TestClassification3CaseTooShort:
    """Test 3: case_too_short → classification 3, fix_target="generator"."""

    def test_only_2_steps_pattern_matches(self):
        """'only 2 steps' error → classification 3 (generator)."""
        result = classify_failure("Case is degenerate: only 2 steps generated")
        assert result.classification_id == 3
        assert result.classification_name == "case_too_short"
        assert result.fix_target == "generator"
        assert result.fix_layer == "Generator"

    def test_step_count_below_4_pattern_matches(self):
        """'step count < 4' error → classification 3."""
        result = classify_failure("Step count < 4 — case rejected by supervision")
        assert result.classification_id == 3

    def test_degenerate_case_pattern_matches(self):
        """'degenerate case' error → classification 3."""
        result = classify_failure("Degenerate case detected — only page elements tested")
        assert result.classification_id == 3


class TestClassification4WrongProjectRouting:
    """Test 4: wrong_project_routing → classification 4, fix_target="mcp_config"."""

    def test_project_mismatch_pattern_matches(self):
        """'project mismatch' error → classification 4 (mcp_config)."""
        result = classify_failure("Project mismatch: expected testing_coworker, got oneforma")
        assert result.classification_id == 4
        assert result.classification_name == "wrong_project_routing"
        assert result.fix_target == "mcp_config"
        assert result.fix_layer == "MCP"

    def test_project_oneforma_expected_testing_coworker_pattern_matches(self):
        """'project=oneforma expected testing_coworker' error → classification 4."""
        result = classify_failure(
            "project=oneforma but expected testing_coworker templates"
        )
        assert result.classification_id == 4

    def test_mcp_routing_error_pattern_matches(self):
        """'MCP routing error' → classification 4."""
        result = classify_failure("MCP routing error: tool not registered for project")
        assert result.classification_id == 4


class TestClassification5PageDidntLoad:
    """Test 5: page_didnt_load → classification 5, fix_target="environment"."""

    def test_page_did_not_load_pattern_matches(self):
        """'page did not load' error → classification 5 (environment)."""
        result = classify_failure("Page did not load after navigation")
        assert result.classification_id == 5
        assert result.classification_name == "page_didnt_load"
        assert result.fix_target == "environment"
        assert result.fix_layer == "Env"

    def test_navigation_timeout_pattern_matches(self):
        """'navigation timeout' error → classification 5."""
        result = classify_failure("Navigation timeout exceeded 30000ms")
        assert result.classification_id == 5

    def test_404_pattern_matches(self):
        """'404' error → classification 5."""
        result = classify_failure("HTTP 404 — page not found")
        assert result.classification_id == 5

    def test_500_pattern_matches(self):
        """'500' error → classification 5."""
        result = classify_failure("HTTP 500 — internal server error")
        assert result.classification_id == 5


class TestClassification6Hallucination:
    """Test 6: element_not_in_snapshot → classification 6, fix_target="regenerate".

    This is the NEW classification per spec §9.1 (DeepSeek suggestion).
    Detects LLM hallucination: case references element not in snapshot.
    """

    def test_element_not_in_snapshot_pattern_matches(self):
        """'element not in snapshot' error → classification 6 (regenerate)."""
        result = classify_failure("Element not in snapshot: button 'FooBar' missing")
        assert result.classification_id == 6
        assert result.classification_name == "element_not_in_snapshot"
        assert result.fix_target == "regenerate"
        assert result.fix_layer == "Re-generate"

    def test_hallucinated_element_pattern_matches(self):
        """'hallucinated element' error → classification 6."""
        result = classify_failure("Hallucinated element detected in step 3")
        assert result.classification_id == 6

    def test_referenced_non_existent_pattern_matches(self):
        """'referenced non-existent' error → classification 6.

        Pattern: ``referenced.*non-existent`` (spec §9.1, classification 6).
        The pattern requires the past-tense form 'referenced' to appear
        before 'non-existent' in the error message.
        """
        result = classify_failure("Step referenced non-existent button 'BarBaz'")
        assert result.classification_id == 6

    def test_hallucination_detected_via_check_12_re_run(self):
        """Even without explicit 'not in snapshot' error message, the
        classifier re-runs Check 12 to detect hallucination by comparing
        case element references against snapshot labels.
        """
        # Case references a button "FakeButton" that is NOT in snapshot
        case = _case(
            steps=[
                _step(1, "Click header menu 'Home'"),
                _step(2, "Click 'FakeButton' button"),  # not in snapshot
                _step(3, "Verify the page"),
                _step(4, "Verify the row"),
            ],
            page="TestPage",
        )
        snapshot = _snapshot_with_labels("TestPage", ["Home", "Add", "Save"])
        intent_hints = _intent_hints_with_labels("TestPage", ["Home", "Add"])

        # Generic error message that does NOT match any hallucination regex.
        # The Check 12 re-run should still catch the hallucination.
        result = classify_failure(
            "Step 2 failed for some reason",
            case=case,
            snapshot=snapshot,
            intent_hints=intent_hints,
        )
        assert result.classification_id == 6
        assert "FakeButton" in result.evidence

    def test_hallucination_not_detected_when_no_snapshot_provided(self):
        """Without snapshot/intent_hints, hallucination can't be verified
        — should NOT false-positive (return a different classification).
        """
        case = _case(
            steps=[
                _step(1, "Click header menu 'Home'"),
                _step(2, "Click 'FakeButton' button"),
                _step(3, "Verify the page"),
                _step(4, "Verify the row"),
            ],
            page="TestPage",
        )
        # No snapshot, no intent_hints → cannot verify hallucination
        result = classify_failure("Some other error happened", case=case)
        # Should NOT be classification 6 (no snapshot to verify against)
        assert result.classification_id != 6


class TestClassification7TimeoutWaiting:
    """Test 7: timeout_waiting → classification 7, fix_target="template"."""

    def test_timeout_waiting_pattern_matches(self):
        """'timeout waiting for selector' error → classification 7 (template)."""
        result = classify_failure("Timeout waiting for selector 'button'")
        assert result.classification_id == 7
        assert result.classification_name == "timeout_waiting"
        assert result.fix_target == "template"
        assert result.fix_layer == "Layer 2-3"

    def test_exceeded_ms_pattern_matches(self):
        """'exceeded 30000ms' error → classification 7."""
        result = classify_failure("Timeout exceeded 30000ms during wait")
        assert result.classification_id == 7

    def test_waiting_for_selector_pattern_matches(self):
        """'waiting for selector' error → classification 7."""
        result = classify_failure("Error while waiting for selector to appear")
        assert result.classification_id == 7


class TestClassification8ChineseText:
    """Test 8: chinese_text → classification 8, fix_target="generator"."""

    def test_chinese_text_in_action_triggers_classification(self):
        """Case with Chinese characters in action text → classification 8."""
        case = _case(
            steps=[
                _step(1, "Click header menu 'Home'"),
                _step(2, "点击 '保存' 按钮"),  # Chinese: "Click 'Save' button"
                _step(3, "Verify the page"),
                _step(4, "Verify the row"),
            ],
        )
        result = classify_failure("Step 2 failed", case=case)
        assert result.classification_id == 8
        assert result.classification_name == "chinese_text"
        assert result.fix_target == "generator"
        assert result.fix_layer == "Generator"

    def test_no_chinese_text_does_not_trigger_classification_8(self):
        """Case with English-only action text does NOT trigger classification 8."""
        case = _case()  # All English by default
        result = classify_failure("Some error occurred", case=case)
        assert result.classification_id != 8


# ── Priority resolution test (Test 9) ───────────────────────────────────────


class TestPriorityResolution:
    """Test 9: When error matches multiple classifications, priority decides.

    Per spec §9.1: priority order (highest first):
        6 (hallucination) > 4 (routing) > 5 (page load) > 1 (button)
        > 7 (timeout) > 2 (validation) > 3 (steps) > 8 (Chinese)
    """

    def test_hallucination_wins_over_button_not_found(self):
        """Error matching BOTH 1 (button not found) and 6 (hallucination)
        → classification 6 wins (hallucination higher priority).
        """
        # Error message that matches both classification 1 ("button ... not found")
        # and classification 6 ("not in snapshot")
        error_msg = "button 'FooBar' not found — element not in snapshot"
        result = classify_failure(error_msg)
        assert result.classification_id == 6, (
            "Hallucination (6) should win over button_not_found (1) by priority"
        )

    def test_routing_wins_over_page_load(self):
        """Error matching BOTH 4 (routing) and 5 (page load) → 4 wins."""
        # Construct an error that matches both 4 and 5 patterns
        # Pattern 4: "MCP.*routing.*error"
        # Pattern 5: "navigation.*timeout"
        error_msg = "MCP routing error caused navigation timeout"
        result = classify_failure(error_msg)
        assert result.classification_id == 4, (
            "Routing (4) should win over page_didnt_load (5) by priority"
        )

    def test_page_load_wins_over_button_not_found(self):
        """Error matching BOTH 5 (page load) and 1 (button) → 5 wins."""
        # Pattern 1: "button.*not found"
        # Pattern 5: "page.*did not load"
        error_msg = "Page did not load: button not found on page"
        result = classify_failure(error_msg)
        assert result.classification_id == 5, (
            "Page load (5) should win over button_not_found (1) by priority"
        )

    def test_button_wins_over_timeout(self):
        """Error matching BOTH 1 (button) and 7 (timeout) → 1 wins."""
        # Pattern 1: "button.*not found"
        # Pattern 7: "timeout.*waiting"
        error_msg = "button not found — timeout waiting for selector"
        result = classify_failure(error_msg)
        assert result.classification_id == 1, (
            "Button (1) should win over timeout (7) by priority"
        )

    def test_timeout_wins_over_validation(self):
        """Error matching BOTH 7 (timeout) and 2 (validation) → 7 wins."""
        # Pattern 2: "validation.*not triggered"
        # Pattern 7: "timeout.*waiting"
        error_msg = "Timeout waiting for validation not triggered"
        result = classify_failure(error_msg)
        assert result.classification_id == 7, (
            "Timeout (7) should win over validation (2) by priority"
        )

    def test_validation_wins_over_case_too_short(self):
        """Error matching BOTH 2 (validation) and 3 (case too short) → 2 wins."""
        # Pattern 2: "validation.*not triggered"
        # Pattern 3: "degenerate case"
        error_msg = "Validation not triggered — degenerate case with 2 steps"
        result = classify_failure(error_msg)
        assert result.classification_id == 2, (
            "Validation (2) should win over case_too_short (3) by priority"
        )


# ── Multi-failure case classification (Test 10) ──────────────────────────────


class TestClassifyCaseFailure:
    """Test 10: classify_case_failure with multiple failed steps → multiple
    classifications (one per failed step).
    """

    def test_multiple_failed_steps_produce_multiple_classifications(self):
        """A case with 3 failed steps → 3 classifications."""
        case = _case()
        execution_result = {
            "status": "failed",
            "failed_steps": [
                {
                    "step_no": 1,
                    "error": "button not found: Save",
                    "action": "Click 'Save' button",
                },
                {
                    "step_no": 3,
                    "error": "Timeout waiting for selector",
                    "action": "Verify the form",
                },
                {
                    "step_no": 5,
                    "error": "Validation not triggered",
                    "action": "Submit form",
                },
            ],
        }
        results = classify_case_failure(case, execution_result)
        assert len(results) == 3
        # Each failed step → one classification
        ids = [r.classification_id for r in results]
        assert 1 in ids  # button_not_found from step 1
        assert 7 in ids  # timeout_waiting from step 3
        assert 2 in ids  # validation_not_triggered from step 5

    def test_no_failed_steps_returns_empty_list(self):
        """Execution result with status=passed → empty list."""
        case = _case()
        execution_result = {"status": "passed", "failed_steps": []}
        results = classify_case_failure(case, execution_result)
        assert results == []

    def test_no_failed_steps_field_falls_back_to_case_error(self):
        """If failed_steps is missing, fall back to case-level error message."""
        case = _case()
        execution_result = {
            "status": "failed",
            "error": "Page did not load after navigation",
        }
        results = classify_case_failure(case, execution_result)
        assert len(results) == 1
        assert results[0].classification_id == 5

    def test_hallucination_added_once_for_case(self):
        """If hallucination is detected (via Check 12 re-run), it's added
        only ONCE for the whole case, not per failed step.
        """
        case = _case(
            steps=[
                _step(1, "Click header menu 'Home'"),
                _step(2, "Click 'FakeButton' button"),  # hallucination
                _step(3, "Verify the page"),
                _step(4, "Verify the row"),
            ],
            page="TestPage",
        )
        snapshot = _snapshot_with_labels("TestPage", ["Home", "Add", "Save"])
        intent_hints = _intent_hints_with_labels("TestPage", ["Home", "Add"])

        execution_result = {
            "status": "failed",
            "failed_steps": [
                {"step_no": 2, "error": "Step failed", "action": "Click 'FakeButton' button"},
            ],
        }
        results = classify_case_failure(case, execution_result, snapshot, intent_hints)
        # Should have: 1 from step error + 1 hallucination (added once)
        # The step error is generic so it falls back to classification 1,
        # but the hallucination should ALSO be detected via Check 12.
        hallucination_count = sum(1 for r in results if r.classification_id == 6)
        assert hallucination_count == 1, (
            "Hallucination should be added exactly once per case"
        )

    def test_chinese_text_added_once_for_case(self):
        """If Chinese text is detected, it's added only once per case."""
        case = _case(
            steps=[
                _step(1, "Click header menu 'Home'"),
                _step(2, "点击 '保存' 按钮"),  # Chinese
                _step(3, "Verify the page"),
                _step(4, "Verify the row"),
            ],
        )
        execution_result = {
            "status": "failed",
            "failed_steps": [
                {"step_no": 1, "error": "button not found", "action": "Click 'Home'"},
            ],
        }
        results = classify_case_failure(case, execution_result)
        chinese_count = sum(1 for r in results if r.classification_id == 8)
        assert chinese_count == 1, (
            "Chinese text classification should be added exactly once per case"
        )


# ── Fix-layer routing (Test 11) ──────────────────────────────────────────────


class TestRouteToFixLayer:
    """Test 11: route_to_fix_layer returns correct layer name for each
    classification.
    """

    @pytest.mark.parametrize(
        "classification_id,expected_layer",
        [
            (1, "Layer 2-3"),       # button_not_found → template
            (2, "Layer 0"),          # validation_not_triggered → ast
            (3, "Generator"),        # case_too_short → generator
            (4, "MCP"),              # wrong_project_routing → mcp_config
            (5, "Env"),              # page_didnt_load → environment
            (6, "Re-generate"),      # element_not_in_snapshot → regenerate
            (7, "Layer 2-3"),        # timeout_waiting → template
            (8, "Generator"),        # chinese_text → generator
        ],
    )
    def test_route_returns_correct_layer_for_each_classification(
        self, classification_id, expected_layer
    ):
        """Each classification 1-8 routes to its expected fix layer."""
        # Build a FailureClassification by triggering the corresponding error
        error_messages = {
            1: "button not found",
            2: "validation not triggered",
            3: "only 2 steps in case",
            4: "project mismatch detected",
            5: "page did not load",
            6: "element not in snapshot",
            7: "timeout waiting for selector",
            8: "",  # Special: requires case with Chinese text
        }
        if classification_id == 8:
            case = _case(steps=[_step(1, "点击 '保存' 按钮")])
            classification = classify_failure(error_messages[8], case=case)
        else:
            classification = classify_failure(error_messages[classification_id])
        assert classification.classification_id == classification_id
        layer = route_to_fix_layer(classification)
        assert layer == expected_layer


# ── Unknown error fallback (Test 12) ─────────────────────────────────────────


class TestUnknownErrorFallback:
    """Test 12: Unknown error → default classification (button_not_found,
    lowest priority fallback)."""

    def test_unknown_error_falls_back_to_button_not_found(self):
        """Error that doesn't match any pattern → classification 1
        (button_not_found, the most common failure type per spec §13.4).
        """
        result = classify_failure("An unknown error occurred with no matching pattern")
        assert result.classification_id == 1
        assert result.classification_name == "button_not_found"
        assert result.fix_target == "template"

    def test_empty_error_message_falls_back_to_button_not_found(self):
        """Empty error message → classification 1 (fallback)."""
        result = classify_failure("")
        assert result.classification_id == 1
        # Should still produce a valid evidence string
        assert result.evidence

    def test_none_case_does_not_crash(self):
        """Passing case=None should not crash — only regex matching runs."""
        result = classify_failure("button not found", case=None)
        assert result.classification_id == 1


# ── Serialization test ────────────────────────────────────────────────────────


class TestSerialization:
    """Verify FailureClassification.to_dict() produces JSON-serializable output."""

    def test_to_dict_contains_all_required_fields(self):
        """to_dict() output has all 6 required fields per spec."""
        result = classify_failure("button not found")
        d = result.to_dict()
        assert "classification_id" in d
        assert "classification_name" in d
        assert "fix_target" in d
        assert "fix_layer" in d
        assert "evidence" in d
        assert "suggested_action" in d
        assert isinstance(d["classification_id"], int)
        assert isinstance(d["classification_name"], str)
        assert isinstance(d["fix_target"], str)
        assert isinstance(d["fix_layer"], str)
        assert isinstance(d["evidence"], str)
        assert isinstance(d["suggested_action"], str)

    def test_to_dict_is_json_serializable(self):
        """to_dict() output must be JSON-serializable (no dataclass leftovers)."""
        import json
        result = classify_failure("button not found")
        d = result.to_dict()
        # Should not raise
        json_str = json.dumps(d)
        assert json.loads(json_str) == d
