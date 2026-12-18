"""Unit tests for Phase A' (P3-HeaderExternalization): strip comments + blank lines.

Spec: mcp-script-size-reduction-layered-externalization/header-base-externalization-plan.md
Phase A': strip comments from HEADER_BASE using tokenize module.

Covers:
  - _strip_comments_and_blanks: pure comment / inline comment / blank / shebang / coding
  - _strip_comments_regex_fallback: when tokenize fails
  - build_header_base with strip_comments=True
  - Integration: sample_code size reduction (79.4KB -> <40KB)
  - Integration: INLINE_HELPERS=1 disables comment stripping
  - Strings containing '#' are preserved
  - Shebang and coding declarations are preserved

Run: python -m pytest tests/adhoc/test_p3_phase_a_strip_comments.py -v
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.base_executor import BaseExecutor  # noqa: E402


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean_env():
    """Remove INLINE_HELPERS env var."""
    saved = os.environ.pop("INLINE_HELPERS", None)
    yield
    if saved is not None:
        os.environ["INLINE_HELPERS"] = saved


@pytest.fixture
def inline_helpers_env():
    """Set INLINE_HELPERS=1."""
    saved = os.environ.get("INLINE_HELPERS")
    os.environ["INLINE_HELPERS"] = "1"
    yield
    if saved is None:
        os.environ.pop("INLINE_HELPERS", None)
    else:
        os.environ["INLINE_HELPERS"] = saved


# ── Test: _strip_comments_and_blanks ──────────────────────────────────────


class TestStripCommentsAndBlanks:
    """Test _strip_comments_and_blanks() token-based comment stripping."""

    def test_strips_pure_comment_lines(self):
        """Lines starting with # (after whitespace) should be removed."""
        lines = [
            "# This is a comment",
            "x = 1",
            "    # Indented comment",
            "y = 2",
        ]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert result == ["x = 1", "y = 2"]

    def test_strips_inline_comments(self):
        """Inline comments (after code) should be stripped, code preserved."""
        lines = [
            "x = 1  # set x to 1",
            "y = 2  # set y to 2",
        ]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert result == ["x = 1", "y = 2"]

    def test_removes_blank_lines(self):
        """Blank lines should be removed."""
        lines = ["x = 1", "", "    ", "y = 2"]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert result == ["x = 1", "y = 2"]

    def test_preserves_strings_containing_hash(self):
        """Strings containing '#' should NOT be treated as comments."""
        lines = [
            '_ICON_ALIASES = {"edit": "pen#cil", "delete": "trash#2"}',
            's = "this # is not a comment"',
        ]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert len(result) == 2
        assert "pen#cil" in result[0]
        assert "trash#2" in result[0]
        assert "this # is not a comment" in result[1]

    def test_preserves_shebang(self):
        """Shebang (#!) lines should be preserved."""
        lines = ["#!/usr/bin/env python", "x = 1"]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert "#!/usr/bin/env python" in result
        assert "x = 1" in result

    def test_preserves_coding_declaration(self):
        """Coding declarations (# -*- coding: utf-8 -*-) should be preserved."""
        lines = ["# -*- coding: utf-8 -*-", "x = 1"]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert any("coding" in line for line in result)
        assert "x = 1" in result

    def test_preserves_coding_equals_form(self):
        """Alternative coding=#coding=utf-8 form should be preserved."""
        lines = ["#coding=utf-8", "x = 1"]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert any("coding" in line for line in result)

    def test_empty_input(self):
        """Empty input should return empty list."""
        assert BaseExecutor._strip_comments_and_blanks([]) == []

    def test_only_comments(self):
        """Input with only comments should return empty list."""
        lines = ["# comment 1", "# comment 2", "    # indented"]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert result == []

    def test_only_blanks(self):
        """Input with only blank lines should return empty list."""
        lines = ["", "    ", ""]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert result == []

    def test_multiline_dict_with_comments(self):
        """Multi-line dict with comments interspersed should preserve dict."""
        lines = [
            "_MAP = {",
            "    # comment in dict",
            "    'a': 1,",
            "    'b': 2,  # inline",
            "}",
        ]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert "_MAP = {" in result
        assert any("'a': 1," in line for line in result)
        assert any("'b': 2," in line for line in result)
        assert "}" in result
        # Comment line should be removed
        assert not any("comment in dict" in line for line in result)

    def test_preserves_decorators(self):
        """@decorator lines should be preserved (not treated as comments)."""
        lines = [
            "@staticmethod",
            "def foo():",
            "    pass",
        ]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        assert "@staticmethod" in result
        assert "def foo():" in result

    def test_preserves_docstrings(self):
        """Triple-quoted strings (docstrings) should be preserved."""
        lines = [
            '"""Module docstring."""',
            "x = 1",
            '"""Function docstring',
            '   multi-line.',
            '"""',
        ]
        result = BaseExecutor._strip_comments_and_blanks(lines)
        # Docstrings are STRING tokens, not COMMENT — must be preserved
        assert any("Module docstring" in line for line in result)
        assert any("Function docstring" in line for line in result)
        assert "x = 1" in result


# ── Test: _strip_comments_regex_fallback ───────────────────────────────────


class TestStripCommentsRegexFallback:
    """Test _strip_comments_regex_fallback() when tokenize fails."""

    def test_strips_pure_comment_lines(self):
        """Pure comment lines should be removed."""
        lines = ["# comment", "x = 1", "    # indented"]
        result = BaseExecutor._strip_comments_regex_fallback(lines)
        assert result == ["x = 1"]

    def test_removes_blank_lines(self):
        """Blank lines should be removed."""
        lines = ["x = 1", "", "y = 2"]
        result = BaseExecutor._strip_comments_regex_fallback(lines)
        assert result == ["x = 1", "y = 2"]

    def test_preserves_shebang(self):
        """Shebang should be preserved."""
        lines = ["#!/usr/bin/env python", "x = 1"]
        result = BaseExecutor._strip_comments_regex_fallback(lines)
        assert "#!/usr/bin/env python" in result

    def test_preserves_coding(self):
        """Coding declaration should be preserved."""
        lines = ["# -*- coding: utf-8 -*-", "x = 1"]
        result = BaseExecutor._strip_comments_regex_fallback(lines)
        assert any("coding" in line for line in result)

    def test_keeps_inline_comments(self):
        """Fallback is conservative — keeps inline comments."""
        lines = ["x = 1  # inline comment"]
        result = BaseExecutor._strip_comments_regex_fallback(lines)
        # Inline comment preserved (fallback is conservative)
        assert "inline comment" in result[0]


# ── Test: build_header_base with strip_comments ───────────────────────────


class TestBuildHeaderBaseStripComments:
    """Test build_header_base() with strip_comments=True."""

    def test_strip_comments_false_preserves_comments(self):
        """When strip_comments=False, comments should be preserved."""
        lines = [
            "# header comment",
            "import json",
            "_X = 1",
            "",
            "if _action == 'click':",
            "    pass",
        ]
        # header_end = 4 (line index of 'if _action')
        result = BaseExecutor.build_header_base(lines, [], 4, strip_comments=False)
        assert "# header comment" in result
        assert "import json" in result

    def test_strip_comments_true_removes_comments(self):
        """When strip_comments=True, comments should be removed."""
        lines = [
            "# header comment",
            "import json",
            "_X = 1",
            "",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(lines, [], 4, strip_comments=True)
        assert "# header comment" not in result
        assert "import json" in result
        assert "_X = 1" in result

    def test_strip_comments_true_removes_blank_lines(self):
        """When strip_comments=True, blank lines should be removed."""
        lines = [
            "import json",
            "",
            "",
            "_X = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(lines, [], 4, strip_comments=True)
        # No blank lines in result
        assert "" not in result.split("\n")

    def test_strip_comments_preserves_strings_with_hash(self):
        """When strip_comments=True, strings containing '#' should be preserved."""
        lines = [
            '_MAP = {"key": "value#1", "x": "y#2"}',
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(lines, [], 1, strip_comments=True)
        assert "value#1" in result
        assert "y#2" in result

    def test_strip_comments_combines_with_strip_all_helpers(self):
        """strip_comments and strip_all_helpers can both be True."""
        lines = [
            "# header comment",
            "import json",
            "",
            "async def _helper():",
            "    pass",
            "",
            "_X = 1",
            "if _action == 'click':",
            "    pass",
        ]
        # header_end = 7 (index of 'if _action')
        result = BaseExecutor.build_header_base(
            lines, [], 7,
            strip_all_helpers=True,
            strip_comments=True,
        )
        # Helper removed
        assert "async def _helper" not in result
        # Comment removed
        assert "# header comment" not in result
        # Blank lines removed
        assert "" not in result.split("\n")
        # Other code preserved
        assert "import json" in result
        assert "_X = 1" in result


# ── Integration: sample_code size reduction ───────────────────────────────


class TestSampleCodeSizeReduction:
    """Integration: verify sample_code size is reduced after Phase A'."""

    def test_sample_code_under_40kb(self):
        """After Phase A', sample_code should be < 40 KB."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        size_kb = len(code) / 1024
        assert size_kb < 40, (
            f"sample_code {size_kb:.1f}KB exceeds 40KB threshold "
            f"(Phase A' should reduce from 79.4KB to <40KB)"
        )

    def test_sample_code_still_compiles(self):
        """After Phase A', sample_code should still be valid Python (parseable).

        Note: sample_code contains `await` at module level because it's
        wrapped in `async def __exec__()` at runtime by playwright_manager.
        We use ast.parse() instead of compile() to validate syntax only.
        """
        import ast
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        # Should parse without SyntaxError (await outside function is OK at parse stage)
        ast.parse(code)

    def test_sample_code_contains_intent_json(self):
        """sample_code should still contain the intent JSON after stripping."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        assert "click" in code
        assert "Save" in code

    def test_sample_code_contains_action_block(self):
        """sample_code should still contain the ACTION_BLOCK."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        # ACTION_BLOCK marker
        assert "if _action == " in code or "if _action==" in code

    def test_no_inline_helpers_after_phase_a(self):
        """Phase A' should not re-introduce inline helpers.

        B16 fix: helpers in _SKIP_NAMES (e.g., _click_with_spa_wait) are
        intentionally inlined per-template because modal/page/table versions
        have incompatible return types (None/JSON string vs dict). These
        skip-list helpers are exempt from the "0 inline helpers" expectation.
        """
        import re
        from src.mcp_server.helper_bundle import _SKIP_NAMES
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        helpers = re.findall(
            r'^(?:async\s+def|def)\s+(_[a-z_]+)', code, re.MULTILINE
        )
        non_skip_helpers = [h for h in helpers if h not in _SKIP_NAMES]
        assert len(non_skip_helpers) == 0, (
            f"Expected 0 non-skip-list inline helpers after Phase A', "
            f"found {len(non_skip_helpers)}: {non_skip_helpers}"
        )


# ── Integration: INLINE_HELPERS=1 disables comment stripping ──────────────


class TestInlineHelpersDisablesStripComments:
    """Integration: INLINE_HELPERS=1 should disable comment stripping."""

    def test_inline_helpers_env_has_comments_in_sample_code(self, inline_helpers_env):
        """When INLINE_HELPERS=1, comments should be preserved in sample_code."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        # INLINE_HELPERS=1 → comments should be present (legacy mode)
        assert "#" in code, (
            "Expected comments in sample_code when INLINE_HELPERS=1 (legacy mode)"
        )

    def test_inline_helpers_env_sample_code_larger(self, inline_helpers_env, _clean_env):
        """sample_code with INLINE_HELPERS=1 should be larger than with P3 enabled.

        Note: TestingCoworkerPageExecutor caches _HEADER_BASE at register() time,
        so we must re-register to pick up the env var change.
        """
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        # P3 enabled (default) — register with INLINE_HELPERS unset
        os.environ.pop("INLINE_HELPERS", None)
        TestingCoworkerPageExecutor.register()
        code_p3 = TestingCoworkerPageExecutor.build("click", intent)
        size_p3 = len(code_p3)

        # INLINE_HELPERS=1 — re-register to rebuild cached _HEADER_BASE
        os.environ["INLINE_HELPERS"] = "1"
        try:
            TestingCoworkerPageExecutor.register()
            code_inline = TestingCoworkerPageExecutor.build("click", intent)
            size_inline = len(code_inline)
        finally:
            # Restore P3 mode + re-register
            os.environ.pop("INLINE_HELPERS", None)
            TestingCoworkerPageExecutor.register()

        # Inline should be larger (helpers + comments included)
        assert size_inline > size_p3, (
            f"Inline ({size_inline}B) should be > P3 ({size_p3}B) — "
            "inline includes helpers + comments"
        )
        # P3 should achieve significant reduction
        reduction_pct = (1 - size_p3 / size_inline) * 100
        assert reduction_pct > 30, (
            f"P3 reduction is only {reduction_pct:.1f}% — expected >30% "
            "(helpers + comments should be stripped)"
        )


# ── Integration: real template constant tables preserved ─────────────────


class TestRealTemplateConstantsPreserved:
    """Integration: verify constant tables (_ICON_ALIASES etc.) are handled correctly.

    Phase A' (comment stripping) preserves constant tables in sample_code.
    Phase B' (constant externalization) removes them from sample_code and
    injects them at exec() time via helper_bundle (when INLINE_HELPERS != "1").
    """

    def test_icon_aliases_preserved(self):
        """_ICON_ALIASES dict handling depends on externalization mode.

        - INLINE_HELPERS=1 (legacy): _ICON_ALIASES stays in sample_code
        - INLINE_HELPERS!=1 (default, externalized): _ICON_ALIASES is removed
          from sample_code and injected via helper_bundle at exec() time
        """
        import os
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        if os.environ.get("INLINE_HELPERS", "") == "1":
            # Legacy mode: constants should be in sample_code
            assert "_ICON_ALIASES" in code or "edit" in code
        else:
            # Externalized mode: constants removed from sample_code (injected via helper_bundle)
            assert "_ICON_ALIASES = {" not in code

    def test_css_prefix_constants_preserved(self):
        """_CSS_PREFIX and selector constants should be preserved."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        # _CSS_PREFIX should be set at runtime (depends on snapshot)
        assert "_CSS_PREFIX" in code

    def test_imports_preserved(self):
        """Import statements should be preserved."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        assert "import json" in code or "import json as" in code
        assert "import logging" in code

    def test_intent_parsing_preserved(self):
        """Intent parsing logic (_intent = _json.loads(...)) should be preserved."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        assert "_intent = " in code
        assert "_action = " in code
        assert "_target = " in code
