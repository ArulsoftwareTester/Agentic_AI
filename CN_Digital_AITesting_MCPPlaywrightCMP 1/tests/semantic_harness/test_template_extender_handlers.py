"""Tests for template_auto_extender shared-helper handler registry.

Per spec §6 (P3): 10 common actions (navigate_to_url, open_modal,
close_modal, submit_form, download_file, verify_success_toast,
copy_to_clipboard, switch_tab, delete_row, export_data) use
shared_ui_helpers.py.tpl and do NOT need project-level template extensions.

When no source handler matches in handler_logic_entries, these actions
fall back to the shared helper registry instead of logging the
"no handler matched" warning.

Test coverage:
  - All 10 actions are registered in HANDLERS
  - "no handler matched" warning is NOT logged for these 10 actions
  - Handlers return shared_helper type
  - Source handler match still takes priority when available
"""
from __future__ import annotations

import logging

import pytest

from semantic_harness._65_dryrun.template_auto_extender import (
    HANDLERS,
    SHARED_HELPER_ACTIONS,
    ExtensionResult,
    auto_extend_for_gap,
    generate_action_block,
    get_handler,
    handle_shared_helper,
)


# The 10 actions that should use shared helpers (per spec §6)
EXPECTED_SHARED_ACTIONS = {
    "navigate_to_url",
    "open_modal",
    "close_modal",
    "submit_form",
    "download_file",
    "verify_success_toast",
    "copy_to_clipboard",
    "switch_tab",
    "delete_row",
    "export_data",
}

_LOGGER_NAME = "semantic_harness._65_dryrun.template_auto_extender"


# ── Handler Registry Tests ─────────────────────────────────────────────────


class TestHandlerRegistry:
    """Verify all 10 actions are registered in HANDLERS."""

    def test_all_10_actions_have_handlers(self):
        for action in EXPECTED_SHARED_ACTIONS:
            assert action in HANDLERS, f"Action '{action}' not registered in HANDLERS"

    def test_handler_count_is_10(self):
        assert len(HANDLERS) == 10

    def test_shared_helper_actions_set_matches_expected(self):
        assert SHARED_HELPER_ACTIONS == EXPECTED_SHARED_ACTIONS

    def test_get_handler_returns_callable_for_registered_actions(self):
        for action in EXPECTED_SHARED_ACTIONS:
            handler = get_handler(action)
            assert handler is not None, f"get_handler returned None for '{action}'"
            assert callable(handler), f"Handler for '{action}' is not callable"

    def test_get_handler_returns_none_for_unregistered_action(self):
        assert get_handler("totally_unknown_action") is None
        assert get_handler("click") is None
        assert get_handler("fill") is None

    def test_all_handlers_point_to_handle_shared_helper(self):
        for action in EXPECTED_SHARED_ACTIONS:
            assert HANDLERS[action] is handle_shared_helper, (
                f"Handler for '{action}' is not handle_shared_helper"
            )


# ── handle_shared_helper Function Tests ─────────────────────────────────────


class TestHandleSharedHelper:
    """Verify handle_shared_helper returns shared_helper metadata."""

    def test_returns_shared_helper_dict_for_registered_action(self):
        element = {"element_id": "elem_123", "label": "Export"}
        result = handle_shared_helper("export_data", element, "oneforma")
        assert result is not None
        assert result["action"] == "export_data"
        assert result["handler_type"] == "shared_helper"
        assert result["template_reference"] == "shared_ui_helpers.py.tpl"
        assert result["extension"] is None
        assert result["element_id"] == "elem_123"

    def test_returns_none_for_unregistered_action(self):
        result = handle_shared_helper("totally_unknown_action", {}, "oneforma")
        assert result is None

    def test_handles_empty_element_dict(self):
        result = handle_shared_helper("open_modal", {}, "flow")
        assert result is not None
        assert result["element_id"] == ""
        assert result["handler_type"] == "shared_helper"

    def test_handles_none_element(self):
        result = handle_shared_helper("close_modal", None, "ups")
        assert result is not None
        assert result["element_id"] == ""

    def test_all_10_actions_return_shared_helper_type(self):
        for action in EXPECTED_SHARED_ACTIONS:
            result = handle_shared_helper(action, {}, "testing_coworker")
            assert result is not None, f"handle_shared_helper returned None for '{action}'"
            assert result["handler_type"] == "shared_helper"
            assert result["template_reference"] == "shared_ui_helpers.py.tpl"
            assert result["extension"] is None

    def test_element_id_propagated_to_result(self):
        result = handle_shared_helper(
            "delete_row",
            {"element_id": "row_42"},
            "centrifuge_pricing",
        )
        assert result["element_id"] == "row_42"

    def test_project_name_does_not_affect_result(self):
        # handle_shared_helper is generic across projects — same output regardless
        r1 = handle_shared_helper("switch_tab", {}, "oneforma")
        r2 = handle_shared_helper("switch_tab", {}, "flow")
        assert r1 == r2


# ── "no handler matched" Warning Suppression Tests ──────────────────────────


class TestNoHandlerMatchedWarningSuppressed:
    """Verify the 'no handler matched' warning is NOT logged for the 10 actions.

    These actions should fall back to the shared helper registry instead of
    logging the warning that was previously emitted.
    """

    @pytest.mark.parametrize("action", sorted(EXPECTED_SHARED_ACTIONS))
    def test_no_warning_logged_for_action(self, action, caplog):
        # Provide handlers that DON'T match the action's pattern — this would
        # previously trigger "no handler matched" for this action.
        non_matching_handlers = [{"handler_name": "handleClick", "body": "click()"}]
        with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
            result = generate_action_block(action, non_matching_handlers)
        # Must NOT log "no handler matched" for these 10 actions
        assert not any(
            "no handler matched" in record.message.lower()
            for record in caplog.records
        ), f"'no handler matched' warning logged for action '{action}'"
        # Must fall back to shared helper
        assert result.matched_pattern is True
        assert result.handler_type == "shared_helper"
        assert result.template_reference == "shared_ui_helpers.py.tpl"

    def test_no_warning_logged_with_empty_handler_list(self, caplog):
        # Edge case: no handlers at all — still no warning for these 10 actions
        with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
            for action in EXPECTED_SHARED_ACTIONS:
                result = generate_action_block(action, [])
                assert result.handler_type == "shared_helper"
        assert not any(
            "no handler matched" in record.message.lower()
            for record in caplog.records
        )

    def test_warning_still_logged_for_truly_unknown_action(self, caplog):
        # Sanity check: actions NOT in pattern library AND NOT in HANDLERS
        # should still log "not in pattern library" (the warning path is intact
        # for genuinely unknown actions).
        with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
            result = generate_action_block("totally_unknown_action", [])
        assert result.matched_pattern is False
        assert any(
            "not in pattern library" in record.message.lower()
            for record in caplog.records
        )

    def test_no_handler_matched_warning_only_for_unregistered_pattern_actions(self, caplog):
        # The "no handler matched" warning should only appear for actions that
        # ARE in the pattern library but are NOT in HANDLERS. Since all 10
        # pattern-library actions are also in HANDLERS, this warning should
        # never appear for any pattern-library action.
        for action in EXPECTED_SHARED_ACTIONS:
            with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
                generate_action_block(action, [])
        assert not any(
            "no handler matched" in record.message.lower()
            for record in caplog.records
        )


# ── generate_action_block Shared-Helper Integration Tests ───────────────────


class TestGenerateActionBlockSharedHelper:
    """Verify generate_action_block returns shared_helper metadata."""

    @pytest.mark.parametrize("action", sorted(EXPECTED_SHARED_ACTIONS))
    def test_action_with_no_source_handler_uses_shared_helper(self, action):
        result = generate_action_block(action, [])
        assert result.matched_pattern is True
        assert result.block_generated is False
        assert result.handler_type == "shared_helper"
        assert result.template_reference == "shared_ui_helpers.py.tpl"
        assert "No source handler matched" not in result.error
        assert result.error == ""

    def test_source_handler_match_takes_priority_over_shared_helper(self):
        """When a matching source handler IS found, it takes priority.

        The shared helper is a FALLBACK for when no source handler matches —
        not a replacement for source-handler-based block generation.
        """
        handlers = [{"handler_name": "handleExport", "body": "exportData();"}]
        result = generate_action_block("export_data", handlers)
        # Should generate a block (source handler matched)
        assert result.matched_pattern is True
        assert result.block_generated is True
        assert result.handler_name == "handleExport"
        # Should NOT use shared helper (source handler takes priority)
        assert result.handler_type != "shared_helper"
        assert "expect_download" in result.block_code

    def test_open_modal_source_handler_takes_priority(self):
        handlers = [{"handler_name": "handleAdd", "body": "setShowModal(true);"}]
        result = generate_action_block("open_modal", handlers)
        assert result.block_generated is True
        assert result.handler_type != "shared_helper"

    def test_extension_result_to_dict_includes_shared_helper_fields(self):
        result = generate_action_block("switch_tab", [])
        d = result.to_dict()
        assert d["handler_type"] == "shared_helper"
        assert d["template_reference"] == "shared_ui_helpers.py.tpl"

    def test_shared_helper_result_has_no_block_code(self):
        result = generate_action_block("navigate_to_url", [])
        assert result.block_code == ""
        assert result.syntax_ok is False  # no block to syntax-check

    def test_shared_helper_result_not_inserted_by_auto_extend(self, tmp_path):
        """auto_extend_for_gap should NOT try to insert a block when using shared helper."""
        tpl = tmp_path / "page_template.py.tpl"
        tpl.write_text(
            "if _action == 'click':\n    pass\nelse:\n    return {}\n",
            encoding="utf-8",
        )
        result = auto_extend_for_gap("download_file", [], str(tpl))
        assert result.matched_pattern is True
        assert result.handler_type == "shared_helper"
        assert result.inserted is False  # no project-level insertion
        # Template file should be unchanged
        content = tpl.read_text(encoding="utf-8")
        assert "download_file" not in content


# ── ExtensionResult Default Field Tests ─────────────────────────────────────


class TestExtensionResultSharedHelperFields:
    """Verify ExtensionResult has shared_helper fields with proper defaults."""

    def test_default_handler_type_is_empty(self):
        result = ExtensionResult(action_name="x")
        assert result.handler_type == ""

    def test_default_template_reference_is_empty(self):
        result = ExtensionResult(action_name="x")
        assert result.template_reference == ""

    def test_to_dict_includes_handler_type_and_template_reference(self):
        result = ExtensionResult(action_name="x")
        d = result.to_dict()
        assert "handler_type" in d
        assert "template_reference" in d
        assert d["handler_type"] == ""
        assert d["template_reference"] == ""

    def test_to_dict_preserves_shared_helper_values(self):
        result = ExtensionResult(
            action_name="export_data",
            handler_type="shared_helper",
            template_reference="shared_ui_helpers.py.tpl",
        )
        d = result.to_dict()
        assert d["handler_type"] == "shared_helper"
        assert d["template_reference"] == "shared_ui_helpers.py.tpl"
