"""Unit tests for P-Fix batch (2026-08-05): 5 root cause fixes in case generation.

Root causes fixed:
  1. P-Fix-DupIndexLeak: #N suffix leaked from case_name into action text
     ("Click 'Refresh #2' button" — button doesn't exist on page)
  2. P-Fix-BllHallucination: DomainM generated UI test cases from BLL try/catch
     patterns (hallucinated "Retry" button, "DashboardBLL exception" UI elements)
  3. P-Fix-EmptyTable: P9 fallback verified "column contains data rows" which
     fails on empty tables (no data precondition)
  4. P-Fix-ColumnNameAsSearchLabel: table_column routed to P4 (Search) which
     used column name as search input label ("Fill 'Test Case ID' into search")
  5. P-Fix-DupIndexLeak (dry run): mock_runner fuzzy match let "Refresh #2"
     match "Refresh" via substring, hiding the #N leak bug
"""
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Ensure scripts/ is on sys.path for semantic_harness imports
_CMP_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _CMP_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))


# ── Root Cause 1: #N suffix leak ────────────────────────────────────────────

class TestDupIndexLeakFix:
    """P-Fix-DupIndexLeak: display_label (with #N) is for case_name only;
    test_point_labels holds the clean label for action text.
    """

    def test_type_to_scenarios_table_column_no_p4(self):
        """table_column should NOT be routed to P4 (Search/Filter)."""
        from semantic_harness._60_generator.case_generator_v2 import _TYPE_TO_SCENARIOS
        assert "P4" not in _TYPE_TO_SCENARIOS["table_column"], (
            "table_column should not route to P4 — column names are not search labels"
        )

    def test_type_to_scenarios_table_column_has_table_scenarios(self):
        """table_column should still route to P12/P17/P29 (table scenarios)."""
        from semantic_harness._60_generator.case_generator_v2 import _TYPE_TO_SCENARIOS
        scenarios = _TYPE_TO_SCENARIOS["table_column"]
        for expected in ("P12", "P17", "P29"):
            assert expected in scenarios, f"table_column should route to {expected}"


# ── Root Cause 2: BLL hallucination disabled ────────────────────────────────

class TestBllHallucinationFix:
    """P-Fix-BllHallucination: DomainM removed from DOMAIN_GENERATORS."""

    def test_domainm_not_in_generators(self):
        """DomainM should NOT be in DOMAIN_GENERATORS list."""
        from semantic_harness._60_generator.case_matrix_generators import DOMAIN_GENERATORS
        from semantic_harness._60_generator.case_matrix_generators import DomainM
        assert DomainM not in DOMAIN_GENERATORS, (
            "DomainM generates hallucinated UI cases from BLL try/catch patterns — "
            "it must not be in DOMAIN_GENERATORS"
        )

    def test_domainm_class_still_exists(self):
        """DomainM class should still exist (kept for reference, just not used)."""
        from semantic_harness._60_generator.case_matrix_generators import DomainM
        assert DomainM is not None

    def test_generate_all_cases_no_bll_retry(self):
        """generate_all_cases should NOT produce cases with 'Retry' button
        or 'DashboardBLL' in action text."""
        from semantic_harness._60_generator.case_matrix_generators import generate_all_cases
        cases = generate_all_cases("testing_coworker", expand_variants=False)
        for case in cases:
            for step in case.get("steps", []):
                action = step.get("action", "")
                assert "DashboardBLL" not in action, (
                    f"BLL class name leaked into action: {action}"
                )
                assert "automatic retry logic" not in action.lower(), (
                    f"BLL retry hallucination in action: {action}"
                )


# ── Root Cause 3: P9 fallback doesn't check data rows ──────────────────────

class TestP9EmptyTableFix:
    """P-Fix-EmptyTable: P9 fallback verifies column header visibility,
    not data rows (tables may be empty in fresh environments).
    """

    def test_p9_fallback_verify_checks_header_not_rows(self):
        """P9 fallback verify action (step 3) should check column header
        visibility, NOT 'contains data rows'."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P9", "TestSuite", "Module", [], "")
        assert len(steps) >= 3
        # Step 3 (index 2) is the P9-specific verify (before padding steps)
        verify_action = steps[2].get("action", "")
        assert "column header is visible" in verify_action.lower(), (
            f"P9 verify should check column header visibility, not data rows: {verify_action}"
        )
        assert "data rows" not in verify_action.lower(), (
            f"P9 verify should NOT check data rows (empty table false failure): {verify_action}"
        )

    def test_p17_fallback_verify_checks_header_not_rows(self):
        """P17 (Sort) fallback should also use header visibility."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P17", "TestSuite", "Name", [], "")
        assert len(steps) >= 3
        verify_action = steps[2].get("action", "")
        assert "data rows" not in verify_action.lower(), (
            f"P17 verify should NOT check data rows: {verify_action}"
        )


# ── Root Cause 4b: table_column not routed to P4 ───────────────────────────

class TestColumnNameAsSearchLabelFix:
    """P-Fix-ColumnNameAsSearchLabel: table_column removed from P4 routing."""

    def test_table_column_not_routed_to_p4(self):
        """A table_column test_point should NOT get P4 (Search) scenario."""
        from semantic_harness._60_generator.case_generator_v2 import _match_scenarios_by_type_and_verb
        tp = {"type": "table_column", "action_verb": "Filter", "label": "Test Case ID"}
        sids = _match_scenarios_by_type_and_verb(tp)
        assert "P4" not in sids, (
            f"table_column should not route to P4 — column names are not search labels: {sids}"
        )

    def test_filter_type_still_routes_to_p4(self):
        """A filter type test_point SHOULD still get P4."""
        from semantic_harness._60_generator.case_generator_v2 import _match_scenarios_by_type_and_verb
        tp = {"type": "filter", "action_verb": "Search", "label": "Search input"}
        sids = _match_scenarios_by_type_and_verb(tp)
        assert "P4" in sids, (
            f"filter type should still route to P4: {sids}"
        )


# ── Root Cause 5: dry run strips #N suffix ─────────────────────────────────

class TestDryRunDupIndexStrip:
    """P-Fix-DupIndexLeak (dry run): mock_runner strips #N suffix before matching.
    """

    def test_simulate_click_strips_dup_suffix(self):
        """_simulate_click should strip #N suffix and match the clean label."""
        from semantic_harness._65_dryrun.mock_runner import _simulate_click
        virtual_dom = {
            "elements": [
                {"label": "Refresh", "element_type": "button", "enabled": True},
            ],
            "url_state": {"current_path": "TestSuite"},
            "modal_state": {"open": False, "name": ""},
            "table_state": {"sorted_by": ""},
        }
        step = {"action": "Click 'Refresh #2' button"}
        passed, root_cause = _simulate_click(step, virtual_dom)
        assert passed, (
            f"Click 'Refresh #2' should match 'Refresh' button after #N strip: {root_cause}"
        )

    def test_simulate_fill_strips_dup_suffix(self):
        """_simulate_fill should strip #N suffix and match the clean label."""
        from semantic_harness._65_dryrun.mock_runner import _simulate_fill
        virtual_dom = {
            "elements": [
                {"label": "Test ID", "element_type": "form_field", "enabled": True, "value": ""},
            ],
            "url_state": {"current_path": "TestSuite"},
            "modal_state": {"open": False, "name": ""},
            "table_state": {"sorted_by": ""},
        }
        step = {"action": "Fill 'value123' into 'Test ID #2'"}
        passed, root_cause = _simulate_fill(step, virtual_dom)
        assert passed, (
            f"Fill 'Test ID #2' should match 'Test ID' field after #N strip: {root_cause}"
        )

    def test_simulate_click_real_mismatch_still_fails(self):
        """After stripping #N, a genuinely non-existent button should still fail."""
        from semantic_harness._65_dryrun.mock_runner import _simulate_click
        virtual_dom = {
            "elements": [
                {"label": "Save", "element_type": "button", "enabled": True},
            ],
            "url_state": {"current_path": "TestSuite"},
            "modal_state": {"open": False, "name": ""},
            "table_state": {"sorted_by": ""},
        }
        step = {"action": "Click 'NonExistentButton #3' button"}
        passed, root_cause = _simulate_click(step, virtual_dom)
        assert not passed, (
            "Genuinely non-existent button should still fail after #N strip"
        )


# ── Root Cause 6: verify hallucination (P-Fix-VerifyHallucination) ─────────

# Hallucination phrases that must NEVER appear in verify step labels —
# the UI does not display such text; using them causes get_by_text to match
# ancestor containers (e.g. case-name cells) -> Text mismatch failures.
_HALLUCINATION_PHRASES = ("page loaded", "cascade status", "deleted", " in ")


def _verify_actions(case: Dict[str, Any]) -> List[str]:
    """Extract all verify-step action texts from a case."""
    return [s.get("action", "") for s in case.get("steps", []) if "Verify" in s.get("action", "")]


def _has_hallucination(text: str) -> bool:
    """Check if a verify action text contains any hallucination phrase."""
    low = text.lower()
    return any(p in low for p in _HALLUCINATION_PHRASES)


class TestPageVerifyLabelHelper:
    """P-Fix-VerifyHallucination: _page_verify_label returns a REAL nav menu
    label (visible sidebar text), never a hallucinated phrase."""

    def test_returns_real_menu_label_for_site(self):
        """_page_verify_label('Site') should return 'Test Suite' (the nav menu
        label), not 'Site page loaded'."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        label = DomainN()._page_verify_label("Site")
        assert label == "Test Suite", f"Expected 'Test Suite', got {label!r}"

    def test_returns_real_menu_label_for_library(self):
        """_page_verify_label('Library') should return 'Test Case Library'."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        label = DomainN()._page_verify_label("Library")
        assert label == "Test Case Library", f"Expected 'Test Case Library', got {label!r}"

    def test_no_hallucination_in_label(self):
        """The returned label must not contain any hallucination phrase."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        for page in ("Site", "Library", "Home", "Account"):
            label = DomainN()._page_verify_label(page)
            assert not _has_hallucination(label), (
                f"_page_verify_label({page!r})={label!r} contains hallucination phrase"
            )

    def test_fallback_to_page_name_when_no_menu(self):
        """When a page has no nav menu, fallback to the page name itself
        (still a real string, better than hallucination)."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        # 'Detail' has no nav menu entry — fallback returns 'Detail'
        label = DomainN()._page_verify_label("NonExistentPageXYZ")
        assert label == "NonExistentPageXYZ", (
            f"Expected fallback to page name, got {label!r}"
        )


class TestP52SamePageSkip:
    """P-Fix-VerifyHallucination: P52 skips when parent_page == child_page.

    Entity-to-page mapping (_ENTITY_TO_PAGE) collapses many entities to the
    same page (e.g. Suite AND Detail both -> Site). A 'navigate Site -> Site'
    P52 is meaningless — previously it generated a case that clicked the
    page's own nav menu item and verified a hallucinated 'Detail page loaded'.
    """

    def test_p52_same_page_returns_none(self):
        """_build_p52 with parent_page == child_page must return None."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        result = DomainN()._build_p52(
            parent="Suite", child="Detail",
            parent_page="Site", child_page="Site",
            seen_ids=set(),
        )
        assert result is None, (
            "P52 with parent_page == child_page must be skipped (same-page "
            "navigation is meaningless)"
        )

    def test_p50_same_page_returns_none(self):
        """_build_p50 with parent_page == child_page must return None."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        result = DomainN()._build_p50(
            parent="Suite", child="Detail",
            parent_page="Site", child_page="Site",
            seen_ids=set(),
        )
        assert result is None, (
            "P50 with parent_page == child_page must be skipped"
        )

    def test_p51_same_page_returns_none(self):
        """_build_p51 with parent_page == child_page must return None."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        result = DomainN()._build_p51(
            parent="Suite", child="Detail",
            parent_page="Site", child_page="Site",
            seen_ids=set(),
        )
        assert result is None, (
            "P51 with parent_page == child_page must be skipped"
        )


class TestVerifyNoHallucination:
    """P-Fix-VerifyHallucination: P50/P51/P52 verify steps must use REAL nav
    menu labels, never hallucinated '{x} page loaded' / '{x} deleted' /
    '{x} cascade status' / '{child} in {parent}' phrases."""

    def test_all_domainn_verify_steps_no_hallucination(self):
        """Every verify step in every DomainN-generated case must be free of
        hallucination phrases."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        cases = DomainN().generate()
        assert cases, "DomainN should generate at least one case"
        violations = []
        for c in cases:
            for action in _verify_actions(c):
                if _has_hallucination(action):
                    violations.append((c["case_id"], action))
        assert not violations, (
            f"DomainN cases contain hallucination phrases in verify steps: {violations}"
        )

    def test_p52_verify_uses_real_menu_label(self):
        """P52 verify steps must use the nav menu label (e.g. 'Test Suite'),
        not '{x} page loaded'."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        cases = DomainN().generate()
        p52_cases = [c for c in cases if "-P52" in c["case_id"]]
        if not p52_cases:
            pytest.skip("No P52 cases generated (no valid cross-page flows)")
        for c in p52_cases:
            for action in _verify_actions(c):
                # verify action format: "Verify '<label>' is visible"
                match = re.search(r"Verify '(.+)' is visible", action)
                assert match, f"Unexpected verify action format: {action}"
                label = match.group(1)
                assert not _has_hallucination(action), (
                    f"P52 {c['case_id']} verify uses hallucination: {action}"
                )
                # The label must be a real nav menu label (non-empty, no 'page loaded')
                assert "page loaded" not in label.lower(), (
                    f"P52 verify label {label!r} contains 'page loaded'"
                )

    def test_p50_verify_no_in_parent_hallucination(self):
        """P50 Step 9 verify must NOT use '{child} in {parent}' (hallucination)."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        cases = DomainN().generate()
        p50_cases = [c for c in cases if "-P50" in c["case_id"]]
        if not p50_cases:
            pytest.skip("No P50 cases generated")
        for c in p50_cases:
            for action in _verify_actions(c):
                assert " in " not in action.lower(), (
                    f"P50 {c['case_id']} verify uses '{{child}} in {{parent}}' "
                    f"hallucination: {action}"
                )

    def test_p51_verify_no_deleted_cascade_hallucination(self):
        """P51 Step 4/6 verify must NOT use '{parent} deleted' or
        '{child} cascade status' (hallucination)."""
        from semantic_harness._60_generator.case_matrix_generators import DomainN
        cases = DomainN().generate()
        p51_cases = [c for c in cases if "-P51" in c["case_id"]]
        if not p51_cases:
            pytest.skip("No P51 cases generated")
        for c in p51_cases:
            for action in _verify_actions(c):
                low = action.lower()
                assert "deleted" not in low, (
                    f"P51 {c['case_id']} verify uses 'deleted' hallucination: {action}"
                )
                assert "cascade status" not in low, (
                    f"P51 {c['case_id']} verify uses 'cascade status' hallucination: {action}"
                )


# ── Topic 8: toolbar Delete/Edit/Remove fallback skip ──────────────────────

class TestTopic8ToolbarActionFallbackSkip:
    """Topic 8: _build_fallback_steps MUST return [] for toolbar
    Delete/Edit/Remove buttons on click-based scenarios.

    Root cause: when base scenario self-skips (e.g. P23 has no target_name),
    the fallback generated "Navigate + Click 'Delete' button + Verify" —
    clicking a DISABLED toolbar button (no row selected) → runtime failure.
    The base templates (P3/P23) handle these correctly via "on the first
    row" / "on the row containing" row-level actions. The fallback must
    NOT generate a broken substitute.
    """

    @pytest.mark.parametrize("sid", ["P2", "P3", "P22", "P23", "P28"])
    @pytest.mark.parametrize("label", ["Delete", "Edit", "Remove"])
    def test_toolbar_action_fallback_returns_empty(self, sid, label):
        """Fallback for toolbar Delete/Edit/Remove must return []."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps(sid, "TestSuite", label, [], "")
        assert steps == [], (
            f"Topic8: _build_fallback_steps(sid={sid!r}, tp_label={label!r}) "
            f"must return [] (toolbar action requires row selection) — got "
            f"{len(steps)} steps: {[s.get('action', '') for s in steps]}"
        )

    @pytest.mark.parametrize("sid,label", [
        ("P1", "Add"),
        ("P10", "Save"),
        ("P13", "Cancel"),
        ("P16", "Refresh"),
    ])
    def test_non_toolbar_action_fallback_still_works(self, sid, label):
        """Fallback for non-toolbar actions (Add/Save/Cancel/Refresh)
        must still generate steps — only Delete/Edit/Remove are skipped.
        Topic 9b: label must also match the scenario's semantic intent
        (P1→Add/Create/New, P10→Save/Submit/OK)."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps(sid, "TestSuite", label, [], "")
        assert len(steps) >= 3, (
            f"Non-toolbar fallback (sid={sid!r}, tp_label={label!r}) should "
            f"still produce >=3 steps — got {len(steps)}"
        )

    def test_p23_fallback_with_non_delete_label_still_works(self):
        """P23 fallback with a non-Delete/Edit/Remove label should still work
        (e.g. tp_label='Add' is not a toolbar row-action button)."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P23", "TestSuite", "Add", [], "")
        assert len(steps) >= 3, (
            f"P23 fallback with tp_label='Add' should still produce steps — "
            f"got {len(steps)}"
        )


# ── Topic 9: type-scenario compatibility + label-scenario semantic check ──

class TestTopic9TypeScenarioCompatibility:
    """Topic 9: _build_fallback_steps MUST skip when test_point type is
    incompatible with the scenario's action type.

    Without this check, fallback generates meaningless cases:
      - P9 (Table) on a page with no table → "Verify table with 'Home' column"
      - P1 (Create) on a menu item → "Click 'Home' button"
      - P12 (Pagination) on any test_point → meaningless
    """

    def test_p9_table_with_button_type_returns_empty(self):
        """P9 (Table) fallback with tp_type='button' must return []."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P9", "TestSuite", "Home", [], "", "button")
        assert steps == [], (
            f"P9 fallback with tp_type='button' must return [] — table "
            f"scenario requires type='table_column', got {len(steps)} steps"
        )

    def test_p9_table_with_table_column_type_works(self):
        """P9 (Table) fallback with tp_type='table_column' should work."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P9", "TestSuite", "Test ID", [], "", "table_column")
        assert len(steps) >= 3, (
            f"P9 fallback with tp_type='table_column' should produce steps — "
            f"got {len(steps)}"
        )

    def test_p1_create_with_table_column_type_returns_empty(self):
        """P1 (Create) fallback with tp_type='table_column' must return []."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P1", "TestSuite", "Test ID", [], "", "table_column")
        assert steps == [], (
            f"P1 fallback with tp_type='table_column' must return [] — create "
            f"scenario requires type='button', got {len(steps)} steps"
        )

    def test_p12_pagination_always_returns_empty(self):
        """P12 (Pagination) fallback must always return [] (no compatible type)."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        for tp_type in ("button", "table_column", "input", "link"):
            steps = _build_fallback_steps("P12", "TestSuite", "Next", [], "", tp_type)
            assert steps == [], (
                f"P12 fallback with tp_type={tp_type!r} must return [] — "
                f"pagination has no compatible test_point type, got {len(steps)} steps"
            )

    def test_p4_search_with_input_type_works(self):
        """P4 (Search) fallback with tp_type='input' should work."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P4", "TestSuite", "Search", [], "", "input")
        assert len(steps) >= 3, (
            f"P4 fallback with tp_type='input' should produce steps — got {len(steps)}"
        )

    def test_p4_search_with_button_type_returns_empty(self):
        """P4 (Search) fallback with tp_type='button' must return []."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P4", "TestSuite", "Search", [], "", "button")
        assert steps == [], (
            f"P4 fallback with tp_type='button' must return [] — search "
            f"scenario requires type='input'/'select'/'filter', got {len(steps)} steps"
        )

    def test_empty_tp_type_skips_check_backward_compat(self):
        """Empty tp_type (legacy callers) must skip the Topic 9 check."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        # P9 with empty tp_type should still produce steps (backward compat)
        steps = _build_fallback_steps("P9", "TestSuite", "Test ID", [], "", "")
        assert len(steps) >= 3, (
            f"P9 fallback with empty tp_type (legacy) should produce steps — "
            f"got {len(steps)}"
        )


class TestTopic9LabelScenarioSemantic:
    """Topic 9b: label-scenario semantic check for P1 (Create) and P10 (Submit).

    Even when tp_type='button', the label must match the scenario's intent:
      - P1 (Create): label must contain add/create/new
      - P10 (Form Submit): label must contain save/submit/ok/confirm/create/update
    """

    def test_p1_create_with_add_label_works(self):
        """P1 fallback with tp_label='Add' (matches create keyword) should work."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P1", "TestSuite", "Add", [], "", "button")
        assert len(steps) >= 3, (
            f"P1 fallback with tp_label='Add' should produce steps — got {len(steps)}"
        )

    def test_p1_create_with_home_label_returns_empty(self):
        """P1 fallback with tp_label='Home' (not a create keyword) must return []."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P1", "TestSuite", "Home", [], "", "button")
        assert steps == [], (
            f"P1 fallback with tp_label='Home' must return [] — 'Home' is not "
            f"a create button (add/create/new), got {len(steps)} steps"
        )

    def test_p10_submit_with_save_label_works(self):
        """P10 fallback with tp_label='Save' (matches submit keyword) should work."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P10", "TestSuite", "Save", [], "", "button")
        assert len(steps) >= 3, (
            f"P10 fallback with tp_label='Save' should produce steps — got {len(steps)}"
        )

    def test_p10_submit_with_home_label_returns_empty(self):
        """P10 fallback with tp_label='Home' (not a submit keyword) must return []."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P10", "TestSuite", "Home", [], "", "button")
        assert steps == [], (
            f"P10 fallback with tp_label='Home' must return [] — 'Home' is not "
            f"a submit button (save/submit/ok/confirm/create/update), got {len(steps)} steps"
        )


# ── Topic 10: newline sanitization in labels ───────────────────────────────

class TestTopic10NewlineSanitization:
    """Topic 10: labels with newline characters must be sanitized.

    The probe may capture heading text that spans multiple lines (e.g.
    "TC\\nTesting Coworker" from a heading element). Newlines in action text
    break locator matching and look unprofessional. The fallback function
    must sanitize labels by replacing newlines with single spaces.
    """

    def test_newline_in_label_replaced_with_space(self):
        """tp_label with \\n must be sanitized to single space in action text."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P8", "TestSuite", "TC\nTesting Coworker", [], "", "link")
        assert len(steps) >= 3, (
            f"P8 fallback with newline label should still produce steps — got {len(steps)}"
        )
        action = steps[1].get("action", "")
        assert "\n" not in action, (
            f"Action text must not contain newline: {action!r}"
        )
        assert "TC Testing Coworker" in action, (
            f"Action should contain sanitized label 'TC Testing Coworker': {action!r}"
        )

    def test_carriage_return_in_label_replaced(self):
        """tp_label with \\r must be sanitized."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        steps = _build_fallback_steps("P8", "TestSuite", "TC\r\nTesting", [], "", "link")
        assert len(steps) >= 3
        action = steps[1].get("action", "")
        assert "\r" not in action and "\n" not in action, (
            f"Action must not contain \\r or \\n: {action!r}"
        )

    def test_multiple_spaces_collapsed(self):
        """Multiple spaces from newline replacement must be collapsed to one."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        # "A\n\nB" → "A  B" (after replace) → "A B" (after collapse)
        steps = _build_fallback_steps("P8", "TestSuite", "A\n\nB", [], "", "link")
        assert len(steps) >= 3
        action = steps[1].get("action", "")
        assert "  " not in action, (
            f"Action must not contain double spaces: {action!r}"
        )

    def test_p10_padding_verify_no_newline(self):
        """P10 padding verify steps must not contain newlines from tp_label."""
        from semantic_harness._60_generator.case_generator_v2 import _build_fallback_steps
        # P10 with a submit label that has a newline
        steps = _build_fallback_steps("P10", "TestSuite", "Save\nNow", [], "", "button")
        assert len(steps) >= 3
        for step in steps:
            action = step.get("action", "")
            assert "\n" not in action, (
                f"Step action must not contain newline: {action!r}"
            )


# ── Topic 11: P19 field label matches test_point ──────────────────────────

class TestTopic11P19FieldLabelMatch:
    """Topic 11: P19 (Error State) must use the test_point's own label as
    the field to test, NOT form_fields[0] (the first field on the page).

    Without this, all P19 cases for the same page test the same field
    (e.g., "Test Case ID") regardless of which field the case_name says.
    """

    def test_p19_uses_test_point_label_as_field(self):
        """P19 with test_point_labels=['Test Case Name'] should fill
        'Test Case Name', not form_fields[0] ('Test Case ID')."""
        from semantic_harness._50_scenarios.scenario_templates import scenario_p19_error_state
        params = {
            "form_fields": ["Test Case ID", "Test Case Name", "Module"],
            "submit_button": "Save",
            "test_point_labels": ["Test Case Name"],
        }
        steps = scenario_p19_error_state("TestSuite", [], params=params)
        assert len(steps) >= 5
        # Step 2 should fill 'Test Case Name' (the test_point label), NOT
        # 'Test Case ID' (form_fields[0])
        fill_action = steps[1].get("action", "")
        assert "Test Case Name" in fill_action, (
            f"P19 Step 2 should fill 'Test Case Name' (test_point label), "
            f"got: {fill_action!r}"
        )
        assert "Test Case ID" not in fill_action, (
            f"P19 Step 2 should NOT fill 'Test Case ID' (form_fields[0]) when "
            f"test_point label is 'Test Case Name': {fill_action!r}"
        )

    def test_p19_falls_back_to_form_fields_zero_when_tp_label_not_in_fields(self):
        """P19 with test_point_labels=['NonExistent'] should fall back to
        form_fields[0]."""
        from semantic_harness._50_scenarios.scenario_templates import scenario_p19_error_state
        params = {
            "form_fields": ["Test Case ID", "Test Case Name"],
            "submit_button": "Save",
            "test_point_labels": ["NonExistent"],
        }
        steps = scenario_p19_error_state("TestSuite", [], params=params)
        assert len(steps) >= 5
        fill_action = steps[1].get("action", "")
        assert "Test Case ID" in fill_action, (
            f"P19 should fall back to form_fields[0]='Test Case ID' when "
            f"test_point label 'NonExistent' is not in form_fields: {fill_action!r}"
        )

    def test_p19_without_test_point_labels_uses_form_fields_zero(self):
        """P19 without test_point_labels should use form_fields[0] (backward compat)."""
        from semantic_harness._50_scenarios.scenario_templates import scenario_p19_error_state
        params = {
            "form_fields": ["Test Case ID", "Test Case Name"],
            "submit_button": "Save",
        }
        steps = scenario_p19_error_state("TestSuite", [], params=params)
        assert len(steps) >= 5
        fill_action = steps[1].get("action", "")
        assert "Test Case ID" in fill_action, (
            f"P19 without test_point_labels should use form_fields[0]: {fill_action!r}"
        )


# ── Topic 11+: P17 label match + P25/P29 fallback skip ──────────────────────

class TestTopic11PlusP17LabelMatch:
    """Topic 11+: P17 (Bidirectional Sort) must use the test_point's own
    label as the sort column, NOT table_columns[0].

    Same root cause as P19: case_name says "- Role" but steps used
    table_columns[0]="Account Name" — a label mismatch causing the executor
    to sort the wrong column.
    """

    def test_p17_uses_test_point_label_as_column(self):
        """P17 with test_point_labels=['Role'] and table_columns including
        'Role' should sort by 'Role', not table_columns[0]."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p17_bidirectional_sort,
        )
        params = {
            "table_columns": ["Account Name", "Role", "Description"],
            "test_point_labels": ["Role"],
        }
        steps = scenario_p17_bidirectional_sort("Environment", [], params=params)
        assert len(steps) >= 6
        sort_action = steps[1].get("action", "")
        assert "'Role'" in sort_action, (
            f"P17 Step 2 should sort by 'Role' (test_point label), got: {sort_action!r}"
        )
        assert "'Account Name'" not in sort_action, (
            f"P17 Step 2 should NOT sort by 'Account Name' (table_columns[0]) "
            f"when test_point label is 'Role': {sort_action!r}"
        )

    def test_p17_falls_back_to_table_columns_zero_when_tp_label_not_in_cols(self):
        """P17 with test_point_labels=['NonExistent'] should fall back to
        table_columns[0]."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p17_bidirectional_sort,
        )
        params = {
            "table_columns": ["Account Name", "Role"],
            "test_point_labels": ["NonExistent"],
        }
        steps = scenario_p17_bidirectional_sort("Environment", [], params=params)
        assert len(steps) >= 6
        sort_action = steps[1].get("action", "")
        assert "'Account Name'" in sort_action, (
            f"P17 should fall back to table_columns[0]='Account Name' when "
            f"test_point label not in table_columns: {sort_action!r}"
        )

    def test_p17_without_test_point_labels_uses_table_columns_zero(self):
        """P17 without test_point_labels should use table_columns[0] (backward compat)."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p17_bidirectional_sort,
        )
        params = {
            "table_columns": ["Account Name", "Role"],
        }
        steps = scenario_p17_bidirectional_sort("Environment", [], params=params)
        assert len(steps) >= 6
        sort_action = steps[1].get("action", "")
        assert "'Account Name'" in sort_action, (
            f"P17 without test_point_labels should use table_columns[0]: {sort_action!r}"
        )


class TestTopic11PlusP25P29FallbackSkip:
    """Topic 11+: P25 (Status Filter) and P29 (Bulk Select + Action) must
    NOT generate fallback cases.

    Both scenarios require specific UI elements (status dropdown / bulk
    action button) detected by the base scenario. When the base self-skips,
    fallback can't substitute — a text fill or column verify is NOT a
    status filter or bulk select test.
    """

    def test_p25_fallback_returns_empty(self):
        """P25 fallback must return [] (status filter requires a real
        dropdown, not a text fill)."""
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        steps = _build_fallback_steps(
            "P25", "TestSuite", "Status", [], "", "select",
        )
        assert steps == [], (
            f"P25 fallback should return [] (no text-fill substitute for "
            f"status dropdown), got {len(steps)} steps"
        )

    def test_p29_fallback_returns_empty(self):
        """P29 fallback must return [] (bulk select requires per-row
        checkboxes + bulk action button, not a column verify)."""
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        steps = _build_fallback_steps(
            "P29", "TestSuite", "Test Case ID", [], "", "table_column",
        )
        assert steps == [], (
            f"P29 fallback should return [] (no column-verify substitute "
            f"for bulk select), got {len(steps)} steps"
        )

    def test_p25_not_in_fill_sids(self):
        """P25 must NOT be in fill_sids (it has its own always-skip branch)."""
        # Verify by checking that P25 with a fill-compatible type still skips
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        # 'input' is a FILL_TYPE — if P25 were in fill_sids, this would
        # generate steps. But P25 has its own always-skip branch.
        steps = _build_fallback_steps(
            "P25", "TestSuite", "Status", [], "", "input",
        )
        assert steps == [], (
            f"P25 fallback should skip even for input type (always-skip "
            f"branch), got {len(steps)} steps"
        )

    def test_p29_not_in_table_sids(self):
        """P29 must NOT be in table_sids (it has its own always-skip branch)."""
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        # 'table_column' is a TABLE_TYPE — if P29 were in table_sids, this
        # would generate steps. But P29 has its own always-skip branch.
        steps = _build_fallback_steps(
            "P29", "TestSuite", "Name", [], "", "table_column",
        )
        assert steps == [], (
            f"P29 fallback should skip even for table_column type "
            f"(always-skip branch), got {len(steps)} steps"
        )


# ── Topic 14: P10 label match + P27 double-braces fix ───────────────────────

class TestTopic14P10LabelMatch:
    """Topic 14: P10 (Form Submit + Verify) must use the test_point's own
    label as the fill field, NOT form_fields[0].

    Same root cause as P19/P17: case_name says "- Test Case Name" but steps
    filled form_fields[0]="Test Case ID" — a label mismatch.
    """

    def test_p10_uses_test_point_label_as_field(self):
        """P10 with test_point_labels=['Test Case Name'] should fill
        'Test Case Name', not form_fields[0] ('Test Case ID')."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p10_form_submit_verify,
        )
        params = {
            "form_fields": ["Test Case ID", "Test Case Name", "Module"],
            "submit_button": "Save",
            "test_point_labels": ["Test Case Name"],
        }
        steps = scenario_p10_form_submit_verify("TestSuite", [], params=params)
        assert len(steps) >= 5
        fill_action = steps[1].get("action", "")
        assert "Test Case Name" in fill_action, (
            f"P10 Step 2 should fill 'Test Case Name' (test_point label), "
            f"got: {fill_action!r}"
        )
        assert "Test Case ID" not in fill_action, (
            f"P10 Step 2 should NOT fill 'Test Case ID' (form_fields[0]) when "
            f"test_point label is 'Test Case Name': {fill_action!r}"
        )

    def test_p10_falls_back_to_form_fields_zero_when_tp_label_not_in_fields(self):
        """P10 with test_point_labels=['NonExistent'] should fall back to
        form_fields[0]."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p10_form_submit_verify,
        )
        params = {
            "form_fields": ["Test Case ID", "Test Case Name"],
            "submit_button": "Save",
            "test_point_labels": ["NonExistent"],
        }
        steps = scenario_p10_form_submit_verify("TestSuite", [], params=params)
        assert len(steps) >= 5
        fill_action = steps[1].get("action", "")
        assert "Test Case ID" in fill_action, (
            f"P10 should fall back to form_fields[0]='Test Case ID' when "
            f"test_point label not in form_fields: {fill_action!r}"
        )

    def test_p10_without_test_point_labels_uses_form_fields_zero(self):
        """P10 without test_point_labels should use form_fields[0] (backward compat)."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p10_form_submit_verify,
        )
        params = {
            "form_fields": ["Test Case ID", "Test Case Name"],
            "submit_button": "Save",
        }
        steps = scenario_p10_form_submit_verify("TestSuite", [], params=params)
        assert len(steps) >= 5
        fill_action = steps[1].get("action", "")
        assert "Test Case ID" in fill_action, (
            f"P10 without test_point_labels should use form_fields[0]: {fill_action!r}"
        )


class TestTopic14P27DoubleBraces:
    """Topic 14: P27 (Per-Field Search) must NOT have double braces in the
    search value.

    Bug: f"{{AutoTest-{{timestamp}}}}" produced "{AutoTest-{timestamp}}" —
    the extra outer braces caused the execution engine to fail to resolve
    the {timestamp} placeholder.
    """

    def test_p27_search_value_has_no_double_braces(self):
        """P27 fill action should use 'AutoTest-{timestamp}' (single braces),
        NOT '{AutoTest-{timestamp}}' (double-wrapped)."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p27_per_field_search,
        )
        steps = scenario_p27_per_field_search("TestSuite", [], search_inventory=None)
        assert len(steps) >= 2
        # Find the fill step
        fill_actions = [
            s.get("action", "") for s in steps
            if "Fill" in s.get("action", "")
        ]
        assert fill_actions, f"P27 should have at least 1 fill step, got: {steps}"
        for action in fill_actions:
            assert "{AutoTest-" not in action, (
                f"P27 fill action has double-wrapped braces: {action!r} — "
                f"should be 'AutoTest-{{timestamp}}' not '{{AutoTest-{{timestamp}}}}'"
            )
            assert "AutoTest-{timestamp}" in action, (
                f"P27 fill action should contain 'AutoTest-{{timestamp}}': {action!r}"
            )


# ── Topic 16: Verify steps not dropped by filter_and_regen_steps ────────────

class TestTopic16VerifyStepsNotDropped:
    """Topic 16: Verify steps must NOT be dropped by filter_and_regen_steps.

    Bug: filter_and_regen_steps dropped verify steps that had no quoted value
    (e.g., "Verify a success message is displayed"), then padding replaced
    them with generic "Verify 'X' is still visible". This caused 200 padding
    steps across 103/244 cases.

    Fix: Verify steps are ALWAYS meaningful — the verb "Verify" itself is a
    concrete signal. has_concrete_signal returns True for any action starting
    with "Verify" (case-insensitive).
    """

    def test_verify_step_without_quote_is_kept(self):
        """A verify step without a quoted value must be kept (not dropped)."""
        from semantic_harness._60_generator.intent_validator import (
            filter_and_regen_steps,
        )
        steps = [
            {"step_no": 1, "action": "Click 'Save' button"},
            {"step_no": 2, "action": "Verify a success message is displayed"},
        ]
        result = filter_and_regen_steps(steps)
        actions = [s.get("action", "") for s in result]
        assert "Verify a success message is displayed" in actions, (
            f"Verify step without quote was dropped: {actions}"
        )

    def test_verify_step_with_toast_keyword_is_kept(self):
        """A verify step mentioning 'toast' must be kept."""
        from semantic_harness._60_generator.intent_validator import (
            filter_and_regen_steps,
        )
        steps = [
            {"step_no": 1, "action": "Click 'Submit' button"},
            {"step_no": 2, "action": "Verify the toast notification disappears after a short delay"},
        ]
        result = filter_and_regen_steps(steps)
        actions = [s.get("action", "") for s in result]
        assert len(result) == 2, f"Both steps should survive, got {len(result)}: {actions}"

    def test_non_verify_step_without_quote_is_still_dropped(self):
        """A non-verify step without a quoted value should still be dropped
        (only Verify steps get the exception)."""
        from semantic_harness._60_generator.intent_validator import (
            filter_and_regen_steps,
        )
        steps = [
            {"step_no": 1, "action": "Click 'Save' button"},
            {"step_no": 2, "action": "Teleport to nowhere"},
        ]
        result = filter_and_regen_steps(steps)
        actions = [s.get("action", "") for s in result]
        assert "Teleport to nowhere" not in actions, (
            f"Non-verify ambiguous step should be dropped: {actions}"
        )
        assert "Click 'Save' button" in actions

    def test_p10_verify_steps_survive_filter(self):
        """P10 base scenario generates meaningful verify steps (success message,
        toast dismiss). These must survive filter_and_regen_steps — not be
        replaced by padding."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p10_form_submit_verify,
        )
        from semantic_harness._60_generator.intent_validator import (
            filter_and_regen_steps,
        )
        params = {
            "form_fields": ["Test Case ID", "Test Case Name"],
            "submit_button": "Save",
            "test_point_labels": ["Test Case ID"],
        }
        steps = scenario_p10_form_submit_verify("TestSuite", [], params=params)
        filtered = filter_and_regen_steps(steps)
        actions = [s.get("action", "") for s in filtered]
        # The meaningful verify steps should survive
        has_success_verify = any(
            "success" in a.lower() and "verify" in a.lower()
            for a in actions
        )
        assert has_success_verify, (
            f"P10 should retain 'Verify success message' step after filter, "
            f"got: {actions}"
        )


# ── Topic 17: Verify label substitution for descriptive labels ─────────────

class TestTopic17VerifyLabelSubstitution:
    """Topic 17: When a verify label is a DESCRIPTION (not a real UI element),
    use the expectation directly instead of substituting with a random page
    label.

    Bug: _build_verify_step substituted descriptive labels like "Exported
    insights" with the first real label on the page (e.g., "Refresh"),
    causing ALL CapabilityInsights cases to verify 'Refresh' regardless of
    the actual action (Export, Switch Tab, etc.).

    Fix: When the label is not found on the page, use "Verify {expectation}"
    (no quoted label) instead of "Verify '{wrong_label}' is visible".
    """

    def test_descriptive_label_uses_expectation_not_quoted_label(self):
        """When label is not on the page, verify action should use the
        expectation directly, not a substituted label."""
        from semantic_harness._60_generator.case_matrix_generators import DomainK
        dk = DomainK()
        step = dk._build_verify_step(
            3, "Exported insights",
            "The insights data is exported as a downloadable file",
            page="CapabilityInsights",
        )
        action = step.get("action", "")
        assert "Refresh" not in action, (
            f"Verify action should NOT contain 'Refresh' (wrong substitution): {action}"
        )
        assert "exported as a downloadable file" in action.lower(), (
            f"Verify action should use expectation directly: {action}"
        )

    def test_real_label_uses_quoted_format(self):
        """When label IS on the page, verify action should use the
        'Verify '{label}' is visible' format."""
        from semantic_harness._60_generator.case_matrix_generators import DomainK
        dk = DomainK()
        # 'Refresh' is a real label on CapabilityInsights page
        step = dk._build_verify_step(
            3, "Refresh",
            "The dashboard data is refreshed",
            page="CapabilityInsights",
        )
        action = step.get("action", "")
        assert "Verify 'Refresh' is visible" in action, (
            f"Real label should use quoted format: {action}"
        )

    def test_export_case_does_not_verify_refresh(self):
        """K6 (Export Insights) should NOT verify 'Refresh' — it should
        verify the export result."""
        from semantic_harness._60_generator.case_matrix_generators import DomainK
        dk = DomainK()
        case = dk._k6_export_insights()
        steps = case.get("steps", [])
        verify_actions = [s.get("action", "") for s in steps if "Verify" in s.get("action", "")]
        assert verify_actions, "K6 should have at least 1 verify step"
        for va in verify_actions:
            assert "Refresh" not in va, (
                f"K6 Export case should NOT verify 'Refresh': {va}"
            )

    def test_switch_tab_case_does_not_verify_refresh(self):
        """K7 (Switch Tab) should NOT verify 'Refresh' — it should verify
        the tab content."""
        from semantic_harness._60_generator.case_matrix_generators import DomainK
        dk = DomainK()
        case = dk._k7_switch_tab()
        steps = case.get("steps", [])
        verify_actions = [s.get("action", "") for s in steps if "Verify" in s.get("action", "")]
        assert verify_actions, "K7 should have at least 1 verify step"
        for va in verify_actions:
            assert "Refresh" not in va, (
                f"K7 Switch Tab case should NOT verify 'Refresh': {va}"
            )




