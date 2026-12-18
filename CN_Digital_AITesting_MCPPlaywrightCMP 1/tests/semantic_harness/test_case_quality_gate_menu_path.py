"""Case quality gate menu_path validation tests (P-Fix-QGate-MenuPath).

Regression guards for the 2026-08-05 batch run bug:
- 139 cases failed with "Menu item not found" because cases_master.json
  contained "Click header menu 'Intent'/'Run Pass'/'Prd'" steps.
- These steps passed the quality gate because the gate only checked the
  "Click header menu" prefix, not whether the menu label is a REAL
  header menu entry.

Fix: case_quality_gate.py Check 6 (valid_menu_path) — extracts the menu
label from "Click header menu 'X'" and validates it against
nav_menu_config.is_nav_menu_page.

Test coverage:
1. "Click header menu 'Test Suite'" (real menu) → passes
2. "Click header menu 'Intent'" (route name, NOT a menu) → rejected
3. "Click header menu 'Run Pass'" → rejected
4. "Click header menu 'Prd'" → rejected
5. "Access page url /intent" (URL nav, not menu click) → passes
6. "Navigate to Intent page" (generic nav) → passes
7. "Hover 'Settings' header menu then click 'Account'" (dropdown) → passes
"""
# NOTE: no sys.path hack here — tests/semantic_harness/conftest.py already
# inserts scripts/ into sys.path. Inserting tests/ here shadowed the real
# semantic_harness package with tests/semantic_harness (which has an
# __init__.py) and broke collection with ModuleNotFoundError.
from semantic_harness._99_audit.case_quality_gate import (
    _extract_header_menu_target,
    _is_valid_menu_path,
    _validate_case,
    REASON_INVALID_MENU_PATH,
    REASON_MIN_STEPS,
    REASON_NAVIGATE,
    REASON_VERIFY,
    REASON_PAGE,
)


class TestExtractHeaderMenuTarget:
    """Verify _extract_header_menu_target correctly parses action strings."""

    def test_simple_header_menu_click(self):
        assert _extract_header_menu_target("Click header menu 'Test Suite'") == "Test Suite"

    def test_single_word_menu(self):
        assert _extract_header_menu_target("Click header menu 'Home'") == "Home"

    def test_non_menu_action_returns_none(self):
        assert _extract_header_menu_target("Access page url /intent") is None
        assert _extract_header_menu_target("Navigate to Intent page") is None
        assert _extract_header_menu_target("Verify 'text' is visible") is None

    def test_dropdown_hover_click_returns_none(self):
        """Dropdown child clicks use 'Hover ... then click ...' format — not a simple header menu click."""
        assert _extract_header_menu_target(
            "Hover 'Settings' header menu then click 'Account'"
        ) is None

    def test_empty_action_returns_none(self):
        assert _extract_header_menu_target("") is None
        assert _extract_header_menu_target(None) is None


class TestIsValidMenuPath:
    """Verify _is_valid_menu_path checks against nav_menu_config."""

    def test_real_menu_label_passes(self):
        """Real header menu labels should pass validation."""
        # 'Test Suite' is a real header menu entry in nav_menu_config
        assert _is_valid_menu_path("Test Suite") is True

    def test_route_name_intent_fails(self):
        """'Intent' is a route name, NOT a real header menu entry."""
        assert _is_valid_menu_path("Intent") is False

    def test_route_name_runpass_fails(self):
        """'Run Pass' is a route name, NOT a real header menu entry."""
        assert _is_valid_menu_path("Run Pass") is False

    def test_route_name_prd_fails(self):
        """'Prd' is a route name, NOT a real header menu entry."""
        assert _is_valid_menu_path("Prd") is False

    def test_empty_menu_path_fails(self):
        assert _is_valid_menu_path("") is False
        assert _is_valid_menu_path(None) is False


class TestValidateCaseMenuPath:
    """Verify _validate_case rejects cases with fake header-menu steps."""

    def _make_case(self, page, steps):
        return {
            "page_name": page,
            "case_name": f"Test case for {page}",
            "steps": steps,
        }

    def _valid_route_pages(self):
        """Route pages set that includes common pages."""
        return {"Intent", "RunPass", "Prd", "TestSuite", "Home", "Library", "Terminology"}

    def test_case_with_real_menu_passes(self):
        """Case with 'Click header menu 'Test Suite'' should NOT be rejected for menu_path."""
        case = self._make_case("TestSuite", [
            {"step_no": 1, "action": "Click header menu 'Test Suite'"},
            {"step_no": 2, "action": "Click 'Add' button"},
            {"step_no": 3, "action": "Verify 'Success' is visible"},
        ])
        reasons, _ = _validate_case(case, self._valid_route_pages(), {}, skip_tp=True)
        assert REASON_INVALID_MENU_PATH not in reasons, (
            f"Real menu label 'Test Suite' should pass menu_path validation. "
            f"Reasons: {reasons}"
        )

    def test_case_with_fake_menu_intent_rejected(self):
        """Case with 'Click header menu 'Intent'' MUST be rejected (P-Fix-QGate-MenuPath)."""
        case = self._make_case("Intent", [
            {"step_no": 1, "action": "Click header menu 'Intent'"},
            {"step_no": 2, "action": "Click 'Add' button"},
            {"step_no": 3, "action": "Verify 'Success' is visible"},
        ])
        reasons, _ = _validate_case(case, self._valid_route_pages(), {}, skip_tp=True)
        assert REASON_INVALID_MENU_PATH in reasons, (
            f"'Click header menu Intent' must be rejected — Intent is a route "
            f"name, NOT a real header menu entry. Reasons: {reasons}"
        )

    def test_case_with_fake_menu_runpass_rejected(self):
        """Case with 'Click header menu 'Run Pass'' MUST be rejected."""
        case = self._make_case("RunPass", [
            {"step_no": 1, "action": "Click header menu 'Run Pass'"},
            {"step_no": 2, "action": "Click 'Add' button"},
            {"step_no": 3, "action": "Verify 'Success' is visible"},
        ])
        reasons, _ = _validate_case(case, self._valid_route_pages(), {}, skip_tp=True)
        assert REASON_INVALID_MENU_PATH in reasons, (
            f"'Click header menu Run Pass' must be rejected. Reasons: {reasons}"
        )

    def test_case_with_fake_menu_prd_rejected(self):
        """Case with 'Click header menu 'Prd'' MUST be rejected."""
        case = self._make_case("Prd", [
            {"step_no": 1, "action": "Click header menu 'Prd'"},
            {"step_no": 2, "action": "Click 'Add' button"},
            {"step_no": 3, "action": "Verify 'Success' is visible"},
        ])
        reasons, _ = _validate_case(case, self._valid_route_pages(), {}, skip_tp=True)
        assert REASON_INVALID_MENU_PATH in reasons, (
            f"'Click header menu Prd' must be rejected. Reasons: {reasons}"
        )

    def test_case_with_url_navigation_passes(self):
        """Case with 'Access page url /intent' should NOT be rejected for menu_path."""
        case = self._make_case("Intent", [
            {"step_no": 1, "action": "Access page url /intent"},
            {"step_no": 2, "action": "Click 'Add' button"},
            {"step_no": 3, "action": "Verify 'Success' is visible"},
        ])
        reasons, _ = _validate_case(case, self._valid_route_pages(), {}, skip_tp=True)
        assert REASON_INVALID_MENU_PATH not in reasons, (
            f"URL navigation should not trigger menu_path validation. "
            f"Reasons: {reasons}"
        )

    def test_case_with_generic_navigate_passes(self):
        """Case with 'Navigate to Intent page' should NOT be rejected for menu_path."""
        case = self._make_case("Intent", [
            {"step_no": 1, "action": "Navigate to Intent page"},
            {"step_no": 2, "action": "Click 'Add' button"},
            {"step_no": 3, "action": "Verify 'Success' is visible"},
        ])
        reasons, _ = _validate_case(case, self._valid_route_pages(), {}, skip_tp=True)
        assert REASON_INVALID_MENU_PATH not in reasons, (
            f"Generic 'Navigate to X page' should not trigger menu_path validation. "
            f"Reasons: {reasons}"
        )
