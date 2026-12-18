"""Unit tests for L11 fixes (P-Fix-TryAutoOpenForm):

1. shared_ui_helpers.py.tpl defines _try_auto_open_form() helper
2. The helper uses cross-project keywords (New/Add/Create + Chinese)
3. The helper waits for form/modal visibility after clicking
4. The helper skips buttons inside already-open modals
5. form_template.py.tpl (testing_coworker) calls _try_auto_open_form()
   at ALL 3 FORM_NOT_OPEN locations (fill, submit, click)

Source contract tests: these read the .py.tpl template files and assert
on the literal source text (not runtime execution). Same pattern as
test_l9_locate_input_dom_probe.py.
"""
import re
import unittest
from pathlib import Path


SHARED_HELPERS = Path(
    r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP"
    r"\src\mcp_server\shared_ui_helpers.py.tpl"
)

FORM_TEMPLATE = Path(
    r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP"
    r"\src\mcp_server\projects\testing_coworker\templates\form_template.py.tpl"
)


def _read_shared() -> str:
    return SHARED_HELPERS.read_text(encoding="utf-8")


def _read_form_template() -> str:
    return FORM_TEMPLATE.read_text(encoding="utf-8")


class TestTryAutoOpenFormHelper(unittest.TestCase):
    """Verify _try_auto_open_form() is defined in shared_ui_helpers.py.tpl."""

    def setUp(self):
        self.src = _read_shared()

    def test_helper_exists(self):
        """The _try_auto_open_form helper must be defined."""
        self.assertIn(
            "async def _try_auto_open_form():",
            self.src,
            "_try_auto_open_form helper not found in shared_ui_helpers.py.tpl",
        )

    def test_uses_cross_project_keywords(self):
        """Must use universal New/Add/Create keywords (English + Chinese)."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            self.src, re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        # English keywords
        self.assertIn('"New"', body, "Must search for 'New' button")
        self.assertIn('"Add"', body, "Must search for 'Add' button")
        self.assertIn('"Create"', body, "Must search for 'Create' button")
        # Chinese keywords
        self.assertIn("新建", body, "Must search for Chinese '新建' button")
        self.assertIn("新增", body, "Must search for Chinese '新增' button")
        self.assertIn("添加", body, "Must search for Chinese '添加' button")

    def test_does_not_use_edit_delete_keywords(self):
        """Must NOT click Edit/Delete buttons (those open existing records)."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            self.src, re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        # The _FORM_OPENER_KEYWORDS list should not contain Edit/Delete
        kw_match = re.search(r"_FORM_OPENER_KEYWORDS\s*=\s*\[(.*?)\]", body, re.DOTALL)
        assert kw_match, "_FORM_OPENER_KEYWORDS list not found"
        kw_list = kw_match.group(1)
        self.assertNotIn('"Edit"', kw_list, "Must NOT click 'Edit' buttons")
        self.assertNotIn('"Delete"', kw_list, "Must NOT click 'Delete' buttons")

    def test_waits_for_form_after_click(self):
        """Must wait for form/modal to appear after clicking (5s timeout)."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            self.src, re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        self.assertIn("wait_for_selector", body,
                       "Must use page.wait_for_selector to wait for form")
        self.assertIn("5000", body,
                       "Must wait up to 5 seconds (5000ms) for form to appear")

    def test_checks_multiple_modal_selectors(self):
        """Must check cross-project modal selectors (Ant Design + Element UI + ARIA)."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            self.src, re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        # Ant Design
        self.assertIn(".ant-modal", body, "Must check .ant-modal selectors")
        # Element UI
        self.assertIn(".el-dialog", body, "Must check .el-dialog selectors")
        # ARIA fallback (cross-framework) — template may use single or double quotes
        self.assertTrue(
            '[role="dialog"]' in body or "[role='dialog']" in body,
            "Must check [role=dialog] ARIA fallback",
        )
        # Inline forms
        self.assertIn("form.el-form", body, "Must check inline form selectors")

    def test_skips_buttons_inside_modals(self):
        """Must skip buttons inside already-open modals (avoid double-opening)."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            self.src, re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        self.assertIn("closest", body,
                       "Must check if button is inside a modal via .closest()")
        self.assertIn("_inside_modal", body,
                       "Must have _inside_modal variable for the skip check")

    def test_returns_bool(self):
        """Must return True/False (not None or dict)."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            self.src, re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        self.assertIn("return True", body, "Must return True on success")
        self.assertIn("return False", body, "Must return False on failure")

    def test_l11_a_marker_comment_present(self):
        """The L11-A marker comment must be present for traceability."""
        self.assertIn("P-Fix-TryAutoOpenForm (L11-A", self.src,
                      "L11-A marker comment not found")


class TestFormTemplateCallsAutoOpen(unittest.TestCase):
    """Verify form_template.py.tpl calls _try_auto_open_form() at all 3 FORM_NOT_OPEN locations."""

    def setUp(self):
        self.src = _read_form_template()

    def test_fill_action_calls_auto_open(self):
        """Fill action must call _try_auto_open_form() before FORM_NOT_OPEN."""
        # Find the fill action's FORM_NOT_OPEN block
        fill_block = re.search(
            r'Form/modal not open: cannot find input.*?FORM_NOT_OPEN',
            self.src, re.DOTALL,
        )
        assert fill_block, "Fill FORM_NOT_OPEN block not found"
        # Check _try_auto_open_form is called BEFORE the FORM_NOT_OPEN error
        block_start = fill_block.start()
        # Search backwards from the FORM_NOT_OPEN block for the call
        preceding = self.src[:block_start]
        # Find the LAST occurrence of _try_auto_open_form before this block
        last_call_pos = preceding.rfind("_try_auto_open_form")
        assert last_call_pos >= 0, \
            "_try_auto_open_form() not called before fill FORM_NOT_OPEN"
        # The call must be within ~500 chars before the block (same try/except)
        self.assertLess(block_start - last_call_pos, 1000,
                        "Fill: _try_auto_open_form call too far from FORM_NOT_OPEN block")

    def test_submit_action_calls_auto_open(self):
        """Submit button action must call _try_auto_open_form() before FORM_NOT_OPEN."""
        submit_block = re.search(
            r'Form/modal not open: cannot find submit button.*?FORM_NOT_OPEN',
            self.src, re.DOTALL,
        )
        assert submit_block, "Submit FORM_NOT_OPEN block not found"
        block_start = submit_block.start()
        preceding = self.src[:block_start]
        last_call_pos = preceding.rfind("_try_auto_open_form")
        assert last_call_pos >= 0, \
            "_try_auto_open_form() not called before submit FORM_NOT_OPEN"
        self.assertLess(block_start - last_call_pos, 1000,
                        "Submit: _try_auto_open_form call too far from FORM_NOT_OPEN block")

    def test_click_action_calls_auto_open(self):
        """Click button action must call _try_auto_open_form() before FORM_NOT_OPEN."""
        click_block = re.search(
            r'Form/modal not open: cannot find button.*?FORM_NOT_OPEN',
            self.src, re.DOTALL,
        )
        assert click_block, "Click FORM_NOT_OPEN block not found"
        block_start = click_block.start()
        preceding = self.src[:block_start]
        last_call_pos = preceding.rfind("_try_auto_open_form")
        assert last_call_pos >= 0, \
            "_try_auto_open_form() not called before click FORM_NOT_OPEN"
        self.assertLess(block_start - last_call_pos, 1000,
                        "Click: _try_auto_open_form call too far from FORM_NOT_OPEN block")

    def test_all_three_form_not_open_locations_exist(self):
        """All 3 FORM_NOT_OPEN error messages must still exist (not accidentally removed)."""
        self.assertIn("cannot find input", self.src,
                      "Fill FORM_NOT_OPEN message missing")
        self.assertIn("cannot find submit button", self.src,
                      "Submit FORM_NOT_OPEN message missing")
        self.assertIn("cannot find button", self.src,
                      "Click FORM_NOT_OPEN message missing")

    def test_re_locate_form_after_auto_open(self):
        """After auto-opening, must re-locate form (_locate_form + _pin_form_to_modal_if_open)."""
        # Count occurrences of _try_auto_open_form followed by _locate_form
        pattern = r"_try_auto_open_form\(\).*?_locate_form\(\)"
        matches = re.findall(pattern, self.src, re.DOTALL)
        self.assertGreaterEqual(len(matches), 3,
                                "Must re-locate form after auto-open in all 3 locations")


class TestCrossProjectExtensibility(unittest.TestCase):
    """Verify the fix is cross-project (not testing_coworker-specific)."""

    def test_helper_in_shared_layer(self):
        """_try_auto_open_form must be in shared_ui_helpers.py.tpl (not project-specific)."""
        src = _read_shared()
        self.assertIn("async def _try_auto_open_form():", src)

    def test_helper_does_not_reference_project_specific_selectors(self):
        """Must not use project-specific class names like 'testing-coworker-*'."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            _read_shared(), re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        # Should NOT contain project-specific selectors
        self.assertNotIn("testing-coworker", body.lower(),
                         "Must not reference testing_coworker-specific selectors")
        # ai-testing-form IS allowed (it's the Ant Design prefixCls used by
        # testing_coworker, but it's a generic Ant Design pattern, not
        # project-specific)

    def test_no_hardcoded_project_names(self):
        """Must not hardcode project names in the helper."""
        match = re.search(
            r"async def _try_auto_open_form\(\):.*?(?=\n\n\n#|\nasync def |\ndef )",
            _read_shared(), re.DOTALL,
        )
        assert match, "_try_auto_open_form helper body not found"
        body = match.group(0)
        for proj in ["centrifuge", "oneforma", "intune", "flow", "ups"]:
            self.assertNotIn(proj, body.lower(),
                             f"Must not hardcode project name '{proj}'")


if __name__ == "__main__":
    unittest.main()
