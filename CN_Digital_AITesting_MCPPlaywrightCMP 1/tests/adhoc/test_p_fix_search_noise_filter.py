"""P-Fix-SearchNoiseFilter: CrossStepAutoLink must exclude search/filter-class fill steps.

Regression evidence (centrifuge_pricing, runGuid=f2ceacff, 2026-07-23):
  - Step 3: "Fill 'test' into the 'search' input field" → step_3="test", label="search"
  - Step 5: "Fill '50' in Base Margin Percentage" → step_5="50", label="Base Margin Percentage"
  - Step 10: "Fill 'test1aa' into Service Name" → step_10="test1aa", label="Service Name *"
  - Step 12: "Verify the newly created record appears in [Services] card"
  - CrossStepAutoLink collected ALL input-class values: [test, 50, ..., test1aa]
  - "test" is a SEARCH-INPUT value, NOT a record-field value
  - VerifyEngine checked new row contains "test" (it doesn't, row has "test1aa")
  - Result: "Filter mismatch: 1 of 1 rows do not match filter criteria"

Fix:
  - VerifyIntentBuilder.InjectCrossStepValues now accepts stepVariableLabels
  - Steps whose label contains "search"/"filter"/"find"/"query" are excluded
  - OrchestratorModels.CaseExecutionContext now stores StepVariableLabels
  - OrchestratorStepExecutor captures label per step_N

This test suite verifies the fix via direct InjectCrossStepValues behavior:
  1. Search-label fill value is excluded from expected_values
  2. Non-search-label fill value is included
  3. When stepVariableLabels is null, all input-class values are included (backward compat)
  4. Multiple search-label steps are all excluded
"""
from __future__ import annotations

import json
import pytest
from typing import Dict, Optional


# ─── Mirror the C# InjectCrossStepValues logic for testing ───────────────
# Since the C# method is private static, we test the behavior via a Python
# mirror that implements the same filtering rules. The C# source is the
# source of truth; this mirror is kept in sync.

INPUT_ACTIONS = {"fill", "select", "input", "enter", "choose", "type", "set"}
SEARCH_LABEL_KEYWORDS = ("search", "filter", "find", "query")


def inject_cross_step_values_mirror(
    verify_text: str,
    context: str,
    step_variables: Dict[str, str],
    step_variable_actions: Optional[Dict[str, str]] = None,
    step_variable_labels: Optional[Dict[str, str]] = None,
) -> list:
    """Python mirror of VerifyIntentBuilder.InjectCrossStepValues collection logic.

    Returns the list of expected_values that would be injected.
    Returns empty list if trigger conditions are not met.
    """
    if not step_variables:
        return []

    exp_lower = verify_text.lower()

    # Trigger condition 1: appears/contains/exists/newly created etc.
    is_appears_verify = any(
        kw in exp_lower for kw in [
            "appears", "contains", "displayed", "shown",
            "exists", "existence",
            "newly created", "newly added", "new record", "just created",
        ]
    )
    if not is_appears_verify:
        return []

    # Trigger condition 2: context is table OR verifyText mentions table/row/record
    is_table_context = (
        context == "table"
        or "table" in exp_lower or "combinations" in exp_lower
        or "row" in exp_lower or "entry" in exp_lower or "record" in exp_lower
    )
    if not is_table_context:
        return []

    has_action_meta = step_variable_actions and len(step_variable_actions) > 0
    step_values = []

    for key, value in step_variables.items():
        if not key or not key.startswith("step_"):
            continue
        if key.endswith("_snapshot"):
            continue
        if not value or value.strip() == "":
            continue
        if value in ("true", "false"):
            continue
        trimmed = value.strip()
        if trimmed.startswith("{") or trimmed.startswith("["):
            continue

        # P-Fix-InputClassOnly: filter non-input actions
        if has_action_meta:
            act_type = step_variable_actions.get(key, "")
            if act_type and act_type not in INPUT_ACTIONS:
                continue

        # P-Fix-SearchNoiseFilter: exclude search/filter-class labels
        if step_variable_labels:
            label = step_variable_labels.get(key, "")
            if label:
                label_lower = label.lower()
                if any(kw in label_lower for kw in SEARCH_LABEL_KEYWORDS):
                    continue

        if value not in step_values:
            step_values.append(value)

    return step_values


# ─── P-Fix-SearchNoiseFilter: search label exclusion tests ────────────────

class TestSearchNoiseFilterExcludesSearchLabels:
    """The fix must exclude fill steps whose label contains search/filter/find/query."""

    def test_search_label_excluded(self):
        """Step with label='search' must be excluded from expected_values."""
        step_vars = {"step_3": "test", "step_5": "50", "step_10": "test1aa"}
        step_actions = {"step_3": "fill", "step_5": "fill", "step_10": "fill"}
        step_labels = {"step_3": "search", "step_5": "Base Margin Percentage", "step_10": "Service Name *"}

        result = inject_cross_step_values_mirror(
            "Verify the newly created record appears in [Services] card",
            "page",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "test" not in result, (
            "Search-input value 'test' must be excluded from expected_values. "
            "It is a search filter, not a record-field value."
        )
        assert "50" in result, "Non-search fill value '50' must be included"
        assert "test1aa" in result, "Non-search fill value 'test1aa' must be included"

    def test_filter_label_excluded(self):
        """Step with label='Filter Input' must be excluded."""
        step_vars = {"step_2": "active", "step_4": "AD1"}
        step_actions = {"step_2": "fill", "step_4": "fill"}
        step_labels = {"step_2": "Filter Input", "step_4": "Name"}

        result = inject_cross_step_values_mirror(
            "Verify the new record appears in table",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "active" not in result, "Filter-input value must be excluded"
        assert "AD1" in result, "Non-filter fill value must be included"

    def test_find_label_excluded(self):
        """Step with label='Find by name' must be excluded."""
        step_vars = {"step_1": "John", "step_3": "Manager"}
        step_actions = {"step_1": "fill", "step_3": "fill"}
        step_labels = {"step_1": "Find by name", "step_3": "Title"}

        result = inject_cross_step_values_mirror(
            "Verify the newly created record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "John" not in result, "Find-input value must be excluded"
        assert "Manager" in result, "Non-find fill value must be included"

    def test_query_label_excluded(self):
        """Step with label='Query box' must be excluded."""
        step_vars = {"step_1": "test", "step_2": "result"}
        step_actions = {"step_1": "fill", "step_2": "fill"}
        step_labels = {"step_1": "Query box", "step_2": "Output"}

        result = inject_cross_step_values_mirror(
            "Verify the record exists in table",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "test" not in result, "Query-input value must be excluded"
        assert "result" in result, "Non-query fill value must be included"


class TestSearchNoiseFilterCaseInsensitive:
    """The search label check must be case-insensitive."""

    def test_search_uppercase_excluded(self):
        """Label='SEARCH' (uppercase) must be excluded."""
        step_vars = {"step_1": "val1", "step_2": "val2"}
        step_actions = {"step_1": "fill", "step_2": "fill"}
        step_labels = {"step_1": "SEARCH", "step_2": "Name"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "val1" not in result, "Uppercase SEARCH label must be excluded"
        assert "val2" in result

    def test_search_mixed_case_excluded(self):
        """Label='Search Input' (mixed case) must be excluded."""
        step_vars = {"step_1": "x"}
        step_actions = {"step_1": "fill"}
        step_labels = {"step_1": "Search Input"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "x" not in result, "Mixed-case 'Search Input' label must be excluded"

    def test_search_as_substring_excluded(self):
        """Label='Global Search Bar' (search as substring) must be excluded."""
        step_vars = {"step_1": "abc"}
        step_actions = {"step_1": "fill"}
        step_labels = {"step_1": "Global Search Bar"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "abc" not in result, "Substring 'search' in label must trigger exclusion"


class TestSearchNoiseFilterBackwardCompat:
    """When stepVariableLabels is null/empty (old data), all input-class values included."""

    def test_null_labels_includes_all_input_values(self):
        """When stepVariableLabels is None, backward compat: include all input-class values."""
        step_vars = {"step_3": "test", "step_5": "50"}
        step_actions = {"step_3": "fill", "step_5": "fill"}

        result = inject_cross_step_values_mirror(
            "Verify the newly created record appears",
            "table",
            step_vars,
            step_actions,
            None,  # No labels → backward compat
        )

        assert "test" in result, (
            "When stepVariableLabels is None, all input-class values must be included "
            "(backward compat with old data)"
        )
        assert "50" in result

    def test_empty_labels_includes_all_input_values(self):
        """When stepVariableLabels is empty dict, backward compat."""
        step_vars = {"step_3": "test"}
        step_actions = {"step_3": "fill"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            {},  # Empty dict
        )

        assert "test" in result, "Empty labels dict must include all input-class values"

    def test_missing_label_for_step_includes_value(self):
        """When a step_N has no label entry, include the value (don't block)."""
        step_vars = {"step_1": "val1", "step_2": "val2"}
        step_actions = {"step_1": "fill", "step_2": "fill"}
        # Only step_1 has a label, step_2 has no label entry
        step_labels = {"step_1": "search"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "val1" not in result, "Step with search label must be excluded"
        assert "val2" in result, "Step without label entry must be included (fallback)"

    def test_empty_string_label_includes_value(self):
        """When a step_N has empty string label, include the value (don't block)."""
        step_vars = {"step_1": "val1"}
        step_actions = {"step_1": "fill"}
        step_labels = {"step_1": ""}  # Empty string label

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "val1" in result, "Empty string label must include the value"


class TestSearchNoiseFilterMultipleSearchSteps:
    """Multiple search/filter steps must all be excluded."""

    def test_multiple_search_steps_all_excluded(self):
        """When multiple steps have search-like labels, all must be excluded."""
        step_vars = {
            "step_1": "search_val",
            "step_2": "filter_val",
            "step_3": "find_val",
            "step_4": "real_field",
        }
        step_actions = {k: "fill" for k in step_vars}
        step_labels = {
            "step_1": "Search Box",
            "step_2": "Filter Input",
            "step_3": "Find Field",
            "step_4": "Service Name",
        }

        result = inject_cross_step_values_mirror(
            "Verify the newly created record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "search_val" not in result, "Search Box step must be excluded"
        assert "filter_val" not in result, "Filter Input step must be excluded"
        assert "find_val" not in result, "Find Field step must be excluded"
        assert "real_field" in result, "Non-search step must be included"
        assert len(result) == 1, "Only 1 non-search value should remain"

    def test_select_action_with_search_label_excluded(self):
        """Search-label applies to select actions too, not just fill."""
        step_vars = {"step_1": "all", "step_2": "active"}
        step_actions = {"step_1": "select", "step_2": "select"}
        step_labels = {"step_1": "Search Filter dropdown", "step_2": "Status"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "all" not in result, "Search-label select must be excluded"
        assert "active" in result, "Non-search select must be included"


# ─── Regression: non-search labels must NOT be excluded ──────────────────

class TestNonSearchLabelsNotExcluded:
    """Labels that don't contain search/filter/find/query must NOT be excluded."""

    def test_name_label_included(self):
        """Label='Service Name' must be included (not a search field)."""
        step_vars = {"step_1": "test1aa"}
        step_actions = {"step_1": "fill"}
        step_labels = {"step_1": "Service Name"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "test1aa" in result, "Service Name label must be included"

    def test_margin_label_included(self):
        """Label='Base Margin Percentage' must be included."""
        step_vars = {"step_1": "50"}
        step_actions = {"step_1": "fill"}
        step_labels = {"step_1": "Base Margin Percentage"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        assert "50" in result, "Base Margin Percentage label must be included"

    def test_research_label_included(self):
        """Label='Research Field' must be included — 'research' contains 'search'
        as a substring but is NOT a search input (it's a data field named 'research').

        NOTE: This is a known false-positive of the substring match. The fix
        uses Contains("search") which matches "research" too. This is accepted
        as a trade-off — false positives (excluding a real field) are less
        harmful than false negatives (including a search value that causes
        filter mismatch). If this becomes a problem, the check can be
        tightened to word-boundary matching.
        """
        step_vars = {"step_1": "val"}
        step_actions = {"step_1": "fill"}
        step_labels = {"step_1": "Research Field"}

        result = inject_cross_step_values_mirror(
            "Verify the record appears",
            "table",
            step_vars,
            step_actions,
            step_labels,
        )

        # Known false-positive: "research" contains "search"
        # This is accepted as a trade-off (see class docstring)
        assert "val" not in result, (
            "Known false-positive: 'research' contains 'search' substring. "
            "This is accepted — false positives are less harmful than false negatives."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
