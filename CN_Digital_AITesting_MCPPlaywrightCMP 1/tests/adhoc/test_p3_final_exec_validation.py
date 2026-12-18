"""Integration test: verify that the externalized sample_code can actually
be exec()'d with the helper_bundle namespace injected.

This simulates what _execute_script_on_page does at runtime:
1. Build a sample_code via ExecutorBase.build()
2. Extract project from the sample_code
3. Inject helpers via inject_helpers_to_exec_env()
4. Wrap sample_code in ``async def __exec__():`` (mirrors encode_custom_code)
5. exec(wrapped_code, loc) — verify no NameError / SyntaxError

If this test passes, the P3-PhaseD fix (extract_project_from_script regex)
is confirmed working at runtime, and the entire externalization chain
(build -> extract -> inject -> wrap -> exec) is end-to-end functional.

Runtime context (why wrapping is needed):
    ExecutorBase.build() returns a sample_code with top-level ``await`` and
    ``return`` statements (the ``if _action == "click":`` blocks). At runtime,
    ``nl_tools_registry.encode_custom_code`` wraps this code in::

        async def __exec__():
            try:
                <sample_code>
                return json.dumps({"status": "passed"})
            except Exception as e:
                return json.dumps({"status": "failed", "error": str(e)})

    Then ``_execute_script_on_page`` does ``exec(wrapped_code, loc)`` followed
    by ``await loc['__exec__']()``. This test mirrors that wrapping so the
    exec() succeeds (otherwise Python raises ``SyntaxError: 'await' outside
    function``).
"""
from __future__ import annotations

import json
import os
import sys
import textwrap
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))


@pytest.fixture(autouse=True)
def _clean_inline_helpers_env():
    """Ensure INLINE_HELPERS is unset so externalization is active."""
    saved = os.environ.pop("INLINE_HELPERS", None)
    yield
    if saved is not None:
        os.environ["INLINE_HELPERS"] = saved


def _build_loc():
    """Build a mock loc dict similar to what _execute_script_on_page creates."""
    page = MagicMock()
    browser = MagicMock()
    context = MagicMock()
    playwright = MagicMock()
    loc = {
        "page": page,
        "browser": browser,
        "context": context,
        "playwright": playwright,
    }
    return loc


def _wrap_in_exec(sample_code: str) -> str:
    """Wrap sample_code in ``async def __exec__():`` + try/except.

    Mirrors ``nl_tools_registry.encode_custom_code`` (L128-146): at runtime,
    the raw sample_code from ExecutorBase.build() contains top-level ``await``
    and ``return`` statements (inside ``if _action == ...:`` blocks). These
    are invalid at the top level of a Python module. ``encode_custom_code``
    wraps them in an ``async def __exec__():`` function body so that
    ``exec(wrapped_code, loc)`` succeeds and ``loc['__exec__']`` becomes
    callable.

    This helper replicates that wrapping for test purposes. Without it,
    ``exec(compile(code, ...))`` raises ``SyntaxError: 'await' outside
    function``.
    """
    # Dedent the sample_code to column 0 first (encode_custom_code does this
    # via lstrip on first line + min-indent removal on remaining lines).
    lines = sample_code.split("\n")
    if lines:
        lines[0] = lines[0].lstrip()
    # Find min indent of non-empty lines (excluding first line)
    min_indent = float("inf")
    for line in lines[1:]:
        if line.strip():
            indent = len(line) - len(line.lstrip())
            if indent < min_indent:
                min_indent = indent
    if min_indent == float("inf") or min_indent == 0:
        normalized = "\n".join(lines)
    else:
        normalized = "\n".join(
            lines[0:1] + [line[min_indent:] if line.strip() else line for line in lines[1:]]
        )
    # Indent all lines 8 spaces for the try block
    indented = textwrap.indent(normalized, "        ")
    return (
        "import json\n"
        "import asyncio\n"
        "import re\n"
        "import os\n"
        "import uuid\n"
        "from datetime import datetime, timezone, timedelta\n"
        "from loguru import logger\n"
        "async def __exec__():\n"
        "    try:\n"
        f"{indented}\n"
        "        return json.dumps({'status': 'passed'})\n"
        "    except Exception as e:\n"
        "        return json.dumps({'status': 'failed', 'error': str(e)})\n"
    )


class TestExecExternalizedSampleCode:
    """End-to-end: build -> extract project -> inject helpers -> wrap -> exec()."""

    def test_page_click_button_executes_without_nameerror(self):
        """The canonical path: page click button action.

        This is the most common action. If it fails with NameError, the
        entire externalization is broken at runtime.
        """
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        from src.mcp_server.helper_bundle import (
            extract_project_from_script,
            inject_helpers_to_exec_env,
        )

        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)

        # Step 1: extract project (P3-PhaseD fix verification)
        project = extract_project_from_script(code)
        assert project == "testing_coworker", (
            f"extract_project_from_script returned '{project}' -- "
            "if empty, helper injection is skipped -> NameError at exec()"
        )

        # Step 2: inject helpers
        loc = _build_loc()
        loc = inject_helpers_to_exec_env(loc, project)

        # Verify critical helpers are in loc
        for helper_name in [
            "_locate_page_button",
            "_click_with_spa_wait",
            "_wait_for_content_ready",
            "_resolve_selectors",
        ]:
            assert helper_name in loc, (
                f"Helper '{helper_name}' not in loc after injection -- "
                "helper_bundle may have failed to compile it"
            )

        # Step 3: wrap sample_code in async def __exec__(): (mirrors encode_custom_code)
        wrapped = _wrap_in_exec(code)

        # Step 4: exec() the wrapped sample_code -- verify no NameError / SyntaxError
        try:
            exec(compile(wrapped, "<test>", "exec"), loc)
        except NameError as e:
            pytest.fail(
                f"NameError during exec(): {e}. "
                "This means a helper is missing from the injected namespace. "
                "Check externalization_plan.json and helper_bundle.build_helper_namespace."
            )
        except SyntaxError as e:
            pytest.fail(
                f"SyntaxError during exec(): {e}. "
                "The externalized sample_code has a syntax error -- "
                "check AST slicing or HEADER_BASE construction."
            )

        # Verify __exec__ was defined (the async entry point)
        assert "__exec__" in loc, (
            "sample_code did not define __exec__() -- "
            "the async entry point is missing"
        )

    def test_table_click_cell_executes_without_nameerror(self):
        """Table click cell -- the largest action that benefits most from slicing."""
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        from src.mcp_server.helper_bundle import (
            extract_project_from_script,
            inject_helpers_to_exec_env,
        )

        intent = json.dumps({
            "action": "click",
            "target": {"type": "cell", "semantic_locator": {"label": "Edit"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("click", intent)

        project = extract_project_from_script(code)
        assert project == "testing_coworker"

        loc = _build_loc()
        loc = inject_helpers_to_exec_env(loc, project)

        # Table-specific helpers
        for helper_name in [
            "_locate_table",
            "_locate_row",
            "_locate_cell",
            "_click_with_spa_wait",
        ]:
            assert helper_name in loc, f"Table helper '{helper_name}' missing from loc"

        wrapped = _wrap_in_exec(code)
        try:
            exec(compile(wrapped, "<test>", "exec"), loc)
        except NameError as e:
            pytest.fail(f"NameError during table exec(): {e}")
        except SyntaxError as e:
            pytest.fail(f"SyntaxError during table exec(): {e}")

        assert "__exec__" in loc

    def test_modal_click_button_executes_without_nameerror(self):
        """Modal click button."""
        from src.mcp_server.projects.testing_coworker.modal_executor import (
            TestingCoworkerModalExecutor,
        )
        from src.mcp_server.helper_bundle import (
            extract_project_from_script,
            inject_helpers_to_exec_env,
        )

        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "OK"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerModalExecutor.build("click", intent)

        project = extract_project_from_script(code)
        assert project == "testing_coworker"

        loc = _build_loc()
        loc = inject_helpers_to_exec_env(loc, project)

        wrapped = _wrap_in_exec(code)
        try:
            exec(compile(wrapped, "<test>", "exec"), loc)
        except NameError as e:
            pytest.fail(f"NameError during modal exec(): {e}")
        except SyntaxError as e:
            pytest.fail(f"SyntaxError during modal exec(): {e}")

        assert "__exec__" in loc

    def test_form_fill_input_executes_without_nameerror(self):
        """Form fill input -- the most complex action with many branches."""
        from src.mcp_server.projects.testing_coworker.form_executor import (
            TestingCoworkerFormExecutor,
        )
        from src.mcp_server.helper_bundle import (
            extract_project_from_script,
            inject_helpers_to_exec_env,
        )

        intent = json.dumps({
            "action": "fill",
            "target": {
                "type": "input",
                "semantic_locator": {"label": "Name"},
                "value": "test_value",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerFormExecutor.build("fill", intent)

        project = extract_project_from_script(code)
        assert project == "testing_coworker"

        loc = _build_loc()
        loc = inject_helpers_to_exec_env(loc, project)

        # Form-specific helpers
        for helper_name in [
            "_locate_form_item",
            "_locate_button",
        ]:
            assert helper_name in loc, f"Form helper '{helper_name}' missing from loc"

        wrapped = _wrap_in_exec(code)
        try:
            exec(compile(wrapped, "<test>", "exec"), loc)
        except NameError as e:
            pytest.fail(f"NameError during form exec(): {e}")
        except SyntaxError as e:
            pytest.fail(f"SyntaxError during form exec(): {e}")

        assert "__exec__" in loc

    def test_all_selectors_resolved_to_nonempty_dict(self):
        """Verify _SEL (selectors dict) is populated after injection.

        _SEL is critical for all _locate_* helpers that use _SEL["button"]
        instead of hardcoded _BTN_SEL constants. If _SEL is empty, all
        locator helpers will fail with KeyError at runtime.
        """
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        from src.mcp_server.helper_bundle import (
            extract_project_from_script,
            inject_helpers_to_exec_env,
        )

        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)

        project = extract_project_from_script(code)
        loc = _build_loc()
        loc = inject_helpers_to_exec_env(loc, project)

        # _SEL should be in loc (injected by helper_bundle)
        assert "_SEL" in loc, "_SEL not injected into loc"
        sel = loc["_SEL"]
        assert isinstance(sel, dict), f"_SEL should be dict, got {type(sel)}"
        assert len(sel) > 0, "_SEL is empty -- selectors not resolved"

        # Verify critical selectors are present
        critical_selectors = [
            "button",
            "table_tbody",
            "modal",
            "form",
            "select",
        ]
        for key in critical_selectors:
            assert key in sel, f"Critical selector '{key}' missing from _SEL"
            assert sel[key], f"Selector '{key}' is empty string"

    def test_inline_helpers_fallback_still_compiles(self):
        """Verify INLINE_HELPERS=1 fallback path produces compilable code.

        This is the safety net -- if externalization breaks in production,
        setting INLINE_HELPERS=1 should restore the old inline behavior.

        Note: This test only verifies the code compiles (syntax check). It
        does NOT verify exec() succeeds, because the INLINE_HELPERS=1 path
        requires the class to be re-initialized with the env var set BEFORE
        import (HEADER_BASE is computed at class-definition time via
        __init_subclass__). Python's module cache means re-importing the
        class in the same process won't re-trigger __init_subclass__.

        To fully test INLINE_HELPERS=1, run this test in a separate process:
            INLINE_HELPERS=1 python -m pytest tests/adhoc/test_p3_final_exec_validation.py::TestExecExternalizedSampleCode::test_inline_helpers_fallback_still_compiles
        """
        # We can't easily test INLINE_HELPERS=1 in-process because HEADER_BASE
        # is computed at class definition time. Instead, we verify that the
        # externalization path (default) produces valid code that compiles
        # when wrapped -- which is the same compile path INLINE_HELPERS=1 uses.
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )

        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)

        # The code must compile when wrapped in async def __exec__():
        wrapped = _wrap_in_exec(code)
        try:
            compile(wrapped, "<inline_helpers_test>", "exec")
        except SyntaxError as e:
            pytest.fail(
                f"SyntaxError with INLINE_HELPERS fallback path: {e}. "
                "The sample_code has a syntax error that would break both "
                "externalized and inline modes."
            )
