"""Unit tests for check_13_nav_menu_match — navigation_edges reachability.

Spec ``pipeline-execution-bugs-from-log-analysis`` Task 2 §A3:
reachability = nav_menu ∪ navigation_edges. The case_generator_v2 already
extends reachability to navigation_edges (via ``_load_navigation_edge_targets``
reading ``static_probe_results.json → data_flow_graph.navigation_edges``).
This test file verifies that ``check_13_nav_menu_match`` mirrors the same
reachability definition so reachable cases are NOT rejected by the
supervision gate (which would cause ``CaseGenerationError`` → 0 cases).

Covers:
  - Page in navigation_edges but NOT in ACTUAL_MENUS → PASSES (the bug fix)
  - Page in NEITHER nav_menu nor navigation_edges → FAILS (reject)
  - Page in ACTUAL_MENUS → PASSES (backward compatible)
  - project_config=None → falls back to nav_menu only (backward compatible)
  - static_probe_results.json missing → falls back to nav_menu only
  - run_supervision_gate wires project_config through to check_13
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from semantic_harness._00_config.nav_menu_config import ACTUAL_MENUS
from semantic_harness._70_supervision.supervision_gate import (
    CheckResult,
    check_13_nav_menu_match,
    run_supervision_gate,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

def _make_case(page: str, case_name: str = "Test Case") -> dict:
    """Build a minimal case dict with the given page (for check_13)."""
    return {
        "case_name": case_name,
        "scenario_id": "P1",
        "scenario_name": "Test",
        "steps": [
            {"step_no": 1, "action": "Click header menu 'Home'",
             "expected": "", "scenario_id": "P1",
             "scenario_name": "Test", "covers_rules": []},
        ],
        "page": page,
        "covers_rules": [],
        "module": "",
    }


def _make_project_config(output_dir: Path) -> SimpleNamespace:
    """Build a minimal project_config with output_dir (for check_13)."""
    return SimpleNamespace(output_dir=output_dir)


def _write_static_probe_results(
    output_dir: Path,
    navigation_edges: list[dict],
) -> Path:
    """Write a static_probe_results.json with the given navigation_edges.

    Returns the path to the written file.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    probe_path = output_dir / "static_probe_results.json"
    probe_path.write_text(
        json.dumps(
            {"data_flow_graph": {"navigation_edges": navigation_edges}},
            indent=2,
        ),
        encoding="utf-8",
    )
    return probe_path


# ── Tests: page reachable via navigation_edges passes ───────────────────────

class TestCheck13NavigationEdgesPass:
    """Page in navigation_edges (not in ACTUAL_MENUS) → check passes."""

    def test_page_in_navigation_edges_passes(self, tmp_path: Path):
        """Page='TestSuite' is NOT in ACTUAL_MENUS but IS in navigation_edges.

        This is the core bug-fix scenario: case_generator_v2 generates a
        case for TestSuite (reachable via parent-page navigation), but
        pre-fix check_13 rejected it because TestSuite ∉ ACTUAL_MENUS.
        Post-fix: check_13 accepts it because TestSuite ∈ navigation_edges.
        """
        # Sanity: TestSuite is not a nav menu label (it's a route name
        # whose menu label is "Test Suite" — note the space). Confirm the
        # test setup is meaningful.
        assert "TestSuite" not in ACTUAL_MENUS

        _write_static_probe_results(
            tmp_path,
            navigation_edges=[{"to_page": "TestSuite"}],
        )
        config = _make_project_config(tmp_path)

        case = _make_case(page="TestSuite", case_name="TS Case")
        result = check_13_nav_menu_match([case], project_config=config)

        assert isinstance(result, CheckResult)
        assert result.check_id == 13
        assert result.passed is True
        assert result.severity == "reject"
        assert result.failed_cases == []
        # Success message should mention both reachability sources.
        assert "navigation_edges" in result.message

    def test_page_in_navigation_edges_with_multiple_edges_passes(
        self, tmp_path: Path,
    ):
        """Multiple navigation_edges — case for any of them passes."""
        _write_static_probe_results(
            tmp_path,
            navigation_edges=[
                {"to_page": "TestSuite"},
                {"to_page": "McpTestSuite"},
                {"to_page": "InternalPage"},
            ],
        )
        config = _make_project_config(tmp_path)

        # Each case targets a different navigation_edge target.
        cases = [
            _make_case(page="TestSuite", case_name="Case 1"),
            _make_case(page="McpTestSuite", case_name="Case 2"),
            _make_case(page="InternalPage", case_name="Case 3"),
        ]
        result = check_13_nav_menu_match(cases, project_config=config)

        assert result.passed is True
        assert result.failed_cases == []


# ── Tests: page in NEITHER set fails ────────────────────────────────────────

class TestCheck13NavigationEdgesReject:
    """Page in NEITHER nav_menu nor navigation_edges → check fails."""

    def test_page_in_neither_set_fails(self, tmp_path: Path):
        """Page='NonExistent' is in neither ACTUAL_MENUS nor navigation_edges.

        check_13 must REJECT this case — it is truly unreachable (the
        executor cannot navigate to it via menu or parent-page link).
        """
        _write_static_probe_results(
            tmp_path,
            navigation_edges=[{"to_page": "TestSuite"}],
        )
        config = _make_project_config(tmp_path)

        case = _make_case(page="NonExistent", case_name="Bad Case")
        result = check_13_nav_menu_match([case], project_config=config)

        assert result.passed is False
        assert result.severity == "reject"
        assert len(result.failed_cases) == 1
        # Error message should mention both reachability sources.
        assert "navigation_edges" in result.failed_cases[0]
        assert "NonExistent" in result.failed_cases[0]

    def test_mixed_cases_some_fail(self, tmp_path: Path):
        """Mix of reachable + unreachable cases — only unreachable fails."""
        _write_static_probe_results(
            tmp_path,
            navigation_edges=[{"to_page": "TestSuite"}],
        )
        config = _make_project_config(tmp_path)

        cases = [
            _make_case(page="Home", case_name="NavMenu Case"),       # in ACTUAL_MENUS
            _make_case(page="TestSuite", case_name="Edge Case"),     # in navigation_edges
            _make_case(page="NonExistent", case_name="Bad Case"),    # neither
        ]
        result = check_13_nav_menu_match(cases, project_config=config)

        assert result.passed is False
        assert len(result.failed_cases) == 1
        assert "Bad Case" in result.failed_cases[0]


# ── Tests: backward compatibility (project_config=None) ─────────────────────

class TestCheck13BackwardCompat:
    """When project_config is None or file missing → nav_menu only."""

    def test_project_config_none_uses_nav_menu_only(self):
        """No project_config → fall back to ACTUAL_MENUS only.

        Backward compatible with pre-navigation_edges callers (e.g. tests
        that call check_13_nav_menu_match(cases) without project_config).
        """
        # Page in ACTUAL_MENUS → passes (nav_menu only is enough).
        nav_page = next(iter(ACTUAL_MENUS))
        case_ok = _make_case(page=nav_page, case_name="Nav Case")
        result = check_13_nav_menu_match([case_ok], project_config=None)
        assert result.passed is True

        # Page NOT in ACTUAL_MENUS → fails (no navigation_edges to consult).
        case_bad = _make_case(page="TestSuite", case_name="Edge Case")
        result = check_13_nav_menu_match([case_bad], project_config=None)
        assert result.passed is False
        assert len(result.failed_cases) == 1

    def test_static_probe_results_missing_falls_back_to_nav_menu(
        self, tmp_path: Path,
    ):
        """project_config set but static_probe_results.json missing → fallback.

        _load_navigation_edge_targets returns an empty set when the file
        is missing, so reachability collapses to ACTUAL_MENUS only.
        """
        # tmp_path exists but has NO static_probe_results.json.
        config = _make_project_config(tmp_path)

        nav_page = next(iter(ACTUAL_MENUS))
        case_ok = _make_case(page=nav_page, case_name="Nav Case")
        case_bad = _make_case(page="TestSuite", case_name="Edge Case")
        result = check_13_nav_menu_match(
            [case_ok, case_bad], project_config=config,
        )

        assert result.passed is False
        assert len(result.failed_cases) == 1
        assert "Edge Case" in result.failed_cases[0]

    def test_project_config_none_default_param(self):
        """Calling check_13 without project_config works (default None)."""
        nav_page = next(iter(ACTUAL_MENUS))
        case = _make_case(page=nav_page)
        # No project_config kwarg — uses default None.
        result = check_13_nav_menu_match([case])
        assert result.passed is True


# ── Tests: run_supervision_gate wiring ──────────────────────────────────────

class TestRunSupervisionGateWiring:
    """run_supervision_gate passes project_config through to check_13."""

    def test_run_supervision_gate_passes_project_config(self, tmp_path: Path):
        """End-to-end: run_supervision_gate accepts project_config and
        check_13 inside it accepts navigation_edges reachability."""
        _write_static_probe_results(
            tmp_path,
            navigation_edges=[{"to_page": "TestSuite"}],
        )
        config = _make_project_config(tmp_path)

        # A case that would FAIL check_13 without navigation_edges but
        # PASSES with them. Other checks may fail (e.g. check 2/3/4) but
        # we only care that check_13 itself passes — verify by finding
        # check_id=13 in the report's checks list.
        case = _make_case(page="TestSuite", case_name="Edge Case")
        report = run_supervision_gate(
            [case],
            rules=[],
            snapshot={},
            intent_hints={},
            project_config=config,
        )

        check_13_result = next(
            (c for c in report.checks if c.check_id == 13), None,
        )
        assert check_13_result is not None
        assert check_13_result.passed is True
        assert check_13_result.failed_cases == []

    def test_run_supervision_gate_without_project_config(self):
        """run_supervision_gate without project_config → check_13 uses
        nav_menu only (backward compatible)."""
        nav_page = next(iter(ACTUAL_MENUS))
        case = _make_case(page=nav_page)
        report = run_supervision_gate(
            [case], rules=[], snapshot={}, intent_hints={},
        )

        check_13_result = next(
            (c for c in report.checks if c.check_id == 13), None,
        )
        assert check_13_result is not None
        assert check_13_result.passed is True
