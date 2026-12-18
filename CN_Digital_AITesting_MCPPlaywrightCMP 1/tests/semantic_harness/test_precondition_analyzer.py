"""Unit tests for precondition_analyzer.py — Phase 4F.

Covers:
  - Guard clause pattern matching (requires_suite/case/project/row/login)
  - analyze_handler_preconditions: single handler extraction
  - analyze_handlers_batch: aggregated preconditions across handlers
  - build_precondition_steps: step dict construction
  - inject_precondition_steps: case header insertion + renumbering
  - attach_precondition_to_intent: intent field annotation

Per spec SubTask 4.15.1-4.15.2.
"""
from __future__ import annotations

import pytest

from semantic_harness._65_dryrun.precondition_analyzer import (
    PreconditionInfo,
    analyze_handler_preconditions,
    analyze_handlers_batch,
    attach_precondition_to_intent,
    build_precondition_steps,
    inject_precondition_steps,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def suite_guard_handler():
    """Handler with a suite-id guard clause."""
    return {
        "handler_name": "handleExport",
        "guards": [
            {"condition": "if (!currentSuiteId) { message.warning('Please select a suite'); return; }",
             "action": "return"},
        ],
    }


@pytest.fixture
def case_guard_handler():
    return {
        "handler_name": "handleRun",
        "guards": [
            {"condition": "if (!currentCaseId) { return; }", "action": "return"},
        ],
    }


@pytest.fixture
def project_guard_handler():
    return {
        "handler_name": "handleDelete",
        "guards": [
            {"condition": "if (!currentProjectId) { return; }", "action": "return"},
        ],
    }


@pytest.fixture
def no_guard_handler():
    return {
        "handler_name": "handleClick",
        "guards": [],
    }


# ── analyze_handler_preconditions Tests ────────────────────────────────────

class TestAnalyzeHandlerPreconditions:

    def test_suite_guard_detected(self, suite_guard_handler):
        info = analyze_handler_preconditions(suite_guard_handler)
        assert info.requires_suite is True
        assert "Click first suite in suite list" in info.precondition_steps
        assert "handleExport" in info.matched_handlers

    def test_case_guard_detected(self, case_guard_handler):
        info = analyze_handler_preconditions(case_guard_handler)
        assert info.requires_case is True
        assert "Click first test case in case list" in info.precondition_steps

    def test_project_guard_detected(self, project_guard_handler):
        info = analyze_handler_preconditions(project_guard_handler)
        assert info.requires_project is True
        assert "Click first project in project list" in info.precondition_steps

    def test_no_guards_returns_empty_info(self, no_guard_handler):
        info = analyze_handler_preconditions(no_guard_handler)
        assert info.requires_suite is False
        assert info.requires_case is False
        assert info.requires_project is False
        assert info.precondition_steps == []
        assert "handleClick" in info.matched_handlers

    def test_alternative_suite_var_names_matched(self):
        # Pattern supports suiteId/selectedSuite as alternatives
        handler = {
            "handler_name": "h",
            "guards": [
                {"condition": "if (!suiteId) { return; }", "action": "return"},
            ],
        }
        info = analyze_handler_preconditions(handler)
        assert info.requires_suite is True

    def test_alternative_case_var_names_matched(self):
        handler = {
            "handler_name": "h",
            "guards": [
                {"condition": "if (!testCaseId) { return; }", "action": "return"},
            ],
        }
        info = analyze_handler_preconditions(handler)
        assert info.requires_case is True

    def test_row_selection_guard_detected(self):
        handler = {
            "handler_name": "h",
            "guards": [
                {"condition": "if (!selectedRow) { return; }", "action": "return"},
            ],
        }
        info = analyze_handler_preconditions(handler)
        assert info.requires_row_selection is True
        assert "Select a row in the table" in info.precondition_steps

    def test_login_guard_detected(self):
        handler = {
            "handler_name": "h",
            "guards": [
                {"condition": "if (!loggedInUser) { return; }", "action": "return"},
            ],
        }
        info = analyze_handler_preconditions(handler)
        assert info.requires_login is True

    def test_multiple_guards_in_one_handler(self):
        handler = {
            "handler_name": "h",
            "guards": [
                {"condition": "if (!currentSuiteId) { return; }", "action": "return"},
                {"condition": "if (!currentCaseId) { return; }", "action": "return"},
            ],
        }
        info = analyze_handler_preconditions(handler)
        assert info.requires_suite is True
        assert info.requires_case is True
        assert len(info.precondition_steps) == 2

    def test_empty_guard_condition_skipped(self):
        handler = {
            "handler_name": "h",
            "guards": [{"condition": "", "action": "return"}],
        }
        info = analyze_handler_preconditions(handler)
        assert info.requires_suite is False

    def test_empty_handler_returns_empty_info(self):
        info = analyze_handler_preconditions({})
        assert info.precondition_steps == []
        assert info.matched_handlers == []
        # Empty handler_name is NOT appended (only non-empty names are recorded)


# ── analyze_handlers_batch Tests ───────────────────────────────────────────

class TestAnalyzeHandlersBatch:

    def test_aggregates_preconditions_across_handlers(
        self, suite_guard_handler, case_guard_handler
    ):
        info = analyze_handlers_batch([suite_guard_handler, case_guard_handler])
        assert info.requires_suite is True
        assert info.requires_case is True
        assert len(info.precondition_steps) == 2
        assert "handleExport" in info.matched_handlers
        assert "handleRun" in info.matched_handlers

    def test_deduplicates_precondition_steps(self):
        # Two handlers requiring suite — should produce ONE suite step
        handlers = [
            {"handler_name": "h1", "guards": [
                {"condition": "if (!currentSuiteId) { return; }", "action": "return"}]},
            {"handler_name": "h2", "guards": [
                {"condition": "if (!suiteId) { return; }", "action": "return"}]},
        ]
        info = analyze_handlers_batch(handlers)
        assert info.precondition_steps.count("Click first suite in suite list") == 1

    def test_empty_entries_returns_empty_info(self):
        info = analyze_handlers_batch([])
        assert info.precondition_steps == []
        assert info.matched_handlers == []

    def test_aggregates_matched_handlers_dedup(self):
        handlers = [
            {"handler_name": "h", "guards": [
                {"condition": "if (!currentSuiteId) { return; }", "action": "return"}]},
            {"handler_name": "h", "guards": [
                {"condition": "if (!currentCaseId) { return; }", "action": "return"}]},
        ]
        info = analyze_handlers_batch(handlers)
        # Same handler name appears once
        assert info.matched_handlers.count("h") == 1


# ── build_precondition_steps Tests ─────────────────────────────────────────

class TestBuildPreconditionSteps:

    def test_builds_step_dicts_for_each_precondition(self, suite_guard_handler):
        info = analyze_handler_preconditions(suite_guard_handler)
        steps = build_precondition_steps(info)
        assert len(steps) == 1
        assert steps[0]["action"] == "Click first suite in suite list"
        assert steps[0]["is_precondition"] is True
        assert steps[0]["scenario_id"] == "PRECONDITION"
        assert steps[0]["step_no"] == 0  # placeholder

    def test_empty_precondition_returns_empty_list(self):
        info = PreconditionInfo()
        assert build_precondition_steps(info) == []

    def test_multiple_preconditions_preserves_order(self):
        info = PreconditionInfo(
            requires_suite=True,
            requires_case=True,
            precondition_steps=[
                "Click first suite in suite list",
                "Click first test case in case list",
            ],
        )
        steps = build_precondition_steps(info)
        assert len(steps) == 2
        assert steps[0]["action"].endswith("suite list")
        assert steps[1]["action"].endswith("case list")


# ── inject_precondition_steps Tests ────────────────────────────────────────

class TestInjectPreconditionSteps:

    def test_prepends_precondition_steps_and_renumbers(self, suite_guard_handler):
        case = {
            "case_name": "c1",
            "page": "P",
            "steps": [
                {"step_no": 1, "action": "Click 'Save'"},
                {"step_no": 2, "action": "Verify 'X'"},
            ],
        }
        info = analyze_handler_preconditions(suite_guard_handler)
        new_case = inject_precondition_steps(case, info)

        # Precondition step prepended
        assert len(new_case["steps"]) == 3
        assert new_case["steps"][0]["action"] == "Click first suite in suite list"
        assert new_case["steps"][0]["is_precondition"] is True

        # Steps renumbered (1-based)
        assert new_case["steps"][0]["step_no"] == 1
        assert new_case["steps"][1]["step_no"] == 2
        assert new_case["steps"][2]["step_no"] == 3

        # Original case not mutated
        assert len(case["steps"]) == 2

    def test_no_precondition_steps_returns_original_case(self):
        case = {"case_name": "c", "steps": [{"step_no": 1, "action": "X"}]}
        info = PreconditionInfo()
        new_case = inject_precondition_steps(case, info)
        # No precondition → returns original case (no copy)
        assert new_case is case

    def test_precondition_attached_to_case(self, suite_guard_handler):
        case = {"case_name": "c", "steps": []}
        info = analyze_handler_preconditions(suite_guard_handler)
        new_case = inject_precondition_steps(case, info)
        assert "precondition" in new_case
        assert new_case["precondition"]["requires_suite"] is True


# ── attach_precondition_to_intent Tests ────────────────────────────────────

class TestAttachPreconditionToIntent:

    def test_attaches_precondition_field_to_intent(self, suite_guard_handler):
        intent = {"action": "click", "label": "Export"}
        result = attach_precondition_to_intent(intent, [suite_guard_handler])
        assert "precondition" in result
        assert result["precondition"]["requires_suite"] is True

    def test_returns_same_intent_object(self, suite_guard_handler):
        intent = {"action": "click", "label": "Export"}
        result = attach_precondition_to_intent(intent, [suite_guard_handler])
        # Function mutates intent in place AND returns it
        assert result is intent


# ── Data Model Tests ───────────────────────────────────────────────────────

class TestPreconditionInfoDataModel:

    def test_to_dict_roundtrip(self):
        info = PreconditionInfo(
            requires_suite=True,
            requires_case=False,
            requires_project=True,
            precondition_steps=["Step A", "Step B"],
            matched_handlers=["h1"],
        )
        d = info.to_dict()
        assert d["requires_suite"] is True
        assert d["requires_case"] is False
        assert d["requires_project"] is True
        assert d["precondition_steps"] == ["Step A", "Step B"]
        assert d["matched_handlers"] == ["h1"]

    def test_default_values(self):
        info = PreconditionInfo()
        assert info.requires_suite is False
        assert info.requires_case is False
        assert info.requires_project is False
        assert info.requires_row_selection is False
        assert info.requires_login is False
        assert info.precondition_steps == []
        assert info.matched_handlers == []
