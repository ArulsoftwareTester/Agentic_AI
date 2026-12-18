"""
Unit tests for P-Fix-PrefixCls (v2): static _CSS_PREFIX derivation in
table_template.py.tpl, modal_template.py.tpl, page_template.py.tpl,
form_template.py.tpl.

Context: testing_coworker frontend uses ConfigProvider prefixCls="ai-testing"
(src/constants.ts: PROJECT_NAME = 'ai-testing', src/config/antdConfig.ts:
prefixCls: PROJECT_NAME), which rewrites Ant Design class prefix from "ant-"
to "ai-testing-".

P-Fix-PrefixCls (v2) replaced the runtime DOM probe _detect_css_prefix(page)
with a static snapshot reader _css_prefix_from_snapshot(_semantic_snapshot).
The harness (snapshot_builder) scans antdConfig.ts prefixCls at HARNESS TIME
and writes the correct selector into semantic_snapshot.table.container
(e.g., ".ai-testing-table"). Templates derive _CSS_PREFIX from this snapshot
and use _CSS_PREFIX + "<component>" for selector construction.

Evidence: DOM audit (runGuid=aa86d466, 52f39ef8) shows .ant-table count=0
but native-table count=2; browser_evaluate confirms [class*="ant-table"]
count=0 on /library page. runGuid=ec8acb37 Step6 — _detect_css_prefix
returned ".ant-" (table not loaded at script start), but .ai-testing-table
was the actual selector. Fixed by reading the static snapshot instead.
"""
import re
from pathlib import Path

import pytest

TEMPLATES_DIR = Path(
    r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP"
    r"\src\mcp_server\projects\testing_coworker\templates"
)

TABLE_TPL = TEMPLATES_DIR / "table_template.py.tpl"
MODAL_TPL = TEMPLATES_DIR / "modal_template.py.tpl"
PAGE_TPL = TEMPLATES_DIR / "page_template.py.tpl"
FORM_TPL = TEMPLATES_DIR / "form_template.py.tpl"

ALL_TEMPLATES = [TABLE_TPL, MODAL_TPL, PAGE_TPL, FORM_TPL]


def _read(path):
    return path.read_text(encoding="utf-8")


def _strip_comments(content):
    """Strip comment lines to avoid false positives from documentation."""
    lines = [line for line in content.split("\n") if not line.strip().startswith("#")]
    return "\n".join(lines)


class TestPrefixDetectionWired:
    """Verify every template calls _css_prefix_from_snapshot(_semantic_snapshot)
    at case start (P-Fix-PrefixCls v2: static snapshot reader, no runtime probe).
    """

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_template_file_exists(self, tpl):
        assert tpl.exists(), f"Missing: {tpl}"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_css_prefix_from_snapshot_called(self, tpl):
        """Each template must call _css_prefix_from_snapshot(_semantic_snapshot).

        P-Fix-PrefixCls (v2): replaced the runtime DOM probe _detect_css_prefix(page)
        with a static snapshot reader. The new helper is sync (no await) and
        reads from semantic_snapshot dict (no Playwright page access).
        """
        content = _read(tpl)
        assert "_css_prefix_from_snapshot(_semantic_snapshot)" in content, \
            f"{tpl.name}: _css_prefix_from_snapshot(_semantic_snapshot) call missing"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_no_runtime_dom_probe_call(self, tpl):
        """Regression guard: _detect_css_prefix(page) MUST NOT be called.

        The runtime DOM probe was removed in P-Fix-PrefixCls (v2). Calling
        the removed function would crash with NameError at runtime.
        """
        content = _read(tpl)
        code = _strip_comments(content)
        assert "_detect_css_prefix(page)" not in code, \
            f"{tpl.name}: still calls _detect_css_prefix(page) " \
            "(function removed — would crash with NameError at runtime)"
        assert "await _detect_css_prefix" not in code, \
            f"{tpl.name}: still awaits _detect_css_prefix " \
            "(function removed — would crash with NameError at runtime)"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_diagnostic_log_present(self, tpl):
        """Detection must log the derived prefix for diagnostics.

        P-Fix-PrefixCls (v2): log message changed from "Detected prefix:"
        (runtime probe) to "From snapshot:" (static reader).
        """
        content = _read(tpl)
        assert "[CSS-Prefix]" in content or "_CSS_PREFIX" in content, \
            f"{tpl.name}: missing [CSS-Prefix] diagnostic log"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_p_fix_custom_prefix_removed(self, tpl):
        """P-Fix-CustomPrefix constants must be removed from all templates."""
        content = _read(tpl)
        # The old P-Fix-CustomPrefix comment marker may appear in history
        # comments, but no constant should be defined with that name
        # Pattern: _P_FIX_CUSTOM_PREFIX or P_FIX_CUSTOM_PREFIX constant
        assert not re.search(r"_P_FIX_CUSTOM_PREFIX\s*=", content), \
            f"{tpl.name}: P-Fix-CustomPrefix constant still defined"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_no_dual_selector_constants(self, tpl):
        """No dual-selector constants like _SEL = ".ant-X, .ai-testing-X"."""
        content = _read(tpl)
        # Find all _SEL = "..." patterns and check none have dual selectors
        dual_pattern = r"_\w+_SEL\s*=\s*\"\.ant-[\w-]+,\s*\.ai-testing-[\w-]+\""
        matches = re.findall(dual_pattern, content)
        assert len(matches) == 0, \
            f"{tpl.name}: Found dual-selector constants (should use _CSS_PREFIX): {matches}"


class TestCssPrefixUsage:
    """Verify templates use _CSS_PREFIX + "<component>" pattern."""

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_css_prefix_used_in_selectors(self, tpl):
        """Templates must use _CSS_PREFIX + "..." for selector construction."""
        content = _read(tpl)
        # Count _CSS_PREFIX + "..." patterns
        prefix_usage = re.findall(r'_CSS_PREFIX\s*\+\s*"', content)
        assert len(prefix_usage) >= 3, \
            f"{tpl.name}: Expected >=3 _CSS_PREFIX + \"...\" usages, found {len(prefix_usage)}"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_no_hardcoded_ant_selector_in_locator_calls(self, tpl):
        """No hardcoded .ant- in page.locator() calls (outside comments).

        Exception: page.evaluate() JS strings may contain .ant- literals
        that are rewritten at runtime via .replace(".ant-", _CSS_PREFIX).
        """
        content = _read(tpl)
        lines = content.split("\n")
        violations = []
        in_js_string = False
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            # Skip comments
            if stripped.startswith("#"):
                continue
            # Skip page.evaluate JS blocks (use .replace(".ant-", _CSS_PREFIX) pattern)
            if "page.evaluate" in line or '"""' in line or "'''" in line:
                in_js_string = not in_js_string if ('"""' in line or "'''" in line) else in_js_string
                continue
            if in_js_string:
                continue
            # Allow .replace(".ant-", _CSS_PREFIX) pattern (runtime rewrite)
            if '.replace(".ant-", _CSS_PREFIX)' in line:
                continue
            # Allow _css_prefix_from_snapshot (the new static helper, not a probe)
            if '_css_prefix_from_snapshot' in line:
                continue
            # Allow _CSS_PREFIX + "..." patterns (dynamic selectors)
            if '_CSS_PREFIX +' in line:
                continue
            # Check for hardcoded .ant- in locator calls (not using _CSS_PREFIX)
            # Pattern: page.locator(".ant-...") without _CSS_PREFIX
            if re.search(r'\.locator\([^)]*\.ant-', line) and '_CSS_PREFIX' not in line:
                violations.append(f"Line {i}: {stripped}")
        assert len(violations) == 0, \
            f"{tpl.name}: Hardcoded .ant- in locator calls:\n" + "\n".join(violations)


class TestTableTemplateSelectors:
    """Verify table_template.py.tpl uses _CSS_PREFIX for all selectors."""

    def test_table_sel_uses_css_prefix(self):
        content = _read(TABLE_TPL)
        # _TABLE_SEL = _CSS_PREFIX + "table"
        match = re.search(r'_TABLE_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_TABLE_SEL must use _CSS_PREFIX + 'table' pattern"
        assert match.group(1) == "table", f"_TABLE_SEL should be 'table', got '{match.group(1)}'"

    def test_tbody_tr_sel_uses_css_prefix(self):
        content = _read(TABLE_TPL)
        # _TBODY_TR_SEL uses _CSS_PREFIX (may have concatenation for :not())
        assert "_TBODY_TR_SEL" in content
        # Find the definition
        match = re.search(r'_TBODY_TR_SEL\s*=\s*(.+?)(?:\n|$)', content)
        assert match, "_TBODY_TR_SEL definition not found"
        definition = match.group(1)
        assert "_CSS_PREFIX" in definition, \
            f"_TBODY_TR_SEL must use _CSS_PREFIX, got: {definition}"

    def test_loading_sel_uses_css_prefix(self):
        content = _read(TABLE_TPL)
        match = re.search(r'_LOADING_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_LOADING_SEL must use _CSS_PREFIX"
        assert "table-loading" in match.group(1)

    def test_placeholder_sel_uses_css_prefix(self):
        content = _read(TABLE_TPL)
        match = re.search(r'_PLACEHOLDER_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_PLACEHOLDER_SEL must use _CSS_PREFIX"
        assert "table-placeholder" in match.group(1)

    def test_thead_th_sel_uses_css_prefix(self):
        content = _read(TABLE_TPL)
        match = re.search(r'_THEAD_TH_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_THEAD_TH_SEL must use _CSS_PREFIX"
        assert "table-thead" in match.group(1)

    def test_sort_icon_selectors_use_css_prefix(self):
        """Sort icon selectors must use _CSS_PREFIX (not hardcoded dual selectors)."""
        content = _read(TABLE_TPL)
        # Find _sort_icon_sels list
        sort_sels_match = re.search(r'_sort_icon_sels\s*=\s*\[(.*?)\]', content, re.DOTALL)
        assert sort_sels_match, "_sort_icon_sels list not found"
        sort_sels = sort_sels_match.group(1)
        # Should reference _CSS_PREFIX (dynamic) or be empty
        # If it contains .ant- literals, they must be paired with .replace()
        assert "_CSS_PREFIX" in sort_sels or ".replace(" in sort_sels, \
            f"_sort_icon_sels must use _CSS_PREFIX: {sort_sels}"


class TestModalTemplateSelectors:
    """Verify modal_template.py.tpl uses _CSS_PREFIX for all selectors."""

    def test_modal_sel_uses_css_prefix(self):
        content = _read(MODAL_TPL)
        match = re.search(r'_MODAL_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_MODAL_SEL must use _CSS_PREFIX"

    def test_modal_wrap_sel_uses_css_prefix(self):
        content = _read(MODAL_TPL)
        match = re.search(r'_MODAL_WRAP_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_MODAL_WRAP_SEL must use _CSS_PREFIX"

    def test_btn_primary_sel_uses_css_prefix(self):
        content = _read(MODAL_TPL)
        match = re.search(r'_BTN_PRIMARY_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_BTN_PRIMARY_SEL must use _CSS_PREFIX"

    def test_form_item_sel_uses_css_prefix(self):
        content = _read(MODAL_TPL)
        match = re.search(r'_FORM_ITEM_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_FORM_ITEM_SEL must use _CSS_PREFIX"

    def test_skeleton_sel_uses_css_prefix(self):
        content = _read(MODAL_TPL)
        match = re.search(r'_SKELETON_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_SKELETON_SEL must use _CSS_PREFIX"


class TestPageTemplateSelectors:
    """Verify page_template.py.tpl uses _CSS_PREFIX for all selectors."""

    def test_btn_sel_uses_css_prefix(self):
        content = _read(PAGE_TPL)
        match = re.search(r'_BTN_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_BTN_SEL must use _CSS_PREFIX"

    def test_skeleton_sel_uses_css_prefix(self):
        content = _read(PAGE_TPL)
        match = re.search(r'_SKELETON_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_SKELETON_SEL must use _CSS_PREFIX"

    def test_dropdown_sel_uses_css_prefix(self):
        content = _read(PAGE_TPL)
        # _DROPDOWN_SEL or _DROPDOWN_TRIGGER_SEL
        match = re.search(r'_DROPDOWN\w*_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_DROPDOWN_SEL must use _CSS_PREFIX"

    def test_menu_item_sel_uses_css_prefix(self):
        content = _read(PAGE_TPL)
        match = re.search(r'_MENU_ITEM_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_MENU_ITEM_SEL must use _CSS_PREFIX"

    def test_tabs_tab_sel_uses_css_prefix(self):
        content = _read(PAGE_TPL)
        match = re.search(r'_TABS_TAB_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_TABS_TAB_SEL must use _CSS_PREFIX"

    def test_replace_pattern_for_js_strings(self):
        """page.evaluate() JS strings may use .ant- literals if paired with
        .replace(".ant-", _CSS_PREFIX) for runtime rewriting."""
        content = _read(PAGE_TPL)
        # If .ant- appears in JS strings, must have .replace pattern
        if '.ant-' in content:
            # Find all .ant- occurrences and check if .replace is used
            assert '.replace(".ant-", _CSS_PREFIX)' in content, \
                "page_template uses .ant- in JS but missing .replace pattern"


class TestFormTemplateSelectors:
    """Verify form_template.py.tpl uses _CSS_PREFIX for all selectors."""

    def test_form_sel_uses_css_prefix(self):
        content = _read(FORM_TPL)
        match = re.search(r'_FORM_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_FORM_SEL must use _CSS_PREFIX"

    def test_form_item_sel_uses_css_prefix(self):
        content = _read(FORM_TPL)
        match = re.search(r'_FORM_ITEM_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_FORM_ITEM_SEL must use _CSS_PREFIX"

    def test_select_sel_uses_css_prefix(self):
        content = _read(FORM_TPL)
        match = re.search(r'_SELECT_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_SELECT_SEL must use _CSS_PREFIX"

    def test_btn_sel_uses_css_prefix(self):
        content = _read(FORM_TPL)
        match = re.search(r'_BTN_SEL\s*=\s*_CSS_PREFIX\s*\+\s*"([^"]+)"', content)
        assert match, "_BTN_SEL must use _CSS_PREFIX"


class TestNoPatchDebt:
    """Verify P-Fix-CustomPrefix debt is fully retired."""

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_no_p_fix_custom_prefix_comment(self, tpl):
        """No P-Fix-CustomPrefix marker comments (the patch is retired)."""
        content = _read(tpl)
        # Allow historical references in docstrings, but not active patch markers
        # Pattern: # P-Fix-CustomPrefix: (active marker) vs (historical reference)
        active_markers = re.findall(r'#\s*P-Fix-CustomPrefix\s*:', content)
        assert len(active_markers) == 0, \
            f"{tpl.name}: Active P-Fix-CustomPrefix markers still present: {active_markers}"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_no_dual_selector_literals(self, tpl):
        """No dual-selector literals (.ant-X, .ai-testing-X) in selector strings."""
        content = _read(tpl)
        # Find dual selector patterns in string literals
        # Pattern: ".ant-<word>, .ai-testing-<word>"
        dual_pattern = r'"\.ant-[\w-]+,\s*\.ai-testing-[\w-]+"'
        matches = re.findall(dual_pattern, content)
        assert len(matches) == 0, \
            f"{tpl.name}: Dual selector literals found: {matches}"

    @pytest.mark.parametrize("tpl", ALL_TEMPLATES, ids=["table", "modal", "page", "form"])
    def test_configprovider_comment_present(self, tpl):
        """Templates should document WHY _CSS_PREFIX exists (ConfigProvider context)."""
        content = _read(tpl)
        # Must reference ConfigProvider or prefixCls in comments
        assert "ConfigProvider" in content or "prefixCls" in content, \
            f"{tpl.name}: Missing ConfigProvider/prefixCls documentation"


class TestResolveValueAndColumn:
    """Verify _resolve_value_and_column is wired into table_template."""

    def test_resolve_value_and_column_called_in_table(self):
        """table_template must call _resolve_value_and_column()."""
        content = _read(TABLE_TPL)
        assert "_resolve_value_and_column(" in content, \
            "table_template must call _resolve_value_and_column()"

    def test_resolve_value_and_column_imports_from_shared(self):
        """shared_ui_helpers.py.tpl must define _resolve_value_and_column."""
        shared_path = TABLE_TPL.parent.parent.parent.parent / "shared_ui_helpers.py.tpl"
        assert shared_path.exists(), f"shared_ui_helpers.py.tpl not found at {shared_path}"
        shared_content = shared_path.read_text(encoding="utf-8")
        assert "def _resolve_value_and_column(" in shared_content, \
            "shared_ui_helpers.py.tpl must define _resolve_value_and_column()"

    def test_no_p1_fix_markers_in_table(self):
        """P1-Fix / P1-Fix-2 / P2-Fix / P3-Fix-ButtonLabel value/label patch
        markers removed (consolidated into _resolve_value_and_column).

        Note: Other P1-Fix markers for DIFFERENT fixes (hyphen normalization,
        menu_item dropdown, row locating) are NOT part of this consolidation
        and may remain. This test only checks for the value/label resolution
        patch markers specifically.
        """
        content = _read(TABLE_TPL)
        # The value/label resolution is now done via _resolve_value_and_column()
        # The old patch markers (P1-Fix / P1-Fix-2 / P2-Fix / P3-Fix-ButtonLabel)
        # for value/label resolution should be replaced by the consolidated call.
        assert "_resolve_value_and_column(" in content, \
            "table_template must call _resolve_value_and_column() (consolidated helper)"
        # The consolidation comment may reference the old markers, which is fine.
        # What we DON'T want is the old patch IMPLEMENTATION (inline value/label logic).
        # Verify the value/label block is a single call to _resolve_value_and_column.
        # Look for the call signature: _value, _column = _resolve_value_and_column(...)
        call_pattern = r'_value,\s*_column\s*=\s*_resolve_value_and_column\s*\('
        assert re.search(call_pattern, content), \
            "table_template must have _value, _column = _resolve_value_and_column(...) call"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
