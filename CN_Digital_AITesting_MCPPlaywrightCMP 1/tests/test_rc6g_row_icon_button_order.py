"""Unit tests for RC6g-fix: text-button fallback before any-svg fallback.

Bug evidence: batch rerun 2b4e3286 (2026-09-06), case 1015990068277547008
(Configuration - Update Entity (P2) - Edit) failed at step4 with
"Button 'Save' not found in form".

Root cause chain:
  1. Step2 "Click 'Edit' button on the first row" was routed through the
     icon-button path because "Edit" is a single-word icon alias
     (edit -> pencil).
  2. The Configuration rows have TEXT buttons (Edit/Delete) plus DISABLED
     Move up/down arrows. The page contains NO lucide/pencil svgs at all.
  3. `_find_row_icon_button`'s "any button with SVG icon in the row"
     fallback ran BEFORE the text-button fallback and did not skip
     disabled buttons -> it resolved to the row's disabled Move-down
     arrow (visible despite disabled), clicked it (no-op), and reported
     passed with a FABRICATED icon_class ("lucide-pencil" built from the
     alias, not detected) -> false positive.
  4. The inline editor never opened. Step3's anchor row had no input, so
     the page-wide fallback filled the top ADD input, which blurred the
     (never-opened) edit flow, and step4 found no Save button.

Fix (dealforce table_template.py.tpl `_find_row_icon_button`):
  - Text-button fallback (`button:has-text(hint)`) runs BEFORE the
    any-svg fallback.
  - The any-svg fallback skips DISABLED buttons.

Test scope (structural, mirroring test_p_fix_multi_word_label_guard.py):
  1. Source order: text fallback before any-svg fallback.
  2. Disabled-skip present in the any-svg fallback.
  3. Template stays AST-valid after placeholder substitution.
"""
import ast
import re
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_TBL_TPL_PATH = (
    _PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "dealforce"
    / "templates"
    / "table_template.py.tpl"
)


def _load_tpl_text() -> str:
    text = _TBL_TPL_PATH.read_text(encoding="utf-8")
    text = text.replace("{FAST_TIMEOUT}", "1000")
    text = text.replace("{LOAD_TIMEOUT}", "5000")
    return text


def _load_find_row_icon_button_source() -> str:
    text = _load_tpl_text()
    match = re.search(
        r'^async def _find_row_icon_button\(row_locator, icon_hint, column_hint=None\):'
        r".*?(?=\nasync def |\ndef |\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert match, "Could not extract _find_row_icon_button"
    return match.group(0)


class TestRc6gTextFallbackOrder:
    """RC6g: text-button fallback must run before any-svg fallback."""

    def test_text_fallback_before_any_svg_fallback(self):
        src = _load_find_row_icon_button_source()
        text_pos = src.find("_txt_hint = (icon_hint or \"\").strip()")
        svg_pos = src.find('# Fallback: any button with SVG icon in the row')
        assert text_pos != -1, "Text fallback block missing"
        assert svg_pos != -1, "Any-svg fallback block missing"
        assert text_pos < svg_pos, (
            "Text-button fallback must appear BEFORE the any-svg fallback. "
            f"Text at {text_pos}, any-svg at {svg_pos}. See case "
            "1015990068277547008: any-svg resolved to a disabled Move arrow."
        )

    def test_any_svg_fallback_skips_disabled(self):
        src = _load_find_row_icon_button_source()
        svg_pos = src.find('# Fallback: any button with SVG icon in the row')
        tail = src[svg_pos:]
        assert "is_enabled" in tail, (
            "Any-svg fallback must skip disabled buttons "
            "(Move up/down arrows are disabled on the first row but "
            "still visible; clicking them is a silent no-op)."
        )
        # The is_enabled check must precede the return inside the loop
        loop = tail[tail.find("for _i in"):tail.find("except Exception:")]
        assert "is_enabled" in loop and "return _btn" in loop

    def test_disabled_never_returned_unconditionally(self):
        """The old `return _icon_btns.nth(_count - 1)` unconditional
        return must be gone (it could return a disabled button)."""
        src = _load_find_row_icon_button_source()
        svg_pos = src.find('# Fallback: any button with SVG icon in the row')
        tail = src[svg_pos:]
        assert "return _icon_btns.nth(_count - 1)" not in tail, (
            "Unconditional last-button return must be removed — it "
            "returned disabled arrows."
        )


class TestRc6gTemplateValid:
    """The modified template must stay AST-valid."""

    def test_table_template_ast_valid(self):
        text = _load_tpl_text()
        wrapped = "async def __exec__():\n" + "\n".join(
            "    " + line for line in text.split("\n")
        )
        ast.parse(wrapped)

    def test_signature_unchanged(self):
        src = _load_find_row_icon_button_source()
        match = re.search(r"async def _find_row_icon_button\(([^)]+)\)", src)
        assert match, "signature not found"
        params = [p.strip() for p in match.group(1).split(",")]
        assert params == ["row_locator", "icon_hint", "column_hint=None"]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
