"""Unit tests for Selector-First Location (Recorder Selector-First Location spec).

Covers the refactored code:
    - _attach_recorded_locator: attach recorded_locator to semantic_locator
    - _build_intent_hint: build intent hint with recorded_locator + container_anchor
    - _restore_recorded_locator: restore recorded_locator after LLM refinement
    - ExecutorBase.discover_helpers: AST-based helper auto-discovery
    - _validate_generated_script: LLM timeout cap enforcement (5s ceiling)
"""

from __future__ import annotations

import ast
import json
from typing import Any, Dict, Optional

import pytest

from src.playwright_server.recorder.nl_converter import (
    _attach_recorded_locator,
    _build_intent_hint,
)
from src.mcp_server.template_base import ExecutorBase


# ============================================================
# _attach_recorded_locator tests
# ============================================================

class TestAttachRecordedLocator:
    """Test _attach_recorded_locator — attaches recorded_locator to semantic_locator."""

    def test_attaches_recorded_locator_when_present(self):
        """When recorded_locator is a dict, it should be attached to semantic_locator."""
        sl: Dict[str, Any] = {"context": "page"}
        rl = {"css_selector": "button.save", "ordinal_index": 2}
        _attach_recorded_locator(sl, "button.save", rl)
        assert sl["recorded_locator"] == rl

    def test_mirrors_selector_when_css_selector_missing(self):
        """When recorded_locator lacks css_selector but selector exists, mirror it."""
        sl: Dict[str, Any] = {"context": "page"}
        rl = {"ordinal_index": 1, "depth_path": "main>div>button"}
        _attach_recorded_locator(sl, "button#save", rl)
        assert sl["recorded_locator"]["css_selector"] == "button#save"
        assert sl["recorded_locator"]["ordinal_index"] == 1

    def test_does_not_overwrite_existing_css_selector(self):
        """When recorded_locator already has css_selector, don't overwrite with selector."""
        sl: Dict[str, Any] = {"context": "page"}
        rl = {"css_selector": "button.existing", "ordinal_index": 0}
        _attach_recorded_locator(sl, "button.different", rl)
        assert sl["recorded_locator"]["css_selector"] == "button.existing"

    def test_no_op_when_both_missing(self):
        """When recorded_locator is None and selector is empty, do nothing."""
        sl: Dict[str, Any] = {"context": "page"}
        _attach_recorded_locator(sl, "", None)
        assert "recorded_locator" not in sl

    def test_attaches_selector_only_when_rl_none_but_selector_present(self):
        """When recorded_locator is None but selector exists, create rl with css_selector."""
        sl: Dict[str, Any] = {"context": "page"}
        _attach_recorded_locator(sl, "button.submit", None)
        assert sl["recorded_locator"]["css_selector"] == "button.submit"

    def test_does_not_mutate_caller_dict(self):
        """The caller's recorded_locator dict should not be mutated."""
        original_rl = {"css_selector": "button.x", "ordinal_index": 3}
        sl: Dict[str, Any] = {"context": "page"}
        _attach_recorded_locator(sl, "button.x", original_rl)
        # The attached dict should be a copy, not the same object
        assert sl["recorded_locator"] is not original_rl

    def test_handles_non_dict_recorded_locator(self):
        """When recorded_locator is not a dict (e.g. string), treat as empty."""
        sl: Dict[str, Any] = {"context": "page"}
        _attach_recorded_locator(sl, "button.go", "not-a-dict")
        assert sl["recorded_locator"]["css_selector"] == "button.go"


# ============================================================
# _build_intent_hint tests
# ============================================================

class TestBuildIntentHint:
    """Test _build_intent_hint — builds standardized intent_hint dict."""

    def test_basic_intent_hint(self):
        """Build a basic intent hint without recorded_locator or container_anchor."""
        hint = _build_intent_hint(
            action="click",
            target_type="button",
            text="Submit",
            selector="button#submit",
            context="page",
        )
        assert hint["action"] == "click"
        assert hint["target"]["type"] == "button"
        assert hint["target"]["text"] == "Submit"
        assert hint["target"]["selector"] == "button#submit"
        assert hint["target"]["semantic_locator"]["context"] == "page"
        assert "recorded_locator" in hint["target"]["semantic_locator"]

    def test_with_container_anchor(self):
        """Container anchor should be in semantic_locator."""
        ca = {"heading": "QA Multiplier", "card_selector": "div.card:has(h3)"}
        hint = _build_intent_hint(
            action="click",
            target_type="switch",
            text="",
            selector="",
            context="page",
            container_anchor=ca,
        )
        assert hint["target"]["semantic_locator"]["container_anchor"] == ca

    def test_with_recorded_locator(self):
        """Recorded locator should be in semantic_locator."""
        rl = {
            "css_selector": "button.icon-btn",
            "ordinal_index": 2,
            "depth_path": "main>div:nth-child(3)>button:nth-child(2)",
            "composite_key": "button|icon-btn|2|QA",
        }
        hint = _build_intent_hint(
            action="click",
            target_type="button",
            text="",
            selector="button.icon-btn",
            context="page",
            recorded_locator=rl,
        )
        assert hint["target"]["semantic_locator"]["recorded_locator"] == rl

    def test_with_both_container_anchor_and_recorded_locator(self):
        """Both container_anchor and recorded_locator should coexist."""
        ca = {"heading": "Settings"}
        rl = {"css_selector": "button.toggle", "ordinal_index": 0}
        hint = _build_intent_hint(
            action="toggle",
            target_type="switch",
            text="",
            selector="button.toggle",
            context="form",
            container_anchor=ca,
            recorded_locator=rl,
        )
        sl = hint["target"]["semantic_locator"]
        assert sl["container_anchor"] == ca
        assert sl["recorded_locator"] == rl

    def test_role_and_source(self):
        """Role and source should be set correctly."""
        hint = _build_intent_hint(
            action="fill",
            target_type="input",
            text="Email",
            selector="#email",
            context="form",
            role="textbox",
            source="verified_run",
        )
        assert hint["target"]["semantic_locator"]["role"] == "textbox"


# ============================================================
# _restore_recorded_locator tests (NLConverter static method)
# ============================================================

class TestRestoreRecordedLocator:
    """Test NLConverter._restore_recorded_locator — restores recorded_locator after LLM refinement."""

    @staticmethod
    def _make_refined(rl=None) -> Dict[str, Any]:
        """Build a refined intent (simulating LLM output)."""
        sl: Dict[str, Any] = {"context": "page"}
        if rl:
            sl["recorded_locator"] = rl
        return {"action": "click", "target": {"type": "button", "semantic_locator": sl}}

    @staticmethod
    def _make_fallback(rl=None) -> Dict[str, Any]:
        """Build a fallback intent (pre-LLM, has recorded_locator)."""
        sl: Dict[str, Any] = {"context": "page"}
        if rl:
            sl["recorded_locator"] = rl
        return {"action": "click", "target": {"type": "button", "semantic_locator": sl}}

    def test_restores_when_llm_dropped_it(self):
        """When LLM dropped recorded_locator but fallback had it, restore it."""
        rl = {"css_selector": "button.go", "ordinal_index": 1}
        refined = self._make_refined()  # no recorded_locator
        fallback = self._make_fallback(rl)

        from src.playwright_server.recorder.nl_converter import NLConverter
        result = NLConverter._restore_recorded_locator(refined, fallback)

        assert result["target"]["semantic_locator"]["recorded_locator"] == rl

    def test_no_restore_when_refined_already_has_it(self):
        """When refined already has recorded_locator, don't overwrite."""
        rl_fallback = {"css_selector": "button.old", "ordinal_index": 0}
        rl_refined = {"css_selector": "button.new", "ordinal_index": 2}
        refined = self._make_refined(rl_refined)
        fallback = self._make_fallback(rl_fallback)

        from src.playwright_server.recorder.nl_converter import NLConverter
        result = NLConverter._restore_recorded_locator(refined, fallback)

        assert result["target"]["semantic_locator"]["recorded_locator"] == rl_refined

    def test_no_restore_when_fallback_lacks_it(self):
        """When fallback has no recorded_locator, return refined unchanged."""
        refined = self._make_refined()
        fallback = self._make_fallback()  # no recorded_locator

        from src.playwright_server.recorder.nl_converter import NLConverter
        result = NLConverter._restore_recorded_locator(refined, fallback)

        assert "recorded_locator" not in result["target"]["semantic_locator"]

    def test_handles_missing_target_in_refined(self):
        """When refined lacks 'target', create it and add recorded_locator."""
        rl = {"css_selector": "button.x"}
        refined: Dict[str, Any] = {"action": "click"}
        fallback = self._make_fallback(rl)

        from src.playwright_server.recorder.nl_converter import NLConverter
        result = NLConverter._restore_recorded_locator(refined, fallback)

        assert result["target"]["semantic_locator"]["recorded_locator"] == rl

    def test_handles_missing_semantic_locator_in_refined(self):
        """When refined has target but no semantic_locator, create it."""
        rl = {"css_selector": "button.y"}
        refined: Dict[str, Any] = {"action": "click", "target": {"type": "button"}}
        fallback = self._make_fallback(rl)

        from src.playwright_server.recorder.nl_converter import NLConverter
        result = NLConverter._restore_recorded_locator(refined, fallback)

        assert result["target"]["semantic_locator"]["recorded_locator"] == rl

    def test_does_not_crash_on_malformed_input(self):
        """Should not raise on malformed input (defensive try/except)."""
        from src.playwright_server.recorder.nl_converter import NLConverter
        # These should not raise
        NLConverter._restore_recorded_locator({}, {})
        NLConverter._restore_recorded_locator(None, None)  # type: ignore
        NLConverter._restore_recorded_locator({"action": "x"}, {"target": "bad"})


# ============================================================
# ExecutorBase.discover_helpers tests
# ============================================================

class TestDiscoverHelpers:
    """Test ExecutorBase.discover_helpers — AST-based helper auto-discovery."""

    def test_discovers_async_helpers(self):
        """Should find all 'async def _xxx(' definitions in template."""
        template = """
import json

async def _locate_element(selector):
    return page.locator(selector).first

async def _click_with_wait(el):
    await el.click()

async def _fill_input(el, value):
    await el.fill(value)
"""
        names = ExecutorBase.discover_helpers(template)
        assert "_locate_element" in names
        assert "_click_with_wait" in names
        assert "_fill_input" in names
        assert len(names) == 3

    def test_preserves_template_order(self):
        """Helpers should be returned in template definition order."""
        template = """
async def _zebra():
    pass

async def _alpha():
    pass

async def _middle():
    pass
"""
        names = ExecutorBase.discover_helpers(template)
        assert names == ["_zebra", "_alpha", "_middle"]

    def test_ignores_sync_def(self):
        """Plain 'def _xxx' should NOT be discovered (only async def)."""
        template = """
def _sync_helper():
    pass

async def _async_helper():
    pass
"""
        names = ExecutorBase.discover_helpers(template)
        assert "_async_helper" in names
        assert "_sync_helper" not in names

    def test_ignores_non_underscore_functions(self):
        """Functions not starting with _ should NOT be discovered."""
        template = """
async def public_function():
    pass

async def _private_helper():
    pass
"""
        names = ExecutorBase.discover_helpers(template)
        assert "_private_helper" in names
        assert "public_function" not in names

    def test_empty_template(self):
        """Empty template returns empty list."""
        assert ExecutorBase.discover_helpers("") == []
        assert ExecutorBase.discover_helpers("   ") == []

    def test_no_helpers(self):
        """Template with no async def _ functions returns empty list."""
        template = """
import json
x = 1
def regular():
    pass
"""
        assert ExecutorBase.discover_helpers(template) == []

    def test_with_parameters(self):
        """Helpers with multiple parameters should be discovered."""
        template = """
async def _locate_by_recorded_locator(page, selector, ordinal_index, depth_path):
    pass
"""
        names = ExecutorBase.discover_helpers(template)
        assert "_locate_by_recorded_locator" in names

    def test_nested_def_not_matched(self):
        """Indented 'async def _xxx' inside a function should not be matched
        (regex uses ^ which matches start of line, and indented lines have spaces first)."""
        template = """
async def _top_level():
    async def _nested():
        pass
"""
        names = ExecutorBase.discover_helpers(template)
        assert "_top_level" in names
        # _nested is indented so ^async won't match (line starts with spaces)
        assert "_nested" not in names


# ============================================================
# _validate_generated_script timeout cap tests
# ============================================================

class TestValidateGeneratedScriptTimeoutCap:
    """Test _validate_generated_script — LLM timeout cap enforcement (5s ceiling).

    Strategy changed from REJECT to WARN-ONLY:
    - LOAD_TIMEOUT (10s) and NAV_TIMEOUT (15s) are template constants for
      page-load/navigation that legitimately exceed 5s.
    - The cap is now a soft limit: >5s timeouts log a warning but do NOT reject.
    - The 2-minute step timeout provides the hard bound.
    """

    @staticmethod
    def _validate(code: str):
        """Call _validate_generated_script, returning None on success, ValueError on failure."""
        from src.mcp_server.nl_tools_registry import _validate_generated_script
        _validate_generated_script(code)

    def test_accepts_5s_timeout(self):
        """timeout=5000 should be accepted (exactly at the cap)."""
        code = """
async def __exec__(page):
    await page.wait_for_selector("button", timeout=5000)
    return '{"status": "passed"}'
"""
        self._validate(code)

    def test_accepts_below_5s_timeout(self):
        """timeout=3000 should be accepted (below the cap)."""
        code = """
async def __exec__(page):
    await page.is_visible("button", timeout=3000)
    return '{"status": "passed"}'
"""
        self._validate(code)

    def test_warns_but_accepts_30s_timeout(self):
        """timeout=30000 exceeds cap but should NOT raise (warn-only)."""
        code = """
async def __exec__(page):
    await page.wait_for_selector("button", timeout=30000)
    return '{"status": "passed"}'
"""
        # Should not raise — warn-only strategy
        self._validate(code)

    def test_warns_but_accepts_10s_timeout(self):
        """timeout=10000 exceeds cap but should NOT raise (warn-only)."""
        code = """
async def __exec__(page):
    btn = page.locator("button")
    await btn.wait_for(state="visible", timeout=10000)
    return '{"status": "passed"}'
"""
        self._validate(code)

    def test_warns_but_accepts_multiple_oversized_timeouts(self):
        """Multiple oversized timeouts should NOT raise (warn-only)."""
        code = """
async def __exec__(page):
    await page.wait_for_selector("button", timeout=30000)
    await page.wait_for_selector("input", timeout=60000)
    return '{"status": "passed"}'
"""
        self._validate(code)

    def test_accepts_variable_timeout(self):
        """Variable timeout (not a numeric literal) should be skipped."""
        code = """
async def __exec__(page):
    t = 30000
    await page.wait_for_selector("button", timeout=t)
    return '{"status": "passed"}'
"""
        self._validate(code)

    def test_accepts_no_timeout(self):
        """Code without any timeout should be accepted."""
        code = """
async def __exec__(page):
    btn = page.locator("button")
    await btn.click()
    return '{"status": "passed"}'
"""
        self._validate(code)

    def test_rejects_syntax_error(self):
        """Syntax errors should raise ValueError."""
        code = "def broken("  # syntax error
        with pytest.raises(ValueError, match="syntax error"):
            self._validate(code)

    def test_accepts_4999ms_timeout(self):
        """timeout=4999 should be accepted (just below the cap)."""
        code = """
async def __exec__(page):
    await page.wait_for_selector("button", timeout=4999)
    return '{"status": "passed"}'
"""
        self._validate(code)

    def test_timeout_in_kwarg_format_warns_only(self):
        """timeout as keyword argument exceeds cap but should NOT raise (warn-only)."""
        code = """
async def __exec__(page):
    await page.locator("button").click(timeout=30000)
    return '{"status": "passed"}'
"""
        self._validate(code)
