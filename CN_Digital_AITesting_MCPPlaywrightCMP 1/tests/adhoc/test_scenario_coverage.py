"""Unit tests for scenario coverage check + generator — Task 6.

Spec: llm-fallback-classifier-rule-resync (Task 6)

Test coverage:
    1. check_scenario_coverage: 8 scenarios identified from MOCK_COVERAGE_CASES
    2. check_scenario_coverage: default_static cases NOT counted as covered
    3. check_scenario_coverage: report format matches EXPECTED_COVERAGE_REPORT
    4. synthesize_coverage_cases: synthesized cases match EXPECTED_SYNTHESIZED_CASES
    5. synthesize_coverage_cases: iframe_context skipped for ups (no iframe)

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_scenario_coverage.py -v --tb=short
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
# Also add tests/adhoc/ to sys.path so the mock data module can be imported
# directly (tests/adhoc/ has no __init__.py, so `from tests.adhoc.xxx` won't work).
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
_ADHOC = _REPO_ROOT / "tests" / "adhoc"
for _p in [str(_SCRIPTS), str(_ADHOC)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

from semantic_harness._65_dryrun.scenario_coverage_check import (  # noqa: E402
    ALL_SCENARIOS,
    check_scenario_coverage,
)
from semantic_harness._65_dryrun.scenario_coverage_generator import (  # noqa: E402
    SCENARIO_TEMPLATES,
    synthesize_coverage_cases,
)

# Import mock data from the existing mock data module.
from test_scenario_coverage_mock_data import (  # noqa: E402
    EXPECTED_COVERAGE_REPORT,
    EXPECTED_COVERAGE_REPORT_WITH_GAPS,
    EXPECTED_SYNTHESIZED_CASES,
    EXPECTED_SYNTHESIS_SKIP,
    MOCK_COVERAGE_CASES,
    MOCK_NEGATIVE_CASES,
    MOCK_SEMANTIC_SNAPSHOT,
)


# ─────────────────────────────────────────────────────────────────────────────
# check_scenario_coverage: 8 scenarios identified from MOCK_COVERAGE_CASES
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckScenarioCoveragePositive:
    """Verify check_scenario_coverage identifies all 8 scenarios."""

    def test_all_8_scenarios_covered(self):
        """MOCK_COVERAGE_CASES covers all 8 LLM fallback scenarios."""
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)

        assert report["project"] == "testing_coworker"
        assert report["all_covered"] is True
        assert report["missing_scenarios"] == []
        # All 8 scenarios must be in covered_scenarios
        assert set(report["covered_scenarios"]) == set(ALL_SCENARIOS)
        # Canonical order (matches ALL_SCENARIOS tuple)
        assert report["covered_scenarios"] == list(ALL_SCENARIOS)

    def test_covered_scenarios_count(self):
        """Exactly 8 scenarios covered (one per mock case)."""
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert len(report["covered_scenarios"]) == 8

    @pytest.mark.parametrize("scenario", list(ALL_SCENARIOS))
    def test_each_scenario_individually_covered(self, scenario):
        """Each scenario is covered by at least one mock case."""
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert scenario in report["covered_scenarios"], (
            f"scenario {scenario!r} not covered"
        )


# ─────────────────────────────────────────────────────────────────────────────
# check_scenario_coverage: default_static NOT counted as covered
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckScenarioCoverageNegative:
    """Verify default_static cases do NOT count as scenario coverage."""

    def test_no_scenarios_covered_from_negative_cases(self):
        """MOCK_NEGATIVE_CASES (all default_static) -> 0 scenarios covered."""
        report = check_scenario_coverage("testing_coworker", MOCK_NEGATIVE_CASES)

        assert report["project"] == "testing_coworker"
        assert report["all_covered"] is False
        assert report["covered_scenarios"] == []
        # All 8 scenarios are missing
        assert set(report["missing_scenarios"]) == set(ALL_SCENARIOS)
        assert len(report["missing_scenarios"]) == 8

    def test_default_static_not_in_covered(self):
        """default_static must NOT appear in covered_scenarios."""
        report = check_scenario_coverage("testing_coworker", MOCK_NEGATIVE_CASES)
        assert "default_static" not in report["covered_scenarios"]


# ─────────────────────────────────────────────────────────────────────────────
# check_scenario_coverage: report format matches EXPECTED_COVERAGE_REPORT
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckScenarioCoverageReportFormat:
    """Verify the report format matches EXPECTED_COVERAGE_REPORT."""

    def test_report_has_all_expected_keys(self):
        """Report must have all keys from EXPECTED_COVERAGE_REPORT."""
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        expected_keys = set(EXPECTED_COVERAGE_REPORT.keys())
        assert set(report.keys()) == expected_keys, (
            f"missing keys: {expected_keys - set(report.keys())}; "
            f"extra keys: {set(report.keys()) - expected_keys}"
        )

    def test_report_project_matches(self):
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert report["project"] == EXPECTED_COVERAGE_REPORT["project"]

    def test_report_all_covered_matches(self):
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert report["all_covered"] == EXPECTED_COVERAGE_REPORT["all_covered"]

    def test_report_covered_scenarios_matches(self):
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert report["covered_scenarios"] == EXPECTED_COVERAGE_REPORT["covered_scenarios"]

    def test_report_missing_scenarios_matches(self):
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert report["missing_scenarios"] == EXPECTED_COVERAGE_REPORT["missing_scenarios"]

    def test_report_synthesized_cases_empty(self):
        """check_scenario_coverage does not synthesize cases (always empty)."""
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert report["synthesized_cases"] == []

    def test_report_last_check_time_is_iso_string(self):
        """last_check_time is a non-empty ISO 8601 UTC string (not exact match).

        EXPECTED_COVERAGE_REPORT has a fixed timestamp "2026-08-14T12:00:00Z"
        which cannot be reproduced at runtime. We verify the format only.
        """
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        ts = report["last_check_time"]
        assert isinstance(ts, str)
        assert len(ts) > 0
        # ISO 8601 format: YYYY-MM-DDTHH:MM:SSZ
        assert "T" in ts
        assert ts.endswith("Z")


# ─────────────────────────────────────────────────────────────────────────────
# check_scenario_coverage: project filtering
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckScenarioCoverageProjectFilter:
    """Verify project filtering — cases for other projects are skipped."""

    def test_other_project_cases_skipped(self):
        """Cases with project='testing_coworker' skipped when checking 'ups'."""
        report = check_scenario_coverage("ups", MOCK_COVERAGE_CASES)
        # All MOCK_COVERAGE_CASES are for testing_coworker -> 0 covered for ups
        assert report["project"] == "ups"
        assert report["covered_scenarios"] == []
        assert report["all_covered"] is False
        assert set(report["missing_scenarios"]) == set(ALL_SCENARIOS)

    def test_cases_without_project_field_processed(self):
        """Cases without a 'project' field are processed (assume current project)."""
        case_no_project = {
            "case_id": 9999,
            "steps": [
                {
                    "step_no": 1,
                    "action": "Drag the row to position 5",
                    "intent_hint": {
                        "action": "drag",
                        "target": {"type": "row", "label": "data row"},
                    },
                },
            ],
        }
        report = check_scenario_coverage("any_project", [case_no_project])
        assert "template_not_implemented" in report["covered_scenarios"]


# ─────────────────────────────────────────────────────────────────────────────
# check_scenario_coverage: partial coverage
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckScenarioCoveragePartial:
    """Verify partial coverage detection."""

    def test_partial_coverage_first_5(self):
        """First 5 cases cover scenarios 1-5; scenarios 6-8 are missing."""
        subset = MOCK_COVERAGE_CASES[:5]
        report = check_scenario_coverage("testing_coworker", subset)

        assert report["all_covered"] is False
        assert len(report["covered_scenarios"]) == 5
        assert len(report["missing_scenarios"]) == 3
        # Missing scenarios are the last 3 in canonical order
        expected_missing = list(ALL_SCENARIOS[5:])
        assert report["missing_scenarios"] == expected_missing

    def test_partial_coverage_matches_expected_gaps_report(self):
        """Verify covered/missing scenarios match EXPECTED_COVERAGE_REPORT_WITH_GAPS structure.

        EXPECTED_COVERAGE_REPORT_WITH_GAPS documents a project with 5 covered
        scenarios: complex_verify, template_not_implemented, unknown_target_type,
        error_recovery, conditional_branch. We select the corresponding mock
        cases (indices 0, 1, 2, 5, 6) to reproduce this exact coverage set.
        """
        # Select cases that cover exactly the 5 scenarios in EXPECTED_COVERAGE_REPORT_WITH_GAPS
        # Case indices: 0=complex_verify, 1=template_not_implemented,
        # 2=unknown_target_type, 5=error_recovery, 6=conditional_branch
        subset = [MOCK_COVERAGE_CASES[i] for i in (0, 1, 2, 5, 6)]
        report = check_scenario_coverage("testing_coworker", subset)

        expected_covered = EXPECTED_COVERAGE_REPORT_WITH_GAPS["covered_scenarios"]
        expected_missing = EXPECTED_COVERAGE_REPORT_WITH_GAPS["missing_scenarios"]

        assert report["covered_scenarios"] == expected_covered
        assert report["missing_scenarios"] == expected_missing
        assert report["all_covered"] is False


# ─────────────────────────────────────────────────────────────────────────────
# check_scenario_coverage: edge cases
# ─────────────────────────────────────────────────────────────────────────────


class TestCheckScenarioCoverageEdgeCases:
    """Verify edge case handling."""

    def test_empty_cases_list(self):
        """Empty cases list -> 0 covered, all 8 missing."""
        report = check_scenario_coverage("testing_coworker", [])
        assert report["all_covered"] is False
        assert report["covered_scenarios"] == []
        assert report["missing_scenarios"] == list(ALL_SCENARIOS)

    def test_none_cases_treated_as_empty(self):
        """None cases -> treated as empty list."""
        report = check_scenario_coverage("testing_coworker", None)
        assert report["covered_scenarios"] == []
        assert report["all_covered"] is False

    def test_case_without_steps_skipped(self):
        """Case without 'steps' field is silently skipped."""
        report = check_scenario_coverage("testing_coworker", [{"case_id": 1}])
        assert report["covered_scenarios"] == []

    def test_step_without_intent_hint_skipped(self):
        """Step without intent_hint is silently skipped."""
        report = check_scenario_coverage(
            "testing_coworker",
            [{"project": "testing_coworker", "steps": [{"step_no": 1, "action": "Click"}]}],
        )
        assert report["covered_scenarios"] == []

    def test_empty_input_does_not_crash(self):
        """Passing empty/None inputs must not raise."""
        assert check_scenario_coverage("x", [])["covered_scenarios"] == []
        assert check_scenario_coverage("x", None)["covered_scenarios"] == []
        assert check_scenario_coverage("x", [{}])["covered_scenarios"] == []


# ─────────────────────────────────────────────────────────────────────────────
# synthesize_coverage_cases: synthesized cases match EXPECTED_SYNTHESIZED_CASES
# ─────────────────────────────────────────────────────────────────────────────


class TestSynthesizeCoverageCases:
    """Verify synthesize_coverage_cases produces expected cases."""

    def test_ups_synthesized_cases_match_expected(self):
        """Synthesizing for ups (missing multi_target, iframe_context,
        runtime_variable_dependency) -> EXPECTED_SYNTHESIZED_CASES.

        ups has has_iframe=False, so iframe_context is skipped.
        """
        missing = EXPECTED_COVERAGE_REPORT_WITH_GAPS["missing_scenarios"]
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]  # has_iframe=False
        synthesized = synthesize_coverage_cases("ups", missing, snapshot)

        # Should match EXPECTED_SYNTHESIZED_CASES exactly
        assert synthesized == EXPECTED_SYNTHESIZED_CASES

    def test_ups_skips_iframe_context(self):
        """iframe_context must be skipped for ups (has_iframe=False)."""
        missing = ["multi_target", "iframe_context", "runtime_variable_dependency"]
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]  # has_iframe=False
        synthesized = synthesize_coverage_cases("ups", missing, snapshot)

        scenario_types = [c["scenario_type"] for c in synthesized]
        assert "iframe_context" not in scenario_types

    def test_iframe_context_kept_when_project_has_iframe(self):
        """iframe_context is synthesized when project has_iframe=True."""
        missing = ["iframe_context"]
        snapshot = MOCK_SEMANTIC_SNAPSHOT["testing_coworker"]  # has_iframe=True
        synthesized = synthesize_coverage_cases("testing_coworker", missing, snapshot)

        assert len(synthesized) == 1
        assert synthesized[0]["scenario_type"] == "iframe_context"

    def test_synthesized_case_name_format(self):
        """Case name follows '[CoverageCheck] <scenario> for <project>' format."""
        missing = ["multi_target"]
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]
        synthesized = synthesize_coverage_cases("ups", missing, snapshot)

        assert len(synthesized) == 1
        assert synthesized[0]["case_name"] == "[CoverageCheck] multi_target for ups"

    def test_synthesized_case_has_one_step_with_step_no_1(self):
        """Each synthesized case has exactly 1 step with step_no=1."""
        missing = ["multi_target", "runtime_variable_dependency"]
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]
        synthesized = synthesize_coverage_cases("ups", missing, snapshot)

        for case in synthesized:
            assert len(case["steps"]) == 1
            assert case["steps"][0]["step_no"] == 1

    def test_synthesized_case_has_action_and_intent_hint(self):
        """Each synthesized step has 'action' and 'intent_hint' keys."""
        missing = ["multi_target"]
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]
        synthesized = synthesize_coverage_cases("ups", missing, snapshot)

        step = synthesized[0]["steps"][0]
        assert "action" in step
        assert "intent_hint" in step
        assert isinstance(step["intent_hint"], dict)

    def test_empty_missing_returns_empty(self):
        """Empty missing_scenarios -> empty synthesized list."""
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]
        assert synthesize_coverage_cases("ups", [], snapshot) == []

    def test_all_8_scenarios_have_templates(self):
        """Every scenario in ALL_SCENARIOS has a template."""
        for scenario in ALL_SCENARIOS:
            assert scenario in SCENARIO_TEMPLATES, (
                f"scenario {scenario!r} missing from SCENARIO_TEMPLATES"
            )


# ─────────────────────────────────────────────────────────────────────────────
# synthesize_coverage_cases: EXPECTED_SYNTHESIS_SKIP verification
# ─────────────────────────────────────────────────────────────────────────────


class TestSynthesizeSkipScenarios:
    """Verify scenarios that should be skipped are skipped."""

    def test_ups_skip_list_matches_expected(self):
        """The skip reason for ups/iframe_context matches EXPECTED_SYNTHESIS_SKIP."""
        # EXPECTED_SYNTHESIS_SKIP documents that ups should skip iframe_context
        # because has_iframe=False
        skip_entry = EXPECTED_SYNTHESIS_SKIP[0]
        assert skip_entry["scenario_type"] == "iframe_context"
        assert skip_entry["project"] == "ups"
        assert skip_entry["reason"] == "no_iframe_in_project"

        # Verify the actual behavior: synthesizing for ups skips iframe_context
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]
        assert snapshot["has_iframe"] is False

        synthesized = synthesize_coverage_cases(
            "ups", ["iframe_context"], snapshot
        )
        assert synthesized == []  # iframe_context skipped -> empty list

    def test_iframe_synthesized_for_iframe_project(self):
        """For projects WITH iframe (testing_coworker, oneforma, intune),
        iframe_context is synthesized (not skipped).
        """
        for project in ("testing_coworker", "oneforma", "intune"):
            snapshot = MOCK_SEMANTIC_SNAPSHOT[project]
            assert snapshot["has_iframe"] is True, (
                f"{project} should have has_iframe=True"
            )
            synthesized = synthesize_coverage_cases(
                project, ["iframe_context"], snapshot
            )
            assert len(synthesized) == 1, (
                f"{project}: iframe_context should be synthesized"
            )

    def test_iframe_skipped_for_non_iframe_project(self):
        """For projects WITHOUT iframe (ups, flow, centrifuge_pricing),
        iframe_context is skipped.
        """
        for project in ("ups", "flow", "centrifuge_pricing"):
            snapshot = MOCK_SEMANTIC_SNAPSHOT[project]
            assert snapshot["has_iframe"] is False, (
                f"{project} should have has_iframe=False"
            )
            synthesized = synthesize_coverage_cases(
                project, ["iframe_context"], snapshot
            )
            assert synthesized == [], (
                f"{project}: iframe_context should be skipped"
            )


# ─────────────────────────────────────────────────────────────────────────────
# Integration: check + synthesize workflow
# ─────────────────────────────────────────────────────────────────────────────


class TestIntegrationCheckAndSynthesize:
    """Integration test: check coverage -> synthesize missing -> verify."""

    def test_ups_full_workflow(self):
        """Full workflow for ups project:
        1. check_scenario_coverage returns all 8 missing (no existing cases)
        2. synthesize_coverage_cases fills gaps (skipping iframe_context)
        3. 7 cases synthesized (8 - 1 skipped iframe_context)
        """
        # Step 1: Check coverage for ups (no existing cases)
        report = check_scenario_coverage("ups", [])
        assert report["all_covered"] is False
        assert set(report["missing_scenarios"]) == set(ALL_SCENARIOS)

        # Step 2: Synthesize cases for missing scenarios
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]
        synthesized = synthesize_coverage_cases(
            "ups", report["missing_scenarios"], snapshot
        )

        # Step 3: iframe_context is skipped (ups has no iframe)
        scenario_types = [c["scenario_type"] for c in synthesized]
        assert "iframe_context" not in scenario_types
        # 7 cases synthesized (8 - 1 skipped iframe_context)
        assert len(synthesized) == 7

    def test_testing_coworker_full_coverage(self):
        """testing_coworker with all 8 mock cases -> no synthesis needed."""
        report = check_scenario_coverage("testing_coworker", MOCK_COVERAGE_CASES)
        assert report["all_covered"] is True
        assert report["missing_scenarios"] == []

        # No synthesis needed when all scenarios are covered
        snapshot = MOCK_SEMANTIC_SNAPSHOT["testing_coworker"]
        synthesized = synthesize_coverage_cases(
            "testing_coworker", report["missing_scenarios"], snapshot
        )
        assert synthesized == []

    def test_ups_synthesized_cases_cover_7_scenarios(self):
        """After synthesis, ups should have 7 of 8 scenarios covered
        (iframe_context intentionally skipped)."""
        report = check_scenario_coverage("ups", [])
        snapshot = MOCK_SEMANTIC_SNAPSHOT["ups"]
        synthesized = synthesize_coverage_cases(
            "ups", report["missing_scenarios"], snapshot
        )

        # The synthesized cases cover 7 scenarios (all except iframe_context)
        covered_by_synthesis = {c["scenario_type"] for c in synthesized}
        expected_covered = set(ALL_SCENARIOS) - {"iframe_context"}
        assert covered_by_synthesis == expected_covered

    def test_testing_coworker_synthesizes_for_partial_coverage(self):
        """If testing_coworker has only 5 scenarios covered, synthesize the
        remaining 3 (including iframe_context, since testing_coworker has_iframe=True).
        """
        subset = MOCK_COVERAGE_CASES[:5]
        report = check_scenario_coverage("testing_coworker", subset)
        assert len(report["missing_scenarios"]) == 3

        snapshot = MOCK_SEMANTIC_SNAPSHOT["testing_coworker"]
        assert snapshot["has_iframe"] is True

        synthesized = synthesize_coverage_cases(
            "testing_coworker", report["missing_scenarios"], snapshot
        )
        # All 3 missing scenarios synthesized (iframe_context NOT skipped)
        assert len(synthesized) == 3
        scenario_types = {c["scenario_type"] for c in synthesized}
        assert scenario_types == set(report["missing_scenarios"])
