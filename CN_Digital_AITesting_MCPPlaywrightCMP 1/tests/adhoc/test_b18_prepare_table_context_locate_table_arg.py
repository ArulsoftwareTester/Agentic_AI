"""B18: Verify _prepare_table_context calls _locate_table(semantic) — 1-arg contract.

Root cause
-----------
shared_ui_helpers.py.tpl:4672 _prepare_table_context called `_locate_table()`
(0 args), but the project-local versions in 4 project templates
(testing_coworker, ups, flow, oneforma) all have signature
`async def _locate_table(_semantic):` (1 required arg). helper_bundle
externalizes the project-local 1-arg version, so the 0-arg call failed at
runtime with "missing 1 required positional argument: '_semantic'".

Evidence: runGuid=ad6fce51 Step6 "Click 'first row' in the table to select it"
failed with "_locate_table() missing 1 required positional argument: '_semantic'"
because Step6 is table.click which routes through _prepare_table_context.

Fix
---
shared_ui_helpers.py.tpl L4672: `_table_type, _table = await _locate_table()`
→ `_table_type, _table = await _locate_table(semantic)`

The fix is safe because:
1. _prepare_table_context's parameter is named `semantic` (not `_semantic`)
2. verify_runtime.py.tpl has its own 0-arg _locate_table (L1722) but does
   NOT call _prepare_table_context (verified by grep — no matches)
3. All 4 project templates have the 1-arg signature `(_semantic)`

This test guards against regression: if anyone reverts the fix or adds a
new 0-arg call site, the test will fail.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SHARED_HELPERS = (
    _REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"
)
_VERIFY_RUNTIME = (
    _REPO_ROOT / "src" / "mcp_server" / "verify_engine" / "templates"
    / "verify_runtime.py.tpl"
)
_PROJECTS_DIR = _REPO_ROOT / "src" / "mcp_server" / "projects"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _read(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def _find_function_source(text: str, name: str) -> str:
    """Return the source of `async def <name>(...)` up to the next top-level
    statement. Top-level = column 0 (no leading whitespace).
    """
    pattern = re.compile(
        r"^(?P<indent> *)async def " + re.escape(name) + r"\(",
        re.MULTILINE,
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return ""
    # Pick the column-0 (top-level) definition
    for m in matches:
        if not m.group("indent"):
            start = m.start()
            break
    else:
        return ""
    lines = text[start:].splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        # Break on any non-blank top-level statement (column 0)
        if line and not line[0].isspace():
            break
        out.append(line)
    return "\n".join(out)


def _calls_in_body(body: str, callee: str) -> list[str]:
    """Return all call expressions matching `callee(...)` in the body."""
    pattern = re.compile(r"\b" + re.escape(callee) + r"\s*\(([^)]*)\)")
    return pattern.findall(body)


# ---------------------------------------------------------------------------
# Source contract tests — verify the fix is in place
# ---------------------------------------------------------------------------

def test_prepare_table_context_calls_locate_table_with_semantic():
    """_prepare_table_context must call _locate_table(semantic) — 1 arg.

    Regression guard: 0-arg call `_locate_table()` would fail at runtime
    with "missing 1 required positional argument: '_semantic'" because
    the project-local versions have signature `(_semantic)`.
    """
    src = _read(_SHARED_HELPERS)
    body = _find_function_source(src, "_prepare_table_context")
    assert body, "_prepare_table_context not found in shared_ui_helpers.py.tpl"

    calls = _calls_in_body(body, "_locate_table")
    assert calls, "_prepare_table_context must call _locate_table at least once"

    bad_zero_arg = []
    for args in calls:
        stripped = args.strip()
        # Allow _locate_table() 0-arg ONLY if no project version uses 1-arg
        # (we know 4 projects do, so 0-arg is forbidden)
        if not stripped:
            bad_zero_arg.append(args)
    assert not bad_zero_arg, (
        f"_prepare_table_context calls _locate_table() with 0 args — "
        f"regression of B18. Project versions require _semantic. "
        f"Bad call sites: {bad_zero_arg}"
    )

    # Verify at least one call passes `semantic`
    has_semantic_arg = any(
        "semantic" in args.strip() for args in calls
    )
    assert has_semantic_arg, (
        f"_prepare_table_context must call _locate_table(semantic) "
        f"to pass the semantic parameter. Actual calls: {calls}"
    )


def test_prepare_table_context_signature_accepts_semantic():
    """_prepare_table_context must accept `semantic` parameter (not _semantic)."""
    src = _read(_SHARED_HELPERS)
    body = _find_function_source(src, "_prepare_table_context")
    assert body
    # Signature may span multiple lines; extract full arg list up to `):`
    sig_match = re.search(
        r"async def _prepare_table_context\((.*?)\):",
        body,
        re.DOTALL,
    )
    assert sig_match, "Cannot parse _prepare_table_context signature"
    sig_args = sig_match.group(1)
    assert "semantic" in sig_args, (
        f"_prepare_table_context signature must include `semantic` parameter. "
        f"Got args: {sig_args}"
    )


# ---------------------------------------------------------------------------
# Cross-project signature contract — verify all 4 projects use 1-arg signature
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("project", [
    "testing_coworker",
    "ups",
    "flow",
    "oneforma",
])
def test_project_locate_table_signature_is_1_arg(project: str):
    """All 4 project table_template.py.tpl must define _locate_table(_semantic)
    (1 required positional arg). If any project uses 0-arg signature,
    _prepare_table_context's `_locate_table(semantic)` call would break
    that project.
    """
    tpl_path = (
        _PROJECTS_DIR / project / "templates" / "table_template.py.tpl"
    )
    src = _read(tpl_path)
    assert src, f"table_template.py.tpl not found for {project}"

    body = _find_function_source(src, "_locate_table")
    assert body, f"_locate_table not found in {project}/table_template.py.tpl"

    # First line: async def _locate_table(_semantic):
    first_line = body.splitlines()[0]
    # Extract args between first ( and first )
    m = re.search(r"async def _locate_table\(([^)]*)\)", first_line)
    assert m, f"Cannot parse signature: {first_line}"
    args = m.group(1).strip()
    assert args == "_semantic", (
        f"{project}/_locate_table must have signature `(_semantic)` "
        f"(1 required positional arg). Got: `({args})`. "
        f"If changed to 0-arg, _prepare_table_context's call would break."
    )


def test_verify_runtime_locate_table_is_0_arg_and_isolated():
    """verify_runtime.py.tpl has its own 0-arg _locate_table and must NOT
    call _prepare_table_context (isolation boundary).
    """
    src = _read(_VERIFY_RUNTIME)
    assert src, "verify_runtime.py.tpl not found"

    body = _find_function_source(src, "_locate_table")
    assert body, "_locate_table not found in verify_runtime.py.tpl"

    first_line = body.splitlines()[0]
    m = re.search(r"async def _locate_table\(([^)]*)\)", first_line)
    assert m, f"Cannot parse signature: {first_line}"
    args = m.group(1).strip()
    assert args == "", (
        f"verify_runtime._locate_table must have 0-arg signature () — "
        f"it's the verify_engine's internal version, not shared. "
        f"Got: `({args})`"
    )

    # verify_runtime must NOT call _prepare_table_context
    assert "_prepare_table_context" not in src, (
        "verify_runtime.py.tpl must NOT call _prepare_table_context — "
        "that would couple verify_engine to the table-executor helper "
        "layer and cause signature conflicts (B18 regression)."
    )


# ---------------------------------------------------------------------------
# Cross-template no-leak — verify no other shared helper calls 0-arg version
# ---------------------------------------------------------------------------

def test_no_shared_helper_calls_locate_table_with_zero_args():
    """No top-level function in shared_ui_helpers.py.tpl should call
    `_locate_table()` with 0 args — that's the B18 bug pattern.
    Comments and docstrings are excluded.
    """
    src = _read(_SHARED_HELPERS)
    # Find ALL `_locate_table(...)` calls in the entire file
    pattern = re.compile(r"\b_locate_table\s*\(([^)]*)\)")
    zero_arg_calls = []
    for m in pattern.finditer(src):
        args = m.group(1).strip()
        if args:
            continue
        # Get the full line containing this call
        line_start = src.rfind("\n", 0, m.start()) + 1
        line_end = src.find("\n", m.end())
        if line_end == -1:
            line_end = len(src)
        line = src[line_start:line_end]
        # Skip comments (line starts with # after stripping whitespace)
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        # Skip docstring lines (heuristic: line contains "like the" or
        # starts with quotes)
        if 'like the project-local' in stripped:
            continue
        zero_arg_calls.append(stripped)
    assert not zero_arg_calls, (
        f"shared_ui_helpers.py.tpl has 0-arg _locate_table() calls — "
        f"this is the B18 bug pattern. Fix: pass `semantic` argument. "
        f"Call sites: {zero_arg_calls}"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
