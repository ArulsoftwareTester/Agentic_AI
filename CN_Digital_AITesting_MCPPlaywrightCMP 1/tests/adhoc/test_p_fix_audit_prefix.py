"""Unit tests for P-Fix-AuditPrefix: audit_dom consumes project css_prefix
from semantic_snapshot instead of hardcoding .ant-*/.el-* selectors.

Background:
    audit_dom's inline fallback JS (_build_inline_audit_js) hardcoded
    .ant-select, .el-select, .ant-table etc. For projects with custom
    prefixCls (e.g., testing_coworker uses prefixCls='ai-testing'), these
    selectors never match → audit_dom reports count=0 for all framework
    components → useless diagnostic data.

    P-Fix-AuditPrefix: _build_inline_audit_js now accepts a css_prefix
    parameter. When provided, it generates prefix-aware selectors
    (.{prefix}-select, .{prefix}-table, etc.) read from the project's
    semantic_snapshot. When None, falls back to the legacy hardcoded list.

Test coverage:
    1. Prefix-aware JS uses .{prefix}-* selectors (no .ant-*/.el-* leakage)
    2. Legacy fallback preserves backward compatibility (still has .ant-*)
    3. Dispatch logic: css_prefix=None → legacy, css_prefix=str → prefix-aware
    4. Generated JS is syntactically valid (has return statement, balanced braces)
    5. Multiple prefixes work correctly (ant, el, ai-testing, custom)
"""
import ast
import os
import sys
import pytest

# Extract functions without importing the full module (avoids circular import)
_CODE_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..',
    'src', 'mcp_server', 'playwright_tools.py'
)
_CODE_PATH = os.path.normpath(_CODE_PATH)

_code = open(_CODE_PATH, encoding='utf-8').read()
_tree = ast.parse(_code)
_ns = {}
for node in ast.walk(_tree):
    if isinstance(node, ast.FunctionDef) and node.name in (
        '_build_inline_audit_js',
        '_build_prefix_aware_audit_js',
        '_build_legacy_audit_js',
    ):
        src = ast.get_source_segment(_code, node)
        exec(src, _ns)

build_inline = _ns['_build_inline_audit_js']
build_prefix_aware = _ns['_build_prefix_aware_audit_js']
build_legacy = _ns['_build_legacy_audit_js']


class TestPrefixAwareAuditJs:
    """Tests for _build_prefix_aware_audit_js — the semantic-layer-aligned path."""

    @pytest.mark.parametrize("prefix", ["ai-testing", "ant", "el", "custom-prefix"])
    def test_uses_prefix_selectors(self, prefix):
        """Generated JS must contain .{prefix}-* selectors."""
        js = build_prefix_aware(prefix)
        assert f'.{prefix}-select' in js
        assert f'.{prefix}-table' in js
        assert f'.{prefix}-form-item' in js
        assert f'.{prefix}-modal' in js
        assert f'.{prefix}-btn' in js

    def test_no_hardcoded_ant_selectors(self):
        """Prefix-aware JS must NOT contain hardcoded .ant-* selectors."""
        js = build_prefix_aware('ai-testing')
        assert '.ant-select' not in js
        assert '.ant-table' not in js
        assert '.ant-form-item' not in js
        assert '.ant-modal' not in js

    def test_no_hardcoded_el_selectors(self):
        """Prefix-aware JS must NOT contain hardcoded .el-* selectors."""
        js = build_prefix_aware('ai-testing')
        assert '.el-select' not in js
        assert '.el-table' not in js
        assert '.el-form-item' not in js
        assert '.el-dialog' not in js

    def test_has_return_statement(self):
        """Generated JS must end with a return statement."""
        js = build_prefix_aware('ai-testing')
        assert 'return r;' in js

    def test_has_balanced_braces(self):
        """Generated JS must have balanced curly braces."""
        js = build_prefix_aware('ai-testing')
        # Remove string contents to avoid false positives from JS strings
        # Count braces in the raw string (f-string already evaluated)
        open_braces = js.count('{')
        close_braces = js.count('}')
        assert open_braces == close_braces, (
            f'Unbalanced braces: {open_braces} open vs {close_braces} close'
        )

    def test_has_semantic_role_fallbacks(self):
        """Prefix-aware JS should include framework-agnostic role selectors."""
        js = build_prefix_aware('ai-testing')
        assert '[role="dialog"]' in js
        assert '[role="tablist"]' in js
        assert '[role="listbox"]' in js
        assert '[role="button"]' in js

    def test_has_native_html_fallbacks(self):
        """Prefix-aware JS should include native HTML element selectors."""
        js = build_prefix_aware('ai-testing')
        assert "'button'" in js or '"button"' in js
        assert "'input'" in js or '"input"' in js
        assert "'table'" in js
        assert "'form'" in js

    def test_select_details_uses_prefix(self):
        """Select detail capture must use .{prefix}-select-* selectors."""
        js = build_prefix_aware('ai-testing')
        assert '.ai-testing-select-selection-item' in js
        assert '.ai-testing-select-selection-placeholder' in js

    def test_table_headers_uses_prefix(self):
        """Table header capture must use .{prefix}-table th."""
        js = build_prefix_aware('ai-testing')
        assert '.ai-testing-table th' in js

    def test_dropdown_options_uses_prefix(self):
        """Dropdown options capture must use .{prefix}-select-dropdown."""
        js = build_prefix_aware('ai-testing')
        assert '.ai-testing-select-dropdown' in js
        assert '.ai-testing-select-item' in js

    def test_inputs_uses_prefix(self):
        """Input capture must use .{prefix}-input and .{prefix}-form-item."""
        js = build_prefix_aware('ai-testing')
        assert '.ai-testing-input' in js
        assert '.ai-testing-form-item' in js


class TestLegacyAuditJs:
    """Tests for _build_legacy_audit_js — backward compatibility path."""

    def test_has_hardcoded_ant_selectors(self):
        """Legacy JS must preserve .ant-* selectors for backward compat."""
        js = build_legacy()
        assert '.ant-select' in js
        assert '.ant-table' in js

    def test_has_hardcoded_el_selectors(self):
        """Legacy JS must preserve .el-* selectors for backward compat."""
        js = build_legacy()
        assert '.el-select' in js
        assert '.el-table' in js

    def test_has_return_statement(self):
        """Legacy JS must have a return statement."""
        js = build_legacy()
        assert 'return r;' in js


class TestDispatchLogic:
    """Tests for _build_inline_audit_js dispatch — the public entry point."""

    def test_none_prefix_dispatches_to_legacy(self):
        """css_prefix=None must dispatch to legacy (hardcoded selectors)."""
        js = build_inline(None)
        assert '.ant-select' in js, 'None prefix should use legacy hardcoded selectors'

    def test_string_prefix_dispatches_to_prefix_aware(self):
        """css_prefix='ai-testing' must dispatch to prefix-aware path."""
        js = build_inline('ai-testing')
        assert '.ai-testing-select' in js
        assert '.ant-select' not in js, 'string prefix should NOT use legacy selectors'

    def test_empty_string_dispatches_to_legacy(self):
        """css_prefix='' (falsy) must dispatch to legacy."""
        js = build_inline('')
        assert '.ant-select' in js, 'empty string prefix should use legacy'

    def test_ant_prefix(self):
        """css_prefix='ant' should generate .ant-* selectors (not hardcoded, generated)."""
        js = build_inline('ant')
        assert '.ant-select' in js
        assert '.el-select' not in js

    def test_el_prefix(self):
        """css_prefix='el' should generate .el-* selectors."""
        js = build_inline('el')
        assert '.el-select' in js
        assert '.ant-select' not in js


class TestJsValidity:
    """Validate generated JS structure for both paths."""

    @pytest.mark.parametrize("prefix", ["ai-testing", "ant", "el", None])
    def test_js_has_page_info(self, prefix):
        """All paths must capture page_info (url + title)."""
        js = build_inline(prefix)
        assert 'page_info' in js
        assert 'window.location.href' in js
        assert 'document.title' in js

    @pytest.mark.parametrize("prefix", ["ai-testing", "ant", "el", None])
    def test_js_has_isvisible_helper(self, prefix):
        """All paths must define the isVisible helper function."""
        js = build_inline(prefix)
        assert 'isVisible' in js

    @pytest.mark.parametrize("prefix", ["ai-testing", "ant", "el", None])
    def test_js_has_counts_dict(self, prefix):
        """All paths must define a counts dict for selector counting."""
        js = build_inline(prefix)
        assert 'counts' in js or 'countAll' in js

    @pytest.mark.parametrize("prefix", ["ai-testing", "ant", "el", None])
    def test_js_has_return_r(self, prefix):
        """All paths must return the result object r."""
        js = build_inline(prefix)
        assert 'return r;' in js


if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short'])
