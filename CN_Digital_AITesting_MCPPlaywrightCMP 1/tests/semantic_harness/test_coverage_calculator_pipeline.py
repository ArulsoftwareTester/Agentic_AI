"""Unit tests for Phase 2 Task 9 pipeline coverage (SubTasks 9.1-9.6).

Tests the ADDITIVE component / scenario / page coverage functions added to
``coverage_calculator.py``. The existing business-rule coverage tests live
in ``test_coverage_calculator.py`` and are NOT modified here.

Test cases (per spec SubTask 9.6):
    1. test_component_coverage_full — all test points covered
    2. test_component_coverage_empty_test_points — 0 test points → 0.0
    3. test_scenario_coverage_partial — some scenarios assigned
    4. test_page_coverage — pages_with_cases / total_pages
    5. test_coverage_matrix_json_output — verify JSON structure
    6. test_coverage_gap_report_low_coverage — pages < 50% flagged
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._70_supervision.coverage_calculator import (
    COVERAGE_GAP_THRESHOLD,
    PipelineCoverageResult,
    compute_component_coverage,
    compute_coverage_gap_report,
    compute_coverage_matrix,
    compute_page_coverage,
    compute_pipeline_coverage,
    compute_scenario_coverage,
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _test_point(page: str, label: str) -> Dict[str, Any]:
    """Build a minimal test_point dict (census_probe schema)."""
    return {
        "page": page,
        "label": label,
        "selector": f"button={label}",
        "type": "button",
        "action_verb": "Click",
        "container_type": "toolbar",
    }


def _case(
    page: str,
    case_name: str,
    scenario_id: str = "P1",
    steps: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Build a minimal case dict.

    The case_name is intentionally formatted with quoted labels so that
    ``_extract_case_labels`` can parse them (mirrors real generated cases
    like ``"[ManageLibrary] Library - 'Test Case ID' column behavior"``).
    """
    return {
        "case_name": case_name,
        "scenario_id": scenario_id,
        "scenario_name": "Test",
        "page": page,
        "steps": steps if steps is not None else [],
        "covers_rules": [],
    }


def _write_harness_data(
    output_dir: Path,
    test_points: List[Dict[str, Any]] | None = None,
    cases: List[Dict[str, Any]] | None = None,
    scenario_assignments: List[Dict[str, Any]] | None = None,
) -> None:
    """Write synthetic harness data files into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "test_points.json").write_text(
        json.dumps(
            {"project": "test", "test_points": test_points or []},
            indent=2,
        ),
        encoding="utf-8",
    )
    (output_dir / "generated_cases_v2.json").write_text(
        json.dumps(
            {"case_count": len(cases or []), "cases": cases or []},
            indent=2,
        ),
        encoding="utf-8",
    )
    (output_dir / "scenario_assignment.json").write_text(
        json.dumps(scenario_assignments or [], indent=2),
        encoding="utf-8",
    )


class _FakeConfig:
    """Minimal stand-in for ProjectConfig with output_dir + ensure_output_dir."""

    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.project_name = "test_project"

    def ensure_output_dir(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)


@pytest.fixture
def patch_project_config(monkeypatch, tmp_path):
    """Patch ProjectConfig.load to return a _FakeConfig pointing at tmp_path.

    Returns a factory so each test can choose a sub-directory if needed.
    """

    def _load(project_name: str, base_dir: Path | None = None) -> _FakeConfig:
        return _FakeConfig(output_dir=tmp_path)

    monkeypatch.setattr(ProjectConfig, "load", staticmethod(_load))
    return tmp_path


# ── 1. Component coverage — full ─────────────────────────────────────────────

class TestComponentCoverage:
    def test_component_coverage_full(self):
        """All test points are covered by cases on the same page."""
        test_points = [
            _test_point("Home", "Add"),
            _test_point("Home", "Edit"),
        ]
        cases = [
            _case("Home", "[Flow] Home - 'Add' button"),
            _case("Home", "[Flow] Home - 'Edit' button"),
        ]
        assert compute_component_coverage(test_points, cases) == 1.0

    def test_component_coverage_partial(self):
        """Only one of two test points is covered → 0.5."""
        test_points = [
            _test_point("Home", "Add"),
            _test_point("Home", "Edit"),
        ]
        cases = [_case("Home", "[Flow] Home - 'Add' button")]
        assert compute_component_coverage(test_points, cases) == pytest.approx(0.5)

    # ── 2. Component coverage — empty test_points ────────────────────────────
    def test_component_coverage_empty_test_points(self):
        """Zero test points → returns 0.0 (graceful, no division by zero)."""
        cases = [_case("Home", "[Flow] Home - 'Add' button")]
        assert compute_component_coverage([], cases) == 0.0

    def test_component_coverage_no_cases(self):
        """Test points exist but no cases → 0.0 covered."""
        test_points = [_test_point("Home", "Add")]
        assert compute_component_coverage(test_points, []) == 0.0

    def test_component_coverage_cross_page_no_match(self):
        """A case on a different page does not cover test points on this page."""
        test_points = [_test_point("Home", "Add")]
        cases = [_case("Library", "[Flow] Library - 'Add' button")]
        assert compute_component_coverage(test_points, cases) == 0.0

    def test_component_coverage_intent_hint_label(self):
        """Labels in step.intent_hint.target.label are also matched."""
        test_points = [_test_point("Home", "Save")]
        cases = [
            _case(
                "Home",
                "[Flow] Home - submit form",
                steps=[
                    {
                        "step_no": 1,
                        "action": "Click 'Save'",
                        "intent_hint": {
                            "action": "click",
                            "target": {"label": "Save", "type": "button"},
                        },
                    }
                ],
            )
        ]
        assert compute_component_coverage(test_points, cases) == 1.0


# ── 3. Scenario coverage — partial ───────────────────────────────────────────

class TestScenarioCoverage:
    def test_scenario_coverage_partial(self):
        """2 unique assigned scenarios out of 5 total → 0.4."""
        assignments = [
            {"page": "Home", "scenario_id": "P1"},
            {"page": "Home", "scenario_id": "P2"},
            {"page": "Home", "scenario_id": "P1"},  # duplicate, ignored
        ]
        assert compute_scenario_coverage(assignments, 5) == pytest.approx(2 / 5)

    def test_scenario_coverage_zero_total(self):
        """total_scenarios=0 → 0.0 (no division by zero)."""
        assert compute_scenario_coverage(
            [{"scenario_id": "P1"}], 0
        ) == 0.0

    def test_scenario_coverage_all_assigned(self):
        """All catalog scenarios assigned → 1.0."""
        assignments = [{"scenario_id": "P1"}, {"scenario_id": "P2"}]
        assert compute_scenario_coverage(assignments, 2) == 1.0

    def test_scenario_coverage_empty_assignments(self):
        """No assignments → 0.0."""
        assert compute_scenario_coverage([], 10) == 0.0


# ── 4. Page coverage ─────────────────────────────────────────────────────────

class TestPageCoverage:
    def test_page_coverage(self):
        """2 distinct pages with cases out of 5 total → 0.4."""
        cases = [
            _case("Home", "c1"),
            _case("Library", "c2"),
            _case("Home", "c3"),  # duplicate page, ignored
        ]
        assert compute_page_coverage(cases, 5) == pytest.approx(2 / 5)

    def test_page_coverage_zero_total(self):
        """total_pages=0 → 0.0."""
        assert compute_page_coverage([_case("Home", "c1")], 0) == 0.0

    def test_page_coverage_all_pages(self):
        """Every page has a case → 1.0."""
        cases = [_case("Home", "c1"), _case("Library", "c2")]
        assert compute_page_coverage(cases, 2) == 1.0

    def test_page_coverage_accepts_page_name_key(self):
        """Cases using ``page_name`` (spec description) instead of ``page``."""
        cases = [{"case_name": "c1", "page_name": "Home", "steps": []}]
        assert compute_page_coverage(cases, 3) == pytest.approx(1 / 3)


# ── 5. Coverage matrix JSON output ───────────────────────────────────────────

class TestCoverageMatrix:
    def test_coverage_matrix_json_output(self, patch_project_config, tmp_path):
        """compute_coverage_matrix returns the expected JSON structure."""
        _write_harness_data(
            tmp_path,
            test_points=[
                _test_point("Home", "Add"),
                _test_point("Home", "Edit"),
                _test_point("Library", "Search"),
            ],
            cases=[
                _case("Home", "[Flow] Home - 'Add' button", scenario_id="P1"),
                _case("Library", "[Flow] Library - 'Search' input", scenario_id="P4"),
            ],
            scenario_assignments=[
                {"page": "Home", "scenario_id": "P1"},
                {"page": "Home", "scenario_id": "P2"},
                {"page": "Library", "scenario_id": "P4"},
            ],
        )

        matrix = compute_coverage_matrix("test_project")

        # Top-level structure
        assert "project" in matrix
        assert "pages" in matrix
        assert "total_pages" in matrix
        assert matrix["total_pages"] == 2  # Home + Library

        # Each page entry has the required keys
        for page_info in matrix["pages"]:
            assert "page" in page_info
            assert "component_coverage" in page_info
            assert "scenario_coverage" in page_info
            assert "case_count" in page_info
            assert isinstance(page_info["component_coverage"], float)
            assert isinstance(page_info["scenario_coverage"], float)
            assert isinstance(page_info["case_count"], int)

        # Home: 1 of 2 test points covered (Add) → 0.5
        home = next(p for p in matrix["pages"] if p["page"] == "Home")
        assert home["component_coverage"] == pytest.approx(0.5)
        assert home["case_count"] == 1
        # Home: assigned {P1, P2}, cases have {P1} → 1/2 = 0.5
        assert home["scenario_coverage"] == pytest.approx(0.5)

        # Library: 1 of 1 test point covered → 1.0
        library = next(p for p in matrix["pages"] if p["page"] == "Library")
        assert library["component_coverage"] == pytest.approx(1.0)
        assert library["case_count"] == 1

    def test_coverage_matrix_empty_data(self, patch_project_config, tmp_path):
        """Empty harness data → empty pages list, total_pages=0."""
        _write_harness_data(tmp_path)
        matrix = compute_coverage_matrix("test_project")
        assert matrix["pages"] == []
        assert matrix["total_pages"] == 0


# ── 6. Coverage gap report — low coverage flagged ────────────────────────────

class TestCoverageGapReport:
    def test_coverage_gap_report_low_coverage(
        self, patch_project_config, tmp_path
    ):
        """Pages with < 50% coverage are flagged in the gap report."""
        _write_harness_data(
            tmp_path,
            # Home has 3 test points, only 1 covered → 33% < 50% → gap
            test_points=[
                _test_point("Home", "Add"),
                _test_point("Home", "Edit"),
                _test_point("Home", "Delete"),
                # Library has 1 test point, 1 covered → 100% → no gap
                _test_point("Library", "Search"),
            ],
            cases=[
                _case("Home", "[Flow] Home - 'Add' button", scenario_id="P1"),
                _case(
                    "Library",
                    "[Flow] Library - 'Search' input",
                    scenario_id="P4",
                ),
            ],
            scenario_assignments=[
                {"page": "Home", "scenario_id": "P1"},
                {"page": "Home", "scenario_id": "P2"},
                {"page": "Library", "scenario_id": "P4"},
            ],
        )

        report = compute_coverage_gap_report("test_project")

        assert "project" in report
        assert "threshold" in report
        assert report["threshold"] == COVERAGE_GAP_THRESHOLD
        assert "gaps" in report
        assert "gap_count" in report

        # Home should be flagged (component 33% < 50%)
        gap_pages = [g["page"] for g in report["gaps"]]
        assert "Home" in gap_pages
        # Library should NOT be flagged (100% coverage)
        assert "Library" not in gap_pages

        # Verify gap entry structure.
        # component_coverage is rounded to 4 decimals in the matrix
        # (1/3 → 0.3333), so use a tolerance wide enough to absorb that.
        home_gap = next(g for g in report["gaps"] if g["page"] == "Home")
        assert home_gap["component_coverage"] == pytest.approx(1 / 3, abs=1e-3)
        assert "scenario_coverage" in home_gap
        assert "case_count" in home_gap

        assert report["gap_count"] == len(report["gaps"])

    def test_coverage_gap_report_no_gaps(self, patch_project_config, tmp_path):
        """All pages well-covered → no gaps."""
        _write_harness_data(
            tmp_path,
            test_points=[_test_point("Home", "Add")],
            cases=[_case("Home", "[Flow] Home - 'Add' button", scenario_id="P1")],
            scenario_assignments=[{"page": "Home", "scenario_id": "P1"}],
        )
        report = compute_coverage_gap_report("test_project")
        assert report["gaps"] == []
        assert report["gap_count"] == 0

    def test_coverage_gap_report_skips_pages_without_data(
        self, patch_project_config, tmp_path
    ):
        """Pages with 0 test_points AND 0 assigned scenarios are not flagged."""
        _write_harness_data(
            tmp_path,
            test_points=[],  # no test points anywhere
            cases=[_case("Orphan", "[Flow] Orphan - 'X' button", scenario_id="P1")],
            scenario_assignments=[],  # no scenario assignments
        )
        report = compute_coverage_gap_report("test_project")
        # Orphan page has no test_points and no assigned scenarios → not a gap
        assert report["gaps"] == []


# ── Integration: compute_pipeline_coverage ───────────────────────────────────

class TestComputePipelineCoverage:
    def test_pipeline_coverage_writes_json_and_returns_result(
        self, patch_project_config, tmp_path
    ):
        """compute_pipeline_coverage writes JSON files + returns result."""
        _write_harness_data(
            tmp_path,
            test_points=[
                _test_point("Home", "Add"),
                _test_point("Home", "Edit"),
            ],
            cases=[
                _case("Home", "[Flow] Home - 'Add' button", scenario_id="P1"),
            ],
            scenario_assignments=[
                {"page": "Home", "scenario_id": "P1"},
                {"page": "Home", "scenario_id": "P2"},
            ],
        )

        result = compute_pipeline_coverage("test_project")

        # Returns PipelineCoverageResult
        assert isinstance(result, PipelineCoverageResult)
        assert 0.0 <= result.component_coverage <= 1.0
        assert 0.0 <= result.scenario_coverage <= 1.0
        assert 0.0 <= result.page_coverage <= 1.0
        assert isinstance(result.per_page, dict)
        assert isinstance(result.gaps, list)

        # component_coverage: 1 of 2 test points covered → 0.5
        assert result.component_coverage == pytest.approx(0.5)
        # page_coverage: 1 page with cases out of 1 total page → 1.0
        assert result.page_coverage == pytest.approx(1.0)

        # JSON files written to output_dir
        assert (tmp_path / "coverage_matrix.json").exists()
        assert (tmp_path / "coverage_gap_report.json").exists()

        # Verify JSON content is valid
        matrix = json.loads(
            (tmp_path / "coverage_matrix.json").read_text(encoding="utf-8")
        )
        assert "pages" in matrix
        gap_report = json.loads(
            (tmp_path / "coverage_gap_report.json").read_text(encoding="utf-8")
        )
        assert "gaps" in gap_report

        # to_dict() round-trips
        d = result.to_dict()
        assert "component_coverage" in d
        assert "scenario_coverage" in d
        assert "page_coverage" in d
        assert "per_page" in d
        assert "gaps" in d

    def test_pipeline_coverage_empty_test_points_warning(
        self, patch_project_config, tmp_path, caplog
    ):
        """Empty test_points.json → component_coverage=0.0 + WARNING logged."""
        _write_harness_data(
            tmp_path,
            test_points=[],
            cases=[_case("Home", "[Flow] Home - 'Add' button", scenario_id="P1")],
            scenario_assignments=[{"page": "Home", "scenario_id": "P1"}],
        )

        import logging

        with caplog.at_level(logging.WARNING):
            result = compute_pipeline_coverage("test_project")

        assert result.component_coverage == 0.0
        assert any(
            "test_points.json is empty" in rec.message
            for rec in caplog.records
        )
