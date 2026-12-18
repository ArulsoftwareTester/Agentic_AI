"""Unit tests for P-Fix-PageClear: clear action support in TestingCoworkerPageExecutor.

Background:
    P4 "Search/Filter" scenario step 4 generates action text
    "Clear the 'X' input field". The _derive_intent_hint_from_action
    pattern matcher produces intent_hint.action="clear" for this.

    However, TestingCoworkerPageExecutor.ACTION_BLOCKS had no 'clear' key —
    only click (+ 6 sub), navigate, verify, fill, keyboard, wait. The
    page_template.py.tpl also had no `elif _action == "clear":` branch.

    Symptom (5 P4 cases failing precheck, runGuid from 2026-08-09 run):
        KeyError: "ExecutorBase[testing_coworker_page]: action 'clear' not
        in ACTION_BLOCKS (available: ['click', 'click:button', 'click:link',
        'click:icon', 'click:menu_item', 'click:tab', 'click:text',
        'navigate', 'verify', 'fill', 'keyboard', 'wait'])"

Fix:
    1. page_template.py.tpl: add `elif _action == "clear":` block between
       fill and keyboard. Mirrors fill's locator strategy (recorded_locator
       → placeholder → label → fallback selectors) but calls .clear()
       instead of .fill(value).
    2. page_executor.py:
       - Add _CLEAR_START line marker (between _FILL_START and _KEYBOARD_START)
       - Add _PAGE_ACTION_CLEAR block constant
       - Update _PAGE_ACTION_FILL range to end at _CLEAR_START
       - Add 'clear' entry to _ACTION_HELPER_NAMES (same helpers as fill)
       - Add 'clear': _PAGE_ACTION_CLEAR to ACTION_BLOCKS

Test coverage:
    1. ACTION_BLOCKS contains 'clear' key
    2. Available actions list now includes 'clear' (regression guard)
    3. _PAGE_ACTION_CLEAR block constant exists and contains clear logic
    4. _PAGE_ACTION_FILL block does NOT include the clear action block
       (boundary check — fill ends before clear starts)
    5. _ACTION_HELPER_NAMES['clear'] mirrors fill's helper list
    6. page_template.py.tpl has the `elif _action == "clear":` block
    7. The clear block calls Playwright .clear() (not .fill("") workaround)
    8. The clear block has same 4 locator fallbacks as fill (recorded →
       placeholder → label → fallback selectors)
    9. End-to-end: TestingCoworkerPageExecutor.build('clear', intent_json)
       produces valid Python code that passes AST parse
    10. Generated code references _locate_by_recorded_locator helper
    11. Real-world P4 step 4 intent_hint (action=clear, target.type=input,
        target.label="Environment Name") builds successfully
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SRC = _REPO_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

_TPL_PATH = _REPO_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates" / "page_template.py.tpl"
_EXECUTOR_PATH = _REPO_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker" / "page_executor.py"


class TestPageExecutorClearActionRegistered:
    """Verify TestingCoworkerPageExecutor has 'clear' action registered."""

    def test_action_blocks_contains_clear(self):
        """ACTION_BLOCKS must include the 'clear' key."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        assert "clear" in TestingCoworkerPageExecutor.ACTION_BLOCKS, (
            "ACTION_BLOCKS must include 'clear' key — without it, precheck "
            "fails with KeyError for P4 Search/Filter step 4 'Clear the X input field'"
        )

    def test_available_actions_list_includes_clear(self):
        """Regression guard: 'clear' must appear in the list of available actions."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        actions = sorted(TestingCoworkerPageExecutor.ACTION_BLOCKS.keys())
        assert "clear" in actions, f"'clear' missing from actions: {actions}"

    def test_clear_block_is_distinct_from_fill(self):
        """The 'clear' block must be a distinct block (not aliased to fill)."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        # clear and fill should reference different block strings — clear
        # has .clear() calls, fill has .fill(_value, ...) calls.
        clear_block = TestingCoworkerPageExecutor.ACTION_BLOCKS["clear"]
        fill_block = TestingCoworkerPageExecutor.ACTION_BLOCKS["fill"]
        assert clear_block != fill_block, (
            "clear and fill share the same ACTION_BLOCK — they must be "
            "distinct so clear uses .clear() not .fill(value)"
        )

    def test_clear_helpers_match_fill(self):
        """clear's helper list must mirror fill's (both use _locate_by_recorded_locator)."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        helpers = TestingCoworkerPageExecutor.ACTION_HELPERS
        assert helpers.get("clear") == helpers.get("fill"), (
            f"clear helpers {helpers.get('clear')} must match fill helpers "
            f"{helpers.get('fill')} — both use the same locator strategy"
        )


class TestPageTemplateClearBlock:
    """Verify page_template.py.tpl has the clear action block."""

    @pytest.fixture
    def template_text(self):
        return _TPL_PATH.read_text(encoding="utf-8")

    def test_template_has_clear_action_branch(self, template_text):
        """page_template.py.tpl must contain `elif _action == "clear":`."""
        assert 'elif _action == "clear":' in template_text, (
            "page_template.py.tpl missing `elif _action == \"clear\":` block — "
            "the P-Fix-PageClear fix requires this branch"
        )

    def test_clear_block_uses_playwright_clear_method(self, template_text):
        """clear block must call Playwright .clear() (not .fill("") workaround)."""
        # Find the clear block
        match = re.search(
            r'elif _action == "clear":(.*?)(?=^elif _action == |^else:)',
            template_text,
            re.DOTALL | re.MULTILINE,
        )
        assert match, "clear block not found in template"
        clear_block = match.group(1)
        # Must contain .clear(timeout=... — Playwright's clear method
        assert re.search(r"\.clear\s*\(\s*timeout\s*=", clear_block), (
            "clear block must call .clear(timeout=...) — Playwright's "
            "canonical clear method, not a .fill('') workaround"
        )

    def test_clear_block_has_four_locator_fallbacks(self, template_text):
        """clear must mirror fill's 4-tier locator strategy."""
        match = re.search(
            r'elif _action == "clear":(.*?)(?=^elif _action == |^else:)',
            template_text,
            re.DOTALL | re.MULTILINE,
        )
        assert match, "clear block not found in template"
        clear_block = match.group(1)
        # 4 locator strategies: recorded_locator → placeholder → label → fallback selectors
        assert "_locate_by_recorded_locator" in clear_block, \
            "clear must try recorded_locator first (Phase 5 recorder support)"
        assert "get_by_placeholder" in clear_block, \
            "clear must fall back to placeholder lookup"
        assert "get_by_label" in clear_block, \
            "clear must fall back to label lookup"
        assert "_input_selectors" in clear_block, \
            "clear must have fallback CSS selector list"

    def test_clear_block_returns_passed_status(self, template_text):
        """clear block must return status='passed' on success."""
        match = re.search(
            r'elif _action == "clear":(.*?)(?=^elif _action == |^else:)',
            template_text,
            re.DOTALL | re.MULTILINE,
        )
        assert match, "clear block not found in template"
        clear_block = match.group(1)
        assert '"status": "passed"' in clear_block or '"status":"passed"' in clear_block, \
            "clear block must return status='passed' on success"
        assert '"cleared"' in clear_block, \
            "clear block must report 'cleared' field on success"

    def test_clear_block_before_keyboard(self, template_text):
        """clear block must appear BEFORE keyboard block (between fill and keyboard)."""
        clear_idx = template_text.find('elif _action == "clear":')
        keyboard_idx = template_text.find('elif _action == "keyboard":')
        fill_idx = template_text.find('elif _action == "fill":')
        assert clear_idx > 0, "clear block not found"
        assert keyboard_idx > 0, "keyboard block not found"
        assert fill_idx > 0, "fill block not found"
        assert fill_idx < clear_idx < keyboard_idx, (
            f"Block order wrong: fill={fill_idx} clear={clear_idx} keyboard={keyboard_idx} "
            f"— clear must be between fill and keyboard"
        )


class TestPageExecutorClearStartMarker:
    """Verify page_executor.py has _CLEAR_START line marker."""

    @pytest.fixture
    def executor_text(self):
        return _EXECUTOR_PATH.read_text(encoding="utf-8")

    def test_has_clear_start_marker(self, executor_text):
        """page_executor.py must define _CLEAR_START constant."""
        assert "_CLEAR_START = BaseExecutor.find_template_line" in executor_text, (
            "page_executor.py missing _CLEAR_START marker — "
            "without it, _PAGE_ACTION_CLEAR block cannot be extracted"
        )

    def test_has_page_action_clear_constant(self, executor_text):
        """page_executor.py must define _PAGE_ACTION_CLEAR block constant."""
        assert "_PAGE_ACTION_CLEAR = BaseExecutor.normalize_block_first_line" in executor_text, (
            "page_executor.py missing _PAGE_ACTION_CLEAR block constant"
        )

    def test_fill_block_uses_clear_start_as_end(self, executor_text):
        """_PAGE_ACTION_FILL range must end at _CLEAR_START (not _KEYBOARD_START)."""
        # The fill block is built from _TEMPLATE_LINES[_FILL_START:_CLEAR_START]
        # (previously _FILL_START:_KEYBOARD_START before P-Fix-PageClear).
        fill_pattern = r"_PAGE_ACTION_FILL = BaseExecutor\.normalize_block_first_line\(\s*'\\n'\.join\(_TEMPLATE_LINES\[_FILL_START:_CLEAR_START\]\)"
        assert re.search(fill_pattern, executor_text), (
            "_PAGE_ACTION_FILL must use [_FILL_START:_CLEAR_START] range — "
            "if it still uses [_FILL_START:_KEYBOARD_START], the fill block "
            "would include the clear block, breaking the boundary."
        )

    def test_clear_block_uses_keyboard_start_as_end(self, executor_text):
        """_PAGE_ACTION_CLEAR range must end at _KEYBOARD_START."""
        clear_pattern = r"_PAGE_ACTION_CLEAR = BaseExecutor\.normalize_block_first_line\(\s*'\\n'\.join\(_TEMPLATE_LINES\[_CLEAR_START:_KEYBOARD_START\]\)"
        assert re.search(clear_pattern, executor_text), (
            "_PAGE_ACTION_CLEAR must use [_CLEAR_START:_KEYBOARD_START] range"
        )


class TestBuildSampleCodeForClearAction:
    """End-to-end: verify build() produces valid Python code for clear action."""

    @pytest.fixture
    def built_clear_code(self):
        """Build sample_code for a clear action intent and return it."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        TestingCoworkerPageExecutor.register()
        intent = {
            "action": "clear",
            "target": {"type": "input", "label": "Environment Name"},
            "project": "testing_coworker",
        }
        intent_json = json.dumps(intent, ensure_ascii=False)
        return TestingCoworkerPageExecutor.build("clear", intent_json)

    def test_build_returns_non_empty_code(self, built_clear_code):
        """build() must return non-empty Python code."""
        assert built_clear_code, "build() returned empty code"
        assert len(built_clear_code) > 100, \
            f"build() returned suspiciously short code: {len(built_clear_code)} chars"

    def test_built_code_is_valid_python(self, built_clear_code):
        """Generated code must pass AST parse (no syntax errors)."""
        ast.parse(built_clear_code)

    def test_built_code_contains_clear_logic(self, built_clear_code):
        """Generated code must contain the .clear() call."""
        # The generated code is the template with intent_json substituted.
        # The clear block's .clear(timeout=...) call must be present.
        assert re.search(r"\.clear\s*\(\s*timeout\s*=", built_clear_code), (
            "Generated code missing .clear(timeout=...) call — "
            "the clear action block was not included in the built code"
        )

    def test_built_code_references_recorded_locator_helper(self, built_clear_code):
        """Generated code must reference _locate_by_recorded_locator helper."""
        assert "_locate_by_recorded_locator" in built_clear_code, \
            "Generated code missing _locate_by_recorded_locator helper reference"

    def test_built_code_does_not_call_fill_for_clear(self, built_clear_code):
        """The clear action block must NOT contain .fill(_value, ...) calls.

        The clear block is separate from fill — calling .fill(_value) would
        be a bug (would overwrite the input instead of clearing it).

        Note: in the built code, ExecutorBase.build() trims to just the
        requested action's block (plus fallback else). The first `elif` in
        the template is normalized to `if` by normalize_block_first_line,
        so the built code starts with `if _action == "clear":` (not elif).
        """
        # Match either `if _action == "clear":` (built code) or
        # `elif _action == "clear":` (raw template).
        match = re.search(
            r'(?:if|elif) _action == "clear":(.*?)(?=elif _action == "|else:)',
            built_clear_code,
            re.DOTALL,
        )
        assert match, "clear block not found in built code"
        clear_block = match.group(1)
        # The clear block must not have .fill(_value, ...) — only .clear(timeout=...)
        assert not re.search(r"\.fill\s*\(\s*_value", clear_block), (
            "clear block contains .fill(_value) call — this is a bug, "
            "clear should only call .clear(timeout=...)"
        )


class TestRealWorldP4ClearIntentHint:
    """Verify the real-world P4 step 4 intent_hint builds successfully."""

    @pytest.mark.parametrize("action_text,label", [
        ("Clear the 'Environment Name' input field", "Environment Name"),
        ("Clear the 'Test Case Name' input field", "Test Case Name"),
        ("Clear the 'Words' search field", "Words"),
    ])
    def test_p4_clear_intent_builds_successfully(self, action_text, label):
        """The intent_hint produced by _derive_intent_hint_from_action for
        'Clear the X input field' must build valid Python code via the
        page executor."""
        # Re-import the derivation function (lives in scenario_templates)
        _SCRIPTS = _REPO_ROOT / "scripts"
        if str(_SCRIPTS) not in sys.path:
            sys.path.insert(0, str(_SCRIPTS))
        from semantic_harness._50_scenarios.scenario_templates import (
            _derive_intent_hint_from_action,
        )

        # Step 1: derive intent_hint from action text
        intent_hint = _derive_intent_hint_from_action(action_text)
        assert intent_hint["action"] == "clear", \
            f"Expected action='clear' for {action_text!r}, got {intent_hint.get('action')!r}"
        assert intent_hint["target"]["label"] == label, \
            f"Expected label={label!r}, got {intent_hint['target'].get('label')!r}"

        # Step 2: build sample_code via page executor
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        TestingCoworkerPageExecutor.register()
        intent = {**intent_hint, "project": "testing_coworker"}
        intent_json = json.dumps(intent, ensure_ascii=False)
        raw_code = TestingCoworkerPageExecutor.build("clear", intent_json)

        # Step 3: verify the code is valid Python
        ast.parse(raw_code)

        # Step 4: verify the clear block is present
        assert re.search(r"\.clear\s*\(\s*timeout\s*=", raw_code), \
            f"Built code for {action_text!r} missing .clear(timeout=...) call"
