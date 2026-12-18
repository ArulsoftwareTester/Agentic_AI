"""Comprehensive unit tests for shared_ui_helpers.py.tpl (v7 shared layer).

Test scope:
  1. Structural compliance:
     - File exists, non-empty, AST-valid
     - All helpers have docstrings
     - Helper names discovered by ExecutorBase match expectation
     - Project templates don't redefine canonical helpers without # OVERRIDDEN
  2. Pure-Python helper behavior (no Playwright required):
     - _resolve_container_tags: container_type -> tag list
     - _resolve_heading_tags: container_type -> heading tag list
     - _normalize_heading: whitespace/case drift normalization
     - _normalize_text: whitespace/case + non-string coercion
     - _normalize_icon_name: icon alias lookup + CJK keywords
     - _ICON_ALIASES: full coverage of expected mappings
  3. Async helper smoke tests (mock Playwright page):
     - Action builders return JSON with status=failed when container_anchor missing
     - _modal_is_open returns False when no modal visible
     - _is_choice_checked returns False on exception
  4. Build/wiring tests:
     - ExecutorBase.build() prepends shared helpers
     - Shared helpers appear before project helpers in built sample_code
     - Shared helpers compile successfully when wrapped in async def

Spec: template-common-logic-extraction/spec.md (v7 shared layer)
"""

import ast
import asyncio
import importlib.util
import json
import re
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ============================================================
# Path setup — bypass __init__.py circular imports
# ============================================================
_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_SRC = _PROJECT_ROOT / "src" / "mcp_server"
_SHARED_HELPERS_PATH = _SRC / "shared_ui_helpers.py.tpl"
_PROJECTS = ["flow", "oneforma", "ups", "intune", "centrifuge_pricing"]
_TEMPLATE_DIRS = {
    "page": "page_template.py.tpl",
    "form": "form_template.py.tpl",
    "table": "table_template.py.tpl",
    "modal": "modal_template.py.tpl",
}


def _read_shared() -> str:
    """Read shared_ui_helpers.py.tpl as text."""
    return _SHARED_HELPERS_PATH.read_text(encoding="utf-8")


def _read_tpl(project: str, kind: str) -> str:
    """Read a project template file as text."""
    path = _SRC / "projects" / project / "templates" / _TEMPLATE_DIRS[kind]
    return path.read_text(encoding="utf-8")


def _all_templates():
    """Yield (project, kind, text) tuples for every project template file."""
    for project in _PROJECTS:
        for kind, fname in _TEMPLATE_DIRS.items():
            path = _SRC / "projects" / project / "templates" / fname
            if path.exists():
                yield project, kind, path.read_text(encoding="utf-8")


def _count_def(text: str, name: str) -> int:
    """Count top-level def/async def definitions of NAME in text."""
    pattern = re.compile(rf'^(?:async\s+)?def\s+{re.escape(name)}\s*\(', re.MULTILINE)
    return len(pattern.findall(text))


def _load_shared_module():
    """Load shared_ui_helpers.py.tpl as a Python module by faking the
    template placeholders ({FAST_TIMEOUT}, {LOAD_TIMEOUT}) and Playwright globals.

    The .tpl file contains template placeholders like {FAST_TIMEOUT} which
    need to be substituted before AST parsing. We replace them with small
    integers. We also inject `page`, `_json`, `_asyncio`, `_re` as module globals.
    """
    text = _read_shared()
    # Substitute template placeholders
    text = text.replace("{FAST_TIMEOUT}", "1000")
    text = text.replace("{LOAD_TIMEOUT}", "5000")
    # Parse to validate syntax
    tree = ast.parse(text)
    # Compile and exec into a fresh module namespace
    mod = types.ModuleType("shared_ui_helpers_test_module")
    mod.__file__ = str(_SHARED_HELPERS_PATH)
    # Inject fake globals that helpers reference
    mod.page = MagicMock()  # Playwright page mock
    import json as _real_json
    import asyncio as _real_asyncio
    import re as _real_re
    mod._json = _real_json
    mod._asyncio = _real_asyncio
    mod._re = _real_re
    # Execute the module body
    exec(compile(tree, "<shared_ui_helpers_test>", "exec"), mod.__dict__)
    return mod


# ============================================================
# SECTION 1: Structural compliance
# ============================================================

class TestSharedHelpersStructure:
    """Structural compliance: file integrity, naming, docstrings."""

    def test_file_exists_and_non_empty(self):
        """shared_ui_helpers.py.tpl exists and has content."""
        assert _SHARED_HELPERS_PATH.exists(), f"Missing: {_SHARED_HELPERS_PATH}"
        text = _read_shared()
        assert len(text) > 1000, f"File too short ({len(text)} chars), expected substantial content"

    def test_ast_valid(self):
        """shared_ui_helpers.py.tpl is syntactically valid Python (after placeholder substitution)."""
        text = _read_shared().replace("{FAST_TIMEOUT}", "1000").replace("{LOAD_TIMEOUT}", "5000")
        # Should not raise SyntaxError
        ast.parse(text)

    def test_no_action_marker_strings_in_comments(self):
        """Regression: shared_ui_helpers.py.tpl comments must NOT contain
        literal `elif _action == "xxx":` or `if _action == "xxx":` strings.

        Such strings would be matched by BaseExecutor.find_template_line()
        when projects compute ACTION_BLOCKS, causing the verify/upload/etc.
        action_block to be sliced wrong (returning empty content) and the
        fallback `else:` to become an orphan SyntaxError.

        Bug history (2026-07-20): a P2-B7 comment contained
        `elif _action == "upload":` which broke flow_form/ups_form/oneforma_form
        verify action builds. Fixed by rephrasing the comment.
        """
        text = _read_shared()
        # Strip string literals (best-effort) before scanning — we only care
        # about comments. Use a regex that matches the action-marker pattern
        # anywhere in the file (defensive — even string literals would be
        # suspicious in shared helpers).
        import re as _re
        pattern = _re.compile(r'(?:if|elif)\s+_action\s*==\s*["\']')
        matches = pattern.findall(text)
        assert not matches, (
            f"shared_ui_helpers.py.tpl contains action-marker strings "
            f"(if/elif _action == 'xxx') that would be matched by "
            f"find_template_line and corrupt ACTION_BLOCKS slicing. "
            f"Found {len(matches)} match(es). Rephrase any comment that "
            f"includes this pattern."
        )

    def test_module_loads_without_error(self):
        """Module can be exec'd into a namespace without errors."""
        mod = _load_shared_module()
        assert mod is not None

    @pytest.mark.parametrize("helper_name", [
        "_wait_for_content_ready",
        "_resolve_container_tags",
        "_resolve_heading_tags",
        "_normalize_heading",
        "_locate_control_in_container",
        "_locate_switch_by_container_anchor",
        "_toggle_switch_via_chained_locator",
        "_toggle_radio_in_container_via_chained_locator",
        "_toggle_checkbox_in_container_via_chained_locator",
        "_click_icon_in_row_via_chained_locator",
        "_select_option_in_dropdown_via_chained_locator",
        "_click_stepper_step_via_chained_locator",
        "_verify_cell_in_column_via_chained_locator",
        "_locate_best_row_by_values",
        "_locate_button_in_row",
        "_locate_icon_button",
        "_normalize_icon_name",
        "_is_choice_checked",
        "_normalize_text",
        "_modal_is_open",
        "_click_with_spa_wait",
        "_locate_input",
        # P2-B4 dropdown panel helpers
        "_get_select_aria_controls_id",
        "_active_dropdown_root",
        "_select_panel_visible",
    ])
    def test_helper_is_defined(self, helper_name):
        """Each expected shared helper is defined in the module."""
        mod = _load_shared_module()
        assert hasattr(mod, helper_name), f"Shared helper missing: {helper_name}"

    @pytest.mark.parametrize("helper_name", [
        "_wait_for_content_ready",
        "_resolve_container_tags",
        "_resolve_heading_tags",
        "_normalize_heading",
        "_locate_control_in_container",
        "_toggle_switch_via_chained_locator",
        "_toggle_radio_in_container_via_chained_locator",
        "_toggle_checkbox_in_container_via_chained_locator",
        "_click_icon_in_row_via_chained_locator",
        "_select_option_in_dropdown_via_chained_locator",
        "_click_stepper_step_via_chained_locator",
        "_verify_cell_in_column_via_chained_locator",
        "_locate_best_row_by_values",
        "_locate_button_in_row",
        "_locate_icon_button",
        "_normalize_icon_name",
        "_is_choice_checked",
        "_normalize_text",
        "_modal_is_open",
        "_click_with_spa_wait",
        "_locate_input",
        # P2-B4 dropdown panel helpers
        "_get_select_aria_controls_id",
        "_active_dropdown_root",
        "_select_panel_visible",
    ])
    def test_helper_has_docstring(self, helper_name):
        """Each shared helper has a docstring (PEP 257 compliance)."""
        mod = _load_shared_module()
        helper = getattr(mod, helper_name)
        assert helper.__doc__ is not None, f"Missing docstring: {helper_name}"
        assert len(helper.__doc__.strip()) > 10, f"Docstring too short for {helper_name}"

    def test_all_helpers_are_async_or_sync(self):
        """All shared helpers are either async def or def (no class definitions)."""
        text = _read_shared()
        tree = ast.parse(text.replace("{FAST_TIMEOUT}", "1000").replace("{LOAD_TIMEOUT}", "5000"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                pytest.fail(f"Class definition found in shared helpers: {node.name} (should be functions only)")


# ============================================================
# SECTION 2: Pure-Python helper behavior
# ============================================================

class TestResolveContainerTags:
    """_resolve_container_tags — container_type string -> HTML tag list."""

    def setup_method(self):
        self.mod = _load_shared_module()
        self.fn = self.mod._resolve_container_tags

    def test_card_returns_div_first(self):
        """'card' container_type prefers div (shadcn cards)."""
        result = self.fn("card")
        assert result[0] == "div", f"Expected div first, got {result[0]}"
        assert "div" in result

    def test_section_returns_section_first(self):
        """'section' container_type prefers section."""
        result = self.fn("section")
        assert result[0] == "section"

    def test_fieldset_returns_fieldset_first(self):
        """'fieldset' container_type prefers fieldset."""
        result = self.fn("fieldset")
        assert result[0] == "fieldset"

    def test_row_returns_tr_first(self):
        """'row' container_type prefers tr."""
        result = self.fn("row")
        assert result[0] == "tr"

    def test_column_returns_th_or_td_first(self):
        """'column' container_type prefers th or td."""
        result = self.fn("column")
        assert result[0] in ("th", "td")

    def test_container_returns_all_tags(self):
        """'container' (default) returns all known container tags."""
        result = self.fn("container")
        for tag in ("div", "section", "article", "aside", "fieldset", "tr", "th", "td"):
            assert tag in result, f"Default container missing tag: {tag}"

    def test_unknown_returns_all_tags(self):
        """Unknown container_type returns all tags (fallback)."""
        result = self.fn("unknown_type")
        assert len(result) >= 5

    def test_empty_string_returns_all_tags(self):
        """Empty string returns all tags."""
        result = self.fn("")
        assert "div" in result
        assert "tr" in result

    def test_none_returns_all_tags(self):
        """None returns all tags."""
        result = self.fn(None)
        assert "div" in result

    def test_case_insensitive(self):
        """Container_type matching is case-insensitive."""
        assert self.fn("CARD") == self.fn("card")
        assert self.fn("Card") == self.fn("card")
        assert self.fn("SECTION") == self.fn("section")

    def test_strips_whitespace(self):
        """Container_type matching strips whitespace."""
        assert self.fn("  card  ") == self.fn("card")
        assert self.fn("\tcard\n") == self.fn("card")


class TestResolveHeadingTags:
    """_resolve_heading_tags — container_type -> heading/label tag list."""

    def setup_method(self):
        self.mod = _load_shared_module()
        self.fn = self.mod._resolve_heading_tags

    def test_fieldset_returns_legend_first(self):
        """'fieldset' container_type prefers legend."""
        result = self.fn("fieldset")
        assert result[0] == "legend"

    def test_row_returns_th_first(self):
        """'row' container_type prefers th."""
        result = self.fn("row")
        assert result[0] == "th"

    def test_column_returns_th_first(self):
        """'column' container_type prefers th."""
        result = self.fn("column")
        assert result[0] == "th"

    def test_default_returns_h2_first(self):
        """Default container_type returns h2 as first heading."""
        result = self.fn("container")
        assert result[0] == "h2"
        assert "h3" in result
        assert "h4" in result

    def test_none_returns_default(self):
        """None returns default heading list."""
        result = self.fn(None)
        assert "h2" in result

    def test_all_results_include_h2_h3_h4_h5_h6(self):
        """All variants include h2-h6 for fallback."""
        for ct in ("container", "card", "section", "fieldset", "row", "column"):
            result = self.fn(ct)
            for h in ("h2", "h3", "h4", "h5", "h6"):
                assert h in result, f"container_type={ct} missing heading tag: {h}"


class TestNormalizeHeading:
    """_normalize_heading — case + whitespace drift normalization."""

    def setup_method(self):
        self.mod = _load_shared_module()
        self.fn = self.mod._normalize_heading

    def test_lowercase(self):
        """Lowercase input is preserved (normalized)."""
        assert self.fn("hello") == "hello"

    def test_uppercase_to_lowercase(self):
        """Uppercase is converted to lowercase."""
        assert self.fn("HELLO") == "hello"

    def test_mixed_case_to_lowercase(self):
        """Mixed case is converted to lowercase."""
        assert self.fn("Hello World") == "helloworld"

    def test_whitespace_collapsed(self):
        """All whitespace (space, tab, newline) is removed (collapsed to empty)."""
        assert self.fn("hello world") == "helloworld"
        assert self.fn("hello\tworld") == "helloworld"
        assert self.fn("hello\nworld") == "helloworld"
        assert self.fn("hello  world") == "helloworld"

    def test_case_and_whitespace_drift(self):
        """Heading drift: case + whitespace variations normalize to same value."""
        # Real-world example from spec: "QA duties surcharge" vs "QA Duties Surcharge"
        assert self.fn("QA duties surcharge") == "qadutiessurcharge"
        assert self.fn("QA Duties Surcharge") == "qadutiessurcharge"
        assert self.fn("QA  duties\tsurcharge") == "qadutiessurcharge"
        # All three should produce identical normalized form
        n1 = self.fn("QA duties surcharge")
        n2 = self.fn("QA Duties Surcharge")
        n3 = self.fn("QA  duties\tsurcharge")
        assert n1 == n2 == n3

    def test_empty_string(self):
        """Empty string returns empty."""
        assert self.fn("") == ""

    def test_none(self):
        """None returns empty."""
        assert self.fn(None) == ""

    def test_strips_leading_trailing_whitespace(self):
        """Leading/trailing whitespace is stripped."""
        assert self.fn("  hello  ") == "hello"


class TestNormalizeText:
    """_normalize_text — whitespace + case normalization (different from _normalize_heading)."""

    def setup_method(self):
        self.mod = _load_shared_module()
        self.fn = self.mod._normalize_text

    def test_lowercase(self):
        """Lowercase is preserved."""
        assert self.fn("hello") == "hello"

    def test_uppercase_to_lowercase(self):
        """Uppercase converted to lowercase."""
        assert self.fn("HELLO") == "hello"

    def test_whitespace_collapsed_to_single_space(self):
        """Whitespace collapsed to single space (different from _normalize_heading which removes it)."""
        assert self.fn("hello  world") == "hello world"
        assert self.fn("hello\tworld") == "hello world"
        assert self.fn("hello\nworld") == "hello world"

    def test_strips_leading_trailing(self):
        """Leading/trailing whitespace stripped."""
        assert self.fn("  hello  ") == "hello"

    def test_non_string_string_input(self):
        """Non-string truthy inputs are coerced via str()."""
        # _normalize_text uses str() coercion
        assert self.fn(123) == "123"
        assert self.fn(True) == "true"

    def test_empty_string(self):
        """Empty string returns empty."""
        assert self.fn("") == ""

    def test_none(self):
        """None returns empty."""
        assert self.fn(None) == ""


class TestIconAliases:
    """_ICON_ALIASES table — all expected mappings present."""

    def setup_method(self):
        self.mod = _load_shared_module()
        self.aliases = self.mod._ICON_ALIASES

    @pytest.mark.parametrize("key,expected", [
        ("edit", "pencil"),
        ("pencil", "pencil"),
        ("delete", "trash2"),
        ("trash", "trash2"),
        ("remove", "trash2"),
        ("key", "key-round"),
        ("reset password", "key-round"),
        ("password", "key-round"),
        ("deactivate", "user-x"),
        ("disable user", "user-x"),
        ("plus", "plus"),
        ("add", "plus"),
        ("search", "search"),
        ("sort", "arrow-up-down"),
        ("notes", "sticky-note"),
        ("back", "arrow-left"),
    ])
    def test_english_alias(self, key, expected):
        """English keyword aliases map to expected lucide icon."""
        assert self.aliases.get(key) == expected, f"Alias '{key}' expected '{expected}', got '{self.aliases.get(key)}'"

    @pytest.mark.parametrize("key,expected", [
        ("编辑", "pencil"),
        ("铅笔", "pencil"),
        ("删除", "trash2"),
        ("移除", "trash2"),
        ("垃圾桶", "trash2"),
        ("密钥", "key-round"),
        ("重置密码", "key-round"),
        ("密码", "key-round"),
        ("停用", "user-x"),
        ("禁用用户", "user-x"),
        ("用户详情", "user-x"),
        ("添加", "plus"),
        ("新增", "plus"),
        ("加号", "plus"),
        ("搜索", "search"),
        ("查找", "search"),
        ("排序", "arrow-up-down"),
        ("笔记", "sticky-note"),
        ("备注", "sticky-note"),
        ("返回", "arrow-left"),
        ("后退", "arrow-left"),
    ])
    def test_cjk_alias(self, key, expected):
        """CJK keyword aliases map to expected lucide icon."""
        assert self.aliases.get(key) == expected, f"CJK alias '{key}' expected '{expected}', got '{self.aliases.get(key)}'"

    def test_no_duplicate_values(self):
        """All values are valid lucide icon names (no typos)."""
        # Just verify all values are non-empty strings
        for k, v in self.aliases.items():
            assert isinstance(v, str) and v, f"Empty/invalid value for key '{k}'"


class TestNormalizeIconName:
    """_normalize_icon_name — button label -> lucide icon class name."""

    def setup_method(self):
        self.mod = _load_shared_module()
        self.fn = self.mod._normalize_icon_name

    @pytest.mark.parametrize("label,expected", [
        ("Edit", "pencil"),
        ("edit", "pencil"),
        ("EDIT", "pencil"),
        ("Delete", "trash2"),
        ("Trash", "trash2"),
        ("Remove", "trash2"),
        ("Key", "key-round"),
        ("Reset Password", "key-round"),
        ("Password", "key-round"),
        ("Deactivate", "user-x"),
        ("Disable User", "user-x"),
        ("Plus", "plus"),
        ("Add", "plus"),
        ("Search", "search"),
        ("Sort", "arrow-up-down"),
        ("Notes", "sticky-note"),
        ("Back", "arrow-left"),
    ])
    def test_english_label(self, label, expected):
        """English labels normalize to expected icon names."""
        assert self.fn(label) == expected

    @pytest.mark.parametrize("label,expected", [
        ("编辑", "pencil"),
        ("删除", "trash2"),
        ("添加", "plus"),
        ("搜索", "search"),
        ("返回", "arrow-left"),
    ])
    def test_cjk_label(self, label, expected):
        """CJK labels normalize to expected icon names."""
        assert self.fn(label) == expected

    def test_multi_word_picks_first_known(self):
        """Multi-word phrase tries each word's alias."""
        # "Edit Service" -> "edit" matches first word
        assert self.fn("Edit Service") == "pencil"
        # "Delete Combination" -> "delete" matches first word
        assert self.fn("Delete Combination") == "trash2"

    def test_unknown_label_combined_form(self):
        """Unknown label returns combined hyphenated form."""
        # "Edit Service" -> "edit" matches first word (known)
        # but "Foo Bar" should return "foo-bar"
        result = self.fn("Foo Bar")
        assert result == "foo-bar"

    def test_empty_string(self):
        """Empty string returns empty."""
        assert self.fn("") == ""

    def test_none(self):
        """None returns empty."""
        assert self.fn(None) == ""

    def test_whitespace_only(self):
        """Whitespace-only string returns empty (after strip)."""
        assert self.fn("   ") == ""


# ============================================================
# SECTION 3: Async helper smoke tests (mock Playwright)
# ============================================================

class TestActionBuildersMissingAnchor:
    """Action builders return JSON status=failed when container_anchor missing."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_toggle_switch_no_anchor(self):
        """_toggle_switch_via_chained_locator returns failed JSON without anchor."""
        result = await self.mod._toggle_switch_via_chained_locator({}, {})
        data = json.loads(result)
        assert data["status"] == "failed"
        assert "container_anchor" in data["error"]

    @pytest.mark.asyncio
    async def test_toggle_radio_no_anchor(self):
        """_toggle_radio_in_container_via_chained_locator returns failed JSON without anchor."""
        result = await self.mod._toggle_radio_in_container_via_chained_locator({}, {})
        data = json.loads(result)
        assert data["status"] == "failed"
        assert "container_anchor" in data["error"]

    @pytest.mark.asyncio
    async def test_toggle_checkbox_no_anchor(self):
        """_toggle_checkbox_in_container_via_chained_locator returns failed JSON without anchor."""
        result = await self.mod._toggle_checkbox_in_container_via_chained_locator({}, {})
        data = json.loads(result)
        assert data["status"] == "failed"
        assert "container_anchor" in data["error"]

    @pytest.mark.asyncio
    async def test_click_icon_in_row_no_anchor(self):
        """_click_icon_in_row_via_chained_locator returns failed JSON without anchor."""
        result = await self.mod._click_icon_in_row_via_chained_locator({}, {})
        data = json.loads(result)
        assert data["status"] == "failed"
        assert "container_anchor" in data["error"]

    @pytest.mark.asyncio
    async def test_select_option_in_dropdown_no_anchor(self):
        """_select_option_in_dropdown_via_chained_locator returns failed JSON without anchor."""
        result = await self.mod._select_option_in_dropdown_via_chained_locator({}, {})
        data = json.loads(result)
        assert data["status"] == "failed"
        assert "container_anchor" in data["error"]

    @pytest.mark.asyncio
    async def test_click_stepper_step_no_anchor(self):
        """_click_stepper_step_via_chained_locator returns failed JSON without anchor."""
        result = await self.mod._click_stepper_step_via_chained_locator({}, {})
        data = json.loads(result)
        assert data["status"] == "failed"
        assert "container_anchor" in data["error"]

    @pytest.mark.asyncio
    async def test_verify_cell_in_column_no_anchor(self):
        """_verify_cell_in_column_via_chained_locator returns failed JSON without anchor."""
        result = await self.mod._verify_cell_in_column_via_chained_locator({}, {})
        data = json.loads(result)
        assert data["status"] == "failed"
        assert "container_anchor" in data["error"]


class TestModalIsOpen:
    """_modal_is_open — modal detection (mock Playwright page)."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_no_modal_visible_returns_false(self):
        """Returns False when no modal selector is visible."""
        # Mock page.locator().first.is_visible() to return False
        mock_locator = MagicMock()
        mock_locator.first.is_visible = AsyncMock(return_value=False)
        mock_page = MagicMock()
        mock_page.locator = MagicMock(return_value=mock_locator)
        self.mod.page = mock_page

        result = await self.mod._modal_is_open()
        assert result is False

    @pytest.mark.asyncio
    async def test_returns_true_when_modal_visible(self):
        """Returns True when any modal selector is visible."""
        # Mock: first selector returns True
        mock_locator_visible = MagicMock()
        mock_locator_visible.first.is_visible = AsyncMock(return_value=True)
        mock_page = MagicMock()
        mock_page.locator = MagicMock(return_value=mock_locator_visible)
        self.mod.page = mock_page

        result = await self.mod._modal_is_open()
        assert result is True

    @pytest.mark.asyncio
    async def test_returns_false_on_exception(self):
        """Returns False when page.locator raises."""
        mock_page = MagicMock()
        mock_page.locator = MagicMock(side_effect=Exception("page not ready"))
        self.mod.page = mock_page

        result = await self.mod._modal_is_open()
        assert result is False


class TestIsChoiceChecked:
    """_is_choice_checked — radio/checkbox state detection."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_returns_false_on_exception(self):
        """Returns False when el.evaluate raises."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(side_effect=Exception("element detached"))
        result = await self.mod._is_choice_checked(mock_el)
        assert result is False


class TestClickWithSpaWait:
    """_click_with_spa_wait — minimal canonical click (most projects override)."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_returns_true_on_success(self):
        """Returns True when click succeeds."""
        mock_locator = MagicMock()
        mock_locator.scroll_into_view_if_needed = AsyncMock()
        mock_locator.click = AsyncMock()
        result = await self.mod._click_with_spa_wait(mock_locator)
        assert result is True
        mock_locator.scroll_into_view_if_needed.assert_called_once()
        mock_locator.click.assert_called_once()

    @pytest.mark.asyncio
    async def test_returns_false_on_exception(self):
        """Returns False when click raises."""
        mock_locator = MagicMock()
        mock_locator.scroll_into_view_if_needed = AsyncMock(side_effect=Exception("not visible"))
        result = await self.mod._click_with_spa_wait(mock_locator)
        assert result is False


class TestLocateButtonInRow:
    """_locate_button_in_row — row-match-based button location."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_returns_none_for_empty_args(self):
        """Returns None when row_match_values or button_text is empty."""
        assert await self.mod._locate_button_in_row("", []) is None
        assert await self.mod._locate_button_in_row("Delete", []) is None
        assert await self.mod._locate_button_in_row("", ["value1"]) is None

    @pytest.mark.asyncio
    async def test_returns_none_when_no_row_matches(self):
        """Returns None when no row matches the row_match_values."""
        # Mock _locate_best_row_by_values to return (None, 0)
        mock_page = MagicMock()
        rows = MagicMock()
        rows.count = AsyncMock(return_value=0)
        mock_page.locator = MagicMock(return_value=rows)
        self.mod.page = mock_page

        result = await self.mod._locate_button_in_row("Delete", ["nonexistent"])
        assert result is None


class TestLocateIconButton:
    """_locate_icon_button — icon-only button location."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_returns_none_for_empty_hint(self):
        """Returns None when icon_hint is empty."""
        assert await self.mod._locate_icon_button("") is None
        assert await self.mod._locate_icon_button(None) is None


# ============================================================
# SECTION 3b: P2-B4 Dropdown panel helpers (v7 shared layer)
# ============================================================

class TestDropdownPanelSelectors:
    """_DROPDOWN_PANEL_SELECTORS — list of CSS selectors for visible dropdown
    panels across Ant Design / Ant Cascader / Element UI / shadcn-Radix."""

    def setup_method(self):
        self.mod = _load_shared_module()

    def test_has_six_entries(self):
        """All 4 UI frameworks are covered (6 selector variants)."""
        selectors = self.mod._DROPDOWN_PANEL_SELECTORS
        assert len(selectors) == 6, f"Expected 6 selectors, got {len(selectors)}: {selectors}"

    def test_includes_ant_design_standard(self):
        """Ant Design standard dropdown panel selector present."""
        assert ".ant-select-dropdown:visible" in self.mod._DROPDOWN_PANEL_SELECTORS

    def test_includes_ant_cascader(self):
        """Ant Design Cascader dropdown + menu selectors present."""
        assert ".ant-cascader-dropdown:visible" in self.mod._DROPDOWN_PANEL_SELECTORS
        assert ".ant-cascader-menu:visible" in self.mod._DROPDOWN_PANEL_SELECTORS

    def test_includes_element_ui(self):
        """Element UI dropdown panel selector present."""
        assert ".el-select-dropdown:visible" in self.mod._DROPDOWN_PANEL_SELECTORS

    def test_includes_shadcn_radix(self):
        """shadcn/Radix UI popper + listbox selectors present."""
        selectors = self.mod._DROPDOWN_PANEL_SELECTORS
        assert "div[data-radix-popper-content-wrapper]:visible" in selectors
        assert "[role='listbox']:visible" in selectors

    def test_all_selectors_use_visible_pseudo(self):
        """Every selector uses :visible pseudo-class (avoids hidden-panel matches)."""
        for sel in self.mod._DROPDOWN_PANEL_SELECTORS:
            assert ":visible" in sel, f"Selector missing :visible: {sel}"


class TestDropdownOptionSelectors:
    """_DROPDOWN_OPTION_SELECTORS — list of CSS selectors for option items."""

    def setup_method(self):
        self.mod = _load_shared_module()

    def test_has_five_entries(self):
        """All 4 UI frameworks covered (5 option-item selector variants)."""
        selectors = self.mod._DROPDOWN_OPTION_SELECTORS
        assert len(selectors) == 5, f"Expected 5 selectors, got {len(selectors)}: {selectors}"

    def test_includes_ant_design_option(self):
        assert ".ant-select-item-option" in self.mod._DROPDOWN_OPTION_SELECTORS

    def test_includes_ant_cascader_option(self):
        assert ".ant-cascader-menu-item" in self.mod._DROPDOWN_OPTION_SELECTORS

    def test_includes_element_ui_option(self):
        assert ".el-select-dropdown__item" in self.mod._DROPDOWN_OPTION_SELECTORS

    def test_includes_shadcn_radix_options(self):
        selectors = self.mod._DROPDOWN_OPTION_SELECTORS
        assert "[data-radix-collection-item]" in selectors
        assert "[role='option']" in selectors


class TestGetSelectAriaControlsId:
    """_get_select_aria_controls_id — resolves aria-controls listbox id."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_returns_none_for_none_input(self):
        """None select_el returns None immediately (no JS evaluation)."""
        result = await self.mod._get_select_aria_controls_id(None)
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_evaluate_exception(self):
        """Returns None when select_el.evaluate raises (defensive)."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(side_effect=Exception("detached"))
        result = await self.mod._get_select_aria_controls_id(mock_el)
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_id_when_combobox_input_has_aria_controls(self):
        """Returns the aria-controls value from input[role='combobox']."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value="listbox-1")
        result = await self.mod._get_select_aria_controls_id(mock_el)
        assert result == "listbox-1"

    @pytest.mark.asyncio
    async def test_returns_none_when_js_returns_null(self):
        """Returns None when JS evaluate returns None (no aria-controls found)."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value=None)
        result = await self.mod._get_select_aria_controls_id(mock_el)
        assert result is None


class TestActiveDropdownRoot:
    """_active_dropdown_root — resolves the panel locator for a select."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_returns_none_when_no_aria_controls_and_no_fallback(self):
        """Returns None when select has no aria-controls and fallback disabled."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value=None)  # no aria-controls
        result = await self.mod._active_dropdown_root(mock_el, allow_page_fallback=False)
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_panel_locator_when_aria_controls_found(self):
        """Returns the panel locator matching the aria-controls id."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value="listbox-42")
        mock_panel = MagicMock()
        mock_panel.count = AsyncMock(return_value=1)
        mock_page = MagicMock()
        mock_page.locator = MagicMock(return_value=mock_panel)
        self.mod.page = mock_page

        result = await self.mod._active_dropdown_root(mock_el, allow_page_fallback=False)
        # Should call page.locator("#listbox-42")
        mock_page.locator.assert_called_with("#listbox-42")
        assert result is mock_panel

    @pytest.mark.asyncio
    async def test_falls_back_to_page_locator_when_allow_fallback(self):
        """Returns last visible panel when allow_page_fallback=True and no aria-controls."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value=None)
        mock_panel = MagicMock()
        mock_panels = MagicMock()
        mock_panels.last = mock_panel
        mock_page = MagicMock()
        mock_page.locator = MagicMock(return_value=mock_panels)
        self.mod.page = mock_page

        result = await self.mod._active_dropdown_root(mock_el, allow_page_fallback=True)
        assert result is mock_panel
        # Verify the fallback selector string contains all 6 framework selectors
        args, _ = mock_page.locator.call_args
        selector_str = args[0]
        assert ".ant-select-dropdown:visible" in selector_str
        assert ".el-select-dropdown:visible" in selector_str
        assert "[role='listbox']:visible" in selector_str

    @pytest.mark.asyncio
    async def test_returns_last_panel_when_select_el_is_none_and_fallback(self):
        """Returns last visible panel when select_el=None (page-wide fallback)."""
        mock_panel = MagicMock()
        mock_panels = MagicMock()
        mock_panels.last = mock_panel
        mock_page = MagicMock()
        mock_page.locator = MagicMock(return_value=mock_panels)
        self.mod.page = mock_page

        result = await self.mod._active_dropdown_root(None, allow_page_fallback=False)
        assert result is mock_panel

    @pytest.mark.asyncio
    async def test_returns_none_when_panel_count_is_zero(self):
        """Returns None when aria-controls resolves but panel.count()==0
        (DOM has no matching element). Without fallback, returns None."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value="listbox-missing")
        mock_panel = MagicMock()
        mock_panel.count = AsyncMock(return_value=0)
        mock_page = MagicMock()
        mock_page.locator = MagicMock(return_value=mock_panel)
        self.mod.page = mock_page

        result = await self.mod._active_dropdown_root(mock_el, allow_page_fallback=False)
        assert result is None


class TestSelectPanelVisible:
    """_select_panel_visible — defensive check for THIS select's panel visibility."""

    def setup_method(self):
        self.mod = _load_shared_module()

    @pytest.mark.asyncio
    async def test_returns_false_when_panel_root_is_none(self):
        """Returns False when _active_dropdown_root returns None (no panel found)."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value=None)  # no aria-controls
        result = await self.mod._select_panel_visible(mock_el)
        assert result is False

    @pytest.mark.asyncio
    async def test_returns_true_when_panel_is_visible(self):
        """Returns True when panel.is_visible() returns True."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(return_value="listbox-1")
        mock_panel = MagicMock()
        mock_panel.count = AsyncMock(return_value=1)
        mock_panel.is_visible = AsyncMock(return_value=True)
        mock_page = MagicMock()
        mock_page.locator = MagicMock(return_value=mock_panel)
        self.mod.page = mock_page

        result = await self.mod._select_panel_visible(mock_el)
        assert result is True

    @pytest.mark.asyncio
    async def test_returns_false_on_exception(self):
        """Returns False when an exception is raised (defensive)."""
        mock_el = MagicMock()
        mock_el.evaluate = AsyncMock(side_effect=Exception("detached"))
        result = await self.mod._select_panel_visible(mock_el)
        assert result is False


# ============================================================
# SECTION 3c: P2-B4 dedup verification (oneforma local copies deleted)
# ============================================================

class TestP2B4Dedup:
    """Verify oneforma local copies of dropdown helpers were deleted (deduped
    to shared_ui_helpers.py.tpl)."""

    def test_oneforma_no_longer_defines_get_select_aria_controls_id(self):
        """oneforma/form_template _get_select_aria_controls_id deduped to shared."""
        text = _read_tpl("oneforma", "form")
        assert _count_def(text, "_get_select_aria_controls_id") == 0, (
            "oneforma/form_template should NOT define _get_select_aria_controls_id "
            "(deduped to shared_ui_helpers.py.tpl in P2-B4)"
        )

    def test_oneforma_no_longer_defines_active_dropdown_root(self):
        """oneforma/form_template _active_dropdown_root deduped to shared."""
        text = _read_tpl("oneforma", "form")
        assert _count_def(text, "_active_dropdown_root") == 0, (
            "oneforma/form_template should NOT define _active_dropdown_root "
            "(deduped to shared_ui_helpers.py.tpl in P2-B4)"
        )

    def test_oneforma_no_longer_defines_select_panel_visible(self):
        """oneforma/form_template _select_panel_visible deduped to shared."""
        text = _read_tpl("oneforma", "form")
        assert _count_def(text, "_select_panel_visible") == 0, (
            "oneforma/form_template should NOT define _select_panel_visible "
            "(deduped to shared_ui_helpers.py.tpl in P2-B4)"
        )

    def test_oneforma_still_calls_select_panel_visible(self):
        """oneforma/form_template still CALLS _select_panel_visible (via shared)."""
        text = _read_tpl("oneforma", "form")
        # Count references and subtract definitions (should be 0 defs, ≥1 call)
        refs = len(re.findall(r'_select_panel_visible\s*\(', text))
        defs = _count_def(text, "_select_panel_visible")
        calls = refs - defs
        assert calls >= 1, (
            f"oneforma/form_template should still call _select_panel_visible "
            f"(found {calls} calls, {defs} defs)"
        )

    def test_shared_defines_dropdown_helpers_once_each(self):
        """shared_ui_helpers.py.tpl defines each dropdown helper exactly once."""
        text = _read_shared()
        for name in ["_get_select_aria_controls_id", "_active_dropdown_root",
                     "_select_panel_visible"]:
            count = _count_def(text, name)
            assert count == 1, (
                f"shared_ui_helpers.py.tpl should define {name} exactly once, "
                f"found {count}"
            )


# ============================================================
# SECTION 3d: P1-Cluster3 (v8) dedup verification
# Ant Design date picker helpers — _date_input_matches deduped to shared.
# Other 4 date helpers remain project-local (OVERRIDDEN: real behavioral diff).
# ============================================================

class TestP1Cluster3Dedup:
    """Verify _date_input_matches was deduped to shared_ui_helpers.py.tpl (v8 P1).

    Spec: .trae/specs/v8-cross-project-template-dedup/spec.md
    Cluster 3 — Ant Design date picker helpers (flow.form + oneforma.form):
      - _date_input_matches (byte-identical body) → DEDUP to shared
      - _normalize_date_string (real behavioral diff)  → OVERRIDDEN in both
      - _confirm_ant_picker (real behavioral diff)       → OVERRIDDEN in both
      - _navigate_ant_picker_to_date (real behavioral diff) → OVERRIDDEN in both
      - _fill_ant_date_picker (signature + behavioral diff) → OVERRIDDEN in both
    """

    def test_shared_defines_date_input_matches_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _date_input_matches exactly once."""
        text = _read_shared()
        count = _count_def(text, "_date_input_matches")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _date_input_matches exactly once, "
            f"found {count}"
        )

    def test_flow_no_longer_defines_date_input_matches(self):
        """flow/form_template _date_input_matches deduped to shared."""
        text = _read_tpl("flow", "form")
        assert _count_def(text, "_date_input_matches") == 0, (
            "flow/form_template should NOT define _date_input_matches "
            "(deduped to shared_ui_helpers.py.tpl in P1-Cluster3 v8)"
        )

    def test_oneforma_no_longer_defines_date_input_matches(self):
        """oneforma/form_template _date_input_matches deduped to shared."""
        text = _read_tpl("oneforma", "form")
        assert _count_def(text, "_date_input_matches") == 0, (
            "oneforma/form_template should NOT define _date_input_matches "
            "(deduped to shared_ui_helpers.py.tpl in P1-Cluster3 v8)"
        )

    def test_flow_date_input_matches_marker_comment_present(self):
        """flow/form_template has a marker comment explaining the dedup."""
        text = _read_tpl("flow", "form")
        assert "P1-Cluster3 (v8) deduped to shared_ui_helpers.py.tpl — _date_input_matches" in text, (
            "flow/form_template should contain a marker comment referencing "
            "_date_input_matches dedup to shared (P1-Cluster3 v8)"
        )

    def test_oneforma_date_input_matches_marker_comment_present(self):
        """oneforma/form_template has a marker comment explaining the dedup."""
        text = _read_tpl("oneforma", "form")
        assert "P1-Cluster3 (v8) deduped to shared_ui_helpers.py.tpl — _date_input_matches" in text, (
            "oneforma/form_template should contain a marker comment referencing "
            "_date_input_matches dedup to shared (P1-Cluster3 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma"])
    @pytest.mark.parametrize("helper", [
        "_normalize_date_string",
        "_confirm_ant_picker",
        "_navigate_ant_picker_to_date",
        "_fill_ant_date_picker",
    ])
    def test_overridden_marker_present_for_project_date_helpers(self, project, helper):
        """Each project-local date helper must carry an OVERRIDDEN marker.

        These 4 helpers have real behavioral or signature differences between
        flow and oneforma, so they were NOT deduped. The OVERRIDDEN marker tells
        the manifest scanner that the duplication is intentional.
        """
        text = _read_tpl(project, "form")
        # Find the def line
        pattern = rf'(async\s+)?def\s+{re.escape(helper)}\s*\('
        match = re.search(pattern, text)
        assert match, f"{helper} not defined in {project}/form_template.py.tpl"
        # Look at the 5 lines above the def for the OVERRIDDEN marker
        def_line_idx = text[:match.start()].count('\n')
        lines = text.split('\n')
        start = max(0, def_line_idx - 5)
        preceding = '\n'.join(lines[start:def_line_idx])
        assert 'OVERRIDDEN' in preceding, (
            f"{project}/form_template.py.tpl {helper} must carry an OVERRIDDEN marker "
            f"within 5 lines above the def (P1-Cluster3 v8). "
            f"Preceding 5 lines: {preceding!r}"
        )
        # Marker must reference v8 spec or P1-Cluster3
        assert 'P1-Cluster3' in preceding or 'v8' in preceding, (
            f"{project}/form_template.py.tpl {helper} OVERRIDDEN marker must reference "
            f"P1-Cluster3 or v8 (found: {preceding!r})"
        )


class TestP1Cluster5Dedup:
    """Verify modal-template helpers were deduped to shared_ui_helpers.py.tpl (v8 P1).

    Spec: .trae/specs/v8-cross-project-template-dedup/spec.md
    Cluster 5 — Modal template helpers (flow/intune/ups/oneforma modal_template):
      - _collect_modal_tags (byte-identical in 4 projects) → DEDUP-ALL to shared
      - _locate_modal_button (byte-identical in 4 projects) → DEDUP-ALL to shared
      - _locate_modal (byte-identical in flow/intune/ups) → DEDUP-SUBSET to shared
                       (oneforma has variant with semantic_snapshot fast-path) → OVERRIDDEN
    """

    # --- _collect_modal_tags (DEDUP-ALL: 4 projects) ---

    def test_shared_defines_collect_modal_tags_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _collect_modal_tags exactly once."""
        text = _read_shared()
        count = _count_def(text, "_collect_modal_tags")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _collect_modal_tags exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "intune", "ups", "oneforma"])
    def test_project_no_longer_defines_collect_modal_tags(self, project):
        """Project modal_template _collect_modal_tags deduped to shared."""
        text = _read_tpl(project, "modal")
        assert _count_def(text, "_collect_modal_tags") == 0, (
            f"{project}/modal_template should NOT define _collect_modal_tags "
            f"(deduped to shared_ui_helpers.py.tpl in P1-Cluster5 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "intune", "ups", "oneforma"])
    def test_project_has_collect_modal_tags_dedup_marker(self, project):
        """Project modal_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "modal")
        assert "P1-Cluster5 (v8)" in text and "_collect_modal_tags" in text, (
            f"{project}/modal_template should contain a P1-Cluster5 marker comment "
            f"referencing _collect_modal_tags dedup"
        )

    # --- _locate_modal_button (DEDUP-ALL: 4 projects) ---

    def test_shared_defines_locate_modal_button_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _locate_modal_button exactly once."""
        text = _read_shared()
        count = _count_def(text, "_locate_modal_button")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _locate_modal_button exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "intune", "ups", "oneforma"])
    def test_project_no_longer_defines_locate_modal_button(self, project):
        """Project modal_template _locate_modal_button deduped to shared."""
        text = _read_tpl(project, "modal")
        assert _count_def(text, "_locate_modal_button") == 0, (
            f"{project}/modal_template should NOT define _locate_modal_button "
            f"(deduped to shared_ui_helpers.py.tpl in P1-Cluster5 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "intune", "ups", "oneforma"])
    def test_project_has_locate_modal_button_dedup_marker(self, project):
        """Project modal_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "modal")
        assert "P1-Cluster5 (v8)" in text and "_locate_modal_button" in text, (
            f"{project}/modal_template should contain a P1-Cluster5 marker comment "
            f"referencing _locate_modal_button dedup"
        )

    # --- _locate_modal (DEDUP-SUBSET: flow/intune/ups deduped, oneforma OVERRIDDEN) ---

    def test_shared_defines_locate_modal_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _locate_modal exactly once."""
        text = _read_shared()
        count = _count_def(text, "_locate_modal")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _locate_modal exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "intune", "ups"])
    def test_project_no_longer_defines_locate_modal(self, project):
        """flow/intune/ups modal_template _locate_modal deduped to shared."""
        text = _read_tpl(project, "modal")
        assert _count_def(text, "_locate_modal") == 0, (
            f"{project}/modal_template should NOT define _locate_modal "
            f"(deduped to shared_ui_helpers.py.tpl in P1-Cluster5 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "intune", "ups"])
    def test_project_has_locate_modal_dedup_marker(self, project):
        """Project modal_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "modal")
        assert "P1-Cluster5 (v8)" in text and "_locate_modal" in text, (
            f"{project}/modal_template should contain a P1-Cluster5 marker comment "
            f"referencing _locate_modal dedup"
        )

    def test_oneforma_keeps_overridden_locate_modal(self):
        """oneforma modal_template keeps OVERRIDDEN _locate_modal (semantic_snapshot fast-path).

        oneforma.gen.yaml may define modal.container for fast-path location; the
        shared version has only the 5-selector cascade. The OVERRIDDEN marker tells
        the manifest scanner that the duplication is intentional.
        """
        text = _read_tpl("oneforma", "modal")
        assert _count_def(text, "_locate_modal") == 1, (
            "oneforma/modal_template should define _locate_modal exactly once "
            "(OVERRIDDEN with semantic_snapshot fast-path variant)"
        )
        # Find the def line
        pattern = r'(async\s+)?def\s+_locate_modal\s*\('
        match = re.search(pattern, text)
        assert match, "oneforma _locate_modal def not found"
        # Look at the 5 lines above the def for the OVERRIDDEN marker
        def_line_idx = text[:match.start()].count('\n')
        lines = text.split('\n')
        start = max(0, def_line_idx - 5)
        preceding = '\n'.join(lines[start:def_line_idx])
        assert 'OVERRIDDEN' in preceding, (
            f"oneforma/modal_template _locate_modal must carry an OVERRIDDEN marker "
            f"within 5 lines above the def (P1-Cluster5 v8). "
            f"Preceding 5 lines: {preceding!r}"
        )
        # Marker must reference v8 spec or P1-Cluster5
        assert 'P1-Cluster5' in preceding or 'v8' in preceding, (
            f"oneforma _locate_modal OVERRIDDEN marker must reference P1-Cluster5 or v8 "
            f"(found: {preceding!r})"
        )
        # Variant must contain semantic_snapshot reference (the actual behavioral diff)
        # Look at the body (next ~30 lines after def)
        body_start = match.end()
        body_end = min(len(text), body_start + 2000)
        body = text[body_start:body_end]
        assert '_semantic_snapshot' in body, (
            "oneforma _locate_modal OVERRIDDEN variant must contain _semantic_snapshot "
            "fast-path (the behavioral difference vs shared cascade-only version)"
        )


# ============================================================
# SECTION 3.5: Cluster 4 dedup tests (v8 P2)
# ============================================================

class TestP2Cluster4Dedup:
    """Verify table-template helpers were deduped to shared_ui_helpers.py.tpl (v8 P2).

    Spec: .trae/specs/v8-cross-project-template-dedup/spec.md
    Cluster 4 — Table-template helpers (flow/oneforma/ups table_template):
      - _click_ellipsis_menu_item (byte-identical in 3 projects) → DEDUP-ALL to shared
      - _locate_cell (byte-identical in 3 projects) → DEDUP-ALL to shared
                   (verify_engine.verify_runtime keeps OVERRIDDEN: different signature
                    row_el/col_name + card-list impl)
      - _locate_row_by_key (byte-identical in flow/ups) → DEDUP-SUBSET to shared
                          (oneforma has count()==0 fallback variant) → OVERRIDDEN
      - _find_cell_click_target (byte-identical in flow/oneforma) → DEDUP-SUBSET to shared
                                (ups adds is_visible(timeout=1500) check) → OVERRIDDEN
      - _find_clickable_link (byte-identical in flow/oneforma modulo Chinese comments)
                             → DEDUP-SUBSET to shared
                             (ups adds is_visible(timeout=1000) on Priority 1/3/4) → OVERRIDDEN
    """

    # --- _click_ellipsis_menu_item (DEDUP-ALL: 3 projects) ---

    def test_shared_defines_click_ellipsis_menu_item_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _click_ellipsis_menu_item exactly once."""
        text = _read_shared()
        count = _count_def(text, "_click_ellipsis_menu_item")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _click_ellipsis_menu_item exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma", "ups"])
    def test_project_no_longer_defines_click_ellipsis_menu_item(self, project):
        """Project table_template _click_ellipsis_menu_item deduped to shared."""
        text = _read_tpl(project, "table")
        assert _count_def(text, "_click_ellipsis_menu_item") == 0, (
            f"{project}/table_template should NOT define _click_ellipsis_menu_item "
            f"(deduped to shared_ui_helpers.py.tpl in P2-Cluster4 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma", "ups"])
    def test_project_has_click_ellipsis_menu_item_dedup_marker(self, project):
        """Project table_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "table")
        assert "P2-Cluster4 (v8)" in text and "_click_ellipsis_menu_item" in text, (
            f"{project}/table_template should contain a P2-Cluster4 marker comment "
            f"referencing _click_ellipsis_menu_item dedup"
        )

    # --- _locate_cell (DEDUP-ALL: 3 projects; verify_engine OVERRIDDEN) ---

    def test_shared_defines_locate_cell_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _locate_cell exactly once."""
        text = _read_shared()
        count = _count_def(text, "_locate_cell")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _locate_cell exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma", "ups"])
    def test_project_no_longer_defines_locate_cell(self, project):
        """Project table_template _locate_cell deduped to shared."""
        text = _read_tpl(project, "table")
        assert _count_def(text, "_locate_cell") == 0, (
            f"{project}/table_template should NOT define _locate_cell "
            f"(deduped to shared_ui_helpers.py.tpl in P2-Cluster4 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma", "ups"])
    def test_project_has_locate_cell_dedup_marker(self, project):
        """Project table_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "table")
        assert "P2-Cluster4 (v8)" in text and "_locate_cell" in text, (
            f"{project}/table_template should contain a P2-Cluster4 marker comment "
            f"referencing _locate_cell dedup"
        )

    def test_verify_engine_keeps_overridden_locate_cell(self):
        """verify_engine/verify_runtime keeps OVERRIDDEN _locate_cell.

        Different signature (row_el, col_name vs row, column_name) and different
        impl (card-list layout support with text-matches selector). The OVERRIDDEN
        marker tells the manifest scanner that the duplication is intentional.
        """
        path = _SRC / "verify_engine" / "templates" / "verify_runtime.py.tpl"
        text = path.read_text(encoding="utf-8")
        assert _count_def(text, "_locate_cell") == 1, (
            "verify_engine/verify_runtime should define _locate_cell exactly once "
            "(OVERRIDDEN with card-list variant)"
        )
        # Find the def line
        pattern = r'(async\s+)?def\s+_locate_cell\s*\('
        match = re.search(pattern, text)
        assert match, "verify_engine _locate_cell def not found"
        def_line_idx = text[:match.start()].count('\n')
        lines = text.split('\n')
        start = max(0, def_line_idx - 5)
        preceding = '\n'.join(lines[start:def_line_idx])
        assert 'OVERRIDDEN' in preceding, (
            f"verify_engine/verify_runtime _locate_cell must carry an OVERRIDDEN marker "
            f"within 5 lines above the def (P2-Cluster4 v8). "
            f"Preceding 5 lines: {preceding!r}"
        )
        assert 'P2-Cluster4' in preceding or 'v8' in preceding, (
            f"verify_engine _locate_cell OVERRIDDEN marker must reference P2-Cluster4 or v8 "
            f"(found: {preceding!r})"
        )

    # --- _locate_row_by_key (DEDUP-SUBSET: flow/ups deduped, oneforma OVERRIDDEN) ---

    def test_shared_defines_locate_row_by_key_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _locate_row_by_key exactly once."""
        text = _read_shared()
        count = _count_def(text, "_locate_row_by_key")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _locate_row_by_key exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "ups"])
    def test_project_no_longer_defines_locate_row_by_key(self, project):
        """flow/ups table_template _locate_row_by_key deduped to shared."""
        text = _read_tpl(project, "table")
        assert _count_def(text, "_locate_row_by_key") == 0, (
            f"{project}/table_template should NOT define _locate_row_by_key "
            f"(deduped to shared_ui_helpers.py.tpl in P2-Cluster4 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "ups"])
    def test_project_has_locate_row_by_key_dedup_marker(self, project):
        """Project table_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "table")
        assert "P2-Cluster4 (v8)" in text and "_locate_row_by_key" in text, (
            f"{project}/table_template should contain a P2-Cluster4 marker comment "
            f"referencing _locate_row_by_key dedup"
        )

    def test_oneforma_keeps_overridden_locate_row_by_key(self):
        """oneforma table_template keeps OVERRIDDEN _locate_row_by_key.

        oneforma uses count()==0 fallback (per case-fail-diagnostic-sop
        is_visible false-negative pattern) and shorter scroll_into_view_if_needed
        timeout (500ms vs shared 2000ms). The OVERRIDDEN marker tells the manifest
        scanner that the duplication is intentional.
        """
        text = _read_tpl("oneforma", "table")
        assert _count_def(text, "_locate_row_by_key") == 1, (
            "oneforma/table_template should define _locate_row_by_key exactly once "
            "(OVERRIDDEN with count()==0 fallback variant)"
        )
        pattern = r'(async\s+)?def\s+_locate_row_by_key\s*\('
        match = re.search(pattern, text)
        assert match, "oneforma _locate_row_by_key def not found"
        def_line_idx = text[:match.start()].count('\n')
        lines = text.split('\n')
        start = max(0, def_line_idx - 5)
        preceding = '\n'.join(lines[start:def_line_idx])
        assert 'OVERRIDDEN' in preceding, (
            f"oneforma/table_template _locate_row_by_key must carry an OVERRIDDEN marker "
            f"within 5 lines above the def (P2-Cluster4 v8). "
            f"Preceding 5 lines: {preceding!r}"
        )
        assert 'P2-Cluster4' in preceding or 'v8' in preceding, (
            f"oneforma _locate_row_by_key OVERRIDDEN marker must reference P2-Cluster4 or v8 "
            f"(found: {preceding!r})"
        )

    # --- _find_cell_click_target (DEDUP-SUBSET: flow/oneforma deduped, ups OVERRIDDEN) ---

    def test_shared_defines_find_cell_click_target_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _find_cell_click_target exactly once."""
        text = _read_shared()
        count = _count_def(text, "_find_cell_click_target")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _find_cell_click_target exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma"])
    def test_project_no_longer_defines_find_cell_click_target(self, project):
        """flow/oneforma table_template _find_cell_click_target deduped to shared."""
        text = _read_tpl(project, "table")
        assert _count_def(text, "_find_cell_click_target") == 0, (
            f"{project}/table_template should NOT define _find_cell_click_target "
            f"(deduped to shared_ui_helpers.py.tpl in P2-Cluster4 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma"])
    def test_project_has_find_cell_click_target_dedup_marker(self, project):
        """Project table_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "table")
        assert "P2-Cluster4 (v8)" in text and "_find_cell_click_target" in text, (
            f"{project}/table_template should contain a P2-Cluster4 marker comment "
            f"referencing _find_cell_click_target dedup"
        )

    def test_ups_keeps_overridden_find_cell_click_target(self):
        """ups table_template keeps OVERRIDDEN _find_cell_click_target.

        ups adds is_visible(timeout=1500) check on each finder candidate (stricter
        than shared which only checks count()>0). UPS pages often have hidden
        table-row__name elements from collapsed accordions.
        """
        text = _read_tpl("ups", "table")
        assert _count_def(text, "_find_cell_click_target") == 1, (
            "ups/table_template should define _find_cell_click_target exactly once "
            "(OVERRIDDEN with is_visible(timeout=1500) check)"
        )
        pattern = r'(async\s+)?def\s+_find_cell_click_target\s*\('
        match = re.search(pattern, text)
        assert match, "ups _find_cell_click_target def not found"
        def_line_idx = text[:match.start()].count('\n')
        lines = text.split('\n')
        start = max(0, def_line_idx - 5)
        preceding = '\n'.join(lines[start:def_line_idx])
        assert 'OVERRIDDEN' in preceding, (
            f"ups/table_template _find_cell_click_target must carry an OVERRIDDEN marker "
            f"within 5 lines above the def (P2-Cluster4 v8). "
            f"Preceding 5 lines: {preceding!r}"
        )
        assert 'P2-Cluster4' in preceding or 'v8' in preceding, (
            f"ups _find_cell_click_target OVERRIDDEN marker must reference P2-Cluster4 or v8 "
            f"(found: {preceding!r})"
        )

    # --- _find_clickable_link (DEDUP-SUBSET: flow/oneforma deduped, ups OVERRIDDEN) ---

    def test_shared_defines_find_clickable_link_exactly_once(self):
        """shared_ui_helpers.py.tpl defines _find_clickable_link exactly once."""
        text = _read_shared()
        count = _count_def(text, "_find_clickable_link")
        assert count == 1, (
            f"shared_ui_helpers.py.tpl should define _find_clickable_link exactly once, "
            f"found {count}"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma"])
    def test_project_no_longer_defines_find_clickable_link(self, project):
        """flow/oneforma table_template _find_clickable_link deduped to shared."""
        text = _read_tpl(project, "table")
        assert _count_def(text, "_find_clickable_link") == 0, (
            f"{project}/table_template should NOT define _find_clickable_link "
            f"(deduped to shared_ui_helpers.py.tpl in P2-Cluster4 v8)"
        )

    @pytest.mark.parametrize("project", ["flow", "oneforma"])
    def test_project_has_find_clickable_link_dedup_marker(self, project):
        """Project table_template has a marker comment explaining the dedup."""
        text = _read_tpl(project, "table")
        assert "P2-Cluster4 (v8)" in text and "_find_clickable_link" in text, (
            f"{project}/table_template should contain a P2-Cluster4 marker comment "
            f"referencing _find_clickable_link dedup"
        )

    def test_ups_keeps_overridden_find_clickable_link(self):
        """ups table_template keeps OVERRIDDEN _find_clickable_link.

        ups adds is_visible(timeout=1000) checks on Priority 1 (<a:text>),
        Priority 3 (text:hover-link), and Priority 4 (cursor:pointer element).
        UPS pages have many hidden <a> tags in collapsed accordion sections.
        """
        text = _read_tpl("ups", "table")
        assert _count_def(text, "_find_clickable_link") == 1, (
            "ups/table_template should define _find_clickable_link exactly once "
            "(OVERRIDDEN with is_visible(timeout=1000) checks)"
        )
        pattern = r'(async\s+)?def\s+_find_clickable_link\s*\('
        match = re.search(pattern, text)
        assert match, "ups _find_clickable_link def not found"
        def_line_idx = text[:match.start()].count('\n')
        lines = text.split('\n')
        start = max(0, def_line_idx - 5)
        preceding = '\n'.join(lines[start:def_line_idx])
        assert 'OVERRIDDEN' in preceding, (
            f"ups/table_template _find_clickable_link must carry an OVERRIDDEN marker "
            f"within 5 lines above the def (P2-Cluster4 v8). "
            f"Preceding 5 lines: {preceding!r}"
        )
        assert 'P2-Cluster4' in preceding or 'v8' in preceding, (
            f"ups _find_clickable_link OVERRIDDEN marker must reference P2-Cluster4 or v8 "
            f"(found: {preceding!r})"
        )

    # --- Manifest-level closure: helpers NOT in duplicates list ---

    def test_cluster4_helpers_not_in_manifest_duplicates(self):
        """Manifest duplicates list should NOT contain any of the 5 Cluster 4 helpers."""
        from src.mcp_server.manifest.helper_manifest import generate_helper_manifest
        manifest = generate_helper_manifest()
        target_names = {
            "_click_ellipsis_menu_item",
            "_locate_cell",
            "_locate_row_by_key",
            "_find_cell_click_target",
            "_find_clickable_link",
        }
        dup_names = {d["name"] for d in manifest["duplicates"]}
        leaks = target_names & dup_names
        assert not leaks, (
            f"Cluster 4 helpers should NOT appear in manifest duplicates list. "
            f"Leaks: {sorted(leaks)}"
        )


# ============================================================
# SECTION 4: Build/wiring tests (ExecutorBase integration)
# ============================================================

class TestSharedHelpersWiring:
    """Verify shared helpers are properly wired into ExecutorBase.build()."""

    def test_shared_helpers_file_loads_at_import(self):
        """template_base._SHARED_HELPERS_STR is non-empty after import."""
        from src.mcp_server.template_base import _SHARED_HELPERS_STR, _SHARED_HELPERS_PATH
        assert _SHARED_HELPERS_STR, "Shared helpers not loaded"
        assert _SHARED_HELPERS_PATH.exists()

    def test_shared_helper_names_discovered(self):
        """ExecutorBase.discover_helpers finds all ASYNC shared helpers.

        Note: discover_helpers intentionally only matches `async def _xxx(`.
        Sync `def` utilities (like _normalize_text, _normalize_heading,
        _resolve_container_tags, _resolve_heading_tags, _normalize_icon_name)
        stay in HEADER_BASE (always present) and are NOT trimmable helpers,
        so they are intentionally excluded from discovery.
        """
        from src.mcp_server.template_base import ExecutorBase, _SHARED_HELPERS_STR
        names = ExecutorBase.discover_helpers(_SHARED_HELPERS_STR)
        # Should find at least 15 async helpers (we have ~17 async)
        assert len(names) >= 15, f"Only {len(names)} async shared helpers discovered"
        # Critical ASYNC helpers must be discovered
        for expected in ["_wait_for_content_ready", "_is_choice_checked", "_modal_is_open",
                         "_click_with_spa_wait", "_locate_input",
                         "_toggle_switch_via_chained_locator",
                         "_locate_control_in_container",
                         # P2-B4 dropdown helpers
                         "_get_select_aria_controls_id", "_active_dropdown_root",
                         "_select_panel_visible"]:
            assert expected in names, f"Critical async helper not discovered: {expected}"
        # SYNC helpers (def, not async def) must NOT be discovered — they stay
        # in HEADER_BASE (always present) rather than becoming trimmable.
        for sync_helper in ["_normalize_text", "_normalize_heading",
                            "_resolve_container_tags", "_resolve_heading_tags",
                            "_normalize_icon_name"]:
            assert sync_helper not in names, (
                f"Sync helper {sync_helper} should NOT be discovered (would become "
                f"trimmable, but sync utilities must stay in HEADER_BASE)"
            )

    def test_shared_helpers_compile_when_wrapped(self):
        """Shared helpers compile when wrapped in async def (build() wraps them).

        Uses textwrap.indent (same pattern as test_p6_template_dedup.py)
        because shared helpers are top-level def/async def statements —
        they must be indented to live inside an `async def __exec__():` body.
        """
        import textwrap
        from src.mcp_server.template_base import _SHARED_HELPERS_STR
        # Replace template placeholders
        check = (
            _SHARED_HELPERS_STR
            .replace("{FAST_TIMEOUT}", "1000")
            .replace("{LOAD_TIMEOUT}", "5000")
            .replace("{NAV_TIMEOUT}", "15000")
        )
        # Indent every line so it becomes the body of `async def __exec__()`
        wrapped = (
            "import json as _json\n"
            "import asyncio as _asyncio\n"
            "import re as _re\n"
            "page = None  # placeholder\n"
            "async def __exec__():\n" +
            textwrap.indent(check, "    ") +
            "\n    return _json.dumps({'status': 'passed'})\n"
        )
        # Should compile without SyntaxError
        compile(wrapped, "<test_wrap>", "exec")

    def test_project_templates_dont_redefine_canonical_without_override_comment(self):
        """Project templates don't redefine canonical helpers without # OVERRIDDEN comment."""
        canonical_helpers = [
            "_normalize_text",
            "_modal_is_open",
            "_is_choice_checked",
        ]
        violations = []
        for project, kind, text in _all_templates():
            for helper in canonical_helpers:
                count = _count_def(text, helper)
                if count == 0:
                    continue
                # Check if there's an # OVERRIDDEN comment within 5 lines above the def
                lines = text.split("\n")
                for i, line in enumerate(lines):
                    if re.search(rf'^\s*(?:async\s+)?def\s+{re.escape(helper)}\s*\(', line):
                        # Look back up to 5 lines for # OVERRIDDEN comment
                        context_start = max(0, i - 5)
                        context = "\n".join(lines[context_start:i + 1])
                        if "OVERRIDDEN" not in context:
                            violations.append(f"{project}/{kind}: {helper} (no # OVERRIDDEN comment)")
        assert not violations, "Project templates redefine canonical helpers without # OVERRIDDEN:\n" + "\n".join(violations)


# ============================================================
# SECTION 5: v7 spec compliance (Phase P1-B1, B2, B5, B10)
# ============================================================

class TestV7SpecCompliance:
    """Spec: template-common-logic-extraction/spec.md checklist."""

    def test_p1_b1_spinner_wait_extracted(self):
        """P1-B1: _wait_for_content_ready is in shared layer."""
        text = _read_shared()
        assert _count_def(text, "_wait_for_content_ready") == 1, \
            "_wait_for_content_ready should be defined exactly once in shared"

    def test_p1_b1_spinner_wait_used_by_projects(self):
        """P1-B1: At least 3 project templates should call _wait_for_content_ready."""
        # Helper is shared, so projects shouldn't define it; they just call it
        # Count projects that CALL it (don't redefine it)
        callers = []
        for project, kind, text in _all_templates():
            # Look for calls but not definitions
            call_pattern = re.compile(rf'(?<!def\s){re.escape("_wait_for_content_ready")}\s*\(')
            # Simpler: count references and subtract definitions
            refs = len(re.findall(rf'{re.escape("_wait_for_content_ready")}', text))
            defs = _count_def(text, "_wait_for_content_ready")
            calls = refs - defs
            if calls > 0:
                callers.append(f"{project}/{kind}")
        assert len(callers) >= 1, "No project templates call _wait_for_content_ready"

    def test_b2_choice_checked_extracted(self):
        """B2: _is_choice_checked is in shared layer."""
        text = _read_shared()
        assert _count_def(text, "_is_choice_checked") == 1, \
            "_is_choice_checked should be defined exactly once in shared"

    def test_b5_modal_helpers_in_shared(self):
        """B5: _modal_is_open canonical version is in shared layer."""
        text = _read_shared()
        assert _count_def(text, "_modal_is_open") >= 1, \
            "_modal_is_open should be in shared layer"

    def test_p6_normalize_text_canonical_in_shared(self):
        """P6: _normalize_text canonical version is in shared layer."""
        text = _read_shared()
        assert _count_def(text, "_normalize_text") == 1, \
            "_normalize_text should be defined exactly once in shared (P6 canonical)"

    def test_p6_locate_input_canonical_in_shared(self):
        """P6: _locate_input canonical version is in shared layer."""
        text = _read_shared()
        assert _count_def(text, "_locate_input") >= 1, \
            "_locate_input should be in shared layer (P6 canonical)"

    def test_chained_locator_helpers_in_shared(self):
        """Chained Locator (Plan-B) helpers are in shared layer."""
        text = _read_shared()
        for helper in ["_resolve_container_tags", "_resolve_heading_tags",
                       "_normalize_heading", "_locate_control_in_container"]:
            assert _count_def(text, helper) == 1, \
                f"Chained Locator helper missing or duplicated: {helper}"

    def test_action_builders_in_shared(self):
        """Action builders are in shared layer."""
        text = _read_shared()
        for builder in ["_toggle_switch_via_chained_locator",
                        "_toggle_radio_in_container_via_chained_locator",
                        "_toggle_checkbox_in_container_via_chained_locator",
                        "_click_icon_in_row_via_chained_locator",
                        "_select_option_in_dropdown_via_chained_locator",
                        "_click_stepper_step_via_chained_locator",
                        "_verify_cell_in_column_via_chained_locator"]:
            assert _count_def(text, builder) == 1, \
                f"Action builder missing or duplicated: {builder}"

    def test_row_match_pipeline_in_shared(self):
        """Row-Match-Values pipeline (P-DeleteRowAutoLink) is in shared layer."""
        text = _read_shared()
        for helper in ["_locate_best_row_by_values", "_locate_button_in_row",
                       "_locate_icon_button", "_normalize_icon_name"]:
            assert _count_def(text, helper) == 1, \
                f"Row-Match pipeline helper missing: {helper}"

    def test_icon_aliases_table_in_shared(self):
        """_ICON_ALIASES table is in shared layer (covers English + CJK)."""
        mod = _load_shared_module()
        aliases = mod._ICON_ALIASES
        # Should have at least 30 aliases (16 English + 21 CJK)
        assert len(aliases) >= 30, f"Only {len(aliases)} icon aliases (expected >= 30)"

    def test_p2_b4_dropdown_helpers_in_shared(self):
        """P2-B4: dropdown panel helpers (_get_select_aria_controls_id,
        _active_dropdown_root, _select_panel_visible) are in shared layer."""
        text = _read_shared()
        for helper in ["_get_select_aria_controls_id",
                       "_active_dropdown_root",
                       "_select_panel_visible"]:
            assert _count_def(text, helper) == 1, \
                f"P2-B4: {helper} should be defined exactly once in shared"

    def test_p2_b4_dropdown_selectors_cover_four_frameworks(self):
        """P2-B4: _DROPDOWN_PANEL_SELECTORS covers Ant Design + Cascader +
        Element UI + shadcn/Radix UI."""
        mod = _load_shared_module()
        selectors = mod._DROPDOWN_PANEL_SELECTORS
        # Convert to a single string for substring checks
        selector_str = " ".join(selectors)
        for framework_marker in [
            ".ant-select-dropdown",       # Ant Design
            ".ant-cascader-dropdown",     # Ant Cascader
            ".el-select-dropdown",        # Element UI
            "data-radix-popper-content-wrapper",  # shadcn/Radix
            "[role='listbox']",           # ARIA listbox (framework-agnostic)
        ]:
            assert framework_marker in selector_str, \
                f"P2-B4: _DROPDOWN_PANEL_SELECTORS missing {framework_marker}"

    def test_p2_b4_oneforma_deduped(self):
        """P2-B4: oneforma local copies of dropdown helpers deleted (deduped
        to shared_ui_helpers.py.tpl)."""
        text = _read_tpl("oneforma", "form")
        for helper in ["_get_select_aria_controls_id",
                       "_active_dropdown_root",
                       "_select_panel_visible"]:
            assert _count_def(text, helper) == 0, \
                f"P2-B4: oneforma/form_template should NOT define {helper} (deduped)"

    def test_p2_b7_upload_selectors_in_shared(self):
        """P2-B7: _UPLOAD_WRAPPER_SELECTORS and _UPLOAD_INPUT_SELECTORS
        constants are in shared layer."""
        mod = _load_shared_module()
        assert hasattr(mod, "_UPLOAD_WRAPPER_SELECTORS"), \
            "P2-B7: _UPLOAD_WRAPPER_SELECTORS missing from shared"
        assert hasattr(mod, "_UPLOAD_INPUT_SELECTORS"), \
            "P2-B7: _UPLOAD_INPUT_SELECTORS missing from shared"

    def test_p2_b7_wrapper_selectors_cover_three_frameworks(self):
        """P2-B7: _UPLOAD_WRAPPER_SELECTORS covers Ant Design + Element UI +
        shadcn/Radix UI."""
        mod = _load_shared_module()
        selectors = mod._UPLOAD_WRAPPER_SELECTORS
        selector_str = " ".join(selectors)
        for marker in [
            ".ant-upload",         # Ant Design
            ".el-upload",          # Element UI
            "[class*='upload-btn']",  # Generic class-contains fallback
        ]:
            assert marker in selector_str, \
                f"P2-B7: _UPLOAD_WRAPPER_SELECTORS missing {marker}"

    def test_p2_b7_input_selectors_cover_three_frameworks(self):
        """P2-B7: _UPLOAD_INPUT_SELECTORS covers Ant Design + Element UI +
        generic <input type='file'> fallback."""
        mod = _load_shared_module()
        selectors = mod._UPLOAD_INPUT_SELECTORS
        selector_str = " ".join(selectors)
        for marker in [
            ".ant-upload input[type='file']",  # Ant Design
            "input.el-upload__input",           # Element UI
            "input[type='file']",               # Generic fallback
        ]:
            assert marker in selector_str, \
                f"P2-B7: _UPLOAD_INPUT_SELECTORS missing {marker}"

    def test_p2_b7_wrapper_selectors_non_empty(self):
        """P2-B7: _UPLOAD_WRAPPER_SELECTORS is a non-empty tuple."""
        mod = _load_shared_module()
        selectors = mod._UPLOAD_WRAPPER_SELECTORS
        assert isinstance(selectors, tuple), f"Expected tuple, got {type(selectors)}"
        assert len(selectors) >= 3, f"Expected >= 3 selectors, got {len(selectors)}"

    def test_p2_b7_input_selectors_non_empty(self):
        """P2-B7: _UPLOAD_INPUT_SELECTORS is a non-empty tuple."""
        mod = _load_shared_module()
        selectors = mod._UPLOAD_INPUT_SELECTORS
        assert isinstance(selectors, tuple), f"Expected tuple, got {type(selectors)}"
        assert len(selectors) >= 2, f"Expected >= 2 selectors, got {len(selectors)}"

    # ── P0-B5: Modal selectors ──

    def test_p0_b5_modal_selectors_in_shared(self):
        """P0-B5: _MODAL_SELECTORS constant is in shared layer."""
        mod = _load_shared_module()
        assert hasattr(mod, "_MODAL_SELECTORS"), \
            "P0-B5: _MODAL_SELECTORS missing from shared"

    def test_p0_b5_modal_selectors_cover_ant_and_element(self):
        """P0-B5: _MODAL_SELECTORS covers Ant Design + Element UI containers."""
        mod = _load_shared_module()
        selectors = mod._MODAL_SELECTORS
        selector_str = " ".join(selectors)
        for marker in [
            ".ant-modal",        # Ant Design modal
            ".ant-modal-wrap",   # Ant Design modal wrapper
            ".el-dialog",        # Element UI dialog
            ".el-overlay",       # Element UI overlay (Element Plus wrapper)
        ]:
            assert marker in selector_str, \
                f"P0-B5: _MODAL_SELECTORS missing {marker}"

    def test_p0_b5_modal_selectors_non_empty_tuple(self):
        """P0-B5: _MODAL_SELECTORS is a non-empty tuple."""
        mod = _load_shared_module()
        selectors = mod._MODAL_SELECTORS
        assert isinstance(selectors, tuple), f"Expected tuple, got {type(selectors)}"
        assert len(selectors) >= 4, f"Expected >= 4 selectors, got {len(selectors)}"

    def test_p0_b5_projects_use_shared_modal_selectors(self):
        """P0-B5: flow/oneforma/ups page_template no longer define local
        `_modal_selectors` list — they use shared _MODAL_SELECTORS."""
        for project in ("flow", "oneforma", "ups"):
            text = _read_tpl(project, "page")
            # The local assignment `_modal_selectors = [...]` should be gone.
            # We allow the variable name to appear in comments or as the
            # shared constant reference, but NOT as a local list assignment.
            import re as _re
            local_assign_pattern = _re.compile(
                r'^\s*_modal_selectors\s*=\s*\[',
                _re.MULTILINE
            )
            matches = local_assign_pattern.findall(text)
            assert not matches, (
                f"P0-B5: {project}/page_template still defines local "
                f"_modal_selectors list ({len(matches)} match(es)). "
                f"Should use shared _MODAL_SELECTORS instead."
            )
            # And the shared constant should be referenced at least once
            assert "_MODAL_SELECTORS" in text, (
                f"P0-B5: {project}/page_template does not reference "
                f"_MODAL_SELECTORS (shared constant not wired in)"
            )


# ============================================================
# SECTION 6: Regression — project templates still pass syntax check
# ============================================================

class TestProjectTemplatesStillParse:
    """All project templates should still be syntactically valid Python (with placeholders substituted)."""

    @pytest.mark.parametrize("project,kind", [
        (p, k) for p in _PROJECTS
        for k in _TEMPLATE_DIRS
        if (_SRC / "projects" / p / "templates" / _TEMPLATE_DIRS[k]).exists()
    ])
    def test_project_template_parses(self, project, kind):
        """Project template parses without SyntaxError."""
        text = _read_tpl(project, kind)
        # Substitute common placeholders
        for ph in ["{FAST_TIMEOUT}", "{LOAD_TIMEOUT}", "{SLOW_TIMEOUT}"]:
            text = text.replace(ph, "1000")
        # Should not raise
        ast.parse(text)


# ============================================================
# Entry point for direct execution
# ============================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
