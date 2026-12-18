"""Unit tests for template_auto_extender.py — Phase 4H.

Covers:
  - Pattern library coverage (10 patterns)
  - find_handler_for_action: handler lookup by name + body
  - generate_action_block: block generation + syntax validation
  - insert_block_into_template: file insertion before else: branch
  - auto_extend_for_gap: closed-loop generation + insertion
  - Deduplication (skip if action already in template)
  - Unrecognized handler pattern → matched_pattern=False

Per spec SubTask 4.12.1-4.12.5.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from semantic_harness._65_dryrun.template_auto_extender import (
    ExtensionResult,
    _ELSE_FALLBACK_RE,
    _PATTERN_LIBRARY,
    auto_extend_for_gap,
    find_handler_for_action,
    generate_action_block,
    insert_block_into_template,
    list_supported_patterns,
)


# ── Pattern Library Tests ──────────────────────────────────────────────────

class TestPatternLibrary:

    def test_library_has_10_patterns(self):
        # Per spec SubTask 4.11.3: 10 pattern mappings
        assert len(_PATTERN_LIBRARY) == 10

    def test_library_includes_export_data_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "export_data" in actions

    def test_library_includes_open_modal_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "open_modal" in actions

    def test_library_includes_close_modal_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "close_modal" in actions

    def test_library_includes_submit_form_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "submit_form" in actions

    def test_library_includes_delete_row_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "delete_row" in actions

    def test_library_includes_switch_tab_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "switch_tab" in actions

    def test_library_includes_download_file_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "download_file" in actions

    def test_library_includes_navigate_to_url_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "navigate_to_url" in actions

    def test_library_includes_copy_to_clipboard_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "copy_to_clipboard" in actions

    def test_library_includes_verify_success_toast_pattern(self):
        actions = [e[0] for e in _PATTERN_LIBRARY]
        assert "verify_success_toast" in actions

    def test_list_supported_patterns_returns_metadata(self):
        patterns = list_supported_patterns()
        assert len(patterns) == 10
        for p in patterns:
            assert "action_name" in p
            assert "handler_name_pattern" in p
            assert "body_pattern" in p


# ── find_handler_for_action Tests ──────────────────────────────────────────

class TestFindHandlerForAction:

    def test_finds_handler_by_name_match(self):
        handlers = [
            {"handler_name": "handleExport", "body": ""},
            {"handler_name": "handleSave", "body": ""},
        ]
        result = find_handler_for_action("export_data", handlers)
        assert result is not None
        assert result["handler_name"] == "handleExport"

    def test_finds_handler_by_body_match(self):
        handlers = [
            {"handler_name": "unknown", "body": "exportData(); something();"},
        ]
        result = find_handler_for_action("export_data", handlers)
        assert result is not None
        assert result["handler_name"] == "unknown"

    def test_prefers_handler_matching_both_name_and_body(self):
        handlers = [
            {"handler_name": "handleExport", "body": ""},  # name only
            {"handler_name": "handleExportData", "body": "exportExcel();"},  # both
        ]
        result = find_handler_for_action("export_data", handlers)
        assert result["handler_name"] == "handleExportData"

    def test_returns_none_for_action_not_in_library(self):
        handlers = [{"handler_name": "h", "body": "x"}]
        result = find_handler_for_action("nonexistent_action", handlers)
        assert result is None

    def test_returns_none_when_no_handler_matches(self):
        handlers = [{"handler_name": "handleClick", "body": "click()"}]
        result = find_handler_for_action("export_data", handlers)
        assert result is None


# ── generate_action_block Tests ────────────────────────────────────────────

class TestGenerateActionBlock:

    def test_generates_export_data_block(self):
        # SubTask 4.12.1 (analog: exportData handler → export_data block)
        handlers = [{"handler_name": "handleExport", "body": "exportData();"}]
        result = generate_action_block("export_data", handlers)
        assert result.matched_pattern is True
        assert result.block_generated is True
        assert result.syntax_ok is True
        assert "export_data" in result.block_code
        assert "expect_download" in result.block_code

    def test_generates_open_modal_block(self):
        # SubTask 4.12.2
        handlers = [{"handler_name": "handleAdd", "body": "setShowModal(true);"}]
        result = generate_action_block("open_modal", handlers)
        assert result.block_generated is True
        assert "open_modal" in result.block_code
        assert "modal_opened" in result.block_code or "Modal did not open" in result.block_code

    def test_generated_block_is_valid_python(self):
        # SubTask 4.12.3
        handlers = [{"handler_name": "handleSave", "body": "form.submit();"}]
        result = generate_action_block("submit_form", handlers)
        assert result.syntax_ok is True
        # Verify by parsing the test wrapper (block alone isn't valid Python
        # because elif needs preceding if, but the wrapper makes it valid).
        # The block must be indented to match the function body.
        import textwrap
        test_code = (
            "async def _test_func():\n"
            "    if _action == '_test':\n"
            "        pass\n"
            + textwrap.indent(result.block_code, "    ")
        )
        ast.parse(test_code)  # should not raise

    def test_generated_block_calls_existing_helpers(self):
        # SubTask 4.12.4 — block should reuse shared helpers, not define new ones
        handlers = [{"handler_name": "handleExport", "body": "exportData();"}]
        result = generate_action_block("export_data", handlers)
        # Should reference _locate_page_button, _click_with_spa_wait, etc.
        assert "_locate_page_button" in result.block_code or "_locate_by_recorded_locator" in result.block_code
        # Should NOT define new helper functions
        assert "def _locate_" not in result.block_code
        assert "def _click_with" not in result.block_code

    def test_unrecognized_pattern_returns_not_matched(self):
        # SubTask 4.12.5
        handlers = [{"handler_name": "h", "body": "x"}]
        result = generate_action_block("totally_unknown_action", handlers)
        assert result.matched_pattern is False
        assert result.block_generated is False
        assert "not in pattern library" in result.error

    def test_no_matching_handler_falls_back_to_shared_helper(self):
        # export_data is in SHARED_HELPER_ACTIONS (spec §6): when no source
        # handler matches, it falls back to shared_ui_helpers.py.tpl instead
        # of logging "no handler matched".
        handlers = [{"handler_name": "handleClick", "body": "click()"}]
        result = generate_action_block("export_data", handlers)
        assert result.matched_pattern is True
        assert result.block_generated is False
        assert result.handler_type == "shared_helper"
        assert result.template_reference == "shared_ui_helpers.py.tpl"
        assert "No source handler matched" not in result.error

    def test_handler_name_recorded_in_result(self):
        handlers = [{"handler_name": "handleExport", "body": "exportData();"}]
        result = generate_action_block("export_data", handlers)
        assert result.handler_name == "handleExport"


# ── insert_block_into_template Tests ───────────────────────────────────────

class TestInsertBlockIntoTemplate:

    @pytest.fixture
    def template_file(self, tmp_path):
        """A minimal page_template.py.tpl with an else: branch."""
        tpl = tmp_path / "page_template.py.tpl"
        tpl.write_text(
            "if _action == 'click':\n"
            "    pass\n"
            "elif _action == 'fill':\n"
            "    pass\n"
            "else:\n"
            "    return {'status': 'failed'}\n",
            encoding="utf-8",
        )
        return str(tpl)

    def test_inserts_block_before_else_branch(self, template_file):
        block = (
            'elif _action == "export_data":\n'
            '    _btn = await _locate_page_button("Export")\n'
            '    await _btn.click()\n'
        )
        result = insert_block_into_template(block, template_file, "export_data")
        assert result.inserted is True
        assert result.syntax_ok is True

        content = Path(template_file).read_text(encoding="utf-8")
        # Block inserted BEFORE else:
        else_pos = content.index("else:")
        block_pos = content.index('elif _action == "export_data"')
        assert block_pos < else_pos

    def test_dedup_skips_if_action_already_present(self, template_file):
        # First insert
        block = (
            'elif _action == "export_data":\n'
            '    pass\n'
        )
        insert_block_into_template(block, template_file, "export_data")
        # Second insert attempt — should skip
        result2 = insert_block_into_template(block, template_file, "export_data")
        assert result2.inserted is False
        assert "already in template" in result2.error

    def test_nonexistent_template_returns_error(self):
        result = insert_block_into_template(
            "elif _action == 'x':\n    pass\n",
            "/nonexistent/path/template.py.tpl",
            "x",
        )
        assert result.inserted is False
        assert "not found" in result.error.lower()

    def test_template_without_else_returns_error(self, tmp_path):
        tpl = tmp_path / "no_else.py.tpl"
        tpl.write_text("if _action == 'click':\n    pass\n", encoding="utf-8")
        result = insert_block_into_template(
            "elif _action == 'x':\n    pass\n",
            str(tpl),
            "x",
        )
        assert result.inserted is False
        assert "else:" in result.error

    def test_else_fallback_regex_matches_top_level_else(self):
        content = (
            "if x:\n"
            "    pass\n"
            "else:\n"
            "    return\n"
        )
        match = _ELSE_FALLBACK_RE.search(content)
        assert match is not None


# ── auto_extend_for_gap Tests ──────────────────────────────────────────────

class TestAutoExtendForGap:

    def test_closed_loop_generation_and_insertion(self, tmp_path):
        # Create a template file
        tpl = tmp_path / "page_template.py.tpl"
        tpl.write_text(
            "if _action == 'click':\n"
            "    pass\n"
            "else:\n"
            "    return {}\n",
            encoding="utf-8",
        )
        handlers = [{"handler_name": "handleExport", "body": "exportData();"}]

        result = auto_extend_for_gap("export_data", handlers, str(tpl))
        assert result.matched_pattern is True
        assert result.block_generated is True
        assert result.inserted is True

        # Verify template file actually modified
        content = tpl.read_text(encoding="utf-8")
        assert 'elif _action == "export_data"' in content

    def test_returns_unmatched_when_pattern_not_in_library(self, tmp_path):
        tpl = tmp_path / "x.py.tpl"
        tpl.write_text("if x:\n    pass\nelse:\n    pass\n", encoding="utf-8")
        result = auto_extend_for_gap("nonexistent_action", [], str(tpl))
        assert result.matched_pattern is False
        assert result.inserted is False

    def test_export_data_uses_shared_helper_when_no_handler_matches(self, tmp_path):
        # export_data falls back to shared helper (spec §6) — no insertion,
        # no "no handler matched" warning.
        tpl = tmp_path / "x.py.tpl"
        tpl.write_text("if x:\n    pass\nelse:\n    pass\n", encoding="utf-8")
        handlers = [{"handler_name": "h", "body": "x"}]
        result = auto_extend_for_gap("export_data", handlers, str(tpl))
        assert result.matched_pattern is True  # matched to shared helper
        assert result.inserted is False  # no project-level insertion needed
        assert result.handler_type == "shared_helper"


# ── ExtensionResult Data Model Tests ───────────────────────────────────────

class TestExtensionResultDataModel:

    def test_to_dict_truncates_long_block_code(self):
        result = ExtensionResult(
            action_name="x",
            block_code="A" * 600,  # > 500 chars
        )
        d = result.to_dict()
        assert d["block_code"].endswith("...")
        assert len(d["block_code"]) <= 503  # 500 + "..."

    def test_to_dict_preserves_short_block_code(self):
        result = ExtensionResult(action_name="x", block_code="short code")
        d = result.to_dict()
        assert d["block_code"] == "short code"
        assert "..." not in d["block_code"]

    def test_default_values(self):
        result = ExtensionResult(action_name="x")
        assert result.matched_pattern is False
        assert result.block_generated is False
        assert result.inserted is False
        assert result.syntax_ok is False
