"""P-Fix-MultiKeySpaceRepeat: SPACE-separated key sequences must normalize to
comma-separated presses, not reach Keyboard.press("Tab Tab Tab").

Regression evidence (batch 713f5d4b, guid fd0f28fd, 2026-09-26):
  - Case 987406833729675264 Step8: harness standardizer expanded the original
    step "keyboard 'Tab' element" into hint value="Tab Tab Tab" (space-
    separated). P-Fix-MultiKeyRepeat only catches "Tab*3"/"Tab x3", so the
    whole string flowed into Keyboard.press("Tab Tab Tab") → Playwright
    rejected it with "Unknown key".

Fix: in the flow keyboard branch, after P-Fix-MultiKeyRepeat, split on
whitespace and — only when EVERY token is a known key (dict alias, single
char, F-key, or "+"-combo of those) — join with "," to reuse the existing
P-Fix-MultiKey press loop. Unknown tokens leave _key untouched (no
destructive rewriting of prose like "hello world").

This test execs the REAL dict and the REAL block sliced from the flow
page_template.py.tpl (no behavioral drift).
"""
from __future__ import annotations

import re
import textwrap
from pathlib import Path


PAGE_TPL = Path(__file__).resolve().parents[2] / (
    "src/mcp_server/projects/flow/templates/page_template.py.tpl"
)


def _read_tpl_source() -> str:
    return PAGE_TPL.read_text(encoding="utf-8")


def _key_normalize_dict() -> dict:
    """Extract and exec the REAL _KEY_NORMALIZE dict from the template."""
    src = _read_tpl_source()
    m = re.search(r"_KEY_NORMALIZE = \{.*?\n    \}", src, re.DOTALL)
    assert m, "_KEY_NORMALIZE dict literal not found in flow page_template"
    ns: dict = {}
    exec(m.group(0), ns)
    return ns["_KEY_NORMALIZE"]


def _space_repeat_block() -> str:
    """Slice the P-Fix-MultiKeySpaceRepeat block (if _key ... join) from the
    template, dedented for standalone exec."""
    src = _read_tpl_source()
    marker = "P-Fix-MultiKeySpaceRepeat"
    assert marker in src, (
        "P-Fix-MultiKeySpaceRepeat marker not found in flow page_template.py.tpl"
    )
    start = src.index("if _key and len(_key.split()) > 1:", src.index(marker))
    end = src.index("# P-Fix-KeyboardLabel", start)
    return textwrap.dedent(src[start:end])


def _apply_space_repeat_fix(key: str) -> str:
    """Run the real template block against a key string, like the runtime does."""
    ns = {
        "_key": key,
        "_KEY_NORMALIZE": _key_normalize_dict(),
        "_re": re,
    }
    exec(_space_repeat_block(), ns)
    return ns["_key"]


class TestSourceContract:
    """The fix block must exist, sit after MultiKeyRepeat, before KeyboardLabel."""

    def test_marker_present(self):
        assert "P-Fix-MultiKeySpaceRepeat" in _read_tpl_source(), (
            "P-Fix-MultiKeySpaceRepeat fix comment missing from flow "
            "page_template.py.tpl"
        )

    def test_block_order_repeat_then_space_then_label(self):
        src = _read_tpl_source()
        i_repeat = src.index("P-Fix-MultiKeyRepeat:")
        i_space = src.index("P-Fix-MultiKeySpaceRepeat")
        i_label = src.index("P-Fix-KeyboardLabel")
        assert i_repeat < i_space < i_label, (
            "Normalization order must be MultiKeyRepeat → MultiKeySpaceRepeat → "
            "KeyboardLabel; the space-sequence pass consumes the output of the "
            "*3 expander and feeds the comma press loop."
        )

    def test_block_guards_all_tokens_known(self):
        block = _space_repeat_block()
        # single char, dict alias, F-key, plus-combo — all four acceptance arms
        assert "len(_tok) == 1" in block
        assert "_tok.lower() in _KEY_NORMALIZE" in block
        assert '_re.fullmatch(r"F\\d+"' in block
        assert '_tok.split("+")' in block


class TestSpaceSequenceBehavior:
    """Behavior of the real block, exec'd with the real _KEY_NORMALIZE."""

    def test_tab_tab_tab_becomes_comma_joined(self):
        """The exact batch 713f5d4b payload."""
        assert _apply_space_repeat_fix("Tab Tab Tab") == "Tab,Tab,Tab"

    def test_multi_whitespace_collapses(self):
        assert _apply_space_repeat_fix("Tab  Tab   Tab") == "Tab,Tab,Tab"

    def test_mixed_keys_and_fkeys(self):
        assert _apply_space_repeat_fix("Enter F12 Tab") == "Enter,F12,Tab"

    def test_combo_tokens_pass_through(self):
        """'+'-combos are accepted and kept as-is (dict lookup is whole-token)."""
        assert _apply_space_repeat_fix("Control+a Shift+Tab") == "Control+a,Shift+Tab"

    def test_alias_casing_normalized(self):
        assert _apply_space_repeat_fix("tab escape") == "Tab,Escape"

    def test_unknown_token_leaves_key_untouched(self):
        """Prose must never be rewritten destructively."""
        assert _apply_space_repeat_fix("hello world") == "hello world"

    def test_partial_unknown_leaves_key_untouched(self):
        assert _apply_space_repeat_fix("Tab hello") == "Tab hello"

    def test_single_key_unaffected(self):
        """Guard: len(_key.split()) > 1 — single keys skip the whole pass."""
        assert _apply_space_repeat_fix("Tab") == "Tab"

    def test_press_never_receives_space_joined_multikey(self):
        """Downstream contract: whatever _key becomes, a space-separated
        multi-key string must not survive the block (that is what made
        Keyboard.press raise 'Unknown key')."""
        for raw in ("Tab Tab Tab", "Enter Enter"):
            out = _apply_space_repeat_fix(raw)
            assert " " not in out, f"{raw!r} still contains a space after fix: {out!r}"
