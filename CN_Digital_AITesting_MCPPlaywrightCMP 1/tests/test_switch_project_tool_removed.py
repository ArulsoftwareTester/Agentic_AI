"""Regression guard: the testing_coworker_switch_project MCP tool must stay removed.

Background:
    The testing_coworker_switch_project tool was a project-specific MCP tool
    registered on the testing_coworker FastMCP instance. It set
    localStorage['selectedProject'] and navigated to /home. The harness now
    drives project switching through the project_selector DNA record (spec
    v1.3) resolved by the execution layer, so the dedicated MCP tool is
    obsolete and was deleted from tools.py.

These tests guard against re-introducing the tool registration. They verify:
    1. tools.py defines no function named testing_coworker_switch_project.
    2. tools.py source contains no string reference to the tool.
    3. No .py file under src/mcp_server/ references the tool (functional code).
    4. The tools module still imports cleanly (MCP server can start).
    5. The FastMCP instance does not register the tool name.
"""
from __future__ import annotations

import ast
import asyncio
import importlib
from pathlib import Path

import pytest

# Project root (tests/conftest.py adds PROJECT_ROOT and PROJECT_ROOT/src to sys.path)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
TOOLS_PY = PROJECT_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker" / "tools.py"
SRC_MCP_SERVER_DIR = PROJECT_ROOT / "src" / "mcp_server"

TOOL_NAME = "testing_coworker_switch_project"


def _read_tools_source() -> str:
    return TOOLS_PY.read_text(encoding="utf-8")


def _iter_source_py_files():
    """Yield all .py files under src/mcp_server/, excluding __pycache__."""
    for path in SRC_MCP_SERVER_DIR.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        yield path


class TestSwitchProjectToolRemoved:
    """Guard that the testing_coworker_switch_project tool stays deleted."""

    def test_tools_py_has_no_function_definition(self):
        """tools.py must not define a function named testing_coworker_switch_project."""
        source = _read_tools_source()
        tree = ast.parse(source)
        defined = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        assert TOOL_NAME not in defined, (
            f"{TOOLS_PY.name} still defines {TOOL_NAME}() — the tool should have been removed."
        )

    def test_tools_py_source_has_no_string_reference(self):
        """tools.py source must not contain any reference to the tool name."""
        source = _read_tools_source()
        assert TOOL_NAME not in source, (
            f"{TOOLS_PY.name} still references {TOOL_NAME!r}. "
            "Remove the function, its decorator, and the @testing_coworker_mcp.tool() registration."
        )

    def test_no_source_reference_under_src_mcp_server(self):
        """No .py file under src/mcp_server/ may reference the tool name.

        This covers functional source code only (registration / call sites).
        Historical migration scripts under scripts/ and negative-guard tests
        that assert absence are out of scope.
        """
        offenders = []
        for path in _iter_source_py_files():
            try:
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if TOOL_NAME in content:
                offenders.append(path.relative_to(PROJECT_ROOT))
        assert not offenders, (
            "Functional source code still references the removed tool: "
            + ", ".join(str(p) for p in offenders)
        )

    def test_tools_module_imports_without_error(self):
        """The tools module must import cleanly (MCP server can start).

        Uses the src.<...> import path (consistent with main.py) to avoid the
        pre-existing mcp_server/src circular-import aliasing.
        """
        module = importlib.import_module("src.mcp_server.projects.testing_coworker.tools")
        assert hasattr(module, "testing_coworker_mcp"), (
            "testing_coworker_mcp FastMCP instance must still exist — only the "
            "switch_project tool should have been removed, not the shared registration."
        )

    def test_tool_not_registered_on_fastmcp_instance(self):
        """The FastMCP instance must not register testing_coworker_switch_project."""
        module = importlib.import_module("src.mcp_server.projects.testing_coworker.tools")
        mcp = module.testing_coworker_mcp
        tools = asyncio.run(mcp.list_tools())
        names = [t.name for t in tools]
        assert TOOL_NAME not in names, (
            f"{TOOL_NAME} is still registered on the FastMCP instance. "
            f"Registered tools: {names}"
        )
