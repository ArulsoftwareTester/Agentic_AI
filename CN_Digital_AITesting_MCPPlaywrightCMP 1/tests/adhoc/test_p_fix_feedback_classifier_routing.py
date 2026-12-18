"""Unit tests for feedback_classifier routing_error classification (Class 9).

Verifies that routing-related errors are classified as classification 9
(routing_error), NOT as classification 1 (button_not_found) — even though
"Select not found" matches both patterns, the higher-priority routing_error
classification (9) should win.

Added 2026-08-11 as part of P-Fix-SelectMenuItemRoute harness integration.
"""
import pytest

from semantic_harness._70_supervision.feedback_classifier import (
    classify_failure,
    _CLASSIFICATIONS,
    _CLASSIFICATION_PATTERNS,
    _PRIORITY_ORDER,
    _ID_TO_LETTER,
)


# ── Classification registry ──────────────────────────────────────────────────

class TestClassificationRegistry:
    """Verify the routing_error classification is properly registered."""

    def test_classification_9_exists(self):
        assert 9 in _CLASSIFICATIONS

    def test_classification_9_name(self):
        assert _CLASSIFICATIONS[9]["name"] == "routing_error"

    def test_classification_9_fix_target(self):
        assert _CLASSIFICATIONS[9]["fix_target"] == "nl_tools_registry"

    def test_classification_9_letter_is_C(self):
        assert _ID_TO_LETTER[9] == "C"

    def test_classification_9_in_priority_order(self):
        assert 9 in _PRIORITY_ORDER

    def test_classification_9_higher_priority_than_1(self):
        # routing_error (9) must come BEFORE button_not_found (1) so that
        # "Select not found" matches routing_error, not button_not_found.
        assert _PRIORITY_ORDER.index(9) < _PRIORITY_ORDER.index(1)


# ── Pattern matching ────────────────────────────────────────────────────────

class TestRoutingErrorPatterns:
    """Verify routing error patterns match the right error messages."""

    def test_select_not_found_matches_classification_9(self):
        patterns = _CLASSIFICATION_PATTERNS[9]
        msg = "Select not found (label='project navigator')"
        assert any(p.search(msg) for p in patterns)

    def test_unsupported_select_action_matches_classification_9(self):
        patterns = _CLASSIFICATION_PATTERNS[9]
        msg = "Unsupported target type for select action: menu_item"
        assert any(p.search(msg) for p in patterns)

    def test_unsupported_form_click_matches_classification_9(self):
        patterns = _CLASSIFICATION_PATTERNS[9]
        msg = "Unsupported target type for form click: button"
        assert any(p.search(msg) for p in patterns)

    def test_key_error_select_matches_classification_9(self):
        patterns = _CLASSIFICATION_PATTERNS[9]
        msg = "KeyError: 'select'"
        assert any(p.search(msg) for p in patterns)


# ── classify_failure integration ─────────────────────────────────────────────

class TestClassifyFailure:
    """Verify classify_failure returns routing_error for routing errors."""

    def test_select_not_found_classified_as_routing_error(self):
        result = classify_failure(
            error_message="Select not found (label='project navigator')",
            case=None,
            snapshot=None,
            intent_hints=None,
        )
        assert result.classification_id == 9
        assert result.classification_name == "routing_error"
        assert result.classification_letter == "C"
        assert result.fix_target == "nl_tools_registry"

    def test_unsupported_select_action_classified_as_routing_error(self):
        result = classify_failure(
            error_message="Unsupported target type for select action: menu_item",
            case=None,
            snapshot=None,
            intent_hints=None,
        )
        assert result.classification_id == 9

    def test_key_error_select_classified_as_routing_error(self):
        result = classify_failure(
            error_message="KeyError: 'select'",
            case=None,
            snapshot=None,
            intent_hints=None,
        )
        assert result.classification_id == 9

    def test_timeout_still_classified_as_timeout(self):
        # Timeout errors should NOT be misclassified as routing errors.
        result = classify_failure(
            error_message="Timeout 5000ms exceeded waiting for selector",
            case=None,
            snapshot=None,
            intent_hints=None,
        )
        assert result.classification_id == 7  # timeout_waiting

    def test_routing_error_higher_priority_than_button_not_found(self):
        # "Select not found" matches BOTH button_not_found (1) and
        # routing_error (9). routing_error (9) has higher priority.
        result = classify_failure(
            error_message="Select not found (label='project navigator')",
            case=None,
            snapshot=None,
            intent_hints=None,
        )
        # Must be 9 (routing_error), NOT 1 (button_not_found)
        assert result.classification_id == 9

    def test_suggested_action_references_executor_routing_knowledge(self):
        result = classify_failure(
            error_message="Select not found (label='project navigator')",
            case=None,
            snapshot=None,
            intent_hints=None,
        )
        assert "executor_routing_knowledge" in result.suggested_action
        assert "nl_tools_registry" in result.suggested_action


# ── to_dict serialization ────────────────────────────────────────────────────

class TestSerialization:
    """Verify routing_error classification serializes correctly."""

    def test_to_dict_includes_all_fields(self):
        result = classify_failure(
            error_message="Select not found (label='project navigator')",
            case=None,
            snapshot=None,
            intent_hints=None,
        )
        d = result.to_dict()
        assert d["classification_id"] == 9
        assert d["classification_letter"] == "C"
        assert d["classification_name"] == "routing_error"
        assert d["fix_target"] == "nl_tools_registry"
        assert "executor_routing_knowledge" in d["suggested_action"]
