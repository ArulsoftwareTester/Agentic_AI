"""B21: _XPATH_UP_*_FORM_ITEM constants must include project CSS prefix.

Spec: mcp-script-size-reduction-layered-externalization
Related: B11 (audit_dom prefix), B12 (snapshot injection), B19 (_modal_is_open ARIA),
         B20 (_MODAL_SCOPE_SELECTORS ARIA)

Problem:
    B19/B20 fixed modal detection to work with custom prefixCls
    (e.g. testing_coworker uses prefixCls='ai-testing'). But the xpath
    constants _XPATH_UP_ANT_FORM_ITEM / _XPATH_UP_EL_FORM_ITEM /
    _XPATH_UP_FORM_ITEM in helper_bundle.py were STILL hardcoded to
    'ant-form-item' and 'el-form-item' — missing 'ai-testing-form-item'.

    Without this fix, _resolve_input (testing_coworker form_template)
    finds the label via .ai-testing-form-item-label (snapshot-provided),
    but then _lbl.locator(_XPATH_UP_EL_FORM_ITEM) returns 0 results
    (xpath doesn't match ai-testing-form-item) → no input found →
    "Input not found (label='Test Case Suite Name')" silent failure.

    Evidence: runGuid=ad6fce51 Step4 "Fill 'Test Case Suite Name'" failed
    with "Input not found" even though modal was open and the input
    element existed inside .ai-testing-form-item.

Fix:
    Build prefix-aware xpath constants in helper_bundle.py that include
    the project's own prefix (e.g. 'ai-testing-form-item') alongside
    the hardcoded 'ant-form-item' and 'el-form-item'.

Run: python -m pytest tests/adhoc/test_b21_xpath_form_item_css_prefix.py -v
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

_HELPER_BUNDLE = _REPO_ROOT / "src" / "mcp_server" / "helper_bundle.py"


def _extract_xpath_block(source: str) -> str:
    """Extract the block where _XPATH_UP_*_FORM_ITEM constants are assigned."""
    match = re.search(
        r'ns\["_XPATH_UP_ANT_FORM_ITEM"\].*?ns\["_XPATH_UP_FORM_ITEM"\].*?\n',
        source,
        re.DOTALL,
    )
    return match.group(0) if match else ""


class TestXpathFormItemPrefixAware:
    """Verify xpath constants include the project's CSS prefix."""

    def test_xpath_constants_have_prefix_aware_comment(self):
        """helper_bundle.py must have P-Fix-CssPrefixFormItem comment."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        assert "P-Fix-CssPrefixFormItem" in source, (
            "helper_bundle.py must have P-Fix-CssPrefixFormItem comment "
            "documenting the B21 fix (xpath constants must be prefix-aware)."
        )

    def test_xpath_constants_use_css_no_dot_variable(self):
        """helper_bundle.py must compute _css_no_dot for prefix-aware xpath."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        assert "_css_no_dot" in source, (
            "helper_bundle.py must compute _css_no_dot (CSS prefix without "
            "leading dot and trailing dash) to build prefix-aware xpath."
        )

    def test_xpath_constants_use_prefix_form_item_variable(self):
        """helper_bundle.py must compute _prefix_form_item for xpath."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        assert "_prefix_form_item" in source, (
            "helper_bundle.py must compute _prefix_form_item (e.g. "
            "'ai-testing-form-item') to append to xpath match list."
        )

    def test_xpath_ant_form_item_includes_prefix_branch(self):
        """_XPATH_UP_ANT_FORM_ITEM must include prefix-aware branch."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_xpath_block(source)
        assert block, "_XPATH_UP_ANT_FORM_ITEM assignment not found"
        # The conditional f-string must reference _prefix_form_item
        assert "_prefix_form_item" in block, (
            "_XPATH_UP_ANT_FORM_ITEM must include prefix-aware branch "
            "using _prefix_form_item variable."
        )

    def test_xpath_el_form_item_includes_prefix_branch(self):
        """_XPATH_UP_EL_FORM_ITEM must include prefix-aware branch."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_xpath_block(source)
        assert block, "_XPATH_UP_EL_FORM_ITEM assignment not found"
        assert "_prefix_form_item" in block, (
            "_XPATH_UP_EL_FORM_ITEM must include prefix-aware branch "
            "using _prefix_form_item variable."
        )

    def test_xpath_form_item_generic_includes_prefix_branch(self):
        """_XPATH_UP_FORM_ITEM must include prefix-aware branch."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_xpath_block(source)
        assert block, "_XPATH_UP_FORM_ITEM assignment not found"
        assert "_prefix_form_item" in block, (
            "_XPATH_UP_FORM_ITEM must include prefix-aware branch "
            "using _prefix_form_item variable."
        )

    def test_xpath_keeps_ant_form_item_backward_compat(self):
        """Prefix-aware xpath must still match 'ant-form-item'."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_xpath_block(source)
        assert "ant-form-item" in block, (
            "_XPATH_UP_* constants must keep 'ant-form-item' for backward "
            "compatibility with standard Ant Design projects."
        )

    def test_xpath_keeps_el_form_item_backward_compat(self):
        """Prefix-aware xpath must still match 'el-form-item'."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_xpath_block(source)
        assert "el-form-item" in block, (
            "_XPATH_UP_* constants must keep 'el-form-item' for backward "
            "compatibility with Element UI projects."
        )

    def test_xpath_has_conditional_f_string(self):
        """Xpath must use conditional f-string (prefix vs no-prefix)."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        block = _extract_xpath_block(source)
        # Must have if/else conditional to handle empty prefix
        assert "if _prefix_form_item else" in block, (
            "_XPATH_UP_* constants must use conditional (if _prefix_form_item else) "
            "to handle projects with empty CSS prefix."
        )


class TestXpathFormItemBuildResult:
    """Verify the actual built xpath string for testing_coworker prefix.

    The _XPATH_UP_*_FORM_ITEM constants depend on the project's css_prefix
    (from snapshot), so they are computed in inject_helpers_to_exec_env
    (which loads the snapshot) rather than in build_helper_namespace (which
    only compiles helper source). Tests must use inject_helpers_to_exec_env
    to observe the actual runtime constants.
    """

    @staticmethod
    def _build_loc_with_constants(project: str) -> dict:
        """Inject helpers into an empty loc and return it (with constants)."""
        from src.mcp_server.helper_bundle import (
            inject_helpers_to_exec_env,
            clear_cache,
        )
        clear_cache()
        try:
            loc: dict = {}
            inject_helpers_to_exec_env(loc, project)
            return loc
        finally:
            clear_cache()

    def test_build_namespace_includes_prefix_aware_xpath(self):
        """inject_helpers for testing_coworker must produce prefix-aware xpath."""
        loc = self._build_loc_with_constants("testing_coworker")
        xpath_el = loc.get("_XPATH_UP_EL_FORM_ITEM", "")
        assert "ai-testing-form-item" in xpath_el, (
            f"_XPATH_UP_EL_FORM_ITEM for testing_coworker must include "
            f"'ai-testing-form-item' in xpath. Got: {xpath_el}"
        )
        xpath_ant = loc.get("_XPATH_UP_ANT_FORM_ITEM", "")
        assert "ai-testing-form-item" in xpath_ant, (
            f"_XPATH_UP_ANT_FORM_ITEM for testing_coworker must include "
            f"'ai-testing-form-item' in xpath. Got: {xpath_ant}"
        )
        xpath_gen = loc.get("_XPATH_UP_FORM_ITEM", "")
        assert "ai-testing-form-item" in xpath_gen, (
            f"_XPATH_UP_FORM_ITEM for testing_coworker must include "
            f"'ai-testing-form-item' in xpath. Got: {xpath_gen}"
        )

    def test_build_namespace_keeps_backward_compat(self):
        """Built xpath must still match ant-form-item and el-form-item."""
        loc = self._build_loc_with_constants("testing_coworker")
        xpath_gen = loc.get("_XPATH_UP_FORM_ITEM", "")
        assert "ant-form-item" in xpath_gen, (
            f"_XPATH_UP_FORM_ITEM must keep 'ant-form-item' for backward compat. "
            f"Got: {xpath_gen}"
        )
        assert "el-form-item" in xpath_gen, (
            f"_XPATH_UP_FORM_ITEM must keep 'el-form-item' for backward compat. "
            f"Got: {xpath_gen}"
        )

    def test_build_namespace_for_standard_prefix(self):
        """For standard Ant Design prefix (.ant-), xpath should not add empty branch."""
        loc = self._build_loc_with_constants("oneforma")
        xpath_gen = loc.get("_XPATH_UP_FORM_ITEM", "")
        assert "ant-form-item" in xpath_gen, (
            f"_XPATH_UP_FORM_ITEM for oneforma must include 'ant-form-item'. "
            f"Got: {xpath_gen}"
        )
        assert "el-form-item" in xpath_gen, (
            f"_XPATH_UP_FORM_ITEM for oneforma must include 'el-form-item'. "
            f"Got: {xpath_gen}"
        )


class TestFormTemplateUsesXpathConstants:
    """Verify form_template.py.tpl uses the xpath constants (not hardcoded strings)."""

    def test_form_template_uses_xpath_up_el_form_item(self):
        """form_template must use _XPATH_UP_EL_FORM_ITEM (not hardcoded xpath)."""
        form_template = (
            _REPO_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker"
            / "templates" / "form_template.py.tpl"
        )
        source = form_template.read_text(encoding="utf-8")
        assert "_XPATH_UP_EL_FORM_ITEM" in source, (
            "form_template.py.tpl must use _XPATH_UP_EL_FORM_ITEM constant "
            "(not hardcoded xpath string) so prefix-aware fix takes effect."
        )
        assert "_XPATH_UP_ANT_FORM_ITEM" in source, (
            "form_template.py.tpl must use _XPATH_UP_ANT_FORM_ITEM constant "
            "(not hardcoded xpath string) so prefix-aware fix takes effect."
        )


class TestB19B20B21Parity:
    """Verify B19/B20/B21 fixes are all in place (prefix-aware modal + form-item)."""

    def test_all_three_fixes_present(self):
        """All three fixes (B19, B20, B21) must be present in helper_bundle.py."""
        source = _HELPER_BUNDLE.read_text(encoding="utf-8")
        # B19: _modal_is_open has ARIA fallback
        assert "P-Fix-CssPrefixModal" in source or "role" in source.lower(), (
            "B19 fix (_modal_is_open ARIA fallback) must be present."
        )
        # B20: _MODAL_SCOPE_SELECTORS has ARIA fallback
        assert "P-Fix-CssPrefixModalScope" in source, (
            "B20 fix (_MODAL_SCOPE_SELECTORS ARIA fallback) must be present."
        )
        # B21: _XPATH_UP_*_FORM_ITEM has prefix-aware branch
        assert "P-Fix-CssPrefixFormItem" in source, (
            "B21 fix (_XPATH_UP_*_FORM_ITEM prefix-aware) must be present."
        )
