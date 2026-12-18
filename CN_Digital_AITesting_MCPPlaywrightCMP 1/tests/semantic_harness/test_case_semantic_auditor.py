"""Unit tests for case_semantic_auditor.py — 11 semantic checks per step.

Per spec §4.5 "Post-Generation Preprocessing", every case step SHALL pass
11 checks BEFORE any case is run.

Bug fix (2026-07-28): Check 2 (label_matches_intent) and check 10
(action_labels_in_registry) are now NON-BLOCKING (warnings only). Static
intent_hints cannot capture row-level buttons (Edit/Delete per row) or
search-component buttons (Search/Reset inside SearchPanel). Tests updated
to verify the new warning-based behavior.

Check 11 (action_text_unambiguous) was added 2026-07-31: catches action
texts that an LLM could interpret in multiple ways (e.g., "Switch to project"
— Switch could mean select/click/navigate). Rule-based, no LLM.
"""
from __future__ import annotations

import pytest

from semantic_harness._99_audit.case_semantic_auditor import (
    _extract_action_verb,
    _extract_label_from_action,
    _extract_target_type_from_action,
    _is_api_route_target,
    _is_variable_value,
    _check_verb_matches_intent,
    _check_label_matches_intent,
    _check_target_type_matches,
    _check_step_matches_template,
    _check_verify_target_is_ui,
    _check_navigation_in_route_inventory,
    _check_action_labels_in_registry,
    _check_action_text_unambiguous,
    _set_routing_matrix,
    audit_case,
    CaseAudit,
)


# P-RoutingCoverage: existing tests don't load a routing matrix, so Check 13
# would fail with "matrix missing". Default to skip (bypass with warning) for
# all tests in this file. Tests that explicitly test Check 13 live in
# test_case_semantic_auditor_check_13.py.
_set_routing_matrix({}, skipped=True)


@pytest.fixture(autouse=True)
def _reset_routing_skip():
    """Ensure Check 13 is skipped for all tests in this file.

    test_case_semantic_auditor_check_13.py sets _ROUTING_AUDIT_SKIPPED=False
    in its own autouse fixture, which leaks across test files (module-level
    global state). This fixture resets it to True (skip) before each test,
    so existing tests that don't expect Check 13 continue to pass.
    """
    _set_routing_matrix({}, skipped=True)
    yield
    _set_routing_matrix({}, skipped=True)


# ── _extract_action_verb ─────────────────────────────────────────────────────

class TestExtractActionVerb:
    def test_click(self):
        assert _extract_action_verb("Click 'Save' button") == "click"

    def test_fill(self):
        assert _extract_action_verb("Fill 'X' into ...") == "fill"

    def test_verify(self):
        assert _extract_action_verb("Verify main title is 'X'.") == "verify"

    def test_navigate(self):
        assert _extract_action_verb("Navigate to Home page") == "navigate"

    def test_click_header_menu_is_navigate(self):
        """Bug fix: 'Click header menu X' should be navigate, not click."""
        assert _extract_action_verb("Click header menu 'Home'") == "navigate"

    def test_click_tab_is_click(self):
        """Bug fix: 'Click tab' should be click (tab switching), not navigate."""
        assert _extract_action_verb('Click tab "Security"') == "click"

    def test_navigate_to_page_is_navigate(self):
        """Unified format: 'Navigate to X page' (no menu_path) → navigate.

        Spec harness-ontology-driven-breakthrough §1.3 P2 consolidation (Task 6):
        layout_nomenu pages now use unified 'Navigate to {page_name} page' format
        instead of the old 'Access page url {url}' format. The URL is injected
        at runtime via intent_hint.value, NOT embedded in action text.
        """
        assert _extract_action_verb("Navigate to Login page") == "navigate"

    def test_access_page_url_no_longer_recognized(self):
        """Old 'Access page url' format is NO LONGER recognized (P2 eliminated).

        The old format was removed by Task 6.7 (P-Fix-LayoutNomenu elimination).
        case_generator_v2 now emits 'Navigate to {page_name} page' for menu-less
        pages. The auditor no longer special-cases 'Access page url'.
        """
        # 'Access page url' is no longer a navigate verb — returns "" (unknown)
        assert _extract_action_verb("Access page url /login") == ""

    def test_search_for_is_fill(self):
        """Bug fix (2026-07-28): 'Search for X...' → fill (search box)."""
        assert _extract_action_verb("Search for 'cancel_test_{timestamp}'") == "fill"

    def test_reset_search_is_click(self):
        """Bug fix (2026-07-28): 'Reset search...' → click (reset button)."""
        assert _extract_action_verb("Reset search to clear filters") == "click"

    def test_empty(self):
        assert _extract_action_verb("") == ""

    def test_unknown_verb(self):
        assert _extract_action_verb("Hover over X") == ""


# ── _extract_label_from_action ───────────────────────────────────────────────

class TestExtractLabelFromAction:
    def test_single_quoted_label(self):
        assert _extract_label_from_action("Click 'Save' button") == "Save"

    def test_double_quoted_label(self):
        assert _extract_label_from_action('Click tab "Security"') == "Security"

    def test_fill_returns_last_quoted(self):
        """For fill, label is the LAST quoted (first is the value)."""
        label = _extract_label_from_action(
            "Fill 'John' into the input field with label or placeholder 'Name'"
        )
        assert label == "Name"

    def test_navigate_to_X_page_extracts_page_name(self):
        """'Navigate to X page' → extract page name without quotes."""
        assert _extract_label_from_action("Navigate to RunPass page") == "RunPass"

    def test_no_quotes_returns_empty(self):
        assert _extract_label_from_action("Just some text") == ""

    def test_apostrophe_in_row_possessive_not_captured(self):
        """Bug fix (2026-07-28): "row's 'X'" — the apostrophe in "row's"
        must NOT be captured as a quote. Only properly-quoted labels ('X')
        should be extracted.
        """
        label = _extract_label_from_action(
            "Verify the row's 'Test Case ID' field equals 'updated_{timestamp}'"
        )
        # Variable value 'updated_{timestamp}' is filtered out, so the only
        # remaining label is 'Test Case ID' (the field name being verified).
        assert label == "Test Case ID"

    def test_variable_value_filtered_out(self):
        """Bug fix (2026-07-28): Variable values like {AutoTest-{timestamp}}
        are filtered out — they're values, not labels.
        """
        label = _extract_label_from_action(
            "Verify the table shows at least 1 row containing '{AutoTest-{timestamp}}'"
        )
        # Only the variable value is present → no real label → empty string
        assert label == ""

    def test_fill_with_variable_value_extracts_real_label(self):
        """Fill step with variable value as the value → real label extracted."""
        label = _extract_label_from_action(
            "Fill '{AutoTest-{timestamp}}' into the input field with label or placeholder 'Test Case ID'"
        )
        assert label == "Test Case ID"

    def test_fill_with_only_variable_value_returns_empty(self):
        """Fill step with only a variable value (no label) → empty string."""
        label = _extract_label_from_action(
            "Fill '{AutoTest-{timestamp}}' into the search field"
        )
        assert label == ""

    # ── Verify value-comparison patterns (bug fix 2026-08-02) ──────────────
    # Verify steps with value-comparison patterns like "matching 'X'" or
    # "containing 'X'" treat the quoted value as a value (not a label).
    # Previously these falsely failed check 2/10 because the value was
    # treated as a label not present in intent_hints.

    def test_verify_rows_matching_value_returns_empty(self):
        """'Verify the table only shows rows matching 'test_query'' → value
        filtered out, no real label → empty string (check 2/10 pass).
        """
        label = _extract_label_from_action(
            "Verify the table only shows rows matching 'test_query'"
        )
        assert label == ""

    def test_verify_row_containing_bare_variable_returns_empty(self):
        """'Verify a new row containing 'AutoTest-{timestamp}' appears' →
        bare-form variable filtered out → empty string.
        """
        label = _extract_label_from_action(
            "Verify a new row containing 'AutoTest-{timestamp}' appears in the table"
        )
        assert label == ""

    def test_verify_field_equals_value_keeps_field_label(self):
        """'Verify the 'Words' field of the new row equals 'value'' →
        'Words' is the label, 'value' is filtered out → returns 'Words'.
        """
        label = _extract_label_from_action(
            "Verify the 'Words' field of the new row equals 'AutoTest-{timestamp}'"
        )
        assert label == "Words"

    def test_verify_field_equals_plain_value_keeps_field_label(self):
        """'Verify the 'Words' field equals 'test_query'' → 'Words' is label,
        'test_query' is value → returns 'Words'.
        """
        label = _extract_label_from_action(
            "Verify the 'Words' field of the row equals 'test_query'"
        )
        assert label == "Words"

    # ── P38 column-filter fill step (bug fix 2026-08-03, Task 2) ──────────
    # filter_by fill steps use "Fill '{AutoTest-{timestamp}}' into the search
    # input above the Site table" — the variable value is the ONLY quoted
    # string, so it's filtered out and the extracted label is "" (empty).
    # The page name is intentionally NOT quoted (if it were quoted, the
    # fill-step label extractor would return it as the label and fail Check 3
    # because the page name is a table_column intent, not an input intent).
    # Previously "Type '{timestamp}'..." used a non-standard verb (Check 11
    # failure) AND {timestamp} was treated as a literal label (Check 2/10
    # failure).

    def test_fill_filter_by_extracts_empty_label(self):
        """P38 filter_by: "Fill '{AutoTest-{timestamp}}' into the search input
        above the Site table" → variable filtered out, no other quoted label
        → empty string (Check 2/3/10 pass with empty label).
        """
        label = _extract_label_from_action(
            "Fill '{AutoTest-{timestamp}}' into the search input above the Site table"
        )
        assert label == ""

    def test_fill_filter_by_no_page_returns_empty(self):
        """P38 filter_by without page name: "Fill '{AutoTest-{timestamp}}'
        into the table search input" → only variable present → empty label.
        """
        label = _extract_label_from_action(
            "Fill '{AutoTest-{timestamp}}' into the table search input"
        )
        assert label == ""


# ── _is_variable_value ──────────────────────────────────────────────────────

class TestIsVariableValue:
    """Tests for the variable-value detector (spec §4.3 patterns)."""

    def test_autotest_timestamp_pattern(self):
        assert _is_variable_value("{AutoTest-{timestamp}}") is True

    def test_autotest_desc_timestamp_pattern(self):
        assert _is_variable_value("{AutoTest-Desc-{timestamp}}") is True

    def test_cancel_test_timestamp_pattern(self):
        """Underscore variant: {cancel_test_{timestamp}}"""
        assert _is_variable_value("{cancel_test_{timestamp}}") is True

    def test_regular_label_not_variable(self):
        assert _is_variable_value("Test Case ID") is False

    def test_save_button_not_variable(self):
        assert _is_variable_value("Save") is False

    def test_empty_string_not_variable(self):
        assert _is_variable_value("") is False

    def test_plain_timestamp_is_variable(self):
        """{timestamp} alone (without prefix) IS a variable placeholder.

        Bug fix (2026-08-03, Task 2): Previously {timestamp} was treated as a
        literal label (returned False), causing check 2/10 failures on P38
        column-filter cases where filter_by fill steps use '{timestamp}' as
        the search value. Now any quoted string containing { or } is treated
        as a variable placeholder (mirrors supervision_gate.py logic).
        """
        assert _is_variable_value("{timestamp}") is True

    # ── Bare-form (no outer braces) — verify-step quote extraction ──────────
    # Bug fix (2026-08-02): Verify steps like "containing 'AutoTest-{timestamp}'"
    # extract the quote content WITHOUT outer braces (the single quotes replace
    # the curly braces). Previously _is_variable_value only matched the full
    # form {prefix-{timestamp}} and missed the bare form → false check 2/10
    # failures on every P1/P3 verify step.

    def test_bare_autotest_timestamp_is_variable(self):
        """Bare form (no outer braces): 'AutoTest-{timestamp}' is a variable."""
        assert _is_variable_value("AutoTest-{timestamp}") is True

    def test_bare_autotest_desc_timestamp_is_variable(self):
        """Bare form: 'AutoTest-Desc-{timestamp}' is a variable."""
        assert _is_variable_value("AutoTest-Desc-{timestamp}") is True

    def test_bare_cancel_test_timestamp_is_variable(self):
        """Bare form underscore variant: 'cancel_test_{timestamp}' is a variable."""
        assert _is_variable_value("cancel_test_{timestamp}") is True

    def test_plain_literal_not_variable(self):
        """Plain literal like 'test_query' is NOT a variable (no {timestamp})."""
        assert _is_variable_value("test_query") is False


# ── _extract_target_type_from_action ─────────────────────────────────────────

class TestExtractTargetTypeFromAction:
    def test_button(self):
        assert _extract_target_type_from_action("Click 'Save' button") == "button"

    def test_tab(self):
        assert _extract_target_type_from_action('Click tab "X"') == "tab"

    def test_link(self):
        assert _extract_target_type_from_action("Click links 'X'") == "link"

    def test_input(self):
        assert _extract_target_type_from_action(
            "Fill 'X' into the input field with label 'Y'"
        ) == "input"

    def test_verify_title(self):
        assert _extract_target_type_from_action(
            "Verify main title is 'Projects'."
        ) == "title"

    def test_verify_columns(self):
        assert _extract_target_type_from_action(
            "Verify the table is displayed with columns: 'A', 'B'"
        ) == "table_cell"

    def test_navigate(self):
        assert _extract_target_type_from_action("Navigate to Home page") == "page"

    def test_header_menu(self):
        assert _extract_target_type_from_action("Click header menu 'Home'") == "menu"


# ── _is_api_route_target ─────────────────────────────────────────────────────

class TestIsApiRouteTarget:
    def test_get_route(self):
        assert _is_api_route_target("GET TestCase/GetTestcase") is True

    def test_post_route(self):
        assert _is_api_route_target("POST TestCase/Create") is True

    def test_put_route(self):
        assert _is_api_route_target("PUT TestCase/Update") is True

    def test_delete_route(self):
        assert _is_api_route_target("DELETE TestCase/Delete") is True

    def test_ui_label(self):
        assert _is_api_route_target("Save") is False

    def test_empty(self):
        assert _is_api_route_target("") is False


# ── Check 1: _check_verb_matches_intent ──────────────────────────────────────

class TestCheck1VerbMatchesIntent:
    def test_click_matches_click_intent(self):
        page_intents = [{"action": "click", "label": "Save"}]
        passed, _ = _check_verb_matches_intent(
            "Click 'Save' button", page_intents, "Save"
        )
        assert passed

    def test_fill_matches_fill_intent(self):
        page_intents = [{"action": "fill", "label": "Name"}]
        passed, _ = _check_verb_matches_intent(
            "Fill 'X' into ... 'Name'", page_intents, "Name"
        )
        assert passed

    def test_click_without_click_intent_fails(self):
        page_intents = [{"action": "fill", "label": "Name"}]
        passed, msg = _check_verb_matches_intent(
            "Click 'Save' button", page_intents, "Save"
        )
        assert not passed
        assert "click" in msg.lower()

    def test_navigate_passes_if_any_intents(self):
        page_intents = [{"action": "click", "label": "X"}]
        passed, _ = _check_verb_matches_intent(
            "Navigate to Home page", page_intents, "Home"
        )
        assert passed

    def test_navigate_fails_if_no_intents(self):
        passed, msg = _check_verb_matches_intent(
            "Navigate to Home page", [], "Home"
        )
        assert not passed

    def test_verify_main_title_passes_without_verify_intent(self):
        """Bug fix: verify_title is page-state check, doesn't need verify_column."""
        page_intents = [{"action": "click", "label": "X"}]
        passed, _ = _check_verb_matches_intent(
            "Verify main title is 'Home'.", page_intents, "Home"
        )
        assert passed

    def test_verify_columns_passes_with_table_header_labels(self):
        page_intents = [
            {"action": "verify_column", "label": "Name",
             "label_type": "table_column"},
        ]
        passed, _ = _check_verb_matches_intent(
            "Verify the table is displayed with columns: 'Name'",
            page_intents, "Name"
        )
        assert passed

    def test_verify_visible_passes_with_click_intent(self):
        """Bug fix (spec §8.6.24): 'Verify 'X' is visible' should pass when X
        exists as ANY intent (click/fill/verify_column) — not require a
        verify_* intent. Previously failed for pages where X is a button
        (only click intent exists).
        """
        page_intents = [{"action": "click", "label": "Breaking Changes"}]
        passed, _ = _check_verb_matches_intent(
            "Verify 'Breaking Changes' is visible",
            page_intents, "Breaking Changes"
        )
        assert passed

    def test_verify_visible_passes_with_fill_intent(self):
        """Verify-visible also passes if label is a form field (fill intent)."""
        page_intents = [{"action": "fill", "label": "User Name"}]
        passed, _ = _check_verb_matches_intent(
            "Verify 'User Name' is visible",
            page_intents, "User Name"
        )
        assert passed

    def test_verify_visible_passes_when_label_not_in_intents_but_page_has_intents(self):
        """Task 10 relaxation: Verify-visible passes if page has ANY intent,
        even when the specific label is not in page_intents. The element may
        be in a sub-component (TableModal) not captured by intent_extractor.
        Previously this test expected failure, but the relaxation accepts
        page-context as sufficient evidence for verify-visible checks.
        """
        page_intents = [{"action": "click", "label": "Save"}]
        passed, msg = _check_verb_matches_intent(
            "Verify 'Delete' is visible",
            page_intents, "Delete"
        )
        assert passed  # Page has intents → accept (element may be in sub-component)

    # ── P17 sort-icon relaxation (2026-08-02) ─────────────────────────────
    # "Click the sort icon next to the 'X' column header" actions are
    # generated by P17 for every table_column. intent_extractor captures
    # table_column as verify intents but does NOT capture the sort icon as
    # a click intent (icon is implicit on column header). Accept if page
    # has any table_column intent.

    def test_click_sort_icon_passes_with_table_column_intent(self):
        """P17 sort-icon click passes when page has table_column verify intent.

        Bug fix (2026-08-02): Tips page has only verify/navigate/keyboard
        intents (no click intents) — sort-icon clicks falsely failed
        Check 1. Sort icon is an implicit affordance of table_column, not
        a discrete labeled element, so intent_extractor doesn't capture it.
        """
        page_intents = [
            {"action": "verify", "label": "Order #", "label_type": "table_column"},
            {"action": "verify", "label": "Customer", "label_type": "table_column"},
        ]
        passed, _ = _check_verb_matches_intent(
            "Click the sort icon next to the 'Order #' column header",
            page_intents, "Order #"
        )
        assert passed

    def test_click_sort_icon_fails_without_table_column_intent(self):
        """P17 sort-icon click fails when page has NO table_column intent —
        P17 should not have routed to a page without table columns.
        """
        page_intents = [{"action": "fill", "label": "Name"}]
        passed, msg = _check_verb_matches_intent(
            "Click the sort icon next to the 'Name' column header",
            page_intents, "Name"
        )
        assert not passed
        assert "table_column" in msg.lower()

    def test_click_sort_icon_passes_with_table_header_label_type(self):
        """Variant: label_type='table_header' also qualifies (some pages use
        table_header instead of table_column).
        """
        page_intents = [
            {"action": "verify", "label": "Name", "label_type": "table_header"},
        ]
        passed, _ = _check_verb_matches_intent(
            "Click the sort icon next to the 'Name' column header",
            page_intents, "Name"
        )
        assert passed

    def test_click_sort_icon_passes_with_target_type_table_column(self):
        """Variant: intent_hints.json structure has target.type='table_column'
        (not top-level label_type). This is the actual production format
        produced by intent_extractor. Tips page intents look like:
        {action: 'verify', target: {type: 'table_column', label: 'Order #'}}.
        """
        page_intents = [
            {"action": "verify", "target": {"type": "table_column", "label": "Order #"}},
            {"action": "verify", "target": {"type": "table_column", "label": "Customer"}},
        ]
        passed, _ = _check_verb_matches_intent(
            "Click the sort icon next to the 'Order #' column header",
            page_intents, "Order #"
        )
        assert passed


# ── Check 2: _check_label_matches_intent ─────────────────────────────────────

class TestCheck2LabelMatchesIntent:
    """Check 2 is now BLOCKING (failure) per P-Fix-AuditStrict (2026-07-31).

    Silencing missing labels hides upstream bugs in intent_extractor /
    element_case_builder. Row-level dynamic buttons (Edit/Delete) are now
    captured by intent_extractor's row-button scan, so "may be dynamic" is
    no longer a valid escape hatch.
    """

    def test_label_in_intents(self):
        page_intents = [{"label": "Save"}, {"label": "Cancel"}]
        passed, msg, is_warning = _check_label_matches_intent(
            "Click 'Save' button", page_intents, "Save"
        )
        assert passed
        assert not is_warning

    def test_label_not_in_intents_fails_block(self):
        """P-Fix-AuditStrict (2026-07-31): Missing label is now a BLOCKING
        FAILURE (was non-blocking warning). Silencing missing labels hides
        upstream bugs in intent_extractor / element_case_builder. Row-level
        dynamic buttons (Edit/Delete) are now captured by intent_extractor's
        row-button scan, so "may be dynamic" is no longer a valid escape hatch.
        """
        page_intents = [{"label": "Cancel"}]
        passed, msg, is_warning = _check_label_matches_intent(
            "Click 'Save' button", page_intents, "Save"
        )
        assert not passed  # BLOCKING failure
        assert not is_warning  # Not a warning
        assert "Save" in msg

    def test_navigate_skips_label_check(self):
        """Navigate steps use menu_path, validated by check 9."""
        page_intents = [{"label": "Save"}]
        passed, _, is_warning = _check_label_matches_intent(
            "Navigate to Home page", page_intents, "Home"
        )
        assert passed
        assert not is_warning

    def test_verify_title_skips_label_check(self):
        """verify_title is page-state, not in label_registry."""
        page_intents = []
        passed, _, is_warning = _check_label_matches_intent(
            "Verify main title is 'Home'.", page_intents, "Home"
        )
        assert passed
        assert not is_warning

    def test_empty_label_passes(self):
        passed, _, is_warning = _check_label_matches_intent("Click button", [], "")
        assert passed
        assert not is_warning


# ── Check 4: _check_menu_path_matches ─────────────────────────────────────────

from semantic_harness._99_audit.case_semantic_auditor import (
    _check_menu_path_matches,
    _check_container_anchor_matches,
    _check_value_matches_variable,
)


class TestCheck4MenuPathMatches:
    """Check 4: navigate step uses actual menu label, not route name.

    Previously hardcoded pass=True. Now implemented by cross-referencing
    action text with route_inventory's menu_label field.
    """

    def test_non_navigation_passes(self):
        """Non-navigation steps skip this check (always pass)."""
        routes = [{"page_name": "Home", "menu_label": "Home"}]
        passed, _ = _check_menu_path_matches("Click 'Save' button", routes, "Save")
        assert passed

    def test_navigate_with_menu_label_passes(self):
        """Navigate using actual menu label should pass."""
        routes = [{"page_name": "Library", "menu_label": "Test Case Library"}]
        passed, _ = _check_menu_path_matches(
            "Click header menu 'Test Case Library'", routes, "Test Case Library"
        )
        assert passed

    def test_navigate_with_route_name_fails(self):
        """Navigate using route name (e.g., 'Library') instead of menu label
        (e.g., 'Test Case Library') should FAIL — this is the bug Check 4 catches."""
        routes = [{"page_name": "Library", "menu_label": "Test Case Library"}]
        passed, msg = _check_menu_path_matches(
            "Click header menu 'Library'", routes, "Library"
        )
        assert not passed
        assert "route name" in msg.lower()
        assert "Test Case Library" in msg  # suggests the correct menu label

    def test_navigate_with_menu_path_passes(self):
        """Navigate using a REAL nav menu label should pass.

        P-Fix-RootLayer3 (2026-08-05): Updated to use a real nav menu entry
        ('Documentation') instead of the fictional 'Config > Users'. Submenu
        paths like 'Config > Users' are NOT real nav menu entries and should
        use 'Hover ... then click ...' format, not 'Click header menu'.
        """
        routes = [{"page_name": "Documentation", "menu_path": "Documentation"}]
        passed, _ = _check_menu_path_matches(
            "Click header menu 'Documentation'", routes, "Documentation"
        )
        assert passed, "Real nav menu entry 'Documentation' should pass Check 4"

    def test_empty_label_passes(self):
        """No label extracted — nothing to check."""
        routes = [{"page_name": "Home", "menu_label": "Home"}]
        passed, _ = _check_menu_path_matches("Navigate to page", routes, "")
        assert passed


# ── Check 5: _check_container_anchor_matches ──────────────────────────────────

class TestCheck5ContainerAnchorMatches:
    """Check 5: container reference ('in the X card') exists in page_intents.

    Returns 3-tuple (passed, msg, is_warning). Missing container in static
    intent_hints is a NON-BLOCKING warning (container may be dynamic).
    """

    def test_no_container_reference_passes(self):
        """Action without 'in the X card' pattern always passes."""
        result = _check_container_anchor_matches("Click 'Save' button", [])
        assert result[0] is True
        assert result[2] is False  # is_warning=False

    def test_container_in_intents_passes(self):
        """Container label present in page intents should pass."""
        intents = [
            {"label": "User Details", "label_type": "card"},
            {"label": "Save", "label_type": "button"},
        ]
        result = _check_container_anchor_matches(
            "Click 'Edit' button in the 'User Details' card", intents
        )
        assert result[0] is True
        assert result[2] is False  # not a warning

    def test_container_missing_warns(self):
        """Container label missing from static intent_hints should WARN
        (non-blocking), not FAIL — the container may be a dynamic element."""
        intents = [{"label": "Save", "label_type": "button"}]
        result = _check_container_anchor_matches(
            "Click 'Edit' button in the 'Dynamic Card' section", intents
        )
        assert result[0] is True  # passes (non-blocking)
        assert result[2] is True  # is_warning=True
        assert "Dynamic Card" in result[1]

    def test_container_in_heading_label_type_passes(self):
        """Container referenced as heading/section should pass."""
        intents = [
            {"label": "Security Settings", "label_type": "heading"},
        ]
        result = _check_container_anchor_matches(
            "Verify 'X' is visible in the 'Security Settings' section", intents
        )
        assert result[0] is True
        assert result[2] is False

    def test_fieldset_container_pattern_detected(self):
        """All container types (card/section/fieldset/container/row/column/panel)
        should be detected by the regex."""
        intents = [{"label": "X"}]
        # Test all container types
        for container_type in ("card", "section", "fieldset", "container", "row", "column", "panel"):
            action = f"Click 'Y' in the 'X' {container_type}"
            result = _check_container_anchor_matches(action, intents)
            assert result[0] is True, f"Failed for container type: {container_type}"


# ── Check 6: _check_value_matches_variable ────────────────────────────────────

class TestCheck6ValueMatchesVariable:
    """Check 6: fill/verify step variable values match expected format.

    Catches:
      - Banned placeholders (test_row_value, test_target_entity, valid_value)
      - Bare {timestamp} without prefix
      - Malformed {AutoTest} without {timestamp}
    """

    def test_non_fill_non_verify_passes(self):
        """Non-fill/verify steps skip this check."""
        passed, _ = _check_value_matches_variable("Click 'Save' button")
        assert passed

    def test_valid_variable_value_passes(self):
        """Variable values like {AutoTest-{timestamp}} should pass."""
        passed, _ = _check_value_matches_variable(
            "Fill '{AutoTest-{timestamp}}' into the input field with label 'Name'"
        )
        assert passed

    def test_banned_placeholder_fails(self):
        """Banned placeholders (test_row_value etc.) should fail."""
        passed, msg = _check_value_matches_variable(
            "Fill 'test_row_value' into the input field"
        )
        assert not passed
        assert "test_row_value" in msg

    def test_banned_placeholder_test_target_entity_fails(self):
        passed, msg = _check_value_matches_variable(
            "Verify 'test_target_entity' is visible"
        )
        assert not passed
        assert "test_target_entity" in msg

    def test_bare_timestamp_fails(self):
        """Bare {timestamp} without prefix should fail (ambiguous)."""
        passed, msg = _check_value_matches_variable(
            "Fill '{timestamp}' into the input field with label 'Name'"
        )
        assert not passed
        assert "timestamp" in msg.lower()

    def test_malformed_autotest_fails(self):
        """{AutoTest} without {timestamp} suffix should fail."""
        passed, msg = _check_value_matches_variable(
            "Fill '{AutoTest}' into the input field"
        )
        assert not passed
        assert "AutoTest" in msg

    def test_real_label_passes(self):
        """Real labels (not variables) should pass."""
        passed, _ = _check_value_matches_variable(
            "Fill 'John' into the input field with label 'Name'"
        )
        assert passed

    def test_search_step_checked(self):
        """Search steps should also be checked for variable format."""
        passed, _ = _check_value_matches_variable(
            "Search for '{AutoTest-{timestamp}}' in the search box"
        )
        assert passed

    def test_p38_filter_by_fill_passes(self):
        """P38 filter_by fill step uses {AutoTest-{timestamp}} (well-formed
        variable) → passes Check 6.

        Bug fix (2026-08-03, Task 2): Previously used bare {timestamp} which
        failed Check 6 when verb changed from "Type" to "Fill" (Check 6 only
        runs for fill/verify/search steps). Now uses {AutoTest-{timestamp}}.
        """
        passed, _ = _check_value_matches_variable(
            "Fill '{AutoTest-{timestamp}}' into the search input above the 'Site' table"
        )
        assert passed

    def test_p38_filter_by_bare_timestamp_fails(self):
        """P38 filter_by with bare {timestamp} (old form) → fails Check 6.
        Regression guard: ensures we don't revert to the bare {timestamp} form.
        """
        passed, msg = _check_value_matches_variable(
            "Fill '{timestamp}' into the search input above the 'Site' table"
        )
        assert not passed
        assert "timestamp" in msg.lower()

    def test_banned_menu_level_fails(self):
        """'Menu Level' placeholder should fail."""
        passed, msg = _check_value_matches_variable(
            "Fill 'Menu Level' into the input field"
        )
        assert not passed
        assert "Menu Level" in msg


# ── Check 7: _check_step_matches_template ────────────────────────────────────

class TestCheck7StepMatchesTemplate:
    def test_form_allows_navigate(self):
        passed, _ = _check_step_matches_template(
            "Navigate to Home page", "form"
        )
        assert passed

    def test_form_allows_fill(self):
        passed, _ = _check_step_matches_template(
            "Fill 'X' into ... 'Y'", "form"
        )
        assert passed

    def test_form_allows_click(self):
        passed, _ = _check_step_matches_template(
            "Click 'Save' button", "form"
        )
        assert passed

    def test_form_allows_verify(self):
        passed, _ = _check_step_matches_template(
            "Verify main title is 'X'.", "form"
        )
        assert passed

    def test_page_allows_fill(self):
        """Bug fix (2026-08-23): page template allows "fill".

        Modern SPA pages (Library/Site/Account create pages) mix display +
        form elements. CQ error-handling variants legitimately Fill fields
        on these pages to test validation. Strictly forbidding fill on page
        caused 9/268 false BLOCKING failures.
        """
        passed, _ = _check_step_matches_template(
            "Fill 'X' into ... 'Y'", "page"
        )
        assert passed

    def test_unknown_template_fails(self):
        passed, _ = _check_step_matches_template(
            "Click 'X' button", "unknown_template"
        )
        assert not passed

    def test_empty_template_skips_check(self):
        """Bug fix (2026-07-28): Empty template_type skips check (passes).
        case_generator_v2 cases don't carry template_type — only scenario_id.
        Failing on missing template_type caused 100% false-failure rate.
        """
        passed, msg = _check_step_matches_template(
            "Click 'X' button", ""
        )
        assert passed
        assert msg == ""

    def test_narrative_journey_allows_navigate(self):
        """P71 narrative journeys navigate across pages (menu-click legs)."""
        passed, _ = _check_step_matches_template(
            "Click header menu '🏆 Win / Loss Learning'", "narrative_journey"
        )
        assert passed

    def test_narrative_journey_allows_freeform_empty_verb(self):
        """P-Fix (2026-09-12): NJ-2 regression — freeform business phrasings
        ("Register a new deal…", "Log the win/loss outcome…") extract to
        verb "" (not in _ACTION_VERB_MAP) and cannot be judged against a
        template verb set. Blocking them killed the approved NJ-2 narrative
        journey at the semantic audit (exit 4). Empty verbs pass for
        narrative_journey; canonical verbs stay enforced.
        """
        for action in (
            "Register a new deal (with optional RFP attachment) (entity token: 'AutoTest-{timestamp}')",
            "Access page url /?view=scorecard",
            "Submit the 20-criteria Go/No-Go score for the deal (entity token: 'AutoTest-{timestamp}')",
            "Log the win/loss outcome with reason codes (entity token: 'AutoTest-{timestamp}')",
        ):
            passed, msg = _check_step_matches_template(action, "narrative_journey")
            assert passed, f"{action!r} rejected: {msg}"

    def test_narrative_journey_allows_fill_and_verify(self):
        passed, _ = _check_step_matches_template(
            "Fill 'X' into ... 'Y'", "narrative_journey"
        )
        assert passed
        passed, _ = _check_step_matches_template(
            "Verify Deal created for entity 'AutoTest-{timestamp}'", "narrative_journey"
        )
        assert passed

    def test_form_still_rejects_empty_verb(self):
        """The empty-verb allowance is scoped to narrative_journey — known
        templates keep rejecting unclassifiable phrasings."""
        passed, _ = _check_step_matches_template(
            "Log the win/loss outcome with reason codes", "form"
        )
        assert not passed


# ── Check 8: _check_verify_target_is_ui ──────────────────────────────────────

class TestCheck8VerifyTargetIsUi:
    def test_non_verify_passes(self):
        passed, _ = _check_verify_target_is_ui("Click 'X' button")
        assert passed

    def test_verify_with_ui_label_passes(self):
        passed, _ = _check_verify_target_is_ui(
            "Verify main title is 'Projects'."
        )
        assert passed

    def test_verify_with_api_route_fails(self):
        passed, msg = _check_verify_target_is_ui(
            "Verify 'GET TestCase/GetTestcase' is displayed."
        )
        assert not passed
        assert "API route" in msg

    def test_verify_columns_passes(self):
        passed, _ = _check_verify_target_is_ui(
            "Verify the table is displayed with columns: 'A', 'B'"
        )
        assert passed


# ── Check 9: _check_navigation_in_route_inventory ────────────────────────────

class TestCheck9NavigationInRouteInventory:
    def test_navigate_to_known_page_passes(self):
        routes = [{"page_name": "Home", "menu_path": "Home"}]
        passed, _ = _check_navigation_in_route_inventory(
            "Navigate to Home page", routes
        )
        assert passed

    def test_navigate_to_unknown_page_fails(self):
        routes = [{"page_name": "Home", "menu_path": "Home"}]
        passed, msg = _check_navigation_in_route_inventory(
            "Navigate to Unknown page", routes
        )
        assert not passed
        assert "Unknown" in msg

    def test_click_header_menu_known_passes(self):
        routes = [{"page_name": "Home", "menu_path": "Home"}]
        passed, _ = _check_navigation_in_route_inventory(
            "Click header menu 'Home'", routes
        )
        assert passed

    def test_non_navigation_passes(self):
        routes = []
        passed, _ = _check_navigation_in_route_inventory(
            "Click 'Save' button", routes
        )
        assert passed

    def test_submenu_path_passes(self):
        routes = [{"page_name": "Documentation", "menu_path": "Docs > Documentation"}]
        passed, _ = _check_navigation_in_route_inventory(
            "Click header menu 'Docs > Documentation'", routes
        )
        assert passed


# ── Check 10: _check_action_labels_in_registry ───────────────────────────────

class TestCheck10ActionLabelsInRegistry:
    """Check 10 returns 3-tuple (passed, msg, is_warning) per 2026-08-04 fix.

    P-Fix-RootCause (2026-08-05): Blocking-vs-warning now depends on whether
    _RUNTIME_LABELS_CACHE is populated:
    - Cache EMPTY (unit test / no census): real_missing → BLOCKING failure
    - Cache POPULATED (pipeline): real_missing → WARNING (census may have missed it)
    Runtime-verified labels (dynamic_row_labels, brand_buttons, cache) → WARNING.
    """

    def test_label_in_registry_passes(self):
        page_intents = [{"label": "Save"}, {"label": "Cancel"}]
        passed, _, is_warning = _check_action_labels_in_registry(
            "Click 'Save' button", page_intents, "Save"
        )
        assert passed
        assert not is_warning

    def test_label_not_in_registry_fails_block(self):
        """P-Fix-RootCause (2026-08-05): Missing label is BLOCKING when
        _RUNTIME_LABELS_CACHE is empty (no runtime census available).

        In unit tests, the cache is empty, so genuinely-missing labels
        (like "Save" when only "Cancel" exists) are BLOCKING failures.
        This catches fake labels that don't exist anywhere.
        """
        page_intents = [{"label": "Cancel"}]
        passed, msg, is_warning = _check_action_labels_in_registry(
            "Click 'Save' button", page_intents, "Save"
        )
        assert not passed  # BLOCKING failure (cache is empty in unit tests)
        assert not is_warning  # Not a warning — it's a blocking failure
        assert "Save" in msg

    def test_label_not_in_registry_warns_when_census_skipped(self):
        """P-Fix-Regression (2026-08-05): When runtime_census is skipped
        (_CENSUS_SKIPPED=True), missing labels are WARNING not BLOCKING.

        This fixes the pipeline regression where 1297/1316 cases failed
        audit because runtime_census was skipped (login credentials missing)
        and Check 10 treated all label-missing as BLOCKING.
        """
        from semantic_harness._99_audit.case_semantic_auditor import (
            _set_census_skipped,
        )
        _set_census_skipped(True)
        try:
            page_intents = [{"label": "Cancel"}]
            passed, msg, is_warning = _check_action_labels_in_registry(
                "Click 'Save' button", page_intents, "Save"
            )
            assert passed  # WARNING, not BLOCKING
            assert is_warning  # Is a warning
            assert "Save" in msg
            assert "skipped" in msg
        finally:
            # Reset flag so other tests are not affected.
            _set_census_skipped(False)

    def test_label_not_in_intent_hints_warns_when_census_skipped(self):
        """P-Fix-Regression (2026-08-05): Check 2 also respects _CENSUS_SKIPPED.

        Companion to test_label_not_in_registry_warns_when_census_skipped
        but for Check 2 (_check_label_matches_intent).
        """
        from semantic_harness._99_audit.case_semantic_auditor import (
            _set_census_skipped,
        )
        _set_census_skipped(True)
        try:
            page_intents = [{"label": "Cancel"}]
            passed, msg, is_warning = _check_label_matches_intent(
                "Click 'Save' button", page_intents, "Save"
            )
            assert passed  # WARNING, not BLOCKING
            assert is_warning  # Is a warning
            assert "Save" in msg
        finally:
            _set_census_skipped(False)

    def test_verify_title_skips_check(self):
        """Bug fix: verify_title is page-state, not in label_registry."""
        page_intents = []
        passed, _, is_warning = _check_action_labels_in_registry(
            "Verify main title is 'Home'.", page_intents, "Home"
        )
        assert passed
        assert not is_warning

    def test_empty_label_passes(self):
        passed, _, is_warning = _check_action_labels_in_registry("Click button", [], "")
        assert passed
        assert not is_warning

    def test_multi_label_verify_columns(self):
        page_intents = [{"label": "A"}, {"label": "B"}]
        passed, _, is_warning = _check_action_labels_in_registry(
            "Verify columns: 'A', 'B'", page_intents, "A, B"
        )
        assert passed
        assert not is_warning


# ── Check 11: _check_action_text_unambiguous ─────────────────────────────────

class TestCheck11ActionTextUnambiguous:
    """Check 11: action text is unambiguous — standard verb + specific target.

    Catches action texts that an LLM could interpret in multiple ways.
    Rule-based (no LLM), fast.
    """

    # --- FAIL cases: non-standard verbs ---

    def test_switch_verb_fails(self):
        """'Switch to project' — Switch is not a standard verb."""
        passed, msg = _check_action_text_unambiguous("Switch to project")
        assert not passed
        assert "Switch" in msg
        assert "standard verb" in msg.lower()

    def test_open_verb_fails(self):
        """'Open the dialog' — Open is not a standard verb."""
        passed, msg = _check_action_text_unambiguous("Open the dialog")
        assert not passed
        assert "Open" in msg

    def test_go_verb_fails(self):
        """'Go to home' — Go is not a standard verb."""
        passed, _ = _check_action_text_unambiguous("Go to home")
        assert not passed

    def test_hover_verb_fails(self):
        """'Hover over X' — Hover is not a standard verb."""
        passed, _ = _check_action_text_unambiguous("Hover over X")
        assert not passed

    def test_empty_action_fails(self):
        """Empty action text fails."""
        passed, msg = _check_action_text_unambiguous("")
        assert not passed
        assert "empty" in msg.lower()

    # --- FAIL cases: no specific target ---

    def test_click_without_target_fails(self):
        """'Click button' — no quoted/parenthesized target."""
        passed, msg = _check_action_text_unambiguous("Click button")
        assert not passed
        assert "quoted target" in msg.lower() or "concrete target" in msg.lower()

    def test_verb_only_fails(self):
        """'Click' — verb only, no target."""
        passed, _ = _check_action_text_unambiguous("Click")
        assert not passed

    def test_navigate_to_generic_project_fails(self):
        """'Navigate to project' — no quoted target, no specific page name."""
        passed, _ = _check_action_text_unambiguous("Navigate to project")
        assert not passed

    def test_navigate_to_project_page_fails(self):
        """'Navigate to project page' — 'project' is a generic page name."""
        passed, msg = _check_action_text_unambiguous("Navigate to project page")
        assert not passed
        assert "generic" in msg.lower()

    def test_navigate_to_current_page_fails(self):
        """'Navigate to current page' — 'current' is a generic page name."""
        passed, _ = _check_action_text_unambiguous("Navigate to current page")
        assert not passed

    def test_navigate_to_default_page_fails(self):
        """'Navigate to default page' — 'default' is a generic page name."""
        passed, _ = _check_action_text_unambiguous("Navigate to default page")
        assert not passed

    # --- PASS cases: standard verb + quoted target ---

    def test_click_quoted_label_passes(self):
        passed, _ = _check_action_text_unambiguous("Click 'Save' button")
        assert passed

    def test_select_quoted_label_passes(self):
        passed, _ = _check_action_text_unambiguous("Select 'X' in project navigator")
        assert passed

    def test_double_quoted_label_passes(self):
        passed, _ = _check_action_text_unambiguous('Click tab "Security"')
        assert passed

    def test_fill_with_quoted_value_passes(self):
        """Fill step with quoted variable value — value counts as quoted target."""
        passed, _ = _check_action_text_unambiguous(
            "Fill '{AutoTest-{timestamp}}' into the search input field"
        )
        assert passed

    def test_type_verb_fails(self):
        """'Type' is NOT a standard verb — must use 'Fill' instead.

        Bug fix (2026-08-03, Task 2): P38 filter_by previously emitted
        "Type '{timestamp}' into the search input..." which failed Check 11.
        Now uses "Fill" (standard verb).
        """
        passed, msg = _check_action_text_unambiguous(
            "Type '{timestamp}' into the search input above the 'Site' table"
        )
        assert not passed
        assert "Type" in msg
        assert "standard verb" in msg.lower()

    def test_fill_filter_by_passes(self):
        """P38 filter_by: "Fill '{AutoTest-{timestamp}}' into the search input
        above the Site table" — standard verb + quoted value → passes.
        """
        passed, _ = _check_action_text_unambiguous(
            "Fill '{AutoTest-{timestamp}}' into the search input above the Site table"
        )
        assert passed

    def test_fill_with_quoted_value_and_label_passes(self):
        passed, _ = _check_action_text_unambiguous(
            "Fill 'John' into the input field with label or placeholder 'Name'"
        )
        assert passed

    def test_clear_input_field_passes(self):
        """Bug fix (2026-08-02): 'Clear the 'X' input field' is a standard
        verb (P4 scenario emits this to empty a search box). Previously
        'clear' was not in _STANDARD_ACTION_VERBS → false check 11 failure.
        """
        passed, _ = _check_action_text_unambiguous(
            "Clear the 'Full-text search...' input field"
        )
        assert passed

    def test_verify_main_title_passes(self):
        passed, _ = _check_action_text_unambiguous("Verify main title is 'Projects'.")
        assert passed

    def test_verify_columns_passes(self):
        passed, _ = _check_action_text_unambiguous(
            "Verify the table is displayed with columns: 'A', 'B'"
        )
        assert passed

    def test_click_header_menu_quoted_passes(self):
        passed, _ = _check_action_text_unambiguous("Click header menu 'Home'")
        assert passed

    # --- PASS cases: standard verb + parenthesized target ---

    def test_select_parenthesized_target_passes(self):
        """'Select parent entity (ProjectList)' — parenthesized target."""
        passed, _ = _check_action_text_unambiguous(
            "Select parent entity (ProjectList) to set context for this page"
        )
        assert passed

    # --- PASS cases: navigate with specific page name ---

    def test_navigate_to_specific_page_passes(self):
        passed, _ = _check_action_text_unambiguous("Navigate to TestCase page")
        assert passed

    def test_navigate_to_home_page_passes(self):
        """'Home' is NOT generic — it's typically the concrete page name."""
        passed, _ = _check_action_text_unambiguous("Navigate to Home page")
        assert passed

    def test_access_page_url_no_longer_passes(self):
        """Old 'Access page url' format is NO LONGER a valid action (P2 eliminated).

        Spec harness-ontology-driven-breakthrough §1.3 P2 consolidation (Task 6.7):
        the 'Access page url {url}' format was removed from the auditor's
        ambiguity check. case_generator_v2 now emits 'Navigate to {page_name}
        page' for menu-less pages. The old format fails Check 11 because
        'Access' is not a standard verb.
        """
        passed, _ = _check_action_text_unambiguous("Access page url /login")
        assert not passed, "Old 'Access page url' format must FAIL Check 11 (P2 eliminated)"

    # --- PASS cases: all standard verbs ---

    def test_toggle_passes(self):
        passed, _ = _check_action_text_unambiguous("Toggle 'Dark Mode' switch")
        assert passed

    def test_scroll_passes(self):
        passed, _ = _check_action_text_unambiguous("Scroll to 'Footer' section")
        assert passed

    def test_upload_passes(self):
        passed, _ = _check_action_text_unambiguous("Upload 'test_data.csv' file")
        assert passed

    def test_press_passes(self):
        passed, _ = _check_action_text_unambiguous("Press 'Enter' key")
        assert passed

    def test_enter_passes(self):
        passed, _ = _check_action_text_unambiguous("Enter 'John' in the 'Name' field")
        assert passed

    def test_wait_passes(self):
        passed, _ = _check_action_text_unambiguous(
            "Wait for 'Loading' spinner to disappear"
        )
        assert passed

    # --- PASS cases: verify page-state conditions (≥5 words, no quoted target) ---

    def test_verify_page_state_condition_passes(self):
        """Page-state verify conditions without quoted target pass if descriptive
        (≥5 words). E.g., 'Verify all rows are displayed when search is empty'."""
        passed, _ = _check_action_text_unambiguous(
            "Verify all rows are displayed when search is empty"
        )
        assert passed

    def test_verify_search_does_not_crash_passes(self):
        """Another page-state condition: 'Verify search ... does not crash ...'."""
        passed, _ = _check_action_text_unambiguous(
            "Verify search with special characters does not crash the page"
        )
        assert passed

    def test_verify_short_4_words_without_target_fails(self):
        """Verify actions with <5 words and no quoted target still fail.
        E.g., 'Verify the button is enabled' (5 words) passes, but
        'Verify table rows' (3 words) fails — too short to be a condition."""
        # 3 words — too short, fails
        passed, _ = _check_action_text_unambiguous("Verify table rows")
        assert not passed

    def test_verify_button_alone_fails(self):
        """'Verify button' (2 words) — too short, no quoted target → fails."""
        passed, _ = _check_action_text_unambiguous("Verify button")
        assert not passed


# ── audit_case (integration) ─────────────────────────────────────────────────

class TestAuditCase:
    def test_passing_case(self):
        case = {
            "case_name": "Test",
            "page_name": "Home",
            "template_type": "page",
            "steps": [
                {"step_no": 1, "action": "Navigate to Home page"},
                {"step_no": 2, "action": "Click 'Save' button"},
            ],
        }
        intent_hints = {
            "Home": [
                {"action": "navigate", "label": "Home", "target_type": "page"},
                {"action": "click", "label": "Save", "target_type": "button"},
            ]
        }
        route_inventory = [{"page_name": "Home", "menu_path": "Home"}]
        audit = audit_case(case, intent_hints, route_inventory)
        assert isinstance(audit, CaseAudit)
        assert audit.passed
        assert len(audit.step_audits) == 2

    def test_failing_case_verb_mismatch(self):
        """A real failure: page has no click intent (only fill) but step says Click.

        This triggers check 1 (verb_matches_intent) as a hard failure —
        the page genuinely doesn't support the action.
        """
        case = {
            "case_name": "Test",
            "page_name": "Home",
            "template_type": "page",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
            ],
        }
        # Page only has fill intents — no click intent at all
        intent_hints = {"Home": [{"action": "fill", "label": "Name"}]}
        route_inventory = []
        audit = audit_case(case, intent_hints, route_inventory)
        assert not audit.passed
        assert not audit.step_audits[0].passed
        assert any("click" in f.lower() for f in audit.step_audits[0].failures)

    def test_missing_label_is_block_failure(self):
        """P-Fix-AuditStrict (2026-07-31): Missing label is now a BLOCKING FAILURE.

        A step referencing a label not in static intent_hints should FAIL
        the audit. Silencing missing labels hides upstream bugs in
        intent_extractor / element_case_builder. Row-level dynamic buttons
        (Edit/Delete) are now captured by intent_extractor's row-button scan.

        The failure is recorded in step_audits[].failures.
        """
        case = {
            "case_name": "Test",
            "page_name": "Home",
            "template_type": "page",
            "steps": [
                {"step_no": 1, "action": "Click 'NonExistent' button"},
            ],
        }
        intent_hints = {"Home": [{"action": "click", "label": "Save"}]}
        route_inventory = []
        audit = audit_case(case, intent_hints, route_inventory)
        # BLOCKING: case fails
        assert not audit.passed
        assert not audit.step_audits[0].passed
        # Failure is recorded
        assert len(audit.step_audits[0].failures) > 0
        assert any("NonExistent" in f for f in audit.step_audits[0].failures)


# ── P-Fix-NJRule1 (2026-09-12): narrative journey Check 1/11 downgrade ──────

class TestNarrativeJourneyVerbRelaxation:
    """P71 narrative journeys fail Check 1 ('Cannot extract action verb')
    AND Check 11 ('verb X is not a standard verb') on freeform business
    phrasings. Both are downgraded to warnings for
    template_type='narrative_journey' — the LLM fallback executes these
    steps at runtime (same policy as element-level / CoverageCheck cases).

    Evidence: NJ-2 'Deal lifecycle' audit (2026-09-12 dealforce run) —
    steps 8/11/14 ('Approve the deal…', 'Log the win/loss outcome…',
    'Re-open the pipeline deal list…') failed BOTH checks and blocked the
    whole import batch. Downgrading Check 1 alone is insufficient.
    """

    _NJ_STEPS = [
        {"step_no": 1, "action": "Navigate to Deals page"},
        {"step_no": 2, "action": "Register a new deal (entity token: 'AutoTest-{timestamp}')"},
        {"step_no": 3, "action": "Submit the 20-criteria Go/No-Go score for the deal"},
        {"step_no": 4, "action": "Approve the deal to advance its stage (entity token: 'AutoTest-{timestamp}')"},
        {"step_no": 5, "action": "Log the win/loss outcome with reason codes (entity token: 'AutoTest-{timestamp}')"},
        {"step_no": 6, "action": "Re-open the pipeline deal list and locate the deal"},
    ]

    def _nj_case(self) -> dict:
        return {
            "case_name": "[NJ] Deal lifecycle: register → score → approve → log outcome (NJ-2)",
            "page_name": "PipelinePage",
            "template_type": "narrative_journey",
            "scenario_id": "NJ-2",
            "steps": [dict(s) for s in self._NJ_STEPS],
        }

    def test_nj_case_passes_overall(self):
        """Full NJ-2 replay: no blocking failures with empty static intents.

        (The real pipeline supplies live-merged route inventory for the
        nav step; this replay uses the unified 'Navigate to X page' format
        with a matching route entry so Check 4/9 are satisfied and the
        assertion isolates the Check 1/11 downgrade under test.)
        """
        audit = audit_case(
            self._nj_case(), {},
            [
                {"page_name": "PipelinePage", "menu_path": "Deals"},
                {"page_name": "Deals", "menu_path": "Deals"},
            ],
        )
        blocking = [
            f for s in audit.step_audits for f in s.failures
        ]
        assert audit.passed, f"unexpected blocking failures: {blocking}"

    def test_check1_downgraded_on_all_steps(self):
        audit = audit_case(self._nj_case(), {}, [])
        for s in audit.step_audits:
            assert s.checks.get("1_verb_matches_intent") is True, (
                f"step {s.step_no}: check 1 not downgraded"
            )

    def test_check11_downgraded_on_freeform_verbs(self):
        audit = audit_case(self._nj_case(), {}, [])
        for s in audit.step_audits:
            assert s.checks.get("11_action_text_unambiguous") is True, (
                f"step {s.step_no}: check 11 not downgraded"
            )

    def test_control_same_steps_page_template_still_fail(self):
        """Control: identical freeform steps under template 'page' still
        fail — the downgrade must not leak to canonical templates."""
        case = self._nj_case()
        case["template_type"] = "page"
        audit = audit_case(case, {}, [])
        assert not audit.passed
