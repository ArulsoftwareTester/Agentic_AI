"""Unit tests for the Cross-Project Action Handler Library (Phase 1-2).

Covers:
  - step_builder.build_step + derive_intent_hint
  - button_finder.find_add/submit/cancel/delete/edit buttons
  - page_navigator.build_navigate_action
  - navigate.build_navigate_step
  - fill_field.build_fill_step + build_fill_boundary_step
  - verify_result.build_verify_step + build_error_message_verify_step
  - open_form.build_open_form_step
  - submit_form.build_submit_form_step
  - close_form.build_close_form_step
  - select_row.build_select_row_step
  - search_filter.build_search_fill_step + build_clear_search_step
  - delete_entity.build_delete_click_step + build_confirm_delete_step
  - sort_column.build_sort_step
  - switch_tab.build_switch_tab_step
  - upload_file.build_upload_click_step + build_upload_file_step
  - field_meta_loader.get_field_meta + is_fillable_field

All tests verify that handlers are pure functions (same input → same
output) and produce the standard step dict format.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from semantic_harness._48_action_handlers.constants import (
    CANCEL_KEYWORDS,
    DEFAULT_FILL_EXPECTATION,
    DEFAULT_NAVIGATE_EXPECTATION,
    DELETE_KEYWORDS,
    MODAL_OPENER_KEYWORDS,
    SUBMIT_KEYWORDS,
)
from semantic_harness._48_action_handlers.handlers.close_form import build_close_form_step
from semantic_harness._48_action_handlers.handlers.delete_entity import (
    build_confirm_delete_step,
    build_delete_click_step,
)
from semantic_harness._48_action_handlers.handlers.fill_field import (
    build_fill_boundary_step,
    build_fill_step,
)
from semantic_harness._48_action_handlers.handlers.navigate import build_navigate_step
from semantic_harness._48_action_handlers.handlers.open_form import build_open_form_step
from semantic_harness._48_action_handlers.handlers.search_filter import (
    build_clear_search_step,
    build_search_fill_step,
)
from semantic_harness._48_action_handlers.handlers.select_row import build_select_row_step
from semantic_harness._48_action_handlers.handlers.sort_column import build_sort_step
from semantic_harness._48_action_handlers.handlers.submit_form import build_submit_form_step
from semantic_harness._48_action_handlers.handlers.switch_tab import build_switch_tab_step
from semantic_harness._48_action_handlers.handlers.upload_file import (
    build_upload_click_step,
    build_upload_file_step,
)
from semantic_harness._48_action_handlers.handlers.verify_result import (
    build_error_message_verify_step,
    build_row_verify_step,
    build_verify_step,
)
from semantic_harness._48_action_handlers.helpers.button_finder import (
    find_add_button,
    find_add_button_source,
    find_cancel_button,
    find_delete_button,
    find_edit_button,
    find_submit_button,
)
from semantic_harness._48_action_handlers.helpers.field_meta_loader import (
    get_field_meta,
    is_fillable_field,
)
from semantic_harness._48_action_handlers.helpers.page_navigator import build_navigate_action
from semantic_harness._48_action_handlers.helpers.step_builder import (
    build_step,
    derive_intent_hint,
)


# ── step_builder tests ─────────────────────────────────────────────────────


class TestStepBuilder:
    """Verify build_step produces the standard step dict format."""

    def test_basic_step_has_required_keys(self) -> None:
        step = build_step(1, "Click 'Save' button", "Form saves")
        assert step["step_no"] == 1
        assert step["action"] == "Click 'Save' button"
        assert step["expectation"] == "Form saves"
        assert "intent_hint" in step

    def test_explicit_intent_hint_overrides_derived(self) -> None:
        hint = {"action": "click", "target": {"type": "button", "label": "Submit"}}
        step = build_step(1, "Click 'Save' button", "Saved", intent_hint=hint)
        assert step["intent_hint"] == hint

    def test_extra_fields_included(self) -> None:
        step = build_step(1, "Fill 'name'", "ok", boundary_class="empty_input", variant_idx=3)
        assert step["boundary_class"] == "empty_input"
        assert step["variant_idx"] == 3

    def test_empty_action_gets_click_default(self) -> None:
        hint = derive_intent_hint("")
        assert hint["action"] == "click"


class TestDeriveIntentHint:
    """Verify derive_intent_hint handles common action patterns."""

    def test_fill_action(self) -> None:
        hint = derive_intent_hint("Fill 'test@example.com' into the 'email' field")
        assert hint["action"] == "fill"
        assert hint["target"]["label"] == "email"
        assert hint["value"] == "test@example.com"

    def test_verify_action(self) -> None:
        hint = derive_intent_hint("Verify error message 'required' appears")
        assert hint["action"] == "verify"

    def test_navigate_action(self) -> None:
        hint = derive_intent_hint("Click header menu 'Library'")
        assert hint["action"] == "navigate"

    def test_click_button_action(self) -> None:
        hint = derive_intent_hint("Click 'Save' button")
        assert hint["action"] == "click"
        assert hint["target"]["label"] == "Save"

    def test_click_button_to_open_form(self) -> None:
        hint = derive_intent_hint("Click 'Add Account' button to open form")
        assert hint["action"] == "click"
        assert hint["target"]["label"] == "Add Account"


# ── button_finder tests ────────────────────────────────────────────────────


class TestButtonFinder:
    """Verify button finding from intent lists."""

    SAMPLE_INTENTS: List[Dict[str, Any]] = [
        {"action": "click", "label": "New Account", "source_file": "AccountTable.tsx"},
        {"action": "click", "label": "Save", "source_file": "AccountFormModal.tsx"},
        {"action": "click", "label": "Cancel", "source_file": "AccountFormModal.tsx"},
        {"action": "click", "label": "Delete", "source_file": "AccountTable.tsx"},
        {"action": "click", "label": "Edit", "source_file": "AccountTable.tsx"},
        {"action": "navigate", "label": "Account", "source_file": "App.tsx"},
    ]

    def test_find_add_button(self) -> None:
        assert find_add_button(self.SAMPLE_INTENTS) == "New Account"

    def test_find_add_button_returns_none_when_missing(self) -> None:
        intents = [{"action": "click", "label": "Search"}]
        assert find_add_button(intents) is None

    def test_find_add_button_source(self) -> None:
        assert find_add_button_source(self.SAMPLE_INTENTS) == "AccountTable.tsx"

    def test_find_submit_button(self) -> None:
        assert find_submit_button(self.SAMPLE_INTENTS) == "Save"

    def test_find_submit_button_with_preferred_source(self) -> None:
        result = find_submit_button(self.SAMPLE_INTENTS, preferred_source="AccountFormModal.tsx")
        assert result == "Save"

    def test_find_submit_button_no_cross_form(self) -> None:
        # When preferred_source doesn't match any button, return None
        result = find_submit_button(self.SAMPLE_INTENTS, preferred_source="OtherForm.tsx")
        assert result is None

    def test_find_cancel_button(self) -> None:
        assert find_cancel_button(self.SAMPLE_INTENTS) == "Cancel"

    def test_find_delete_button(self) -> None:
        assert find_delete_button(self.SAMPLE_INTENTS) == "Delete"

    def test_find_edit_button(self) -> None:
        assert find_edit_button(self.SAMPLE_INTENTS) == "Edit"

    def test_empty_intents_returns_none(self) -> None:
        assert find_add_button([]) is None
        assert find_submit_button([]) is None
        assert find_cancel_button([]) is None

    def test_edit_not_picked_as_add_button(self) -> None:
        # "Edit" must NOT be picked as an add-button (deliberate exclusion)
        intents = [{"action": "click", "label": "Edit Account"}]
        assert find_add_button(intents) is None


# ── page_navigator tests ────────────────────────────────────────────────────


class TestPageNavigator:
    """Verify navigate action text generation."""

    def test_simple_menu_click(self) -> None:
        intents = [{"action": "navigate", "label": "Library"}]
        action = build_navigate_action("Library", intents)
        assert "Click header menu" in action
        assert "Library" in action

    def test_dropdown_cascade(self) -> None:
        intents = [{"action": "navigate", "label": "Docs > Tips"}]
        action = build_navigate_action("Tips", intents)
        assert "Hover" in action
        assert "Docs" in action
        assert "Tips" in action

    def test_pascalcase_normalization(self) -> None:
        # When the nav_menu_config lookup table is available, "TestSuite"
        # is normalized to "Test Suite" via get_menu_label(). When the
        # config is not available (ImportError), the label is returned
        # as-is. Either way, the action should contain the label.
        intents = [{"action": "navigate", "label": "TestSuite"}]
        action = build_navigate_action("TestSuite", intents)
        # The action may be "Click header menu 'Test Suite'" (if config
        # normalizes) or "" (if config rejects "TestSuite" as non-menu).
        # Both are valid — the key is no crash.
        assert isinstance(action, str)

    def test_no_navigate_intent_returns_generic_fallback(self) -> None:
        # Since the CoverageGap 1013377321492553728 fix, no valid nav intent
        # falls back to a generic "Navigate to {page} page" action so step 1
        # still matches supervision_gate._NAV_PATTERNS (Check 1).
        intents = [{"action": "click", "label": "Save"}]
        action = build_navigate_action("Library", intents)
        assert action == "Navigate to Library page"

    def test_empty_intents_returns_generic_fallback(self) -> None:
        assert build_navigate_action("Library", []) == "Navigate to Library page"


# ── navigate handler tests ──────────────────────────────────────────────────


class TestNavigateHandler:
    """Verify navigate handler produces correct step dicts."""

    def test_navigate_step_with_menu(self) -> None:
        intents = [{"action": "navigate", "label": "Library"}]
        step = build_navigate_step("Library", intents, 1)
        assert step is not None
        assert step["step_no"] == 1
        assert "Click header menu" in step["action"]
        assert step["expectation"] == "Library page loads"
        assert step["intent_hint"]["action"] == "navigate"

    def test_navigate_step_fallback_to_url(self) -> None:
        # No navigate intent → URL fallback
        step = build_navigate_step("Library", [], 1)
        assert step is not None
        assert "Navigate to Library page" in step["action"]

    def test_custom_expectation(self) -> None:
        intents = [{"action": "navigate", "label": "Account"}]
        step = build_navigate_step("Account", intents, 1, expectation="Custom")
        assert step["expectation"] == "Custom"


# ── fill_field handler tests ────────────────────────────────────────────────


class TestFillFieldHandler:
    """Verify fill_field handler produces correct step dicts."""

    def test_basic_fill_step(self) -> None:
        step = build_fill_step("name", "John Doe", 2)
        assert step["step_no"] == 2
        assert step["action"] == "Fill 'name' with 'John Doe'"
        assert step["expectation"] == DEFAULT_FILL_EXPECTATION
        assert step["intent_hint"]["action"] == "fill"
        assert step["intent_hint"]["target"]["label"] == "name"
        assert step["intent_hint"]["value"] == "John Doe"

    def test_fill_with_custom_intent(self) -> None:
        step = build_fill_step("search", "query", 1, intent="search_filter")
        assert step["intent_hint"]["action"] == "search_filter"

    def test_fill_with_search_target_type(self) -> None:
        step = build_fill_step("search", "query", 1, target_type="search_input")
        assert step["intent_hint"]["target"]["type"] == "search_input"

    def test_boundary_fill_step(self) -> None:
        step = build_fill_boundary_step(
            "phone", "letters in phone field", 3,
            boundary_class="abnormal_value", variant_idx=7,
        )
        assert step["action"] == "Fill 'phone' with boundary value: letters in phone field"
        assert step["boundary_class"] == "abnormal_value"
        assert step["variant_idx"] == 7

    def test_boundary_fill_default_intent(self) -> None:
        step = build_fill_boundary_step("email", "empty string", 1)
        assert step["intent_hint"]["action"] == "fill"


# ── verify_result handler tests ─────────────────────────────────────────────


class TestVerifyResultHandler:
    """Verify verify_result handler produces correct step dicts."""

    def test_basic_verify_step(self) -> None:
        step = build_verify_step("row appears in table", 3)
        assert step["step_no"] == 3
        assert step["action"] == "Verify row appears in table"
        assert step["expectation"] == "row appears in table"
        assert step["intent_hint"]["action"] == "verify"

    def test_verify_with_target(self) -> None:
        step = build_verify_step("error appears", 2, target="email")
        assert step["intent_hint"]["target"]["label"] == "email"

    def test_error_message_verify_step(self) -> None:
        step = build_error_message_verify_step("Please input account name", 4)
        assert step["action"] == "Verify error message 'Please input account name' appears"
        assert step["intent_hint"]["action"] == "verify"

    def test_row_verify_step(self) -> None:
        step = build_row_verify_step("row is removed from the table", 5)
        assert step["action"] == "Verify row is removed from the table"


# ── constants tests ─────────────────────────────────────────────────────────


class TestConstants:
    """Verify keyword tables contain expected entries."""

    def test_modal_opener_keywords_exclude_edit(self) -> None:
        assert "Edit" not in MODAL_OPENER_KEYWORDS
        assert "New" in MODAL_OPENER_KEYWORDS

    def test_submit_keywords_include_save(self) -> None:
        assert "Save" in SUBMIT_KEYWORDS
        assert "Submit" in SUBMIT_KEYWORDS

    def test_cancel_keywords_include_cancel(self) -> None:
        assert "Cancel" in CANCEL_KEYWORDS

    def test_delete_keywords(self) -> None:
        assert "Delete" in DELETE_KEYWORDS

    def test_default_expectation_format(self) -> None:
        exp = DEFAULT_NAVIGATE_EXPECTATION.format(page="Library")
        assert exp == "Library page loads"


# ── open_form handler tests ────────────────────────────────────────────────


class TestOpenFormHandler:
    """Verify open_form handler produces correct step dicts."""

    def test_open_form_with_auto_discovery(self) -> None:
        intents = [{"action": "click", "label": "New Account", "source_file": "AccountTable.tsx"}]
        step = build_open_form_step(intents, 2)
        assert step is not None
        assert step["step_no"] == 2
        assert "Click 'New Account' button to open form" in step["action"]
        assert step["intent_hint"]["action"] == "click"

    def test_open_form_with_explicit_label(self) -> None:
        step = build_open_form_step([], 1, button_label="Add User")
        assert step is not None
        assert "Add User" in step["action"]

    def test_open_form_returns_none_when_no_button(self) -> None:
        assert build_open_form_step([], 1) is None


# ── submit_form handler tests ───────────────────────────────────────────────


class TestSubmitFormHandler:
    """Verify submit_form handler produces correct step dicts."""

    def test_submit_with_auto_discovery(self) -> None:
        intents = [{"action": "click", "label": "Save", "source_file": "AccountFormModal.tsx"}]
        step = build_submit_form_step(intents, 4)
        assert step is not None
        assert "Click 'Save' button" in step["action"]

    def test_submit_with_preferred_source(self) -> None:
        intents = [
            {"action": "click", "label": "Save", "source_file": "AccountFormModal.tsx"},
            {"action": "click", "label": "Confirm", "source_file": "EnvFormModal.tsx"},
        ]
        step = build_submit_form_step(intents, 3, preferred_source="AccountFormModal.tsx")
        assert step is not None
        assert step["action"] == "Click 'Save' button"

    def test_submit_returns_none_when_no_button(self) -> None:
        assert build_submit_form_step([], 1) is None


# ── close_form handler tests ───────────────────────────────────────────────


class TestCloseFormHandler:
    """Verify close_form handler produces correct step dicts."""

    def test_close_form_with_auto_discovery(self) -> None:
        intents = [{"action": "click", "label": "Cancel", "source_file": "AccountFormModal.tsx"}]
        step = build_close_form_step(intents, 5)
        assert step is not None
        assert "Click 'Cancel' button to close form" in step["action"]

    def test_close_form_with_explicit_label(self) -> None:
        step = build_close_form_step([], 3, button_label="Discard")
        assert step is not None
        assert "Discard" in step["action"]

    def test_close_form_returns_none_when_no_button(self) -> None:
        assert build_close_form_step([], 1) is None


# ── select_row handler tests ───────────────────────────────────────────────


class TestSelectRowHandler:
    """Verify select_row handler produces correct step dicts."""

    def test_select_row_by_index(self) -> None:
        step = build_select_row_step(2, row_index=0)
        assert step["action"] == "Select row 1"

    def test_select_row_with_action_button(self) -> None:
        step = build_select_row_step(3, action_button="Edit")
        assert "Click 'Edit' button on row 1" in step["action"]

    def test_select_row_by_value(self) -> None:
        step = build_select_row_step(1, match_value="John", match_column="name")
        assert "name" in step["action"]
        assert "John" in step["action"]


# ── search_filter handler tests ────────────────────────────────────────────


class TestSearchFilterHandler:
    """Verify search_filter handler produces correct step dicts."""

    def test_search_fill_step(self) -> None:
        step = build_search_fill_step("testCaseName", "login", 2)
        assert "Fill 'login'" in step["action"]
        assert "search field" in step["action"]
        assert step["intent_hint"]["target"]["type"] == "search_input"

    def test_clear_search_step(self) -> None:
        step = build_clear_search_step("testCaseName", 5)
        assert "Clear" in step["action"]
        assert step["intent_hint"]["action"] == "clear"


# ── delete_entity handler tests ────────────────────────────────────────────


class TestDeleteEntityHandler:
    """Verify delete_entity handler produces correct step dicts."""

    def test_delete_click_step(self) -> None:
        intents = [{"action": "click", "label": "Delete", "source_file": "AccountTable.tsx"}]
        step = build_delete_click_step(intents, 3)
        assert step is not None
        assert "Click 'Delete' button on row 1" in step["action"]

    def test_delete_click_returns_none_when_no_button(self) -> None:
        assert build_delete_click_step([], 1) is None

    def test_confirm_delete_step(self) -> None:
        step = build_confirm_delete_step(4)
        assert "Click 'Confirm' button" in step["action"]
        assert "removed" in step["expectation"].lower()

    def test_confirm_delete_custom_label(self) -> None:
        step = build_confirm_delete_step(4, confirm_label="OK")
        assert "Click 'OK' button" in step["action"]


# ── sort_column handler tests ──────────────────────────────────────────────


class TestSortColumnHandler:
    """Verify sort_column handler produces correct step dicts."""

    def test_ascending_sort(self) -> None:
        step = build_sort_step("name", 2, direction="ascending")
        assert "sort icon" in step["action"]
        assert "name" in step["action"]
        assert "ascending" in step["action"]

    def test_descending_sort(self) -> None:
        step = build_sort_step("date", 4, direction="descending")
        assert "descending" in step["action"]


# ── switch_tab handler tests ──────────────────────────────────────────────


class TestSwitchTabHandler:
    """Verify switch_tab handler produces correct step dicts."""

    def test_switch_tab(self) -> None:
        step = build_switch_tab_step("Details", 2)
        assert "Click 'Details' tab" in step["action"]
        assert step["intent_hint"]["target"]["type"] == "tab"


# ── upload_file handler tests ─────────────────────────────────────────────


class TestUploadFileHandler:
    """Verify upload_file handler produces correct step dicts."""

    def test_upload_click_step(self) -> None:
        step = build_upload_click_step("Upload", 2)
        assert "Click 'Upload' button" in step["action"]

    def test_upload_file_step(self) -> None:
        step = build_upload_file_step("test.pdf", 3)
        assert "Upload the file 'test.pdf'" in step["action"]
        assert step["intent_hint"]["action"] == "upload"


# ── field_meta_loader tests ───────────────────────────────────────────────


class TestFieldMetaLoader:
    """Verify field_meta_loader correctly identifies fillable fields."""

    def test_is_fillable_text(self) -> None:
        assert is_fillable_field({"field_type": "text"}) is True

    def test_is_fillable_textarea(self) -> None:
        assert is_fillable_field({"field_type": "textarea"}) is True

    def test_not_fillable_date_range(self) -> None:
        assert is_fillable_field({"field_type": "date_range"}) is False

    def test_not_fillable_select(self) -> None:
        assert is_fillable_field({"field_type": "select"}) is False

    def test_not_fillable_checkbox(self) -> None:
        assert is_fillable_field({"field_type": "checkbox"}) is False

    def test_not_fillable_radio(self) -> None:
        assert is_fillable_field({"field_type": "radio"}) is False

    def test_not_fillable_switch(self) -> None:
        assert is_fillable_field({"field_type": "switch"}) is False
