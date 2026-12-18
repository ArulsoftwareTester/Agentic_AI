"""P0 Task 3 (harness-runtime-executability-precheck): start_url derivation tests.

Every generated case MUST declare a ``start_url`` field — the URL the browser
must be on before step 1 executes. The orchestrator calls
``page.goto(start_url)`` before step 1 when start_url is non-null.

Derivation priority chain (per spec "Resolved Questions" point 4):
  (1) First step is navigate -> start_url = navigate target's URL (via
      ROUTE_TO_URL lookup). For "Access page url /path", the URL is
      extracted directly from the action text.
  (2) First step is select/click on a global element (project navigator,
      header menu, user menu, breadcrumb, global header) -> start_url =
      "/home". Identified via ``intent_hint.target.semantic_locator.context
      == "menu"`` OR action text matches ``_GLOBAL_ELEMENT_PATTERNS``.
  (3) Otherwise (anomalous) -> start_url = "/home" (safest default).

This test suite verifies:
  - Priority 1: navigate step -> correct URL from ROUTE_TO_URL
  - Priority 2: global element interaction -> "/home"
  - Priority 3: anomalous first step -> "/home"
  - Edge cases: empty steps, non-dict step, intent_hint.page resolution
  - Helper functions: _is_navigate_action, _extract_navigate_page_name,
    _GLOBAL_ELEMENT_PATTERNS regex coverage

Background: the "Select 'Testing Coworker' in project navigator" failure
(runGuid=0c8b3050 Step1) was caused by the browser being left at /runPass
by the previous case. start_url="/home" ensures the browser resets to a
page where the project navigator is visible before step 1 executes.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Ensure scripts/ is on sys.path for semantic_harness imports
_CMP_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _CMP_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator.element_case_builder import (
    _GLOBAL_ELEMENT_PATTERNS,
    _default_start_url,
    _derive_start_url,
    _extract_navigate_page_name,
    _is_navigate_action,
)
from semantic_harness._00_config.nav_menu_config import (
    MENU_TO_ROUTE,
    ROUTE_TO_MENU,
    ROUTE_TO_URL,
)


# ── Priority 1: First step is navigate → start_url = target page's URL ────


class TestPriority1Navigate:
    """Priority 1: first step is a navigate action → start_url = target URL."""

    def test_click_header_menu_home(self):
        """"Click header menu 'Home'" → start_url = "/home" (Home is in ROUTE_TO_URL)."""
        steps = [{"action": "Click header menu 'Home'"}]
        assert _derive_start_url(steps) == "/home"

    def test_click_header_menu_library(self):
        """"Click header menu 'Test Case Library'" → start_url = "/library".

        Menu label "Test Case Library" → MENU_TO_ROUTE → page_name "Library"
        → ROUTE_TO_URL → "/library".
        """
        steps = [{"action": "Click header menu 'Test Case Library'"}]
        assert _derive_start_url(steps) == "/library"

    def test_click_header_menu_test_suite(self):
        """"Click header menu 'Test Suite'" → start_url = "/suite".

        Menu label "Test Suite" → MENU_TO_ROUTE → page_name "Site"
        → ROUTE_TO_URL → "/suite".
        """
        steps = [{"action": "Click header menu 'Test Suite'"}]
        assert _derive_start_url(steps) == "/suite"

    def test_navigate_to_library_page(self):
        """"Navigate to Library page" → start_url = "/library"."""
        steps = [{"action": "Navigate to Library page"}]
        assert _derive_start_url(steps) == "/library"

    def test_navigate_to_home_page(self):
        """"Navigate to Home page" → start_url = "/home"."""
        steps = [{"action": "Navigate to Home page"}]
        assert _derive_start_url(steps) == "/home"

    def test_access_page_url(self):
        """"Access page url /runpass" → start_url = "/runpass" (URL from action text)."""
        steps = [{"action": "Access page url /runpass"}]
        assert _derive_start_url(steps) == "/runpass"

    def test_hover_dropdown_then_click(self):
        """"Hover 'Docs' header menu then click 'Documentation'" → start_url = "/documentation"."""
        steps = [{"action": "Hover 'Docs' header menu then click 'Documentation'"}]
        assert _derive_start_url(steps) == "/documentation"

    def test_navigate_with_intent_hint_page(self):
        """Navigate step with intent_hint.page → start_url from ROUTE_TO_URL[page]."""
        steps = [{
            "action": "Click header menu 'Home'",
            "intent_hint": {"action": "navigate", "page": "Library"},
        }]
        assert _derive_start_url(steps) == "/library"

    def test_navigate_unknown_page_falls_back_to_home(self):
        """Navigate to a page not in ROUTE_TO_URL → start_url = "/home" (default)."""
        steps = [{"action": "Navigate to UnknownPage page"}]
        assert _derive_start_url(steps) == "/home"

    def test_navigate_account_page(self):
        """"Click header menu 'Environment & Account'" → start_url = "/account"."""
        steps = [{"action": "Click header menu 'Environment & Account'"}]
        assert _derive_start_url(steps) == "/account"


# ── Priority 2: First step is global element → start_url = "/home" ────────


class TestPriority2GlobalElement:
    """Priority 2: first step is select/click on a global element → "/home"."""

    def test_click_project_navigator(self):
        """"Click 'project navigator' button" → start_url = "/home" (global element)."""
        steps = [{"action": "Click 'project navigator' button"}]
        assert _derive_start_url(steps) == "/home"

    def test_select_in_project_navigator(self):
        """"Select 'Testing Coworker' in project navigator" → start_url = "/home".

        This is the canonical case from runGuid=0c8b3050 Step1 — the original
        failure that motivated the start_url feature.
        """
        steps = [{"action": "Select 'Testing Coworker' in project navigator"}]
        assert _derive_start_url(steps) == "/home"

    def test_click_user_menu(self):
        """"Click 'user menu' dropdown" → start_url = "/home" (global element)."""
        steps = [{"action": "Click 'user menu' dropdown"}]
        assert _derive_start_url(steps) == "/home"

    def test_click_breadcrumb(self):
        """"Click 'breadcrumb' link" → start_url = "/home" (global element)."""
        steps = [{"action": "Click 'breadcrumb' link"}]
        assert _derive_start_url(steps) == "/home"

    def test_click_global_header(self):
        """"Click 'global header' area" → start_url = "/home" (global element)."""
        steps = [{"action": "Click 'global header' area"}]
        assert _derive_start_url(steps) == "/home"

    def test_intent_hint_context_menu(self):
        """Step with intent_hint.target.semantic_locator.context="menu" → "/home"."""
        steps = [{
            "action": "Click 'Settings' icon",
            "intent_hint": {
                "action": "click",
                "target": {
                    "type": "button",
                    "semantic_locator": {"context": "menu", "label": "Settings"},
                },
            },
        }]
        assert _derive_start_url(steps) == "/home"

    def test_intent_hint_context_menu_overrides_non_global_text(self):
        """context="menu" → "/home" even when action text doesn't match _GLOBAL_ELEMENT_PATTERNS."""
        steps = [{
            "action": "Click 'Settings' icon",
            "intent_hint": {
                "action": "click",
                "target": {
                    "type": "button",
                    "semantic_locator": {"context": "menu", "label": "Settings"},
                },
            },
        }]
        # Action text "Click 'Settings' icon" does NOT match _GLOBAL_ELEMENT_PATTERNS
        assert not _GLOBAL_ELEMENT_PATTERNS.search("Click 'Settings' icon")
        # But context="menu" still triggers priority 2
        assert _derive_start_url(steps) == "/home"


# ── Priority 3: Anomalous first step → start_url = "/home" ────────────────


class TestPriority3Anomalous:
    """Priority 3: anomalous first step (no navigate, no global element) → "/home"."""

    def test_first_step_verify(self):
        """First step is "Verify ..." (anomalous) → start_url = "/home"."""
        steps = [{"action": "Verify 'Welcome' text is visible"}]
        assert _derive_start_url(steps) == "/home"

    def test_first_step_fill(self):
        """First step is "Fill ..." (anomalous — no navigate first) → "/home"."""
        steps = [{"action": "Fill 'test' into the 'Name' input field"}]
        assert _derive_start_url(steps) == "/home"

    def test_first_step_click_non_global_button(self):
        """First step is "Click 'Save' button" (non-global, anomalous) → "/home"."""
        steps = [{"action": "Click 'Save' button"}]
        assert _derive_start_url(steps) == "/home"

    def test_first_step_toggle(self):
        """First step is "Toggle ..." (anomalous) → "/home"."""
        steps = [{"action": "Toggle the 'Auto-refresh' checkbox"}]
        assert _derive_start_url(steps) == "/home"

    def test_empty_steps(self):
        """Empty steps list → start_url = "/home"."""
        assert _derive_start_url([]) == "/home"

    def test_none_steps(self):
        """None steps → start_url = "/home"."""
        assert _derive_start_url(None) == "/home"  # type: ignore[arg-type]

    def test_first_step_not_dict(self):
        """First step is not a dict → start_url = "/home"."""
        steps = ["not a dict"]  # type: ignore[list-item]
        assert _derive_start_url(steps) == "/home"

    def test_first_step_empty_action(self):
        """First step has empty action → start_url = "/home"."""
        steps = [{"action": ""}]
        assert _derive_start_url(steps) == "/home"

    def test_first_step_no_action_key(self):
        """First step has no "action" key → start_url = "/home"."""
        steps = [{"step_no": 1}]
        assert _derive_start_url(steps) == "/home"


# ── Helper function tests ─────────────────────────────────────────────────


class TestIsNavigateAction:
    """Test _is_navigate_action helper."""

    @pytest.mark.parametrize("action", [
        "Click header menu 'Home'",
        "click header menu 'Home'",
        "Hover 'Docs' header menu then click 'Documentation'",
        "hover 'Docs' header menu then click 'Documentation'",
        "Navigate to Library page",
        "navigate to Library page",
        "Access page url /runpass",
        "access page url /runpass",
    ])
    def test_navigate_actions(self, action):
        """All navigate action patterns return True."""
        assert _is_navigate_action(action) is True

    @pytest.mark.parametrize("action", [
        "Click 'Save' button",
        "Fill 'test' into the 'Name' input field",
        "Verify 'Welcome' text is visible",
        "Select 'Option 1' from the 'Status' dropdown",
        "Toggle the 'Auto-refresh' checkbox",
        "",
    ])
    def test_non_navigate_actions(self, action):
        """Non-navigate action patterns return False."""
        assert _is_navigate_action(action) is False


class TestExtractNavigatePageName:
    """Test _extract_navigate_page_name helper."""

    def test_click_header_menu_home(self):
        """"Click header menu 'Home'" → page_name = "Home"."""
        step = {"action": "Click header menu 'Home'"}
        assert _extract_navigate_page_name(step) == "Home"

    def test_click_header_menu_library(self):
        """"Click header menu 'Test Case Library'" → page_name = "Library" (via MENU_TO_ROUTE)."""
        step = {"action": "Click header menu 'Test Case Library'"}
        assert _extract_navigate_page_name(step) == "Library"

    def test_click_header_menu_test_suite(self):
        """"Click header menu 'Test Suite'" → page_name = "Site" (via MENU_TO_ROUTE)."""
        step = {"action": "Click header menu 'Test Suite'"}
        assert _extract_navigate_page_name(step) == "Site"

    def test_navigate_to_library_page(self):
        """"Navigate to Library page" → page_name = "Library"."""
        step = {"action": "Navigate to Library page"}
        assert _extract_navigate_page_name(step) == "Library"

    def test_hover_dropdown(self):
        """"Hover 'Docs' header menu then click 'Documentation'" → page_name = "Documentation"."""
        step = {"action": "Hover 'Docs' header menu then click 'Documentation'"}
        assert _extract_navigate_page_name(step) == "Documentation"

    def test_intent_hint_page_takes_priority(self):
        """intent_hint.page is used first (before action text parsing)."""
        step = {
            "action": "Click header menu 'Home'",
            "intent_hint": {"page": "Library"},
        }
        assert _extract_navigate_page_name(step) == "Library"

    def test_empty_action(self):
        """Empty action → page_name = ""."""
        step = {"action": ""}
        assert _extract_navigate_page_name(step) == ""

    def test_non_navigate_action(self):
        """Non-navigate action → page_name = ""."""
        step = {"action": "Click 'Save' button"}
        assert _extract_navigate_page_name(step) == ""


class TestGlobalElementPatterns:
    """Test _GLOBAL_ELEMENT_PATTERNS regex coverage."""

    @pytest.mark.parametrize("text", [
        "Click 'project navigator' button",
        "Select 'Testing Coworker' in project navigator",
        "Click 'user menu' dropdown",
        "Click 'breadcrumb' link",
        "Click 'global header' area",
        "PROJECT NAVIGATOR",
        "Header Menu",
        "User Menu",
    ])
    def test_matches_global_elements(self, text):
        """All global element patterns match."""
        assert _GLOBAL_ELEMENT_PATTERNS.search(text) is not None

    @pytest.mark.parametrize("text", [
        "Click 'Save' button",
        "Fill 'test' into the 'Name' input field",
        "Verify 'Welcome' text is visible",
        "Click 'Settings' icon",
        "Toggle the 'Auto-refresh' checkbox",
    ])
    def test_does_not_match_non_global(self, text):
        """Non-global element patterns do not match."""
        assert _GLOBAL_ELEMENT_PATTERNS.search(text) is None


# ── ROUTE_TO_URL mapping integrity ────────────────────────────────────────


class TestRouteToUrlMapping:
    """Verify ROUTE_TO_URL mapping is consistent with ROUTE_TO_MENU + MENU_TO_ROUTE."""

    def test_route_to_url_has_all_nav_menu_pages(self):
        """Every page_name in ROUTE_TO_MENU should have a URL in ROUTE_TO_URL.

        Exception: "HelperManifest" and "AiOutputTemplate" are in ROUTE_TO_MENU
        but may not have routes in static_probe_results.json (they're future
        placeholders). These are excluded from the check.
        """
        _EXEMPT = {"HelperManifest", "AiOutputTemplate"}
        for page_name in ROUTE_TO_MENU:
            if page_name in _EXEMPT:
                continue
            assert page_name in ROUTE_TO_URL, (
                f"page_name '{page_name}' is in ROUTE_TO_MENU but missing from "
                f"ROUTE_TO_URL — add its URL path to nav_menu_config.py"
            )

    def test_route_to_url_values_are_paths(self):
        """Every ROUTE_TO_URL value should start with '/' (it's a URL path)."""
        for page_name, url in ROUTE_TO_URL.items():
            assert url.startswith("/"), (
                f"ROUTE_TO_URL['{page_name}'] = '{url}' does not start with '/' — "
                f"it must be a URL path for page.goto()"
            )

    def test_home_url_is_not_root(self):
        """ROUTE_TO_URL['Home'] should be '/home', not '/' (in_menu=true path)."""
        assert ROUTE_TO_URL["Home"] == "/home"

    def test_site_url_is_suite(self):
        """ROUTE_TO_URL['Site'] should be '/suite' (not '/testSuite')."""
        assert ROUTE_TO_URL["Site"] == "/suite"


# ── Integration: case dict builders include start_url ────────────────────


class TestCaseDictStartUrl:
    """Verify that case dict builders include start_url in the output.

    These are smoke tests — they verify the field is present and non-empty,
    not the full case generation pipeline.
    """

    def test_build_case_dict_includes_start_url(self):
        """case_generator_v2._build_case_dict includes start_url in the output."""
        from semantic_harness._60_generator.case_generator_v2 import _build_case_dict

        steps = [
            {"step_no": 1, "action": "Click header menu 'Home'"},
            {"step_no": 2, "action": "Click 'New' button"},
        ]
        case = _build_case_dict("Home", "P1", steps)
        assert "start_url" in case
        assert case["start_url"] == "/home"

    def test_build_case_includes_start_url(self):
        """case_matrix_generators._build_case includes start_url in the output."""
        from semantic_harness._60_generator.case_matrix_generators import DomainA

        # DomainA takes no constructor args (project is hardcoded to
        # "testing_coworker" inside the helpers via _load_test_points_label_index).
        gen = DomainA()
        # _build_navigate_step auto-resolves menu_path from nav_menu_config
        # (page="Library" -> menu label "Test Case Library"), so the action
        # text becomes "Click header menu 'Test Case Library'" and
        # intent_hint.page="Library" -> ROUTE_TO_URL["Library"]="/library".
        steps = [
            gen._build_navigate_step(1, "Library"),
            gen._build_click_step(2, "New"),
        ]
        case = gen._build_case("A1", "Library", "form", "Create TestCase", steps)
        assert case is not None
        assert "start_url" in case
        assert case["start_url"] == "/library"

    def test_start_url_default_value(self):
        """Platform default start_url is "/home" (dynamic lookup, P0 Task 3).

        _default_start_url() reads nav_menu_config.DEFAULT_START_URL at CALL
        time; in the un-configured (platform) state it is "/home".
        """
        assert _default_start_url() == "/home"
