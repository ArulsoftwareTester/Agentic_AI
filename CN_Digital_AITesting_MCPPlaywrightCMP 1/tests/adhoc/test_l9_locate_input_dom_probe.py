"""Unit tests for L9 fixes in shared_ui_helpers.py.tpl:

P-Fix-LocateInputDomProbeFallback (Direction A):
   _locate_input falls back to _locate_input_dom_probe (JavaScript DOM
   probe using inspect_control's strategies) when _resolve_input returns
   None. The fallback is in shared code — ALL projects inherit it.

Source contract tests: these read the .py.tpl template file and assert
on the literal source text (not runtime execution). This is the same
pattern used by test_p_fix_form_fill_recorded_locator.py.

Note (2026-09-04): the L9 Direction D helper `_extract_recorded_locator`
was removed as dead code — project templates read recorded_locator
directly (`_semantic.get("recorded_locator")`), the helper had zero
callers since the 08-20 3-stage refactor. Only Direction A tests remain.
"""
import os
import re
import unittest
from pathlib import Path


def _read_template() -> str:
    p = Path(
        r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP"
        r"\src\mcp_server\shared_ui_helpers.py.tpl"
    )
    return p.read_text(encoding="utf-8")


class TestPFixLocateInputDomProbeFallback(unittest.TestCase):
    """Direction A: _locate_input falls back to DOM probe when _resolve_input fails."""

    def setUp(self):
        self.src = _read_template()

    def test_dom_probe_js_constant_exists(self):
        """The _LOCATE_INPUT_DOM_PROBE_JS constant must be defined."""
        self.assertIn("_LOCATE_INPUT_DOM_PROBE_JS", self.src,
                      "DOM probe JS constant not found")

    def test_dom_probe_js_has_three_strategies(self):
        """The JS probe must include all 3 inspect_control strategies."""
        js_match = re.search(r'_LOCATE_INPUT_DOM_PROBE_JS = """(.*?)"""',
                             self.src, re.DOTALL)
        assert js_match, "_LOCATE_INPUT_DOM_PROBE_JS not found"
        js = js_match.group(1)
        # Strategy A: placeholder/aria-label/name match
        self.assertIn("placeholder_match", js, "Strategy A (placeholder match) missing")
        self.assertIn("aria_label_match", js, "Strategy A (aria-label match) missing")
        self.assertIn("name_attr_match", js, "Strategy A (name attr match) missing")
        # Strategy B: label[for] match
        self.assertIn("label_for_match", js, "Strategy B (label[for] match) missing")
        self.assertIn("label_nested_match", js, "Strategy B (label nested match) missing")
        # Strategy C: text match
        self.assertIn("text_match", js, "Strategy C (text match) missing")

    def test_dom_probe_helper_exists(self):
        """The _locate_input_dom_probe async helper must be defined."""
        self.assertIn("async def _locate_input_dom_probe(",
                      self.src,
                      "_locate_input_dom_probe helper not found")

    def test_dom_probe_uses_page_evaluate(self):
        """The helper must call page.evaluate with the JS probe."""
        match = re.search(
            r'async def _locate_input_dom_probe\(.*?(?=\n\n\n#)',
            self.src, re.DOTALL,
        )
        assert match, "_locate_input_dom_probe body not found"
        body = match.group(0)
        self.assertIn("page.evaluate", body,
                      "Must use page.evaluate to run the JS probe")

    def test_locate_input_has_dom_probe_fallback(self):
        """_locate_input must call _locate_input_dom_probe when _resolve_input returns None."""
        # Find _locate_input function body
        match = re.search(
            r'async def _locate_input\([^)]*\).*?(?=\n\n\n# =)',
            self.src, re.DOTALL,
        )
        assert match, "_locate_input function body not found"
        body = match.group(0)
        # Must check if _el is None before falling back
        self.assertIn("if _el:", body,
                      "Must check if _resolve_input returned a result")
        # Must call the DOM probe fallback
        self.assertIn("_locate_input_dom_probe", body,
                      "_locate_input must call _locate_input_dom_probe as fallback")

    def test_fallback_is_after_resolve_input(self):
        """The DOM probe fallback must come AFTER _resolve_input, not before."""
        match = re.search(
            r'async def _locate_input\([^)]*\).*?(?=\n\n\n# =)',
            self.src, re.DOTALL,
        )
        assert match, "_locate_input function body not found"
        body = match.group(0)
        resolve_idx = body.find("_resolve_input(")
        probe_idx = body.find("_locate_input_dom_probe(")
        assert resolve_idx > 0, "_resolve_input call not found in _locate_input"
        assert probe_idx > 0, "_locate_input_dom_probe call not found"
        self.assertLess(resolve_idx, probe_idx,
                        "DOM probe fallback must come AFTER _resolve_input call")

    def test_trail_diagnostics_appended(self):
        """The fallback must append diagnostics to trail for observability."""
        match = re.search(
            r'async def _locate_input\([^)]*\).*?(?=\n\n\n# =)',
            self.src, re.DOTALL,
        )
        assert match, "_locate_input function body not found"
        body = match.group(0)
        self.assertIn("dom_probe_fallback", body,
                      "Must append 'dom_probe_fallback' to trail for diagnostics")


class TestCrossProjectExtensibility(unittest.TestCase):
    """Verify the fix is in SHARED code (not project-specific)."""

    def test_shared_ui_helpers_has_the_fix(self):
        """The fix must be in shared_ui_helpers.py.tpl (used by ALL projects)."""
        src = _read_template()
        self.assertIn("_locate_input_dom_probe", src,
                      "Direction A fix must be in shared_ui_helpers.py.tpl")

    def test_fix_comment_mentions_generic_scope(self):
        """The fix comment must document that it's generic (all projects)."""
        src = _read_template()
        # The Direction A comment must mention GENERIC / ALL projects
        self.assertIn("GENERIC", src,
                      "Fix comment must mention GENERIC scope")
        self.assertIn("ALL projects", src,
                      "Fix comment must mention it applies to ALL projects")


if __name__ == "__main__":
    unittest.main()
