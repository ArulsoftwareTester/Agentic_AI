"""Test: all 14 action types are covered by intent_extractor.

Per spec section A "Action Vocabulary" and Acceptance Gate G3:
  - G3: distinct actions in intent_hints — 14/14

The 14 action types (per spec):
  click, fill, verify, navigate, keyboard, wait, select, scroll,
  clear, toggle, upload, hover, drag, submit
"""
from __future__ import annotations

import pytest

from semantic_harness._10_source_probe.intent_extractor import (
    ACTION_VOCABULARY,
    extract_intents,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def probe_all_actions():
    """Probe results with element types that exercise all 14 action types.

    Element type -> primary action mapping:
      form_field (text)  -> fill + clear (secondary)
      form_field (file)   -> upload
      button (submit)     -> submit + hover (secondary)
      button (non-submit) -> click + hover (secondary)
      table_column        -> verify
      tab                 -> click + hover (secondary)
      search_input        -> fill + clear (secondary)
      modal_trigger       -> click + hover (secondary)
      dropdown            -> select
      radio               -> click + hover (secondary)
      checkbox            -> toggle

    Page-level generic intents (one set per page with elements):
      scroll, wait, keyboard, drag

    Route inventory -> navigate

    Total: all 14 actions covered.
    """
    return {
        "label_registry": [
            # form_field (text) -> fill + clear
            {"page_name": "Home", "label": "UserName", "label_type": "form_item",
             "element_type": "form_field", "field_type": "text",
             "container": "UserForm", "container_anchor": "", "source_file": "f.tsx"},
            # form_field (file) -> upload
            {"page_name": "Home", "label": "UploadDoc", "label_type": "form_item",
             "element_type": "form_field", "field_type": "file",
             "container": "UserForm", "container_anchor": "", "source_file": "f.tsx"},
            # button (submit-like) -> submit + hover
            {"page_name": "Home", "label": "Save", "label_type": "button",
             "element_type": "button", "container": "UserForm",
             "container_anchor": "", "source_file": "f.tsx"},
            # button (non-submit) -> click + hover
            {"page_name": "Home", "label": "Cancel", "label_type": "button",
             "element_type": "button", "container": "UserForm",
             "container_anchor": "", "source_file": "f.tsx"},
            # table_column -> verify
            {"page_name": "Home", "label": "Status", "label_type": "table_header",
             "element_type": "table_column", "container": "DataTable",
             "container_anchor": "", "source_file": "f.tsx"},
            # tab -> click + hover
            {"page_name": "Home", "label": "Details", "label_type": "tab",
             "element_type": "tab", "container": "Home",
             "container_anchor": "", "source_file": "f.tsx"},
            # search_input -> fill + clear
            {"page_name": "Home", "label": "Search", "label_type": "form_item",
             "element_type": "search_input", "field_type": "text",
             "container": "Home", "container_anchor": "", "source_file": "f.tsx"},
            # modal_trigger -> click + hover
            {"page_name": "Home", "label": "OpenDialog", "label_type": "button",
             "element_type": "modal_trigger", "container": "Home",
             "container_anchor": "", "source_file": "f.tsx"},
            # dropdown -> select
            {"page_name": "Home", "label": "Priority", "label_type": "form_item",
             "element_type": "dropdown", "field_type": "select",
             "container": "TaskForm", "container_anchor": "", "source_file": "f.tsx"},
            # radio -> click + hover
            {"page_name": "Home", "label": "OptionA", "label_type": "form_item",
             "element_type": "radio", "container": "TaskForm",
             "container_anchor": "", "source_file": "f.tsx"},
            # checkbox -> toggle
            {"page_name": "Home", "label": "Accept", "label_type": "form_item",
             "element_type": "checkbox", "container": "TaskForm",
             "container_anchor": "", "source_file": "f.tsx"},
        ],
        "route_inventory": [
            {"page_name": "Home", "menu_path": "Home", "url": "/home"},
        ],
        "component_tree": [],
        "data_flow_map": [],
    }


# ── Tests ───────────────────────────────────────────────────────────────────

class TestActionVocabularyComplete:
    """Verify all 14 action types are covered (Gate G3)."""

    def test_all_14_actions_present(self, probe_all_actions):
        """All 14 action types must appear in the extracted intents."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for page, intents in result.items():
            for intent in intents:
                all_actions.add(intent["action"])

        missing = set(ACTION_VOCABULARY) - all_actions
        assert not missing, (
            f"Missing {len(missing)} action types: {sorted(missing)}\n"
            f"Found: {sorted(all_actions)}"
        )

    def test_action_vocabulary_has_14_types(self):
        """The ACTION_VOCABULARY constant must have exactly 14 entries."""
        assert len(ACTION_VOCABULARY) == 14
        assert len(set(ACTION_VOCABULARY)) == 14  # no duplicates

    def test_click_action_present(self, probe_all_actions):
        """click action comes from button/tab/modal_trigger/radio elements."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "click" in all_actions

    def test_fill_action_present(self, probe_all_actions):
        """fill action comes from form_field (text) and search_input elements."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "fill" in all_actions

    def test_verify_action_present(self, probe_all_actions):
        """verify action comes from table_column elements."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "verify" in all_actions

    def test_navigate_action_present(self, probe_all_actions):
        """navigate action comes from route_inventory entries."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "navigate" in all_actions

    def test_select_action_present(self, probe_all_actions):
        """select action comes from dropdown elements."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "select" in all_actions

    def test_toggle_action_present(self, probe_all_actions):
        """toggle action comes from checkbox elements."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "toggle" in all_actions

    def test_upload_action_present(self, probe_all_actions):
        """upload action comes from form_field with field_type='file'."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "upload" in all_actions

    def test_submit_action_present(self, probe_all_actions):
        """submit action comes from buttons with submit-like labels."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "submit" in all_actions

    def test_clear_action_present(self, probe_all_actions):
        """clear action is a secondary intent for text form_field elements."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "clear" in all_actions

    def test_hover_action_present(self, probe_all_actions):
        """hover action is a secondary intent for button elements."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "hover" in all_actions

    def test_page_level_actions_present(self, probe_all_actions):
        """scroll, wait, keyboard, drag are page-level generic intents."""
        result = extract_intents(probe_all_actions)
        all_actions = set()
        for intents in result.values():
            for i in intents:
                all_actions.add(i["action"])
        assert "scroll" in all_actions
        assert "wait" in all_actions
        assert "keyboard" in all_actions
        assert "drag" in all_actions

    def test_no_unknown_actions(self, probe_all_actions):
        """All actions in output must be within the 14-action vocabulary."""
        result = extract_intents(probe_all_actions)
        for page, intents in result.items():
            for intent in intents:
                assert intent["action"] in ACTION_VOCABULARY, (
                    f"Unknown action {intent['action']!r} on page {page}"
                )
