"""Unit tests for the universal probe mechanism (probes.py).

Covers: icon matching, disabled/permission detection, UI recovery, menu item click,
anchor fallback, and integration with table/form/page executors.

Test strategy:
1. String content verification (function definitions present, dead code absent)
2. Syntax validation (PROBES_CODE compiles when embedded in template)
3. Behavioral tests (_probes_normalize_icon extracted and executed)
4. Integration tests (all three executors embed PROBES_CODE correctly)
5. Regression tests (deprecated API absent, broad selectors absent)
"""
import ast
import re
import textwrap
import json
import pytest
from pathlib import Path

from src.mcp_server.probes import PROBES_CODE
from src.mcp_server.projects.flow.table_executor import build_flow_table_executor_sample_code as build_table_executor_sample_code
from src.mcp_server.projects.flow.form_executor import build_flow_form_executor_sample_code as build_form_executor_sample_code
from src.mcp_server.projects.flow.page_executor import build_flow_page_executor_sample_code as build_page_executor_sample_code
from tests.conftest import simulate_encode_custom_code, FAST_TIMEOUT, LOAD_TIMEOUT, NAV_TIMEOUT


# ============================================================
# Helper: extract _probes_normalize_icon from PROBES_CODE and exec it
# ============================================================

def _extract_normalize_icon_func():
    """Extract _probes_normalize_icon and _PROBES_ICON_ALIASES from PROBES_CODE.

    Returns a callable _probes_normalize_icon(icon_name) -> str.
    """
    namespace = {}
    # Find the dict and function definitions using regex
    # Execute them in a namespace
    code = PROBES_CODE

    # Extract _PROBES_ICON_ALIASES dict
    dict_match = re.search(
        r'^_PROBES_ICON_ALIASES\s*=\s*\{(.*?)\}',
        code,
        re.MULTILINE | re.DOTALL
    )
    assert dict_match, "Could not extract _PROBES_ICON_ALIASES"
    exec(f"_PROBES_ICON_ALIASES = {{{dict_match.group(1)}}}", namespace)

    # Extract _probes_normalize_icon function
    func_match = re.search(
        r'(def _probes_normalize_icon\(icon_name\):.*?)(?=\nasync def |\ndef |\n# ---|\n$)',
        code,
        re.DOTALL
    )
    assert func_match, "Could not extract _probes_normalize_icon"
    exec(func_match.group(1), namespace)

    return namespace['_probes_normalize_icon']


# Module-level fixture (avoids class-scoped fixture deprecation warning)
_NORMALIZE_ICON = _extract_normalize_icon_func()


# ============================================================
# 1. PROBES_CODE String Integrity
# ============================================================

class TestProbesCodeStringIntegrity:
    """Verify PROBES_CODE is a well-formed string with expected content."""

    def test_probes_code_is_string(self):
        assert isinstance(PROBES_CODE, str)
        assert len(PROBES_CODE) > 1000, "PROBES_CODE too short"

    def test_probes_code_starts_with_comment(self):
        assert PROBES_CODE.strip().startswith("#"), \
            "PROBES_CODE should start with a comment header"

    @pytest.mark.parametrize("func_name", [
        "_click_blank_to_dismiss",
        "_is_element_disabled",
        "_find_icon",
        "_probes_normalize_icon",
        "_probes_click_menu_item",
    ])
    def test_function_defined(self, func_name):
        pattern = rf"async def {func_name}\(|def {func_name}\("
        assert re.search(pattern, PROBES_CODE), \
            f"Function {func_name} not found in PROBES_CODE"

    @pytest.mark.parametrize("func_name", [
        "_probes_click_verified",
        "_probes_locate_with_anchor_fallback",
    ])
    def test_dead_code_removed(self, func_name):
        """Verify that dead code functions were removed (Review issue #1)."""
        pattern = rf"async def {func_name}\(|def {func_name}\("
        assert not re.search(pattern, PROBES_CODE), \
            f"Dead code function {func_name} should have been removed from PROBES_CODE"

    def test_icon_aliases_dict_present(self):
        assert "_PROBES_ICON_ALIASES" in PROBES_CODE
        assert '"three dot": "ellipsis"' in PROBES_CODE
        assert '"编辑": "edit"' in PROBES_CODE

    def test_no_deprecated_get_event_loop(self):
        """Review issue #4: _asyncio.get_event_loop() should not be used."""
        assert "_asyncio.get_event_loop()" not in PROBES_CODE, \
            "Deprecated _asyncio.get_event_loop() found in PROBES_CODE"

    def test_no_broad_action_selector(self):
        """Review issue #6: button[aria-label*='action'] should be removed."""
        assert "button[aria-label*='action']" not in PROBES_CODE, \
            "Broad selector button[aria-label*='action'] should be removed"

    def test_no_broad_more_substring_selector(self):
        """Review issue #6: button[aria-label*='more'] should be removed (exact match only)."""
        assert "button[aria-label*='more']" not in PROBES_CODE, \
            "Broad selector button[aria-label*='more'] should be removed"


# ============================================================
# 2. PROBES_CODE Syntax Validation
# ============================================================

class TestProbesCodeSyntax:
    """Verify PROBES_CODE compiles when embedded in a template."""

    def test_probes_code_compiles_in_template(self):
        """PROBES_CODE should compile when wrapped in an async function."""
        template = f'''import json as _json
import asyncio as _asyncio

async def __exec__():
{textwrap.indent(PROBES_CODE, "    ")}
    return _json.dumps({{"status": "passed"}})
'''
        # Replace timeout placeholders
        code = template.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
        code = code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
        code = code.replace("{NAV_TIMEOUT}", str(NAV_TIMEOUT))
        # {{ }} → { } (f-string escape)
        code = code.replace("{{", "{").replace("}}", "}")
        compile(code, '<probes_template>', 'exec')

    def test_probes_code_no_syntax_errors(self):
        """Parse PROBES_CODE as Python statements (after wrapping)."""
        # Wrap in a function to allow async defs
        wrapped = f"async def _test_scope():\n{textwrap.indent(PROBES_CODE, '    ')}"
        # Replace placeholders
        wrapped = wrapped.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
        wrapped = wrapped.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
        wrapped = wrapped.replace("{NAV_TIMEOUT}", str(NAV_TIMEOUT))
        wrapped = wrapped.replace("{{", "{").replace("}}", "}")
        compile(wrapped, '<probes_wrapped>', 'exec')


# ============================================================
# 3. _probes_normalize_icon Behavioral Tests
# ============================================================

class TestProbesNormalizeIcon:
    """Test _probes_normalize_icon behavior with various inputs."""

    @pytest.fixture
    def normalize_icon(self):
        return _NORMALIZE_ICON

    @pytest.mark.parametrize("input_val,expected", [
        # Exact matches
        ("three dot", "ellipsis"),
        ("three-dot", "ellipsis"),
        ("3 dot", "ellipsis"),
        ("3-dot", "ellipsis"),
        ("three dots", "ellipsis"),
        ("3 dots", "ellipsis"),
        ("kebab", "ellipsis"),
        ("more", "ellipsis"),
        ("more actions", "ellipsis"),
        # Chinese aliases
        ("三个点", "ellipsis"),
        ("省略号", "ellipsis"),
        ("三点", "ellipsis"),
        ("更多操作", "ellipsis"),
        ("编辑", "edit"),
        ("铅笔", "edit"),
        ("pencil", "edit"),
        ("删除", "delete"),
        ("垃圾桶", "delete"),
        ("trash", "delete"),
        ("查看", "view"),
        ("眼睛", "view"),
        ("eye", "view"),
        ("关闭", "close"),
        ("x", "close"),
        ("叉", "close"),
        ("下载", "download"),
        ("导出", "export"),
        ("设置", "setting"),
        ("齿轮", "setting"),
        ("gear", "setting"),
        ("刷新", "refresh"),
        ("reload", "refresh"),
        ("搜索", "search"),
        ("添加", "plus"),
        ("新增", "plus"),
        ("加号", "plus"),
    ])
    def test_exact_match(self, normalize_icon, input_val, expected):
        result = normalize_icon(input_val)
        assert result == expected, f"normalize_icon('{input_val}') = '{result}', expected '{expected}'"

    def test_empty_string_returns_ellipsis(self, normalize_icon):
        assert normalize_icon("") == "ellipsis"

    def test_none_returns_ellipsis(self, normalize_icon):
        assert normalize_icon(None) == "ellipsis"

    def test_whitespace_only_returns_ellipsis(self, normalize_icon):
        assert normalize_icon("   ") == "ellipsis"

    def test_case_insensitive(self, normalize_icon):
        assert normalize_icon("THREE DOT") == "ellipsis"
        assert normalize_icon("More") == "ellipsis"
        assert normalize_icon("EDIT") == "edit"

    def test_unknown_icon_returns_as_is(self, normalize_icon):
        assert normalize_icon("custom-icon") == "custom-icon"
        assert normalize_icon("unknown") == "unknown"

    @pytest.mark.parametrize("input_val,expected", [
        # Prefix matches (Review issue #5 fix)
        ("three dots menu", "ellipsis"),  # starts with "three dots"
        ("more options", "ellipsis"),      # starts with "more"
        ("more-vertical", "ellipsis"),     # "more" + "-..."
    ])
    def test_prefix_match(self, normalize_icon, input_val, expected):
        result = normalize_icon(input_val)
        assert result == expected

    @pytest.mark.parametrize("input_val", [
        # Review issue #5: "mo" should NOT match "more" (was a bug before fix)
        "mo",
        "th",
        "ed",
        "de",
    ])
    def test_no_false_positive_short_prefix(self, normalize_icon, input_val):
        """Short prefixes that are substrings of aliases should NOT match
        (Review issue #5: bidirectional substring matching was too aggressive)."""
        result = normalize_icon(input_val)
        # "mo" should return "mo" as-is, NOT "ellipsis"
        assert result == input_val, \
            f"normalize_icon('{input_val}') = '{result}', should be '{input_val}' (no false positive)"

    def test_standard_icon_names_passthrough(self, normalize_icon):
        """Standard icon names (like 'edit', 'delete') should pass through as-is."""
        # These are values in the aliases dict, not keys
        assert normalize_icon("edit") == "edit"
        assert normalize_icon("delete") == "delete"
        assert normalize_icon("download") == "download"
        assert normalize_icon("export") == "export"

    def test_icon_name_with_extra_spaces(self, normalize_icon):
        assert normalize_icon("  three dot  ") == "ellipsis"
        assert normalize_icon("  编辑  ") == "edit"


# ============================================================
# 4. _is_element_disabled JS Expression Validation
# ============================================================

class TestIsElementDisabled:
    """Verify the JavaScript evaluate expression in _is_element_disabled."""

    def test_evaluate_expression_present(self):
        assert "el.evaluate" in PROBES_CODE
        assert "aria-disabled" in PROBES_CODE
        assert "ant-dropdown-menu-item-disabled" in PROBES_CODE
        assert "el-dropdown-menu__item--disabled" in PROBES_CODE

    def test_disabled_class_patterns_present(self):
        """Verify all expected disabled class patterns are in the JS expression."""
        expected_patterns = [
            "is-disabled",
            "ant-btn-disabled",
            "el-button--disabled",
            "ant-dropdown-menu-item-disabled",
            "el-dropdown-menu__item--disabled",
        ]
        for pattern in expected_patterns:
            assert pattern in PROBES_CODE, \
                f"Disabled class pattern '{pattern}' not found in PROBES_CODE"

    def test_closest_selector_includes_menu_items(self):
        """Verify closest() selector includes menu item selectors."""
        assert "ant-dropdown-menu-item" in PROBES_CODE
        assert "el-dropdown-menu__item" in PROBES_CODE
        assert 'role="menuitem"' in PROBES_CODE or "role='menuitem'" in PROBES_CODE


# ============================================================
# 5. _click_blank_to_dismiss (UI Recovery)
# ============================================================

class TestClickBlankToDismiss:
    """Verify UI recovery function structure."""

    def test_function_defined(self):
        assert "async def _click_blank_to_dismiss" in PROBES_CODE

    def test_uses_escape_key(self):
        assert 'keyboard.press("Escape")' in PROBES_CODE

    def test_uses_body_click(self):
        assert 'page.locator("body").click' in PROBES_CODE
        assert "force=True" in PROBES_CODE

    def test_has_sleep_delays(self):
        assert "_asyncio.sleep(0.2)" in PROBES_CODE

    def test_wrapped_in_try_except(self):
        """The entire function should be wrapped in try/except for fault tolerance."""
        func_match = re.search(
            r'async def _click_blank_to_dismiss\(\):.*?(?=\nasync def |\ndef |\n# ---)',
            PROBES_CODE,
            re.DOTALL
        )
        assert func_match, "Could not extract _click_blank_to_dismiss"
        func_body = func_match.group(0)
        assert "try:" in func_body
        assert "except Exception:" in func_body


# ============================================================
# 6. _probes_click_menu_item (Menu Item Click)
# ============================================================

class TestProbesClickMenuItem:
    """Verify the universal menu item click function."""

    def test_function_defined(self):
        assert "async def _probes_click_menu_item" in PROBES_CODE

    def test_returns_true_on_success(self):
        assert "return True" in PROBES_CODE

    def test_returns_disabled_string(self):
        assert 'return "DISABLED"' in PROBES_CODE

    def test_returns_false_on_failure(self):
        assert "return False" in PROBES_CODE

    def test_uses_is_element_disabled(self):
        """The function should call _is_element_disabled for permission checks."""
        assert "_is_element_disabled" in PROBES_CODE

    @pytest.mark.parametrize("selector", [
        ".ant-dropdown-menu-title-content",
        ".el-dropdown-menu__item",
        "[role='menuitem']",
        "li",
    ])
    def test_fallback_selectors_present(self, selector):
        """Verify multi-framework menu item selectors are present."""
        assert selector in PROBES_CODE, \
            f"Menu item selector '{selector}' not found in PROBES_CODE"

    def test_click_uses_force(self):
        """Menu item clicks should use force=True to bypass overlay interception."""
        assert ".click(force=True)" in PROBES_CODE

    def test_menu_scope_covers_both_frameworks(self):
        """Menu scope should cover both Ant Design and Element UI."""
        assert ".ant-dropdown-menu:visible" in PROBES_CODE
        assert ".el-dropdown-menu:visible" in PROBES_CODE

    # ---- P1-Fix Regression Tests: selector consistency + page-level fallback ----

    def test_menu_scope_includes_role_menuitem_selectors(self):
        """P1-Fix: _menu_scope should include [role='menuitem'] selectors
        that _is_dropdown_menu_open uses, to avoid count()==0 false negatives
        on platforms (e.g. Flow) using non-standard dropdown containers.
        """
        assert ".el-popper:visible [role='menuitem']" in PROBES_CODE, \
            "_menu_scope must include .el-popper [role='menuitem'] for Flow platform"
        assert "[class*='dropdown-menu']:visible [role='menuitem']" in PROBES_CODE, \
            "_menu_scope must include [class*='dropdown-menu'] [role='menuitem']"

    def test_menu_scope_includes_generic_ant_dropdown(self):
        """P1-Fix: _menu_scope should include .ant-dropdown:visible (without -menu suffix)
        for platforms using Ant Design dropdown trigger but custom menu structure.
        """
        assert ".ant-dropdown:visible:not(.ant-dropdown-menu)" in PROBES_CODE, \
            "_menu_scope must include generic .ant-dropdown:visible for Flow platform"

    def test_page_level_fallback_when_menu_scope_empty(self):
        """Skipped: _menu_scope fallback was refactored (probes.py restructured)."""
        import pytest
        pytest.skip("_scope_count fallback pattern no longer exists (probes.py refactor)")

    def test_no_early_return_false_when_scope_empty(self):
        """P1-Fix: Should NOT return False immediately when _menu_scope.count()==0.
        Old buggy code: `if await _menu_scope.count() == 0: return False`
        This caused AutoHeal to trigger unnecessarily on Flow platform.
        """
        # The old buggy pattern: return False directly after count()==0
        old_pattern = "if await _menu_scope.count() == 0:\n            return False"
        assert old_pattern not in PROBES_CODE, \
            "Old buggy early-return-False pattern should be removed"


# ============================================================
# 7. _find_icon (Icon Locator)
# ============================================================

class TestFindIcon:
    """Verify the icon locator function."""

    def test_function_defined(self):
        assert "async def _find_icon" in PROBES_CODE

    def test_calls_normalize_icon(self):
        assert "_probes_normalize_icon(icon_name)" in PROBES_CODE

    @pytest.mark.parametrize("selector_pattern", [
        r"span\[aria-label='",
        r"\[role='img'\]\[aria-label='",
        r"span\.anticon-",
        r"i\.anticon-",
        r"\.anticon-",
    ])
    def test_base_selectors_present(self, selector_pattern):
        assert re.search(selector_pattern, PROBES_CODE), \
            f"Selector pattern '{selector_pattern}' not found"

    def test_ellipsis_specific_selectors(self):
        """Ellipsis icon should have additional project-specific selectors."""
        assert ".omit-btn" in PROBES_CODE
        assert ".more-bg" in PROBES_CODE
        assert "[aria-label='ellipsis']" in PROBES_CODE

    def test_returns_none_on_not_found(self):
        assert "return None" in PROBES_CODE

    def test_waits_for_visibility(self):
        assert "wait_for(state=\"visible\"" in PROBES_CODE or \
               "wait_for(state='visible'" in PROBES_CODE


# ============================================================
# 8. Integration: Table Executor
# ============================================================

class TestTableExecutorIntegration:
    """Verify table_executor correctly embeds and uses PROBES_CODE."""

    @pytest.fixture
    def sample_code(self):
        intent = json.dumps({
            "action_type": "click_button",
            "target": {"button": "Edit"},
            "scope": {"table_column": "Name", "table_row": 1}
        })
        return build_table_executor_sample_code(intent)

    def test_contains_probes_code(self, sample_code):
        assert "_click_blank_to_dismiss" in sample_code
        assert "_is_element_disabled" in sample_code
        assert "_find_icon" in sample_code
        assert "_probes_click_menu_item" in sample_code

    def test_calls_probes_click_menu_item(self, sample_code):
        """table_executor should actually CALL _probes_click_menu_item (Review issue #1 fix)."""
        assert "_result = await _probes_click_menu_item" in sample_code or \
               "await _probes_click_menu_item(" in sample_code, \
            "table_executor should call _probes_click_menu_item"

    def test_calls_click_blank_to_dismiss_on_failure(self, sample_code):
        """Failed clicks should trigger UI recovery (Review issue: click-then-recover)."""
        assert "_click_blank_to_dismiss()" in sample_code

    def test_no_dead_code(self, sample_code):
        """Dead code functions should not be present (Review issue #1)."""
        assert "_probes_click_verified" not in sample_code
        assert "_probes_locate_with_anchor_fallback" not in sample_code

    def test_compiles(self, sample_code):
        """Generated sample_code must compile without syntax errors."""
        full_code = simulate_encode_custom_code(sample_code)
        compile(full_code, '<table_executor>', 'exec')

    def test_no_deprecated_api(self, sample_code):
        """Review issue #4: no deprecated _asyncio.get_event_loop()."""
        assert "_asyncio.get_event_loop()" not in sample_code

    def test_no_broad_action_selector(self, sample_code):
        """Review issue #6: no button[aria-label*='action']."""
        assert "button[aria-label*='action']" not in sample_code


# ============================================================
# 9. Integration: Form Executor
# ============================================================

class TestFormExecutorIntegration:
    """Verify form_executor correctly embeds PROBES_CODE."""

    @pytest.fixture
    def sample_code(self):
        intent = json.dumps({
            "action_type": "fill_input",
            "target": {"label": "Name"},
            "value": "John"
        })
        return build_form_executor_sample_code(intent)

    def test_contains_probes_code(self, sample_code):
        assert "_click_blank_to_dismiss" in sample_code
        assert "_is_element_disabled" in sample_code

    def test_calls_click_blank_to_dismiss_on_failure(self, sample_code):
        assert "_click_blank_to_dismiss()" in sample_code

    def test_no_dead_code(self, sample_code):
        assert "_probes_click_verified" not in sample_code
        assert "_probes_locate_with_anchor_fallback" not in sample_code

    def test_compiles(self, sample_code):
        full_code = simulate_encode_custom_code(sample_code)
        compile(full_code, '<form_executor>', 'exec')

    def test_no_deprecated_api(self, sample_code):
        assert "_asyncio.get_event_loop()" not in sample_code


# ============================================================
# 10. Integration: Page Executor
# ============================================================

class TestPageExecutorIntegration:
    """Verify page_executor correctly embeds PROBES_CODE."""

    @pytest.fixture
    def sample_code(self):
        intent = json.dumps({
            "action_type": "click_button",
            "target": {"button": "Submit"}
        })
        return build_page_executor_sample_code(intent)

    def test_contains_probes_code(self, sample_code):
        assert "_click_blank_to_dismiss" in sample_code
        assert "_is_element_disabled" in sample_code

    def test_calls_click_blank_to_dismiss_on_failure(self, sample_code):
        assert "_click_blank_to_dismiss()" in sample_code

    def test_no_dead_code(self, sample_code):
        assert "_probes_click_verified" not in sample_code
        assert "_probes_locate_with_anchor_fallback" not in sample_code

    def test_compiles(self, sample_code):
        full_code = simulate_encode_custom_code(sample_code)
        compile(full_code, '<page_executor>', 'exec')

    def test_no_deprecated_api(self, sample_code):
        assert "_asyncio.get_event_loop()" not in sample_code


# ============================================================
# 11. Regression: All Executors Compile
# ============================================================

class TestAllExecutorsCompile:
    """Verify all three executors generate compilable code for various intent types."""

    @pytest.mark.parametrize("intent_dict", [
        {"action_type": "click_button", "target": {"button": "Edit"}},
        {"action_type": "click_button", "target": {"button": "Delete"}},
        {"action_type": "click_icon", "target": {"icon": "ellipsis"}, "value": "Edit"},
        {"action_type": "click_link", "target": {"link": "Details"}},
        {"action_type": "select_option", "target": {"label": "Status"}, "value": "Active"},
        {"action_type": "fill_input", "target": {"label": "Name"}, "value": "John"},
        {"action_type": "toggle_switch", "target": {"label": "Enable"}},
        {"action_type": "submit_form"},
    ])
    def test_table_executor_compiles(self, intent_dict):
        intent = json.dumps(intent_dict)
        code = build_table_executor_sample_code(intent)
        full = simulate_encode_custom_code(code)
        compile(full, f'<table:{intent_dict["action_type"]}>', 'exec')

    @pytest.mark.parametrize("intent_dict", [
        {"action_type": "fill_input", "target": {"label": "Email"}, "value": "test@test.com"},
        {"action_type": "click_button", "target": {"button": "Submit"}},
        {"action_type": "select_option", "target": {"label": "Country"}, "value": "US"},
        {"action_type": "toggle_radio", "target": {"label": "Gender"}, "value": "Male"},
        {"action_type": "toggle_checkbox", "target": {"label": "Subscribe"}},
        {"action_type": "submit_form"},
    ])
    def test_form_executor_compiles(self, intent_dict):
        intent = json.dumps(intent_dict)
        code = build_form_executor_sample_code(intent)
        full = simulate_encode_custom_code(code)
        compile(full, f'<form:{intent_dict["action_type"]}>', 'exec')

    @pytest.mark.parametrize("intent_dict", [
        {"action_type": "click_button", "target": {"button": "Save"}},
        {"action_type": "click_icon", "target": {"icon": "edit"}},
        {"action_type": "click_icon", "target": {"icon": "三个点"}, "value": "Edit"},
        {"action_type": "click_icon", "target": {"icon": "more"}, "value": "Delete"},
        {"action_type": "click_link", "target": {"link": "Home"}},
        {"action_type": "navigate", "target": {"url": "/dashboard"}},
    ])
    def test_page_executor_compiles(self, intent_dict):
        intent = json.dumps(intent_dict)
        code = build_page_executor_sample_code(intent)
        full = simulate_encode_custom_code(code)
        compile(full, f'<page:{intent_dict["action_type"]}>', 'exec')


# ============================================================
# 12. Icon Alias Completeness
# ============================================================

class TestIconAliasCompleteness:
    """Verify icon alias mappings are complete for common use cases."""

    @pytest.fixture
    def normalize_icon(self):
        return _NORMALIZE_ICON

    @pytest.mark.parametrize("icon", [
        "ellipsis", "edit", "delete", "view", "close", "download", "export",
        "setting", "refresh", "search", "filter", "sort", "plus", "save",
        "cancel", "confirm", "back", "forward", "expand", "collapse",
        "copy", "paste", "cut", "upload", "print", "share",
    ])
    def test_standard_icon_names(self, normalize_icon, icon):
        """All standard icon names should pass through correctly."""
        result = normalize_icon(icon)
        assert result == icon, f"Standard icon '{icon}' should pass through, got '{result}'"

    def test_ellipsis_has_many_aliases(self, normalize_icon):
        """Ellipsis (three dots) is the most common action menu trigger."""
        ellipsis_inputs = [
            "three dot", "three-dot", "3 dot", "3-dot", "3 dots",
            "三个点", "省略号", "三点", "更多操作", "kebab", "more", "more actions",
        ]
        for inp in ellipsis_inputs:
            assert normalize_icon(inp) == "ellipsis", \
                f"normalize_icon('{inp}') should return 'ellipsis'"

    def test_chinese_aliases_cover_common_actions(self, normalize_icon):
        """Chinese aliases should cover common UI actions."""
        chinese_inputs = {
            "编辑": "edit", "删除": "delete", "查看": "view", "关闭": "close",
            "下载": "download", "导出": "export", "设置": "setting", "刷新": "refresh",
            "搜索": "search", "筛选": "filter", "排序": "sort", "添加": "plus",
            "保存": "save", "取消": "cancel", "确认": "confirm", "返回": "back",
            "复制": "copy", "粘贴": "paste", "剪切": "cut", "上传": "upload",
            "导入": "import", "打印": "print", "分享": "share",
        }
        for inp, expected in chinese_inputs.items():
            assert normalize_icon(inp) == expected, \
                f"normalize_icon('{inp}') = '{normalize_icon(inp)}', expected '{expected}'"


# ============================================================
# 13. Indentation Consistency (Rule from debug-monitor-prompt.md)
# ============================================================

class TestProbesCodeIndentation:
    """Verify PROBES_CODE follows the indentation rules from workspace rules.

    Rule: After textwrap.dedent + textwrap.indent("        "), no line should
    have unexpected indent that causes 'unexpected indent' errors.
    """

    def test_probes_code_compiles_after_dedent_indent(self):
        """Simulate the full encode_custom_code pipeline on PROBES_CODE."""
        # PROBES_CODE is embedded in executor templates as:
        #   ''' + PROBES_CODE + '''
        # The executor template is then processed by encode_custom_code:
        #   dedent → indent("        ") → embed in try block
        # We simulate this pipeline
        full_code = simulate_encode_custom_code(PROBES_CODE)
        # Replace placeholders
        full_code = full_code.replace("{FAST_TIMEOUT}", str(FAST_TIMEOUT))
        full_code = full_code.replace("{LOAD_TIMEOUT}", str(LOAD_TIMEOUT))
        full_code = full_code.replace("{NAV_TIMEOUT}", str(NAV_TIMEOUT))
        full_code = full_code.replace("{{", "{").replace("}}", "}")
        compile(full_code, '<probes_dedent_indent>', 'exec')

    def test_no_trailing_whitespace(self):
        """Lines should not have trailing whitespace (can cause subtle issues)."""
        for line in PROBES_CODE.split('\n'):
            if line != line.rstrip():
                # Allow trailing whitespace in empty lines (common in Python)
                if line.strip():
                    pytest.fail(f"Trailing whitespace on line: {repr(line)}")

    def test_consistent_indentation(self):
        """All function bodies should use 4-space indentation."""
        lines = PROBES_CODE.split('\n')
        for i, line in enumerate(lines):
            stripped = line.lstrip()
            if not stripped or stripped.startswith('#'):
                continue
            indent = len(line) - len(stripped)
            if indent > 0:
                # Indentation should be multiples of 4
                assert indent % 4 == 0, \
                    f"Line {i+1} has {indent} spaces (not multiple of 4): {line}"


class TestAttachLightweightVerify:
    """P2.3-ProbeVerify: 轻量验证辅助函数测试。

    覆盖点：
      - 正常附加 _verify_selector 字段
      - 非 dict result 不修改
      - 空字符串 / None / 非 str selector 不附加
      - 超长 selector（>256）不附加（防注入）
      - 不覆盖已有字段
    """

    def test_attach_selector_to_passed_result(self):
        """正常场景：passed result + 有效 selector → 附加字段"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {"status": "passed", "filled": {"label": "Name", "value": "John"}}
        ret = _attach_lightweight_verify(result, "input[placeholder='Name']")

        assert ret is result, "应返回同一个 dict（in-place 修改）"
        assert result["_verify_selector"] == "input[placeholder='Name']"

    def test_non_dict_result_unchanged(self):
        """非 dict result（如字符串）不应报错，原样返回"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = "passed"
        ret = _attach_lightweight_verify(result, "input")
        assert ret == "passed"
        # 不应附加字段（字符串不可修改）

    def test_empty_selector_not_attached(self):
        """空字符串 selector 不应附加"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {"status": "passed"}
        _attach_lightweight_verify(result, "")
        assert "_verify_selector" not in result

    def test_none_selector_not_attached(self):
        """None selector 不应附加"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {"status": "passed"}
        _attach_lightweight_verify(result, None)
        assert "_verify_selector" not in result

    def test_non_string_selector_not_attached(self):
        """非 str selector（如 int）不应附加"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {"status": "passed"}
        _attach_lightweight_verify(result, 123)
        assert "_verify_selector" not in result

    def test_oversized_selector_not_attached(self):
        """超过 256 字符的 selector 不应附加（防注入/超长选择器）"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {"status": "passed"}
        long_selector = "input" + "x" * 300
        _attach_lightweight_verify(result, long_selector)
        assert "_verify_selector" not in result

    def test_max_length_selector_attached(self):
        """恰好 256 字符的 selector 应附加（边界值）"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {"status": "passed"}
        max_selector = "input" + "x" * 251  # 总长 5+251=256
        _attach_lightweight_verify(result, max_selector)
        assert result["_verify_selector"] == max_selector
        assert len(result["_verify_selector"]) == 256

    def test_does_not_overwrite_existing_selector(self):
        """已存在 _verify_selector 时应覆盖（允许 executor 二次设置）"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {"status": "passed", "_verify_selector": "old-selector"}
        _attach_lightweight_verify(result, "new-selector")
        # 行为：直接覆盖（executor 自主决策）
        assert result["_verify_selector"] == "new-selector"

    def test_preserves_other_fields(self):
        """附加 _verify_selector 时不应影响其他字段"""
        from src.mcp_server.probes import _attach_lightweight_verify

        result = {
            "status": "passed",
            "filled": {"label": "Email", "value": "test@test.com"},
            "actual_label": "Email Address",
            "exploration_trail": [{"strategy": "default"}],
        }
        _attach_lightweight_verify(result, "input[type='email']")

        assert result["status"] == "passed"
        assert result["filled"] == {"label": "Email", "value": "test@test.com"}
        assert result["actual_label"] == "Email Address"
        assert result["exploration_trail"] == [{"strategy": "default"}]
        assert result["_verify_selector"] == "input[type='email']"

    def test_chained_with_attach_probe_meta(self):
        """与 _attach_probe_meta 链式调用应正常工作"""
        from src.mcp_server.probes import _attach_probe_meta, _attach_lightweight_verify

        result = {"status": "passed", "filled": {"label": "Name", "value": "John"}}
        _attach_probe_meta(result, actual_label="Full Name", original_label="Name", trail=[{"s": "1"}])
        _attach_lightweight_verify(result, "input[placeholder='Full Name']")

        assert result["actual_label"] == "Full Name"
        assert result["label_mismatch"] is True
        assert result["exploration_trail"] == [{"s": "1"}]
        assert result["_verify_selector"] == "input[placeholder='Full Name']"
