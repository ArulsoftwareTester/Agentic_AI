"""Unit tests for check_14_search_verify_consistency (spec §6.6).

Verifies that the search-aware verify consistency check correctly:
- PASSes when search steps reference real search boxes + fields
- REJECTs hallucinated search_inventory_ref / search_field references
- REJECTs click_search steps whose search box has no search_button_label
- Ignores non-search steps (no meta.is_search_step)
- PASSes when search_inventory is None (backward compatibility)
- Handles wildcard searchable_fields, pages-wrapper form, case-insensitive
  field matching, and verify_result steps (which omit search_inventory_ref)

Tested module: scripts/semantic_harness/_70_supervision/supervision_gate.py
Spec: .trae/specs/harness-search-aware-verify/spec.md §6.5 (meta field),
      §6.6 (check_14)
"""
from __future__ import annotations

import sys
from pathlib import Path

# Add scripts/ to sys.path so the semantic_harness package is importable.
# The root tests/conftest.py adds PROJECT_ROOT and src/ but NOT scripts/.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import pytest

from semantic_harness._70_supervision.supervision_gate import (
    CheckResult,
    check_14_search_verify_consistency,
    run_supervision_gate,
)


# ── Test fixtures (spec §2.1 search inventory schema) ───────────────────────

SEARCH_INVENTORY = {
    "TestSuite": {
        "has_search": True,
        "search_boxes": [
            {
                "id": "sb_1",
                "label": "Test Case ID",
                "form_item_name": "testCaseId",
                "searchable_fields": ["testCaseId"],
                "search_button_label": "Search",
                "reset_button_label": "Reset",
            },
            {
                "id": "sb_2",
                "label": "Test Case Name",
                "form_item_name": "testCaseName",
                "searchable_fields": ["testCaseName"],
                "search_button_label": "Search",
                "reset_button_label": "Reset",
            },
            {
                # Wildcard box — matches any field (spec §3.7 priority 2)
                "id": "sb_wild",
                "label": "Global Search",
                "form_item_name": "keyword",
                "searchable_fields": ["*"],
                "search_button_label": "Search",
            },
            {
                # Box without search_button_label (for negative click_search test)
                "id": "sb_nobutton",
                "label": "No Button Box",
                "form_item_name": "field_x",
                "searchable_fields": ["field_x"],
                # search_button_label intentionally missing
            },
        ],
    },
    "Home": {"has_search": False},
}

# Inventory using the "pages" wrapper form (spec §2.1)
SEARCH_INVENTORY_PAGES_WRAPPER = {
    "project": "testing_coworker",
    "pages": {
        "TestSuite": {
            "has_search": True,
            "search_boxes": [
                {
                    "id": "sb_1",
                    "label": "Test Case ID",
                    "form_item_name": "testCaseId",
                    "searchable_fields": ["testCaseId"],
                    "search_button_label": "Search",
                },
            ],
        },
    },
}


def _step(step_no: int, action: str, meta: dict | None = None) -> dict:
    """Build a minimal step dict for tests."""
    s = {
        "step_no": step_no,
        "action": action,
        "expected": "",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "covers_rules": [],
    }
    if meta is not None:
        s["meta"] = meta
    return s


def _search_meta(
    *,
    search_field: str = "testCaseName",
    ref: str = "sb_2",
    action_type: str = "fill",
) -> dict:
    """Build a search-step meta dict (spec §6.5)."""
    return {
        "is_search_step": True,
        "search_field": search_field,
        "search_inventory_ref": ref,
        "search_action_type": action_type,
    }


def _case(steps: list, *, case_name: str = "TC-1", page: str = "TestSuite") -> dict:
    """Build a minimal case dict for tests."""
    return {
        "case_name": case_name,
        "scenario_id": "P1",
        "scenario_name": "Test",
        "steps": steps,
        "page": page,
        "covers_rules": [],
        "module": "",
    }


# ── Required tests ───────────────────────────────────────────────────────────


class TestCheck14ValidSearchFieldPasses:
    """Test that valid search field references PASS."""

    def test_valid_fill_step_passes(self):
        """Search step with valid ref + field → PASS."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into the 'Test Case Name' search field",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="fill"),
            ),
            _step(3, "Verify the table shows 1 row"),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed
        assert result.severity == "reject"
        assert result.failed_cases == []

    def test_valid_click_search_step_passes(self):
        """click_search step with valid ref + button_label → PASS."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Click 'Search' button",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="click_search"),
            ),
            _step(3, "Verify the table shows 1 row"),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_valid_reset_step_passes(self):
        """reset step with valid ref → PASS."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Click 'Reset' button",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="reset"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_multiple_valid_search_steps_pass(self):
        """Multiple search steps (fill + click + verify + reset) all valid → PASS."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="fill"),
            ),
            _step(
                3,
                "Click 'Search' button",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="click_search"),
            ),
            _step(
                4,
                "Verify the table shows 1 row",
                meta={"is_search_step": True, "search_action_type": "verify_result"},
            ),
            _step(
                5,
                "Click 'Reset' button",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="reset"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed


class TestCheck14HallucinatedSearchFieldRejected:
    """Test that hallucinated search field references are REJECTED."""

    def test_hallucinated_search_inventory_ref_rejected(self):
        """search_inventory_ref not in inventory → REJECT."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="testCaseName",
                                  ref="sb_nonexistent",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert not result.passed
        assert result.severity == "reject"
        assert any("sb_nonexistent" in f for f in result.failed_cases)

    def test_hallucinated_search_field_rejected(self):
        """search_field not in searchable_fields → REJECT."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="hallucinated_field",
                                  ref="sb_2",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert not result.passed
        assert result.severity == "reject"
        assert any("hallucinated_field" in f for f in result.failed_cases)

    def test_click_search_without_button_label_rejected(self):
        """click_search step referencing box without search_button_label → REJECT."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Click 'Search' button",
                meta=_search_meta(search_field="field_x",
                                  ref="sb_nobutton",
                                  action_type="click_search"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert not result.passed
        assert result.severity == "reject"
        assert any("search_button_label" in f for f in result.failed_cases)

    def test_valid_ref_on_wrong_page_rejected(self):
        """ref exists in inventory but on a different page → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="testCaseName",
                                  ref="sb_2",
                                  action_type="fill"),
            ),
        ]
        # Case page is Home, which has no search boxes → sb_2 not found
        case = _case(steps, page="Home")
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert not result.passed
        assert any("sb_2" in f for f in result.failed_cases)


class TestCheck14NonSearchStepIgnored:
    """Test that non-search steps are ignored (no meta or is_search_step=False)."""

    def test_step_without_meta_ignored(self):
        """Step without meta field → ignored, PASS."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(2, "Click 'Add' button"),  # No meta
            _step(3, "Verify the form appears"),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_step_with_is_search_step_false_ignored(self):
        """Step with meta.is_search_step=False → ignored, PASS."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Click 'Add' button",
                meta={"is_search_step": False, "search_field": "anything",
                      "search_inventory_ref": "nonexistent"},
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_mixed_search_and_non_search_steps(self):
        """Mix of search and non-search steps; only search steps verified."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(2, "Click 'Add' button"),  # Non-search, no meta
            _step(
                3,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="fill"),
            ),
            _step(4, "Verify the table shows 1 row"),  # Non-search
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed


class TestCheck14NoneInventoryPasses:
    """Test that search_inventory=None → PASS (backward compatibility)."""

    def test_none_inventory_passes(self):
        """search_inventory=None → PASS (skip)."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="anything",
                                  ref="nonexistent",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], None)
        assert result.passed
        assert result.severity == "reject"
        assert "skipped" in result.message.lower()

    def test_empty_inventory_passes(self):
        """Empty dict inventory → PASS (skip)."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="anything",
                                  ref="nonexistent",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], {})
        assert result.passed


# ── Additional coverage: wildcard, pages-wrapper, field matching ────────────


class TestCheck14WildcardFields:
    """Wildcard ``"*"`` in searchable_fields matches any search_field."""

    def test_wildcard_matches_any_field(self):
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="anyRandomField",
                                  ref="sb_wild",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_wildcard_click_search_passes(self):
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Click 'Search' button",
                meta=_search_meta(search_field="anyField",
                                  ref="sb_wild",
                                  action_type="click_search"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed


class TestCheck14PagesWrapperForm:
    """The ``pages``-wrapper inventory form (spec §2.1) is supported."""

    def test_pages_wrapper_valid_ref_passes(self):
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="testCaseId",
                                  ref="sb_1",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency(
            [case], SEARCH_INVENTORY_PAGES_WRAPPER
        )
        assert result.passed

    def test_pages_wrapper_hallucinated_ref_rejected(self):
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="testCaseId",
                                  ref="sb_nonexistent",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency(
            [case], SEARCH_INVENTORY_PAGES_WRAPPER
        )
        assert not result.passed


class TestCheck14FieldMatching:
    """Field matching is case-insensitive and tolerant of separators."""

    def test_case_insensitive_field_match(self):
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="TESTCASENAME",
                                  ref="sb_2",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_separator_tolerant_field_match(self):
        # "Test Case Name" (spaces) matches searchable_fields=["testCaseName"]
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="Test Case Name",
                                  ref="sb_2",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_substring_field_match_short_target(self):
        # Short target "Name" matches searchable_fields=["testCaseName"]
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="Name",
                                  ref="sb_2",
                                  action_type="fill"),
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed


class TestCheck14VerifyResultStep:
    """verify_result steps omit search_inventory_ref per spec §6.5.

    These steps should PASS check_14 because checks 1 & 2 only apply
    when ``search_inventory_ref`` is present.
    """

    def test_verify_result_without_ref_passes(self):
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Verify the table shows 1 row",
                meta={"is_search_step": True,
                      "search_action_type": "verify_result"},
            ),
        ]
        case = _case(steps)
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed

    def test_verify_result_with_invalid_inventory_passes(self):
        # verify_result step doesn't need ref/field checks; even if inventory
        # has no matching boxes, it passes.
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Verify the table shows 0 rows",
                meta={"is_search_step": True,
                      "search_action_type": "verify_result"},
            ),
        ]
        case = _case(steps, page="UnknownPage")
        result = check_14_search_verify_consistency([case], SEARCH_INVENTORY)
        assert result.passed


# ── Integration: run_supervision_gate end-to-end ────────────────────────────


class TestRunSupervisionGateWithCheck14:
    """Verify check_14 is registered in run_supervision_gate."""

    def test_report_contains_check_14(self):
        case = _case([
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="testCaseName", ref="sb_2",
                                  action_type="fill"),
            ),
            _step(3, "Verify the table shows 1 row"),
        ])
        report = run_supervision_gate(
            cases=[case],
            rules=[],
            snapshot={},
            intent_hints={},
            search_inventory=SEARCH_INVENTORY,
        )
        check_14 = next(
            (c for c in report.checks if c.check_id == 14), None
        )
        assert check_14 is not None
        assert check_14.check_name == "Search-verify consistency"
        assert check_14.passed

    def test_report_blocked_when_check_14_fails(self):
        """When check_14 REJECTs, the report is blocked."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="hallucinated",
                                  ref="sb_nonexistent",
                                  action_type="fill"),
            ),
            _step(3, "Verify the table shows 1 row"),
        ]
        case = _case(steps)
        report = run_supervision_gate(
            cases=[case],
            rules=[],
            snapshot={},
            intent_hints={},
            search_inventory=SEARCH_INVENTORY,
        )
        check_14 = next(c for c in report.checks if c.check_id == 14)
        assert not check_14.passed
        assert check_14.severity == "reject"
        assert report.blocked is True

    def test_no_search_inventory_does_not_block(self):
        """search_inventory=None → check_14 passes, does not block delivery."""
        steps = [
            _step(1, "Click header menu 'Test Suite'"),
            _step(
                2,
                "Fill 'x' into search field",
                meta=_search_meta(search_field="anything",
                                  ref="nonexistent",
                                  action_type="fill"),
            ),
            _step(3, "Verify the table shows 1 row"),
        ]
        case = _case(steps)
        report = run_supervision_gate(
            cases=[case],
            rules=[],
            snapshot={},
            intent_hints={},
            search_inventory=None,  # No inventory
        )
        check_14 = next(c for c in report.checks if c.check_id == 14)
        assert check_14.passed
