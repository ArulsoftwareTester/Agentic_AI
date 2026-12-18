"""Unit tests for case_quality_gate.py — Phase 2 Task 10 (SubTasks 10.1-10.5).

Covers the 5 case-level structural checks:
  1. has_min_steps     (>=4 steps)
  2. has_navigate_step (Navigate / Click header menu / Access page url)
  3. has_verify_step   (Verify prefix)
  4. valid_page        (page in route_inventory, "Page" suffix tolerant)
  5. valid_test_point  (page has >=1 test_point, skipped when census empty)

Plus SubTask 10.4: rejected_cases.json is written to disk.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import pytest

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._99_audit.case_quality_gate import (
    CaseQualityResult,
    REASON_INVALID_MENU_PATH,
    REASON_MIN_STEPS,
    REASON_NAVIGATE,
    REASON_PAGE,
    REASON_TEST_POINT,
    REASON_VERIFY,
    _build_route_page_names,
    _case_id,
    _case_page,
    _is_navigate_step,
    _is_verify_step,
    _load_route_inventory,
    _load_test_points,
    _strip_page_suffix,
    _test_points_by_page,
    _test_points_skipped,
    _validate_case,
    validate_cases,
    validate_cases_inline,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

def _step(step_no: int, action: str) -> Dict[str, Any]:
    """Build a minimal step dict."""
    return {"step_no": step_no, "action": action, "expected": ""}


# A valid 4-step case: Navigate + Action + Action + Verify
VALID_CASE: Dict[str, Any] = {
    "case_id": "C1",
    "case_name": "[Flow] Library — sort behavior",
    "page": "Library",
    "steps": [
        _step(1, "Click header menu 'Test Case Library'"),
        _step(2, "Click the 'Name' column header in the 'Library' table to sort ascending"),
        _step(3, "Click the 'Name' column header in the 'Library' table to sort descending"),
        _step(4, "Verify the 'Name' column is sorted in descending order"),
    ],
}

# Route inventory: valid pages (Library, Home/HomePage, Account, Prd)
ROUTE_INVENTORY: List[Dict[str, Any]] = [
    {"page_name": "Home", "menu_path": "Home"},
    {"page_name": "Library", "menu_path": "Test Case Library"},
    {"page_name": "Account", "menu_path": "Environment & Account"},
    {"page_name": "Prd", "menu_path": ""},
]

# Empty test_points: tp validation should be skipped
EMPTY_TEST_POINTS_DATA: Dict[str, Any] = {
    "project": "testing_coworker",
    "total_test_points": 0,
    "test_points": [],
    "skipped": True,
    "skip_reason": "credentials_missing",
}


def _route_pages() -> set:
    return _build_route_page_names(ROUTE_INVENTORY)


def _empty_tp_counts() -> Dict[str, int]:
    return {}


# ── SubTask 10.1-10.3 + 10.4: per-case checks ────────────────────────────────

class TestValidateCase:
    """Tests for ``_validate_case`` covering SubTasks 10.1-10.5."""

    def test_valid_case_passes(self):
        """SubTask 10.1-10.4: 4-step Navigate+Action+Verify on a valid page passes."""
        reasons, warnings = _validate_case(
            VALID_CASE, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert reasons == [], f"Expected no rejection reasons, got: {reasons}"
        assert warnings, "Expected a tp-skipped warning"

    def test_case_with_less_than_3_steps_rejected(self):
        """SubTask 10.1: case with only 2 steps is rejected for has_min_steps."""
        case = {
            "case_id": "C2",
            "case_name": "short case",
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Verify the page loaded"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_MIN_STEPS in reasons, f"Expected has_min_steps rejection, got: {reasons}"

    def test_case_with_3_steps_rejected(self):
        """SubTask 10.1: 3 steps < the unified >=4 floor → has_min_steps."""
        case = {
            "case_id": "C2b",
            "case_name": "three step case",
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Verify the form is saved"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_MIN_STEPS in reasons, f"Expected has_min_steps rejection, got: {reasons}"

    def test_scenario_floor_allows_three_step_p71_guard(self):
        """P-Fix-QGate-ScenarioFloor (2026-09-20): scenario_templates.MIN_STEPS
        is the per-scenario floor authority (same registry the supervision
        gate consumes). P71-Guard registers 3, so a 3-step case carrying
        scenario_id 'P71-Guard' must NOT be rejected by has_min_steps.
        """
        case = {
            "case_id": "C_p71",
            "case_name": "Library Guard Screen Assert",
            "page": "Library",
            "scenario_id": "P71-Guard",
            "steps": [
                _step(1, "Navigate to 'Library' page"),
                _step(2, "Verify the access guard message is displayed"),
                _step(3, "Verify the page does not display 'Rows per page' selector"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_MIN_STEPS not in reasons, (
            f"P71-Guard 3-step case should pass the per-scenario floor, got: {reasons}"
        )

    def test_scenario_floor_enforces_higher_registered_floor(self):
        """P-Fix-QGate-ScenarioFloor (2026-09-20): a scenario whose registered
        floor is HIGHER than the global 4 (P9 = 5) must still be rejected
        below it — the per-scenario override works in the stricter direction.
        """
        case = {
            "case_id": "C_p9",
            "case_name": "P9 four-step case below registered floor",
            "page": "Library",
            "scenario_id": "P9",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Fill 'John' into the 'Name' input"),
                _step(4, "Verify the 'Name' field contains 'John'"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_MIN_STEPS in reasons, (
            f"P9 floor is 5, a 4-step case should still be rejected, got: {reasons}"
        )

    def test_db_roundtrip_case_name_tag_restores_p71_floor(self):
        """P-Fix-QGate-DbCaseTag (2026-09-20): the case-level quality_gate
        sub-stage rebuilds cases from the DB where scenario_id is not
        persisted — the case_name tag suffix '(P71-Guard)' must restore
        the per-scenario floor of 3 for a 3-step case."""
        case = {
            "case_id": "1020772390285742080",
            "case_name": "👤 Users - Guard Screen Assert (P71-Guard)",
            "steps": [
                _step(1, "Navigate to 'Users' page"),
                _step(2, "Verify the access guard message is displayed"),
                _step(3, "Verify the page does not display 'Rows per page' selector"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_MIN_STEPS not in reasons, (
            f"DB-shaped P71-Guard case should pass via case_name tag, got: {reasons}"
        )

    def test_unknown_scenario_tag_keeps_global_floor(self):
        """P-Fix-QGate-DbCaseTag strictness: a case_name tag that is NOT in
        the MIN_STEPS registry must not lower the global floor of 4."""
        case = {
            "case_id": "C_unknown_tag",
            "case_name": "Something - Made Up (P99-MadeUp)",
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Verify the form is saved"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_MIN_STEPS in reasons, (
            f"Unknown tag must keep the global floor of 4, got: {reasons}"
        )

    def test_case_without_navigate_step_rejected(self):
        """SubTask 10.2: 4 steps but none is a Navigate step → rejected."""
        case = {
            "case_id": "C3",
            "case_name": "no nav case",
            "page": "Library",
            "steps": [
                _step(1, "Click 'Save' button"),
                _step(2, "Fill 'John' into the 'Name' input"),
                _step(3, "Click 'Confirm' button"),
                _step(4, "Verify the 'Name' field contains 'John'"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_NAVIGATE in reasons, f"Expected has_navigate_step rejection, got: {reasons}"
        # Other checks should still pass
        assert REASON_MIN_STEPS not in reasons
        assert REASON_VERIFY not in reasons
        assert REASON_PAGE not in reasons

    def test_case_without_verify_step_rejected(self):
        """SubTask 10.3: 4 steps but none is a Verify step → rejected."""
        case = {
            "case_id": "C4",
            "case_name": "no verify case",
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Fill 'John' into the 'Name' input"),
                _step(4, "Click 'Confirm' button"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY in reasons, f"Expected has_verify_step rejection, got: {reasons}"
        assert REASON_NAVIGATE not in reasons
        assert REASON_MIN_STEPS not in reasons
        assert REASON_PAGE not in reasons

    def test_standardized_verify_step_passes(self):
        """P-Fix-QGate-StdVerify: a bracketed standardizer verify step must
        satisfy has_verify_step (B-30 dry-run false rejections)."""
        case = {
            "case_id": "C_std",
            "case_name": "Standardized verify step test",
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Fill 'John' into the 'Name' input"),
                _step(4, "[Verify] [toast] in container [page]"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY not in reasons, (
            f"Standardized verify step should pass, got: {reasons}"
        )

    def test_case_with_invalid_page_rejected(self):
        """SubTask 10.4: page_name not in route_inventory → rejected."""
        case = {
            "case_id": "C5",
            "case_name": "bad page case",
            "page": "NonExistentPage",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Verify the 'Name' field is visible"),
            ],
        }
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_PAGE in reasons, f"Expected valid_page rejection, got: {reasons}"

    def test_empty_test_points_skips_tp_validation(self):
        """SubTask 10.5: when test_points is empty/skipped, tp validation is
        skipped — an otherwise-valid case still passes (no REASON_TEST_POINT).
        """
        # Skip flag True simulates the empty/skipped test_points.json
        reasons, warnings = _validate_case(
            VALID_CASE, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_TEST_POINT not in reasons, (
            "tp validation should be skipped when test_points is empty"
        )
        assert any("skipped" in w for w in warnings), (
            "Expected a tp-skipped warning when test_points is empty"
        )

    def test_test_point_validation_enabled_when_census_present(self):
        """SubTask 10.5 (positive path): when test_points is non-empty and
        case's page has >=1 test_point, REASON_TEST_POINT is NOT triggered.
        """
        tp_counts = _test_points_by_page([
            {"page": "Library", "label": "Name", "type": "input"},
            {"page": "Library", "label": "Save", "type": "button"},
        ])
        reasons, warnings = _validate_case(
            VALID_CASE, _route_pages(), tp_counts, skip_tp=False,
        )
        assert REASON_TEST_POINT not in reasons
        assert warnings == [], "No skip warning when census is present"

    def test_test_point_rejects_when_page_has_zero_test_points(self):
        """SubTask 10.5 (negative path): census is non-empty but case's page
        has 0 test_points → REASON_TEST_POINT is triggered.
        """
        tp_counts = _test_points_by_page([
            {"page": "Account", "label": "Save", "type": "button"},
        ])
        reasons, _ = _validate_case(
            VALID_CASE, _route_pages(), tp_counts, skip_tp=False,
        )
        assert REASON_TEST_POINT in reasons

    def test_page_name_suffix_mismatch_handled(self):
        """SubTask 10.4: "HomePage" in route_inventory, "Home" in case → passes.

        The "Page" suffix is stripped from BOTH sides during comparison so
        either side may carry the suffix.
        """
        # route_inventory uses "HomePage", case uses "Home" → should match
        route_pages = _build_route_page_names([{"page_name": "HomePage", "menu_path": "Home"}])
        case = {
            "case_id": "C6",
            "case_name": "suffix case",
            "page": "Home",
            "steps": [
                _step(1, "Navigate to Home page"),
                _step(2, "Click 'Save' button"),
                _step(3, "Verify the page loaded"),
            ],
        }
        reasons, _ = _validate_case(
            case, route_pages, _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_PAGE not in reasons, (
            f"Page suffix mismatch should be tolerated, got: {reasons}"
        )

    def test_page_name_suffix_mismatch_other_direction(self):
        """SubTask 10.4 (reverse): "Home" in route_inventory, "HomePage" in case
        → passes. The suffix-stripping is symmetric.
        """
        route_pages = _build_route_page_names([{"page_name": "Home", "menu_path": "Home"}])
        case = {
            "case_id": "C7",
            "case_name": "suffix reverse case",
            "page": "HomePage",
            "steps": [
                _step(1, "Click header menu 'Home'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Verify the page loaded"),
            ],
        }
        reasons, _ = _validate_case(
            case, route_pages, _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_PAGE not in reasons


class TestLiveOverridePageMerge:
    """Live-UI override pages (nav_menu/route_url/element_add) count as
    valid pages — dealforce evidence 2026-09-04: 2 TaskBoardPage boundary
    cases were rejected with reason ``valid_page`` although the page is
    real on the live app (the source route_inventory is stale)."""

    @pytest.fixture
    def patch_live_pages(self, monkeypatch):
        import semantic_harness._00_config.live_ui_overrides as luo

        monkeypatch.setattr(luo, "load_overrides", lambda project: {
            "nav_menu": {"TaskBoardPage": "✅TaskBoard"},
            "route_url": {"TaskBoardPage": "?view=tasklist"},
            "element_add": [
                {"page": "DictionaryPage", "element_type": "button", "label": "Add Option"},
            ],
        })

    def test_override_pages_in_route_set(self, patch_live_pages):
        route_pages = _build_route_page_names(
            [{"page_name": "Home", "menu_path": "Home"}], "dealforce",
        )
        assert "TaskBoard" in route_pages  # suffix-stripped
        assert "Dictionary" in route_pages
        assert "Home" in route_pages

    def test_case_on_override_page_passes_valid_page(self, patch_live_pages):
        route_pages = _build_route_page_names([], "dealforce")
        case = {
            "case_id": "C-LIVE-1",
            "case_name": "boundary form on TaskBoardPage",
            "page": "TaskBoardPage",
            "steps": [
                _step(1, "Navigate to TaskBoardPage"),
                _step(2, "Click 'Add Task' button"),
                _step(3, "Verify the task list loaded"),
            ],
        }
        reasons, _ = _validate_case(
            case, route_pages, _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_PAGE not in reasons, (
            f"Live-override page must pass valid_page, got: {reasons}"
        )

    def test_no_project_keeps_source_pages_only(self, monkeypatch):
        import semantic_harness._00_config.live_ui_overrides as luo

        monkeypatch.setattr(luo, "load_overrides", lambda project: {
            "nav_menu": {"TaskBoardPage": "✅TaskBoard"},
        })
        route_pages = _build_route_page_names(
            [{"page_name": "Home", "menu_path": "Home"}],
        )
        assert "TaskBoard" not in route_pages
        assert "Home" in route_pages

    def test_unknown_project_no_extra_pages(self):
        route_pages = _build_route_page_names(
            [{"page_name": "Home", "menu_path": "Home"}], "no_such_project",
        )
        assert route_pages == {"Home"}

    def test_override_failure_non_blocking(self, monkeypatch):
        import semantic_harness._00_config.live_ui_overrides as luo

        def _boom(project):
            raise RuntimeError("boom")

        monkeypatch.setattr(luo, "load_overrides", _boom)
        route_pages = _build_route_page_names(
            [{"page_name": "Home", "menu_path": "Home"}], "dealforce",
        )
        assert route_pages == {"Home"}


# ── Helpers ─────────────────────────────────────────────────────────────────

class TestHelpers:
    """Tests for low-level helpers."""

    @pytest.mark.parametrize("name,expected", [
        ("HomePage", "Home"),
        ("Home", "Home"),
        ("LoginPage", "Login"),
        ("Login", "Login"),
        ("Page", "Page"),        # too short to strip — preserve
        ("", ""),
        ("SettingsPagePage", "SettingsPage"),   # strip ONE suffix only
    ])
    def test_strip_page_suffix(self, name, expected):
        assert _strip_page_suffix(name) == expected

    @pytest.mark.parametrize("action,expected", [
        ("Click header menu 'Test Case Library'", True),
        ("Navigate to RunPass page", True),
        ("Access page url /login", True),
        # Hover-based dropdown navigation (P11 Tab Switch scenario).
        # scenario_templates.py emits step 1 as
        # "Hover 'Docs' header menu then click 'New Project Online'"
        # for pages reachable via a dropdown submenu. Without the "hover"
        # prefix all 15 P11 cases were falsely rejected by has_navigate_step.
        ("Hover 'Docs' header menu then click 'New Project Online'", True),
        ("Hover 'Settings' header menu then click 'Account'", True),
        ("Click 'Save' button", False),
        ("Verify the page loaded", False),
        ("", False),
    ])
    def test_is_navigate_step(self, action, expected):
        assert _is_navigate_step(action) is expected

    @pytest.mark.parametrize("action,expected", [
        ("Verify the column is sorted", True),
        ("verify main title is 'Home'", True),
        # P-Fix-QGate-StdVerify: LLM fallback standardizer rewrites
        # "Verify ..." into bracketed form "[Verify] [element] ..." —
        # the gate must recognize both spellings.
        ("[Verify] [toast] in container [page]", True),
        ("[Verify] [element] (type=[toast]) in container [page]", True),
        ("Click 'Save' button", False),
        ("Navigate to Home page", False),
        ("", False),
    ])
    def test_is_verify_step(self, action, expected):
        assert _is_verify_step(action) is expected

    def test_case_id_uses_case_id_field_when_present(self):
        assert _case_id({"case_id": "X1", "case_name": "name"}, 0) == "X1"

    def test_case_id_falls_back_to_case_name(self):
        assert _case_id({"case_name": "name"}, 0) == "name"

    def test_case_id_synthetic_when_both_missing(self):
        assert _case_id({}, 2) == "case_3"

    def test_case_page_prefers_page_over_page_name(self):
        # case_generator_v2 uses ``page``; legacy uses ``page_name``
        assert _case_page({"page": "Library", "page_name": "Old"}) == "Library"
        assert _case_page({"page_name": "Library"}) == "Library"
        assert _case_page({}) == ""

    def test_test_points_skipped_when_empty(self):
        assert _test_points_skipped({}) is True
        assert _test_points_skipped({"total_test_points": 0, "test_points": []}) is True
        assert _test_points_skipped({"skipped": True, "total_test_points": 0}) is True
        assert _test_points_skipped({"test_points": []}) is True

    def test_test_points_not_skipped_when_present(self):
        assert _test_points_skipped({
            "total_test_points": 2,
            "test_points": [{"page": "Library"}],
        }) is False

    def test_test_points_by_page_aggregates_counts(self):
        tps = [
            {"page": "Library", "label": "A"},
            {"page": "Library", "label": "B"},
            {"page": "Account", "label": "C"},
            {"page": "HomePage", "label": "D"},   # suffix-stripped to "Home"
        ]
        counts = _test_points_by_page(tps)
        assert counts["Library"] == 2
        assert counts["Account"] == 1
        assert counts["Home"] == 1


# ── SubTask 10.4: rejected_cases.json output ────────────────────────────────

class TestRejectedCasesJsonOutput:
    """SubTask 10.4: validate_cases writes rejected_cases.json."""

    def _setup_output_dir(
        self, tmp_path: Path, cases: List[Dict[str, Any]],
        route_inventory: List[Dict[str, Any]] = ROUTE_INVENTORY,
        test_points_data: Dict[str, Any] = EMPTY_TEST_POINTS_DATA,
    ) -> Path:
        """Build a fake project output_dir with the requested data."""
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        (output_dir / "generated_cases_v2.json").write_text(
            json.dumps({"case_count": len(cases), "cases": cases}),
            encoding="utf-8",
        )
        # route_inventory lives in static_probe_results.json (fallback path)
        (output_dir / "static_probe_results.json").write_text(
            json.dumps({"route_inventory": route_inventory}),
            encoding="utf-8",
        )
        (output_dir / "test_points.json").write_text(
            json.dumps(test_points_data), encoding="utf-8",
        )
        return output_dir

    def _mock_config(self, output_dir: Path) -> ProjectConfig:
        cfg = ProjectConfig(project_name="test")
        cfg.output_dir = output_dir
        return cfg

    def test_rejected_cases_json_written(self, tmp_path: Path):
        """SubTask 10.4: validate_cases writes rejected_cases.json containing
        the rejected case with its rejection reasons.
        """
        # 1 valid + 1 invalid (no verify) case
        invalid_case = {
            "case_id": "BAD1",
            "case_name": "no verify",
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Click 'Reset' button"),
            ],
        }
        output_dir = self._setup_output_dir(tmp_path, [VALID_CASE, invalid_case])
        fake_config = self._mock_config(output_dir)

        with patch(
            "semantic_harness._99_audit.case_quality_gate.ProjectConfig.load",
            return_value=fake_config,
        ):
            result = validate_cases("test")

        # Result assertions
        assert isinstance(result, CaseQualityResult)
        assert result.total_cases == 2
        assert result.passed == 1
        assert result.rejected == 1

        # rejected_cases.json file assertions
        rejected_path = output_dir / "rejected_cases.json"
        assert rejected_path.exists(), "rejected_cases.json must be written"
        payload = json.loads(rejected_path.read_text(encoding="utf-8"))
        assert payload["rejected_count"] == 1
        assert len(payload["rejected_cases"]) == 1
        rc = payload["rejected_cases"][0]
        assert rc["case_id"] == "BAD1"
        assert rc["case_name"] == "no verify"
        assert rc["page_name"] == "Library"
        assert REASON_VERIFY in rc["reasons"]

    def test_validate_cases_no_rejections_when_all_pass(self, tmp_path: Path):
        """When all cases pass, rejected_cases.json still written with empty list."""
        output_dir = self._setup_output_dir(tmp_path, [VALID_CASE])
        fake_config = self._mock_config(output_dir)

        with patch(
            "semantic_harness._99_audit.case_quality_gate.ProjectConfig.load",
            return_value=fake_config,
        ):
            result = validate_cases("test")

        assert result.rejected == 0
        assert result.passed == 1
        rejected_path = output_dir / "rejected_cases.json"
        assert rejected_path.exists()
        payload = json.loads(rejected_path.read_text(encoding="utf-8"))
        assert payload["rejected_count"] == 0
        assert payload["rejected_cases"] == []

    def test_validate_cases_summary_includes_breakdown(self, tmp_path: Path):
        """Result.summary contains rejection_breakdown + test_point_validation flag."""
        output_dir = self._setup_output_dir(tmp_path, [VALID_CASE])
        fake_config = self._mock_config(output_dir)

        with patch(
            "semantic_harness._99_audit.case_quality_gate.ProjectConfig.load",
            return_value=fake_config,
        ):
            result = validate_cases("test")

        assert "rejection_breakdown" in result.summary
        assert "test_point_validation" in result.summary
        assert result.summary["test_point_validation"] == "skipped"
        # breakdown has all 5 reason keys
        for reason in (REASON_MIN_STEPS, REASON_NAVIGATE, REASON_VERIFY,
                       REASON_PAGE, REASON_TEST_POINT):
            assert reason in result.summary["rejection_breakdown"]


# ── CoverageCheck exemption (P-Fix-CoverageCheck-QGate) ─────────────────────

class TestCoverageCheckCaseExemption:
    """CoverageCheck cases are synthetic single-step probes that exercise one
    LLM fallback scenario at runtime. They DELIBERATELY:

      - have only 1 step (one action under test)
      - have NO navigate step (scenario owns routing via LLM fallback)
      - have NO verify step (the scenario action IS the test)
      - have NO page (page-agnostic — runtime fallback owns routing)

    Without the is_coverage_check exemption in _validate_case, these cases
    would be rejected by Check 1-4 (has_min_steps / has_navigate_step /
    has_verify_step / valid_page), defeating the entire scenario coverage
    mechanism (5 synthesized cases dropped at import, 0 enter DB, 0 can
    verify LLM fallback at runtime).

    Evidence (runGuid pipeline_run3.log 2026-08-14 09:25):
      - case_quality_gate rejected 5/93 CoverageCheck cases (reasons:
        has_min_steps + has_navigate_step + has_verify_step + valid_page)
      - import_postprocess dropped them as pre_import:dry_run_failed
      - DB SELECT returned 0 CoverageCheck cases

    This test class verifies:
      A. CoverageCheck case with NO structural requirements passes (all
         5 standard checks skipped).
      B. CoverageCheck case still enforces Check 6 (valid_menu_path) —
         a CoverageCheck case with a fake "Click header menu 'Intent'"
         step is still rejected (defensive guard).
      C. CoverageCheck case emits the expected warning explaining the skip.
      D. validate_cases_inline (used by dry_run_engine) also exempts them —
         ensures dry_run won't reject them either.
      E. Regression: plain case with same shape (1 step, no nav, no verify)
         is STILL rejected (exemption is scoped to is_coverage_check=True).
    """

    # A 1-step CoverageCheck case — would fail Check 1-4 without exemption.
    COVERAGE_CHECK_CASE: Dict[str, Any] = {
        "case_id": "[CoverageCheck] template_not_implemented for test_proj",
        "case_name": "[CoverageCheck] template_not_implemented for test_proj",
        "page": "",  # page-agnostic by design
        "is_coverage_check": True,
        "steps": [
            {
                "step_no": 1,
                "action": "Drag the row to position 5",
                "intent_hint": {
                    "action": "drag",
                    "target": {"type": "row", "label": "data row"},
                    "llm_fallback_eligible": True,
                },
            },
        ],
    }

    def test_coverage_check_case_passes_quality_gate(self):
        """CoverageCheck case must pass despite failing Check 1-4."""
        reasons, warnings = _validate_case(
            self.COVERAGE_CHECK_CASE,
            _route_pages(),
            _empty_tp_counts(),
            skip_tp=True,
        )
        # All 5 structural checks skipped → no rejection reasons.
        assert reasons == [], (
            f"CoverageCheck case should be exempt from Check 1-5, got reasons: {reasons}"
        )
        # Must emit a warning explaining the skip (for traceability).
        assert any("CoverageCheck" in w for w in warnings), (
            f"Expected CoverageCheck skip warning, got: {warnings}"
        )

    def test_coverage_check_case_still_enforces_check6_menu_path(self):
        """Check 6 (valid_menu_path) is STILL enforced on CoverageCheck cases.

        Defensive guard: a CoverageCheck case with a fake header-menu step
        must still be rejected. Current scenario templates never emit such
        steps, but this test guards against future scenario additions.
        """
        case_with_bad_menu = {
            "case_id": "[CoverageCheck] hypothetical_bad_menu",
            "case_name": "[CoverageCheck] hypothetical_bad_menu",
            "page": "",
            "is_coverage_check": True,
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click header menu 'NotARealMenu'",
                },
            ],
        }
        reasons, _ = _validate_case(
            case_with_bad_menu,
            _route_pages(),
            _empty_tp_counts(),
            skip_tp=True,
        )
        # Check 1-5 skipped, but Check 6 (REASON_INVALID_MENU_PATH) fires.
        assert REASON_INVALID_MENU_PATH in reasons, (
            f"CoverageCheck case with invalid header menu should still fail Check 6, "
            f"got reasons: {reasons}"
        )

    def test_validate_cases_inline_exempts_coverage_check(self):
        """validate_cases_inline (used by dry_run_engine) must also exempt.

        Without this, dry_run_engine would mark CoverageCheck cases as
        rejected_by_quality_gate (P-Fix-RootLayer5), skipping mock run
        and dropping them at import.
        """
        from semantic_harness._99_audit.case_quality_gate import (
            validate_cases_inline,
        )
        result = validate_cases_inline(
            cases=[self.COVERAGE_CHECK_CASE],
            route_inventory=ROUTE_INVENTORY,
        )
        assert result.passed == 1, (
            f"CoverageCheck case should pass inline gate, "
            f"got rejected: {result.rejected_cases}"
        )
        assert result.rejected == 0

    def test_plain_case_with_same_shape_still_rejected(self):
        """Regression: a NON-CoverageCheck case with the same shape
        (1 step, no nav, no verify, no page) must STILL be rejected.

        Proves the exemption is scoped to is_coverage_check=True only.
        """
        plain_case = {
            "case_id": "[PlainCase] same_shape",
            "case_name": "[PlainCase] same_shape",
            "page": "",
            # NO is_coverage_check field — this is a normal case.
            "steps": [
                {
                    "step_no": 1,
                    "action": "Drag the row to position 5",
                },
            ],
        }
        reasons, _ = _validate_case(
            plain_case,
            _route_pages(),
            _empty_tp_counts(),
            skip_tp=True,
        )
        # Must fail Check 1+2+3+4 (no exemption).
        assert REASON_MIN_STEPS in reasons
        assert REASON_NAVIGATE in reasons
        assert REASON_VERIFY in reasons
        assert REASON_PAGE in reasons


# ── Data loaders ────────────────────────────────────────────────────────────

class TestLoaders:
    """Tests for the file loaders (route_inventory + test_points)."""

    def test_load_route_inventory_from_bundle(self, tmp_path: Path):
        """When semantic_layer_bundle/route_inventory.json exists, it is used
        (canonical path per spec SubTask 10.2).
        """
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        bundle = output_dir / "semantic_layer_bundle"
        bundle.mkdir()
        (bundle / "route_inventory.json").write_text(
            json.dumps([{"page_name": "Home"}]), encoding="utf-8",
        )
        routes = _load_route_inventory(output_dir)
        assert routes == [{"page_name": "Home"}]

    def test_load_route_inventory_falls_back_to_static_probe_results(
        self, tmp_path: Path,
    ):
        """When bundle is missing, falls back to static_probe_results.json."""
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        (output_dir / "static_probe_results.json").write_text(
            json.dumps({"route_inventory": [{"page_name": "Library"}]}),
            encoding="utf-8",
        )
        routes = _load_route_inventory(output_dir)
        assert routes == [{"page_name": "Library"}]

    def test_load_route_inventory_returns_empty_when_no_source(self, tmp_path: Path):
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        routes = _load_route_inventory(output_dir)
        assert routes == []

    def test_load_test_points_returns_skip_when_missing(self, tmp_path: Path):
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        data, skip = _load_test_points(output_dir)
        assert data == {}
        assert skip is True

    def test_load_test_points_returns_skip_when_empty(self, tmp_path: Path):
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        (output_dir / "test_points.json").write_text(
            json.dumps(EMPTY_TEST_POINTS_DATA), encoding="utf-8",
        )
        data, skip = _load_test_points(output_dir)
        assert skip is True
        assert data.get("skipped") is True

    def test_load_test_points_returns_data_when_present(self, tmp_path: Path):
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        full_data = {
            "project": "testing_coworker",
            "total_test_points": 2,
            "test_points": [
                {"page": "Library", "label": "Name", "type": "input"},
                {"page": "Library", "label": "Save", "type": "button"},
            ],
        }
        (output_dir / "test_points.json").write_text(
            json.dumps(full_data), encoding="utf-8",
        )
        data, skip = _load_test_points(output_dir)
        assert skip is False
        assert data["total_test_points"] == 2
        assert len(data["test_points"]) == 2


# ── Theme 2: case_type classification + type-based verify exemption ────────

from semantic_harness._60_generator.case_generator_v2 import _classify_case_type  # noqa: E402


class TestClassifyCaseType:
    """Theme 2: ``_classify_case_type`` keys off STRUCTURAL properties
    (name patterns + step shapes) so the quality gate can exempt simple
    interaction cases without brittle name-substring matching.
    """

    def test_column_behavior_by_name_marker(self):
        assert _classify_case_type("Library - column behavior", []) == "column_behavior"

    def test_column_behavior_by_structural_steps(self):
        """All steps are single click/fill on a table column → column_behavior
        even without the name marker."""
        steps = [
            {"action": "Click the 'Name' column header to sort ascending"},
            {"action": "Fill 'abc' into the 'Status' column filter input"},
        ]
        assert _classify_case_type("Library - sort interaction", steps) == "column_behavior"

    def test_crud_field_create_entity(self):
        name = "Test Case Library - Create Entity (P1) - Test Case ID"
        assert _classify_case_type(name, []) == "crud_field"

    def test_crud_field_update_entity(self):
        name = "Account - Update Entity (P3) - Name"
        assert _classify_case_type(name, []) == "crud_field"

    def test_form_submit(self):
        name = "Test Case Library - Form Submit + Verify (P10) - Test Case ID"
        assert _classify_case_type(name, []) == "form_submit"

    def test_coverage_check_by_name_marker(self):
        assert _classify_case_type("[CoverageCheck] multi_target for ups", []) == "coverage_check"

    def test_verify_only_by_name_marker(self):
        assert _classify_case_type("[Verify] Library loaded", []) == "verify_only"

    def test_verify_only_by_all_verify_steps(self):
        steps = [
            {"action": "Verify the title is 'Home'"},
            {"action": "Verify the table has 3 rows"},
        ]
        assert _classify_case_type("Library - checks", steps) == "verify_only"

    def test_navigation_only(self):
        steps = [
            {"action": "Click header menu 'Test Case Library'"},
            {"action": "Navigate to Home page"},
        ]
        assert _classify_case_type("Library - nav flow", steps) == "navigation"

    def test_default_for_unmatched_standard_case(self):
        assert _classify_case_type("Library - some standard case", []) == "default"

    def test_form_submit_does_not_collide_with_verify_only(self):
        """Name contains "Form Submit" but not a "[Verify" marker, and steps
        are not all verify → form_submit (not verify_only).
        """
        name = "Library - Form Submit + Verify (P10)"
        steps = [{"action": "Click 'Save' button"}, {"action": "Fill 'x' into 'y'"}]
        assert _classify_case_type(name, steps) == "form_submit"


class TestCaseTypeExemption:
    """Theme 2: Check 3 (has_verify_step) exempts by structural ``case_type``,
    not by a brittle "column behavior" name substring.

    Root cause (the bug this fixes): the previous fix only exempted cases
    whose case_name literally contained "column behavior". 140
    CRUD/Form-Submit cases (names carry "Create Entity (P1)" /
    "Form Submit + Verify (P10)") were rejected because they lack a verify
    step. The fix classifies each case into a structural case_type at
    generation time and the gate exempts
    {column_behavior, crud_field, form_submit} by type.
    """

    def _case_without_verify(
        self, case_type: str, case_name: str,
    ) -> Dict[str, Any]:
        """3-step case (nav + click + fill) with NO verify step — would be
        rejected by Check 3 without the case_type exemption.
        """
        return {
            "case_id": f"C-{case_type}",
            "case_name": case_name,
            "case_type": case_type,
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'New Library' button"),
                _step(3, "Fill 'AutoTest' into the 'Name' input"),
            ],
        }

    def test_column_behavior_case_exempt_from_verify_check(self):
        case = self._case_without_verify("column_behavior", "Library - column behavior")
        reasons, warnings = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY not in reasons
        assert any("column_behavior" in w and "skipped by type" in w for w in warnings)

    def test_crud_field_case_exempt_from_verify_check(self):
        """The bug: Create Entity (P1) cases were rejected — now exempt by type."""
        case = self._case_without_verify(
            "crud_field",
            "Test Case Library - Create Entity (P1) - Test Case ID",
        )
        reasons, warnings = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY not in reasons
        assert any("crud_field" in w for w in warnings)

    def test_form_submit_case_exempt_from_verify_check(self):
        """The bug: Form Submit + Verify (P10) cases were rejected — now exempt."""
        case = self._case_without_verify(
            "form_submit",
            "Test Case Library - Form Submit + Verify (P10) - Test Case ID",
        )
        reasons, warnings = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY not in reasons
        assert any("form_submit" in w for w in warnings)

    def test_default_case_without_verify_still_rejected(self):
        """A default-typed case without a verify step is still rejected."""
        case = self._case_without_verify("default", "Library - standard case")
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY in reasons

    def test_navigation_type_not_exempt(self):
        """navigation case_type is NOT in the exempt set → still requires a
        verify step when the case has interaction steps."""
        case = self._case_without_verify("navigation", "Library - nav case")
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY in reasons

    def test_verify_only_type_not_exempt(self):
        """verify_only case_type is NOT in the exempt set. (verify_only cases
        by definition have verify steps, but the type itself isn't an
        exemption — confirms the exempt set is narrowly scoped.)"""
        case = self._case_without_verify("verify_only", "[Verify] Library loaded")
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY in reasons

    def test_backward_compat_missing_case_type_falls_back_to_name(self, caplog):
        """Old generated_cases_v2.json files lack ``case_type``. The gate
        falls back to the DEPRECATED name-based "column behavior" check so
        old files still pass, and logs a deprecation warning.
        """
        case = self._case_without_verify("", "Library - column behavior")
        case.pop("case_type")  # simulate old file with no case_type field
        with caplog.at_level("WARNING"):
            reasons, warnings = _validate_case(
                case, _route_pages(), _empty_tp_counts(), skip_tp=True,
            )
        assert REASON_VERIFY not in reasons  # exempt via name fallback
        assert any("skipped by type" in w for w in warnings)
        assert any("case_type field missing" in r.message for r in caplog.records)

    def test_backward_compat_missing_case_type_non_column_rejected(self):
        """Old file without case_type whose name does NOT contain
        "column behavior" → not exempt (deprecated path only exempts the
        column-behavior name) → still rejected without a verify step.

        Demonstrates WHY the type-based fix is needed: the old name-based
        fallback still rejects CRUD cases, so regenerated cases must carry
        case_type to be correctly exempted.
        """
        case = self._case_without_verify("", "Library - Create Entity (P1)")
        case.pop("case_type")
        reasons, _ = _validate_case(
            case, _route_pages(), _empty_tp_counts(), skip_tp=True,
        )
        assert REASON_VERIFY in reasons


class TestProjectScopedMenuCheck:
    """P-Fix-QGate-ProjectMenu: the gate must scope nav-menu state to the
    project under validation before running the valid_menu_path check.

    DealForce evidence (2026-09-13): 15 dry-run cases clicking real target
    menus ("Click header menu '🗂️ Deals'") were rejected with
    valid_menu_path because the check consulted the PLATFORM menu
    inventory (testing_coworker) in standalone gate/dry-run processes.
    """

    def test_inline_gate_configures_nav_menu_for_project(self, monkeypatch):
        from semantic_harness._00_config import nav_menu_config

        # configure_for_project mutates the nav module's GLOBAL dicts —
        # snapshot and restore them so this test leaks no state.
        # (ACTUAL_MENUS is a set; copy.copy handles both container types.)
        saved = {
            name: copy.copy(getattr(nav_menu_config, name))
            for name in ("ROUTE_TO_MENU", "MENU_TO_ROUTE", "ACTUAL_MENUS")
        }

        calls: list = []

        def fake_load_route_to_menu(project):
            calls.append(project)
            return {"Deals": "Deals"}

        monkeypatch.setattr(
            nav_menu_config, "load_route_to_menu", fake_load_route_to_menu
        )

        case = {
            "case_id": "M1",
            "case_name": "menu case",
            "page": "Deals",
            "steps": [
                _step(1, "Click header menu 'Deals'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Fill 'John' into the 'Name' input"),
                _step(4, "Verify the page loaded"),
            ],
        }
        try:
            result = validate_cases_inline(
                [case], [{"page_name": "Deals"}], project="menu_proj",
            )
            # The gate re-scoped the menu state to the project being
            # validated (peek + configure → loaded twice for menu_proj)…
            assert calls and calls[0] == "menu_proj"
            # …so the target-app menu label passes valid_menu_path.
            assert result.rejected == 0, (
                f"Target-app menu case should pass, got: "
                f"{[r['reasons'] for r in result.rejected_cases]}"
            )
        finally:
            for name, snapshot in saved.items():
                target = getattr(nav_menu_config, name)
                target.clear()
                target.update(snapshot)

    def test_inline_gate_empty_project_keeps_process_state(self, monkeypatch):
        from semantic_harness._00_config import nav_menu_config

        calls: list = []

        def fake_load_route_to_menu(project):
            calls.append(project)
            return {}

        monkeypatch.setattr(
            nav_menu_config, "load_route_to_menu", fake_load_route_to_menu
        )
        case = {
            "case_id": "M2",
            "case_name": "no project case",
            "page": "Library",
            "steps": [
                _step(1, "Click header menu 'Test Case Library'"),
                _step(2, "Click 'Save' button"),
                _step(3, "Fill 'John' into the 'Name' input"),
                _step(4, "Verify the page loaded"),
            ],
        }
        result = validate_cases_inline(
            [case], [{"page_name": "Library"}], project="",
        )
        # Empty project → no re-configuration (current process state kept).
        assert calls == []
        assert result.rejected == 0

