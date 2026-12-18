"""Unit tests for P-Fix-MultiWordLabelGuard (centrifuge_pricing table_template).

Bug: runGuid=f826bf79 Step 25 "Click the 'Add Existing Locale' button" failed
with MODAL_NOT_OPENED_ZERO_EFFECT.

Root cause:
  1. `_is_icon_action_label("Add Existing Locale")` returned True because
     `_normalize_icon_name` used substring matching ("add" is substring of
     "add existing locale" → returned "plus"), and "plus" is in
     _ICON_ALIASES.values() → returned True.
  2. This routed the step through the icon-button path
     (`_find_row_icon_button` with `.first` selector).
  3. The page had 2 lucide-plus buttons (audit-dom idx=10 and idx=15).
     `.first` picked the wrong one → click had no effect → L1Verify
     MODAL_NOT_OPENED_ZERO_EFFECT → case failed.

Fix:
  - `_is_icon_action_label`: multi-word labels that are NOT exact
    _ICON_ALIASES keys return False (they are buttons with text + icon,
    not icon-only buttons).
  - `_find_row_icon_button`: when icon_hint is multi-word, prefer
    text+icon compound selector before falling back to icon-only selector.

Test scope:
  1. _is_icon_action_label behavior (pure Python, no Playwright)
  2. _find_row_icon_button multi-word selector construction (mock page)
"""
import ast
import re
import sys
import types
from pathlib import Path

import pytest

# ============================================================
# Path setup
# ============================================================
_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_TBL_TPL_PATH = (
    _PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "centrifuge_pricing"
    / "templates"
    / "table_template.py.tpl"
)


def _load_table_module():
    """Load centrifuge_pricing table_template.py.tpl as a Python module.

    The .tpl file contains top-level `await` statements (it's rendered
    inside `async def __exec__():` at runtime), so we can't exec the
    whole file. Instead, we extract only the pure-Python helper functions
    we need to test:
      - _ICON_ALIASES (dict literal)
      - _normalize_icon_name (def)
      - _is_icon_action_label (def)
    by text-scanning the file and exec'ing just those definitions.

    For async helpers (_find_row_icon_button), we extract the function
    source and exec it inside a fake async namespace.
    """
    text = _TBL_TPL_PATH.read_text(encoding="utf-8")
    text = text.replace("{FAST_TIMEOUT}", "1000")
    text = text.replace("{LOAD_TIMEOUT}", "5000")

    mod = types.ModuleType("centrifuge_table_test_module")
    mod.__file__ = str(_TBL_TPL_PATH)
    mod.__dict__["_re"] = re

    # Extract _ICON_ALIASES dict literal
    aliases_match = re.search(
        r'^_ICON_ALIASES\s*=\s*\{.*?^\}',
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert aliases_match, "Could not extract _ICON_ALIASES from table_template.py.tpl"
    exec(aliases_match.group(0), mod.__dict__)

    # Extract _normalize_icon_name function
    norm_match = re.search(
        r'^def _normalize_icon_name\(raw\):.*?(?=\n(?:async )?def |\Z)',
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert norm_match, "Could not extract _normalize_icon_name"
    exec(norm_match.group(0), mod.__dict__)

    # Extract _is_icon_action_label function
    is_icon_match = re.search(
        r'^def _is_icon_action_label\(label_text\):.*?(?=\n(?:async )?def |\Z)',
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert is_icon_match, "Could not extract _is_icon_action_label"
    exec(is_icon_match.group(0), mod.__dict__)

    return mod


def _load_find_row_icon_button_source():
    """Extract _find_row_icon_button source code from table_template.py.tpl.

    Returns the function source as a string (for syntax inspection only).
    The function is async and depends on module globals (_re, _normalize_icon_name,
    _locate_column_scope, page, {FAST_TIMEOUT}), so we don't exec it here.
    Instead, tests use mock page and patch _locate_column_scope.
    """
    text = _TBL_TPL_PATH.read_text(encoding="utf-8")
    text = text.replace("{FAST_TIMEOUT}", "1000")
    text = text.replace("{LOAD_TIMEOUT}", "5000")
    match = re.search(
        r'^async def _find_row_icon_button\(row_locator, icon_hint, column_hint=None\):.*?(?=\nasync def |\ndef |\Z)',
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert match, "Could not extract _find_row_icon_button"
    return match.group(0)


@pytest.fixture(scope="module")
def tbl_module():
    """Load the table_template module once per test module run."""
    return _load_table_module()


# ============================================================
# 1. _is_icon_action_label — pure Python behavior
# ============================================================

class TestIsIconActionLabelMultiWordGuard:
    """P-Fix-MultiWordLabelGuard: multi-word labels that are NOT exact
    _ICON_ALIASES keys should return False.

    Bug evidence: "Add Existing Locale" was misclassified as icon-only
    action, routing it through `_find_row_icon_button` with `.first`
    selector. The page had 2 lucide-plus buttons → wrong one clicked →
    MODAL_NOT_OPENED_ZERO_EFFECT.
    """

    def test_multi_word_label_returns_false(self, tbl_module):
        """Multi-word labels NOT in _ICON_ALIASES return False.

        'Add Existing Locale' is a shadcn button with visible text +
        lucide-plus icon, NOT an icon-only button. It should go through
        the text-based button path (_find_card_action_button /
        button:has-text).
        """
        assert tbl_module._is_icon_action_label("Add Existing Locale") is False

    def test_multi_word_label_with_add_keyword_returns_false(self, tbl_module):
        """Any multi-word label starting with 'Add' returns False
        (unless it's an exact _ICON_ALIASES key, which 'Add X' is not)."""
        assert tbl_module._is_icon_action_label("Add New Service") is False
        assert tbl_module._is_icon_action_label("Add Combination") is False
        assert tbl_module._is_icon_action_label("Add Buy Rate") is False

    def test_multi_word_label_with_delete_keyword_returns_false(self, tbl_module):
        """Multi-word labels with 'delete' keyword return False unless
        they are exact _ICON_ALIASES keys.

        'delete combination row' is NOT an exact key (the exact key is
        'delete combination'), so it returns False under the new guard.
        This is a behavior change from before (previously True via
        keyword check), but it's safer: the text-based button path will
        still find the button via button:has-text.
        """
        assert tbl_module._is_icon_action_label("delete combination row") is False
        assert tbl_module._is_icon_action_label("delete this service") is False

    def test_single_word_label_keeps_original_behavior(self, tbl_module):
        """Single-word labels keep the original icon-action logic.

        'Edit', 'Delete', 'Add' are single words → still return True
        (they are likely icon-only buttons without visible text).
        """
        assert tbl_module._is_icon_action_label("Edit") is True
        assert tbl_module._is_icon_action_label("Delete") is True
        assert tbl_module._is_icon_action_label("Add") is True

    def test_exact_icon_aliases_key_returns_true(self, tbl_module):
        """Exact _ICON_ALIASES keys (including multi-word) return True.

        'delete combination', 'reset password', 'view details' are
        explicit multi-word keys in _ICON_ALIASES → return True.
        """
        assert tbl_module._is_icon_action_label("delete combination") is True
        assert tbl_module._is_icon_action_label("reset password") is True
        assert tbl_module._is_icon_action_label("view details") is True
        assert tbl_module._is_icon_action_label("deactivate user") is True

    def test_empty_and_none_label_returns_false(self, tbl_module):
        """Edge cases: empty/None label returns False."""
        assert tbl_module._is_icon_action_label("") is False
        assert tbl_module._is_icon_action_label(None) is False

    def test_single_word_icon_alias_returns_true(self, tbl_module):
        """Single-word labels that map to icon aliases return True.

        'edit' → 'pencil' (in values) → True
        'trash' → 'trash2' (in values) → True
        """
        assert tbl_module._is_icon_action_label("edit") is True
        assert tbl_module._is_icon_action_label("trash") is True
        assert tbl_module._is_icon_action_label("pencil") is True

    def test_single_word_keyword_match_returns_true(self, tbl_module):
        """Single-word labels matching keyword list return True.

        Keywords: deactivate, delete, remove, edit, reset, password, key,
        pencil, trash, details, note, sticky, sort, download, activate,
        close, cancel.
        """
        # 'details' is a keyword AND an _ICON_ALIASES value (sticky-note
        # is the value for 'details' key, but 'details' alone is also a
        # keyword). Either way returns True.
        assert tbl_module._is_icon_action_label("details") is True
        # 'sort' is a keyword
        assert tbl_module._is_icon_action_label("sort") is True
        # 'download' is a keyword
        assert tbl_module._is_icon_action_label("download") is True

    def test_regression_add_existing_locale_returns_false(self, tbl_module):
        """Regression guard: 'Add Existing Locale' MUST return False.

        This is the exact label that caused runGuid=f826bf79 Step 25
        failure. If this assertion fails, the P-Fix-MultiWordLabelGuard
        has been reverted or bypassed.
        """
        result = tbl_module._is_icon_action_label("Add Existing Locale")
        assert result is False, (
            "P-Fix-MultiWordLabelGuard regression: 'Add Existing Locale' "
            "must return False to avoid icon-button path misrouting. "
            "See runGuid=f826bf79 Step 25 MODAL_NOT_OPENED_ZERO_EFFECT."
        )


# ============================================================
# 2. _find_row_icon_button — multi-word selector construction
# ============================================================

class TestFindRowIconButtonMultiWordSelector:
    """P-Fix-MultiWordLabelGuard: when icon_hint is multi-word, prefer
    text+icon compound selector before falling back to icon-only selector.

    Test strategy: extract the function source code and verify the
    multi-word branch exists with text+icon compound selectors. We
    can't easily exec the async function (it depends on many module
    globals), so we validate the source code structure.
    """

    def test_multi_word_branch_exists_in_source(self):
        """The function source must contain a multi-word branch that
        uses text+icon compound selectors BEFORE the icon-only fallback.

        This is a structural test: it verifies the fix is present in
        the source code. Runtime behavior is validated by integration
        tests (actual case runs).
        """
        src = _load_find_row_icon_button_source()
        # Multi-word detection logic must be present
        assert "_is_multi_word_hint" in src, (
            "Multi-word hint detection missing from _find_row_icon_button. "
            "P-Fix-MultiWordLabelGuard not applied."
        )
        assert "len(_hint_words) > 1" in src, (
            "Multi-word check (len > 1) missing."
        )
        # Text+icon compound selectors must be present
        assert "button:has-text(" in src, (
            "Text+icon compound selector (button:has-text) missing. "
            "Multi-word hint must use compound selector to avoid "
            ".first picking wrong button."
        )
        assert ":has(svg.lucide-" in src, (
            "Icon class filter missing from compound selector."
        )

    def test_multi_word_branch_precedes_icon_only_fallback(self):
        """The multi-word compound selector branch must appear BEFORE
        the icon-only fallback (`button:has(svg.lucide-{_iv})` without
        has-text).

        Order matters: if icon-only fallback runs first, `.first` will
        still pick the wrong button.
        """
        src = _load_find_row_icon_button_source()
        # Find position of multi-word compound selector
        compound_pos = src.find("button:has-text(")
        # Find position of icon-only fallback (the one NOT preceded by has-text)
        # The icon-only block starts with "_icon_variants" loop
        icon_only_pos = src.find("_icon_variants = [")
        assert compound_pos != -1, "Compound selector not found"
        assert icon_only_pos != -1, "Icon-only fallback not found"
        assert compound_pos < icon_only_pos, (
            "Compound selector must appear BEFORE icon-only fallback. "
            f"Compound at {compound_pos}, icon-only at {icon_only_pos}."
        )

    def test_compound_selector_uses_full_label_text(self):
        """The compound selector must use the full icon_hint text
        (not just the normalized icon name).

        e.g. for icon_hint='Add Existing Locale', the selector should be
        `button:has-text('Add Existing Locale'):has(svg.lucide-plus)`,
        NOT `button:has-text('plus'):has(svg.lucide-plus)`.
        """
        src = _load_find_row_icon_button_source()
        # The compound selector must reference {icon_hint} (full text)
        # not {_icon} (normalized)
        assert "has-text('{icon_hint}')" in src or 'has-text("{icon_hint}")' in src, (
            "Compound selector must use {icon_hint} (full text), not "
            "{_icon} (normalized icon name)."
        )


# ============================================================
# 3. Template syntax validation (regression guard)
# ============================================================

class TestTemplateSyntaxValidation:
    """Validate that the modified template file is syntactically valid."""

    def test_table_template_ast_valid(self):
        """table_template.py.tpl must be AST-valid after placeholder substitution.

        Note: the .tpl file contains top-level `await` statements (it's
        rendered inside `async def __exec__():` at runtime), so we wrap
        it in an async function before AST parsing.
        """
        text = _TBL_TPL_PATH.read_text(encoding="utf-8")
        text = text.replace("{FAST_TIMEOUT}", "1000")
        text = text.replace("{LOAD_TIMEOUT}", "5000")
        # Wrap in async function to make top-level await valid
        wrapped = "async def __exec__():\n" + "\n".join(
            "    " + line for line in text.split("\n")
        )
        # Must not raise SyntaxError
        ast.parse(wrapped)

    def test_is_icon_action_label_unchanged_signature(self, tbl_module):
        """_is_icon_action_label must keep the same signature (1 param)."""
        import inspect
        sig = inspect.signature(tbl_module._is_icon_action_label)
        params = list(sig.parameters.keys())
        assert params == ["label_text"], (
            f"Unexpected signature: {params}. Expected ['label_text']."
        )

    def test_find_row_icon_button_unchanged_signature(self):
        """_find_row_icon_button must keep the same signature (3 params).

        We verify by parsing the function definition from source.
        """
        src = _load_find_row_icon_button_source()
        # Extract signature from "async def _find_row_icon_button(...)"
        match = re.search(
            r'async def _find_row_icon_button\(([^)]+)\)',
            src,
        )
        assert match, "Could not extract _find_row_icon_button signature"
        params = [p.strip() for p in match.group(1).split(",")]
        assert params == ["row_locator", "icon_hint", "column_hint=None"], (
            f"Unexpected signature: {params}. "
            "Expected ['row_locator', 'icon_hint', 'column_hint=None']."
        )
