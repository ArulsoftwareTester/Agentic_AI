"""P-Fix-ExternalizeSelectHelpers: unit tests for select ACTION_BLOCK externalization.

Spec: mcp-script-size-reduction-layered-externalization (Phase D')

Background
----------
The form/select ACTION_BLOCK was 11.6KB — over the 10KB soft budget. The two
largest inline blocks were:

1. **Clear-all block (~1.5KB)** — 3-strategy clear logic with a large inline
   JS string passed to ``page.evaluate``. Only triggered when ``_value`` is
   empty (multi-select clear scenario).

2. **Generic-value block (~1.7KB)** — Handles NL values like "certifications"
   / "options" that are not real dropdown options. Returns passed/failed
   only when value is in the generic set; otherwise falls through.

Both blocks were extracted to top-level helpers so they are externalized
via helper_bundle (Phase D'). The select ACTION_BLOCK now calls:

    ``_clear_all_select_options(_select_el, _label, _actual_label_learn, _select_trail)``
    ``_resolve_generic_select_value(_select_el, _value, _label, _actual_label_learn, _select_trail)``

This dropped the select sample_code from 11.6KB → 9.0KB (-22%).

These tests verify:
    1. The two helpers exist as top-level (column-0) definitions in the
       form_template.py.tpl (so helper_bundle can extract them).
    2. The helpers are registered in form_executor._ALL_HELPERS and in
       _ACTION_HELPER_NAMES['select'] (so helper_bundle externalizes them
       and they are injected into the select sample_code namespace).
    3. The select ACTION_BLOCK delegates to the helpers (no inline
       ``page.evaluate`` clear-all JS, no inline generic-value branch).
    4. The real select sample_code is under the 10KB soft budget.

Run: python -m pytest tests/adhoc/test_p_fix_externalize_select_helpers.py -v
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys
from pathlib import Path

import pytest

# Make src/ importable
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

_FORM_TEMPLATE_PATH = (
    _REPO_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "testing_coworker"
    / "templates"
    / "form_template.py.tpl"
)
_FORM_EXECUTOR_PATH = (
    _REPO_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "testing_coworker"
    / "form_executor.py"
)

# ============================================================
# Fixtures
# ============================================================


@pytest.fixture(autouse=True)
def _clean_inline_helpers_env():
    """Ensure INLINE_HELPERS is unset so externalization is active."""
    saved = os.environ.pop("INLINE_HELPERS", None)
    yield
    if saved is not None:
        os.environ["INLINE_HELPERS"] = saved


@pytest.fixture(scope="module")
def form_template_source() -> str:
    """Read the form_template.py.tpl source once per module."""
    return _FORM_TEMPLATE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def form_executor_source() -> str:
    """Read the form_executor.py source once per module."""
    return _FORM_EXECUTOR_PATH.read_text(encoding="utf-8")


# ============================================================
# Test 1: Helpers exist as top-level definitions in the template
# ============================================================


class TestHelperDefinitions:
    """Verify the two new helpers are top-level (column-0) definitions."""

    def test_clear_all_select_options_is_top_level(self, form_template_source):
        """``_clear_all_select_options`` must be a column-0 ``async def``."""
        # Match column-0 async def (no leading whitespace)
        pattern = r"^async def _clear_all_select_options\b"
        match = re.search(pattern, form_template_source, re.MULTILINE)
        assert match is not None, (
            "_clear_all_select_options must be a top-level async def in "
            "form_template.py.tpl — otherwise helper_bundle cannot extract it "
            "and the select ACTION_BLOCK inline call will NameError."
        )

    def test_resolve_generic_select_value_is_top_level(self, form_template_source):
        """``_resolve_generic_select_value`` must be a column-0 ``async def``."""
        pattern = r"^async def _resolve_generic_select_value\b"
        match = re.search(pattern, form_template_source, re.MULTILINE)
        assert match is not None, (
            "_resolve_generic_select_value must be a top-level async def in "
            "form_template.py.tpl — otherwise helper_bundle cannot extract it "
            "and the select ACTION_BLOCK inline call will NameError."
        )

    def test_clear_all_select_options_signature(self, form_template_source):
        """``_clear_all_select_options`` must accept the 4 expected parameters.

        Closures previously captured from the select branch (select_el, label,
        actual_label_learn, select_trail) are now passed as parameters — if
        any are missing, the helper will NameError at runtime.
        """
        # Extract the def line
        match = re.search(
            r"^async def _clear_all_select_options\(([^)]*)\)",
            form_template_source,
            re.MULTILINE,
        )
        assert match is not None
        params = [p.strip() for p in match.group(1).split(",")]
        # Filter out empty strings (trailing comma case)
        params = [p for p in params if p]
        assert "select_el" in params, f"missing select_el param: {params}"
        assert "label" in params, f"missing label param: {params}"
        assert "actual_label_learn" in params, f"missing actual_label_learn param: {params}"
        assert "select_trail" in params, f"missing select_trail param: {params}"

    def test_resolve_generic_select_value_signature(self, form_template_source):
        """``_resolve_generic_select_value`` must accept the 5 expected parameters."""
        match = re.search(
            r"^async def _resolve_generic_select_value\(([^)]*)\)",
            form_template_source,
            re.MULTILINE,
        )
        assert match is not None
        params = [p.strip() for p in match.group(1).split(",")]
        params = [p for p in params if p]
        assert "select_el" in params, f"missing select_el param: {params}"
        assert "value" in params, f"missing value param: {params}"
        assert "label" in params, f"missing label param: {params}"
        assert "actual_label_learn" in params, f"missing actual_label_learn param: {params}"
        assert "select_trail" in params, f"missing select_trail param: {params}"

    def test_clear_all_select_options_has_inline_js(self, form_template_source):
        """The clear-all helper must contain the multi-strategy JS block.

        Verifies the inline JS wasn't accidentally deleted during extraction
        (would cause clear-all to silently return None / always pass).
        """
        # Find the helper body
        match = re.search(
            r"^async def _clear_all_select_options\b.*?(?=^async def |^def |^# Main|\Z)",
            form_template_source,
            re.MULTILINE | re.DOTALL,
        )
        assert match is not None
        body = match.group(0)
        # Must have the remove-icons querySelectorAll JS
        assert "ant-select-selection-item-remove" in body, (
            "clear-all helper must contain the remove-icons JS strategy — "
            "otherwise multi-select clear scenario will silently no-op."
        )
        # Must have the clear-icon strategy
        assert "select_clear" in body or "_SEL" in body, (
            "clear-all helper must reference _SEL snapshot selectors for clear-icon strategy"
        )
        # Must return JSON in all 3 strategies + exception path
        assert body.count("_json.dumps") >= 3, (
            "clear-all helper must have 4 return points (3 strategies + exception) — "
            f"found {body.count('_json.dumps')}"
        )

    def test_resolve_generic_select_value_returns_none_for_non_generic(
        self, form_template_source
    ):
        """The generic-value helper must return None when value is not generic.

        This is the sentinel that tells the caller to fall through to the
        comma / normal-select branch. If this contract breaks, every select
        with a non-generic value will short-circuit.
        """
        match = re.search(
            r"^async def _resolve_generic_select_value\b.*?(?=^async def |^def |^# Main|\Z)",
            form_template_source,
            re.MULTILINE | re.DOTALL,
        )
        assert match is not None
        body = match.group(0)
        assert "return None" in body, (
            "generic-value helper must `return None` when value is not in the "
            "generic set — this is the sentinel for fall-through to normal select."
        )
        # Must reference the generic set
        assert "certifications" in body, "generic-value set must include 'certifications'"
        assert "INVALID_OPTION_VALUE" in body, (
            "generic-value helper must set _root_cause=INVALID_OPTION_VALUE on failure"
        )


# ============================================================
# Test 2: Helpers are registered in form_executor.py
# ============================================================


class TestHelperRegistration:
    """Verify helpers are registered so helper_bundle externalizes them."""

    def test_clear_all_select_options_in_all_helpers(
        self, form_executor_source
    ):
        """``_clear_all_select_options`` must be in ``_ALL_HELPERS``."""
        assert "'_clear_all_select_options'" in form_executor_source, (
            "_clear_all_select_options must be registered in form_executor._ALL_HELPERS — "
            "otherwise helper_bundle won't externalize it and the select ACTION_BLOCK "
            "call will NameError under P2 externalization mode."
        )

    def test_resolve_generic_select_value_in_all_helpers(
        self, form_executor_source
    ):
        """``_resolve_generic_select_value`` must be in ``_ALL_HELPERS``."""
        assert "'_resolve_generic_select_value'" in form_executor_source, (
            "_resolve_generic_select_value must be registered in form_executor._ALL_HELPERS"
        )

    def test_both_helpers_in_select_action_helpers(self, form_executor_source):
        """Both helpers must be in ``_ACTION_HELPER_NAMES['select']``.

        This ensures helper_bundle injects them into the namespace of any
        sample_code whose action is 'select'.
        """
        # Find the 'select': [...] block
        match = re.search(
            r"'select':\s*\[([^\]]*)\]",
            form_executor_source,
            re.DOTALL,
        )
        assert match is not None, "could not find 'select': [...] in _ACTION_HELPER_NAMES"
        select_block = match.group(1)
        assert "'_clear_all_select_options'" in select_block, (
            "_clear_all_select_options must be in _ACTION_HELPER_NAMES['select'] — "
            "without this registration, helper_bundle won't inject the helper into "
            "the select sample_code namespace and the call will NameError."
        )
        assert "'_resolve_generic_select_value'" in select_block, (
            "_resolve_generic_select_value must be in _ACTION_HELPER_NAMES['select']"
        )


# ============================================================
# Test 3: select ACTION_BLOCK delegates to helpers (no inline logic)
# ============================================================


class TestActionBlockDelegates:
    """Verify select ACTION_BLOCK no longer inlines the bulky logic."""

    def test_select_action_block_calls_clear_all_helper(
        self, form_template_source
    ):
        """select ACTION_BLOCK must call ``_clear_all_select_options`` for
        the empty-value branch instead of inlining the JS block.
        """
        # Find the empty-value branch in the select ACTION_BLOCK
        # Look for the marker comment we added
        assert "_clear_all_select_options(" in form_template_source, (
            "select ACTION_BLOCK must call _clear_all_select_options(...) instead of "
            "inlining the clear-all JS block."
        )
        # Verify call appears in the if not _value: branch (not just inside the helper def)
        # Find the call site (not inside the helper def)
        # The call has 4 args: _select_el, _label, _actual_label_learn, _select_trail
        call_pattern = (
            r"return await _clear_all_select_options\(\s*"
            r"_select_el,\s*_label,\s*_actual_label_learn,\s*_select_trail\s*\)"
        )
        assert re.search(call_pattern, form_template_source), (
            "select ACTION_BLOCK must `return await _clear_all_select_options(...)` "
            "with the 4 expected args."
        )

    def test_select_action_block_calls_generic_value_helper(
        self, form_template_source
    ):
        """select ACTION_BLOCK must call ``_resolve_generic_select_value`` for
        the generic-value branch instead of inlining the 1.7KB block.
        """
        assert "_resolve_generic_select_value(" in form_template_source, (
            "select ACTION_BLOCK must call _resolve_generic_select_value(...) instead "
            "of inlining the generic-value branch."
        )
        # Verify the None-sentinel fall-through pattern
        sentinel_pattern = (
            r"_generic_result\s*=\s*await\s+_resolve_generic_select_value\([^)]*\)\s*"
            r"if\s+_generic_result\s+is\s+not\s+None:\s*"
            r"return\s+_generic_result"
        )
        assert re.search(sentinel_pattern, form_template_source, re.DOTALL), (
            "select ACTION_BLOCK must use the None-sentinel pattern: "
            "`_generic_result = await _resolve_generic_select_value(...); "
            "if _generic_result is not None: return _generic_result`. "
            "Otherwise non-generic values will short-circuit instead of "
            "falling through to comma/normal-select."
        )

    def test_no_inline_clear_all_js_in_action_block(self, form_template_source):
        """select ACTION_BLOCK must NOT inline the page.evaluate clear-all JS.

        If the inline JS is still present in the ACTION_BLOCK (outside the
        helper def), the externalization didn't actually happen.
        """
        # Find the select ACTION_BLOCK region: from "elif _action == \"select\":"
        # to the next elif/else.
        match = re.search(
            r"elif _action == [\"']select[\"']:(.*?)(?=^elif _action ==|^else:|\Z)",
            form_template_source,
            re.DOTALL | re.MULTILINE,
        )
        assert match is not None, "could not locate select ACTION_BLOCK"
        action_block = match.group(1)
        # The inline JS querySelectorAll must NOT be in the action block
        # (it should only live inside the helper def now).
        assert "ant-select-selection-item-remove" not in action_block, (
            "select ACTION_BLOCK must NOT inline the clear-all JS — it should "
            "be delegated to _clear_all_select_options. Found inline JS for "
            "'ant-select-selection-item-remove' in the action block."
        )
        # The generic-value set must NOT be in the action block
        assert '"certifications"' not in action_block and (
            "'certifications'" not in action_block
        ), (
            "select ACTION_BLOCK must NOT inline the generic-value set — it "
            "should be delegated to _resolve_generic_select_value."
        )


# ============================================================
# Test 4: Real sample_code size is under 10KB soft budget
# ============================================================


def _build_select_intent(target_type: str = "select") -> str:
    """Build a minimal select intent JSON."""
    return json.dumps({
        "action": "select",
        "target": {
            "type": target_type,
            "semantic_locator": {"label": "Status"},
        },
        "value": "Active",
        "project": "testing_coworker",
    })


class TestRealSampleCodeSize:
    """Verify the real select sample_code is under the 10KB soft budget."""

    def test_select_sample_code_under_soft_budget(self):
        """select sample_code must be ≤ 10KB after Phase D' externalization.

        Pre-fix: 11.6KB (over budget by 1.6KB).
        Post-fix: ~9.0KB (under budget).
        """
        from src.mcp_server.projects.testing_coworker.form_executor import (
            TestingCoworkerFormExecutor,
        )

        intent = _build_select_intent()
        sample_code = TestingCoworkerFormExecutor.build("select", intent)
        size = len(sample_code.encode("utf-8"))
        # Soft budget: 10KB
        soft_budget = 10 * 1024  # 10240 bytes
        assert size <= soft_budget, (
            f"select sample_code={size}B ({size/1024:.1f}KB) exceeds 10KB soft budget. "
            f"Investigate ACTION_BLOCK size or HEADER_BASE content."
        )

    def test_select_sample_code_under_hard_ceiling(self):
        """select sample_code must be ≤ 50KB hard ceiling (regression guard)."""
        from src.mcp_server.projects.testing_coworker.form_executor import (
            TestingCoworkerFormExecutor,
        )

        intent = _build_select_intent()
        sample_code = TestingCoworkerFormExecutor.build("select", intent)
        size = len(sample_code.encode("utf-8"))
        hard_ceiling = 50 * 1024  # 51200 bytes
        assert size <= hard_ceiling, (
            f"select sample_code={size}B ({size/1024:.1f}KB) exceeds 50KB hard ceiling — "
            f"this is a regression (helper re-inlining or unsliced ACTION_BLOCK branch)."
        )

    def test_select_sample_code_contains_helper_calls(self):
        """select sample_code must contain calls to both new externalized helpers.

        Verifies the helpers are actually invoked (not just registered).
        If the calls are missing, the select ACTION_BLOCK was sliced
        incorrectly and the calls are dead code.
        """
        from src.mcp_server.projects.testing_coworker.form_executor import (
            TestingCoworkerFormExecutor,
        )

        intent = _build_select_intent()
        sample_code = TestingCoworkerFormExecutor.build("select", intent)
        # The select ACTION_BLOCK must call both helpers.
        # Note: under P2 externalization, these calls reference helpers that
        # are injected via helper_bundle (not inlined in sample_code).
        assert "_clear_all_select_options(" in sample_code, (
            "select sample_code must call _clear_all_select_options(...) — "
            "the empty-value clear-all branch must be present."
        )
        assert "_resolve_generic_select_value(" in sample_code, (
            "select sample_code must call _resolve_generic_select_value(...) — "
            "the generic-value branch must be present."
        )

    def test_select_sample_code_does_not_inline_clear_all_js(self):
        """select sample_code must NOT contain the inline clear-all JS.

        Verifies the externalization actually happened at runtime — the
        bulky JS block lives in the helper (injected via helper_bundle),
        not in the per-step sample_code.
        """
        from src.mcp_server.projects.testing_coworker.form_executor import (
            TestingCoworkerFormExecutor,
        )

        intent = _build_select_intent()
        sample_code = TestingCoworkerFormExecutor.build("select", intent)
        # The bulky inline JS should NOT be in the per-step sample_code.
        # (it lives in the helper, injected via helper_bundle at runtime).
        assert "ant-select-selection-item-remove" not in sample_code, (
            "select sample_code must NOT inline the clear-all JS — "
            "it should be externalized to _clear_all_select_options via helper_bundle."
        )


# ============================================================
# Test 5: helper_bundle namespace contains the new helpers
# ============================================================


class TestHelperBundleNamespace:
    """Verify the new helpers are compiled into the helper_bundle namespace."""

    def _fresh_namespace(self):
        """Get a fresh (uncached) helper_bundle namespace.

        ``build_helper_namespace`` is lru_cached — we need to clear the cache
        before each test so the latest template changes are picked up.
        """
        from src.mcp_server import helper_bundle
        # Clear lru_cache so latest template changes are picked up
        if hasattr(helper_bundle.build_helper_namespace, "cache_clear"):
            helper_bundle.build_helper_namespace.cache_clear()
        return helper_bundle.build_helper_namespace("testing_coworker")

    def test_clear_all_select_options_in_namespace(self):
        """``_clear_all_select_options`` must be in the testing_coworker
        helper_bundle namespace (compiled + callable).
        """
        ns = self._fresh_namespace()
        assert "_clear_all_select_options" in ns, (
            "_clear_all_select_options must be compiled into the testing_coworker "
            "helper_bundle namespace — otherwise the select ACTION_BLOCK call will "
            "NameError at runtime under P2 externalization."
        )
        assert callable(ns["_clear_all_select_options"]), (
            "_clear_all_select_options in namespace must be callable"
        )

    def test_resolve_generic_select_value_in_namespace(self):
        """``_resolve_generic_select_value`` must be in the namespace."""
        ns = self._fresh_namespace()
        assert "_resolve_generic_select_value" in ns, (
            "_resolve_generic_select_value must be compiled into the testing_coworker "
            "helper_bundle namespace."
        )
        assert callable(ns["_resolve_generic_select_value"]), (
            "_resolve_generic_select_value in namespace must be callable"
        )

    def test_locate_upload_input_still_in_namespace(self):
        """Regression guard: the previously-externalized upload helper
        must still be in the namespace (no accidental removal).
        """
        ns = self._fresh_namespace()
        assert "_locate_upload_input" in ns, (
            "_locate_upload_input must still be in the namespace — "
            "if missing, the upload ACTION_BLOCK will NameError."
        )


# ============================================================
# Test 6: AST validity of the modified template
# ============================================================


class TestTemplateAstValidity:
    """Verify the modified template parses as valid Python (after .tpl
    placeholder substitution)."""

    def test_template_parses_after_placeholder_substitution(
        self, form_template_source
    ):
        """The template must parse as valid Python after substituting
        the {FAST_TIMEOUT}, {LOAD_TIMEOUT}, __INTENT_JSON__,
        __SEMANTIC_SNAPSHOT_JSON__ placeholders.

        Catches syntax errors introduced by the new helper definitions
        (e.g. unbalanced braces, missing colons).
        """
        # Substitute the known placeholders
        src = form_template_source
        src = src.replace("{FAST_TIMEOUT}", "5000")
        src = src.replace("{LOAD_TIMEOUT}", "30000")
        src = src.replace("__INTENT_JSON__", "{}")
        src = src.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
        # The template has top-level `await` calls — wrap in async function
        # for AST parse (Python doesn't allow top-level await in sync parse)
        # Actually, AST parse handles top-level await fine since 3.7+.
        try:
            ast.parse(src)
        except SyntaxError as e:
            pytest.fail(
                f"form_template.py.tpl does not parse as valid Python after "
                f"placeholder substitution: {e}"
            )
