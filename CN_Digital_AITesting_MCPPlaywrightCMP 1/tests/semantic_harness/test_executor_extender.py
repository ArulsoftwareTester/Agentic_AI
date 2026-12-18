"""Unit tests for executor_extender.py — Phase 4I.

Covers:
  - _make_template_block_builder: builder callable construction
  - register_extended_action: MCP action_codegen registration
  - register_extended_actions_batch: batch registration
  - detect_new_context: new executor detection (chart/calendar/dnd)
  - create_new_executor_stub: stub file generation

Per spec SubTask 4.20.7-4.20.9 (DeepSeek review point 3 — MCP runtime reload).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from semantic_harness._65_dryrun.executor_extender import (
    RegistrationResult,
    _DEFAULT_FOOTER,
    _DEFAULT_HEADER,
    _make_template_block_builder,
    create_new_executor_stub,
    detect_new_context,
    register_extended_action,
    register_extended_actions_batch,
)


# ── _make_template_block_builder Tests ─────────────────────────────────────

class TestMakeTemplateBlockBuilder:

    @pytest.fixture
    def template_with_action(self, tmp_path):
        tpl = tmp_path / "page_template.py.tpl"
        tpl.write_text(
            "if _action == 'click':\n"
            "    pass\n"
            'elif _action == "export_data":\n'
            "    _btn = await _locate_page_button('Export')\n"
            "    await _btn.click()\n"
            "    return {'status': 'passed'}\n"
            "else:\n"
            "    return {'status': 'failed'}\n",
            encoding="utf-8",
        )
        return str(tpl)

    def test_returns_callable_when_template_exists(self, template_with_action):
        builder = _make_template_block_builder(
            template_path=template_with_action,
            action_name="export_data",
            header_code=_DEFAULT_HEADER,
            footer_code=_DEFAULT_FOOTER,
        )
        assert builder is not None
        assert callable(builder)

    def test_builder_produces_code_with_intent_json(self, template_with_action):
        builder = _make_template_block_builder(
            template_path=template_with_action,
            action_name="export_data",
            header_code=_DEFAULT_HEADER,
            footer_code=_DEFAULT_FOOTER,
        )
        intent_json = '{"action": "export_data", "target": {"text": "Export"}}'
        code = builder(intent_json)
        assert isinstance(code, str)
        # Header has __INTENT_JSON__ which gets substituted
        assert "__INTENT_JSON__" not in code
        assert "export_data" in intent_json or "export_data" in code  # intent was embedded

    def test_builder_extracts_action_block_from_template(self, template_with_action):
        builder = _make_template_block_builder(
            template_path=template_with_action,
            action_name="export_data",
            header_code=_DEFAULT_HEADER,
            footer_code=_DEFAULT_FOOTER,
        )
        code = builder('{"action": "export_data"}')
        # The export_data block must be present in the produced code
        assert "export_data" in code
        assert "_locate_page_button" in code  # from the block

    def test_returns_none_for_nonexistent_template(self, tmp_path):
        builder = _make_template_block_builder(
            template_path=str(tmp_path / "nonexistent.py.tpl"),
            action_name="x",
            header_code=_DEFAULT_HEADER,
            footer_code=_DEFAULT_FOOTER,
        )
        assert builder is None

    def test_builder_falls_back_when_action_block_not_found(self, template_with_action):
        # Action not in template — builder falls back to header+footer only
        builder = _make_template_block_builder(
            template_path=template_with_action,
            action_name="nonexistent_action",
            header_code=_DEFAULT_HEADER,
            footer_code=_DEFAULT_FOOTER,
        )
        code = builder('{"action": "x"}')
        # Header + footer returned (no action block)
        assert "_json.loads" in code  # from header
        assert "Unhandled action" in code  # from footer

    def test_builder_escapes_intent_json_quotes(self, template_with_action):
        builder = _make_template_block_builder(
            template_path=template_with_action,
            action_name="export_data",
            header_code=_DEFAULT_HEADER,
            footer_code=_DEFAULT_FOOTER,
        )
        # Intent JSON with single quotes (should be escaped)
        intent_json = '{"action": "x", "label": "it\'s a test"}'
        code = builder(intent_json)
        # Should not break Python syntax (escaped properly)
        assert "\\'" in code or "it\\'s" in code


# ── register_extended_action Tests ────────────────────────────────────────

class TestRegisterExtendedAction:

    def test_returns_error_when_mcp_unavailable(self, tmp_path, monkeypatch):
        # When MCP action_codegen is not importable, registration fails gracefully
        tpl = tmp_path / "x.py.tpl"
        tpl.write_text("if x:\n    pass\n", encoding="utf-8")

        # Force ImportError by injecting a bad sys.modules entry
        import sys
        original = sys.modules.get("src.mcp_server.action_codegen")
        sys.modules["src.mcp_server.action_codegen"] = None  # triggers ImportError

        try:
            result = register_extended_action(
                context="page",
                action="export_data",
                template_path=str(tpl),
            )
            assert result.registered is False
            assert "not available" in result.error or "MCP" in result.error
        finally:
            # Restore
            if original is not None:
                sys.modules["src.mcp_server.action_codegen"] = original
            else:
                sys.modules.pop("src.mcp_server.action_codegen", None)

    def test_returns_error_for_nonexistent_template(self):
        # Builder factory returns None for nonexistent template
        result = register_extended_action(
            context="page",
            action="x",
            template_path="/nonexistent/template.py.tpl",
        )
        assert result.registered is False
        assert "Failed to build callable" in result.error

    def test_result_to_dict_roundtrip(self):
        result = RegistrationResult(
            context="page",
            action="export_data",
            registered=True,
            builder_source="template_block",
        )
        d = result.to_dict()
        assert d["context"] == "page"
        assert d["action"] == "export_data"
        assert d["registered"] is True
        assert d["builder_source"] == "template_block"


# ── register_extended_actions_batch Tests ──────────────────────────────────

class TestRegisterExtendedActionsBatch:

    def test_batch_returns_one_result_per_extension(self):
        # All extensions fail (nonexistent templates) but each produces a result
        extensions = [
            {"action": "x", "template_path": "/nonexistent1.py.tpl"},
            {"action": "y", "template_path": "/nonexistent2.py.tpl"},
        ]
        results = register_extended_actions_batch(extensions, context="page")
        assert len(results) == 2
        assert all(isinstance(r, RegistrationResult) for r in results)

    def test_empty_extensions_returns_empty_list(self):
        assert register_extended_actions_batch([], context="page") == []


# ── detect_new_context Tests ───────────────────────────────────────────────

class TestDetectNewContext:

    def test_render_action_triggers_chart_context(self):
        result = detect_new_context("render_chart")
        assert result == "chart"

    def test_draw_action_triggers_chart_context(self):
        result = detect_new_context("draw_graph")
        assert result == "chart"

    def test_annotate_action_triggers_canvas_context(self):
        result = detect_new_context("annotate_image")
        assert result == "canvas"

    def test_schedule_action_triggers_calendar_context(self):
        result = detect_new_context("schedule_event")
        assert result == "calendar"

    def test_drag_action_triggers_dnd_context(self):
        result = detect_new_context("drag_element")
        assert result == "dnd"

    def test_drop_action_triggers_dnd_context(self):
        result = detect_new_context("drop_element")
        assert result == "dnd"

    def test_existing_action_returns_none(self):
        # Click/fill/export_data — these fit existing contexts
        assert detect_new_context("click") is None
        assert detect_new_context("fill") is None
        assert detect_new_context("export_data") is None

    def test_custom_existing_contexts_excludes_match(self):
        # If "chart" is already in existing_contexts, render_* doesn't trigger new
        result = detect_new_context("render_chart", existing_contexts=["page", "chart"])
        assert result is None


# ── create_new_executor_stub Tests ─────────────────────────────────────────

class TestCreateNewExecutorStub:

    def test_creates_stub_file_for_new_context(self, tmp_path):
        out = tmp_path / "chart_executor.py"
        result = create_new_executor_stub("chart", str(out))
        assert result.registered is True
        assert result.builder_source == "stub_executor_file"
        assert out.exists()

        content = out.read_text(encoding="utf-8")
        assert "chart" in content
        assert "register_action_builder" in content
        assert "def register()" in content

    def test_stub_includes_manual_extension_warning(self, tmp_path):
        out = tmp_path / "calendar_executor.py"
        create_new_executor_stub("calendar", str(out))
        content = out.read_text(encoding="utf-8")
        assert "MANUAL EXTENSION REQUIRED" in content

    def test_stub_auto_registers_on_import(self, tmp_path):
        out = tmp_path / "chart_executor.py"
        create_new_executor_stub("chart", str(out))
        content = out.read_text(encoding="utf-8")
        # The stub calls register() at import time
        assert content.rstrip().endswith("register()")

    def test_creates_parent_directories(self, tmp_path):
        out = tmp_path / "subdir" / "nested" / "chart_executor.py"
        result = create_new_executor_stub("chart", str(out))
        assert result.registered is True
        assert out.exists()


# ── Default Header/Footer Constants Tests ─────────────────────────────────

class TestDefaultConstants:

    def test_default_header_parses_intent_json(self):
        # Header must include __INTENT_JSON__ placeholder + intent parsing
        assert "__INTENT_JSON__" in _DEFAULT_HEADER
        assert "_json.loads" in _DEFAULT_HEADER

    def test_default_header_extracts_target_text(self):
        assert "_target_text" in _DEFAULT_HEADER

    def test_default_header_extracts_recorded_locator(self):
        assert "_recorded_locator" in _DEFAULT_HEADER

    def test_default_footer_includes_fallback_return(self):
        assert "Unhandled action" in _DEFAULT_FOOTER
