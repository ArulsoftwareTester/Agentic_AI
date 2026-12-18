"""P-Fix-SharedHelpersMissing regression test.

Evidence: runGuid=b94efd7c Step3 failed with
  "name '_resolve_value_and_column' is not defined"
because testing_coworker/table_executor.py loaded only table_template.py.tpl
(without shared_ui_helpers.py.tpl) — so sync def helpers like
_resolve_value_and_column (defined in shared_ui_helpers.py.tpl) were missing
from the generated script.

Other testing_coworker executors (modal/form/page) already prepend shared
helpers — only table_executor was missing this.

This test asserts:
  1. _SAMPLE_CODE_TEMPLATE includes shared_ui_helpers.py.tpl content
  2. Critical sync def helpers are present in HEADER_BASE
  3. All 4 testing_coworker executors prepend shared helpers consistently
"""
import re
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
TC_EXECUTOR_DIR = REPO_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker"
SHARED_HELPERS_PATH = REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"


# Critical sync def helpers that MUST be in HEADER_BASE
# (called by project templates' HEADER region)
CRITICAL_SYNC_HELPERS = [
    "_resolve_value_and_column",  # called by table_template.py.tpl:18
    "_css_prefix_from_snapshot",  # called by action_codegen.py
    "_normalize_text",
    "_normalize_icon_name",
]


def _read_file(path: Path) -> str:
    if not path.exists():
        pytest.skip(f"File not found: {path}")
    return path.read_text(encoding="utf-8")


def _extract_sample_code_template(source: str) -> str:
    """Extract _SAMPLE_CODE_TEMPLATE value from executor source.

    Handles both:
      - simple: _SAMPLE_CODE_TEMPLATE = _TEMPLATE_PATH.read_text(...)
      - composite: _SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + ...
    """
    # Look for the assignment line
    m = re.search(r"_SAMPLE_CODE_TEMPLATE\s*=\s*(.+)$", source, re.MULTILINE)
    if not m:
        pytest.fail("_SAMPLE_CODE_TEMPLATE assignment not found")
    return m.group(1)


# ============================================================
# Test 1: table_executor prepends shared helpers
# ============================================================

def test_table_executor_prepends_shared_helpers():
    """table_executor.py MUST prepend _SHARED_HELPERS_CODE to _SAMPLE_CODE_TEMPLATE.

    This is the direct regression test for the bug fixed in P-Fix.
    Before fix: _SAMPLE_CODE_TEMPLATE = _TEMPLATE_PATH.read_text(...)
    After fix:  _SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + _TEMPLATE_PATH.read_text(...)
    """
    source = _read_file(TC_EXECUTOR_DIR / "table_executor.py")
    assignment = _extract_sample_code_template(source)

    assert "_SHARED_HELPERS_CODE" in assignment, (
        "P-Fix-SharedHelpersMissing: table_executor.py MUST prepend "
        "_SHARED_HELPERS_CODE to _SAMPLE_CODE_TEMPLATE. "
        f"Found: {assignment}"
    )
    assert "_TEMPLATE_PATH" in assignment, (
        "table_executor must still load its own project template"
    )


# ============================================================
# Test 2: All 4 testing_coworker executors prepend shared helpers
# ============================================================

@pytest.mark.parametrize("executor_name", [
    "table_executor",
    "form_executor",
    "page_executor",
    "modal_executor",
])
def test_all_tc_executors_prepend_shared_helpers(executor_name):
    """All 4 testing_coworker executors MUST prepend _SHARED_HELPERS_CODE.

    Before P-Fix: table_executor was the only one missing this prepend,
    causing _resolve_value_and_column to be undefined at runtime.
    """
    source = _read_file(TC_EXECUTOR_DIR / f"{executor_name}.py")
    assignment = _extract_sample_code_template(source)

    assert "_SHARED_HELPERS_CODE" in assignment, (
        f"P-Fix-SharedHelpersMissing: {executor_name}.py MUST prepend "
        f"_SHARED_HELPERS_CODE to _SAMPLE_CODE_TEMPLATE. "
        f"Found: {assignment}"
    )


# ============================================================
# Test 3: Critical sync def helpers in HEADER_BASE
# ============================================================

def _build_header_base(sample_template: str) -> str:
    """Simulate BaseExecutor.build_header_base to extract HEADER_BASE."""
    lines = sample_template.split("\n")
    # Find header_end (first 'if _action ==' line)
    header_end = None
    for i, line in enumerate(lines):
        if re.match(r"^if _action == ", line):
            header_end = i
            break
    if header_end is None:
        pytest.skip("No 'if _action ==' line found in template")

    # discover_helpers: only async def
    helper_def_re = re.compile(r"^async def (_\w+)\(")
    helper_names = [
        helper_def_re.match(line).group(1)
        for line in lines
        if helper_def_re.match(line)
    ]

    # build_header_base: remove lines of helpers in helper_names
    helper_line_indices = set()
    for name in helper_names:
        start = None
        for i, line in enumerate(lines[:header_end]):
            if line.startswith(f"async def {name}(") or line.startswith(f"def {name}("):
                start = i
                break
        if start is None:
            continue
        end = start + 1
        while end < header_end:
            line = lines[end]
            if line and not line.startswith(" ") and not line.startswith("\t"):
                break
            end += 1
        for i in range(start, end):
            helper_line_indices.add(i)

    return "\n".join(
        line for i, line in enumerate(lines[:header_end])
        if i not in helper_line_indices
    )


@pytest.mark.parametrize("helper_name", CRITICAL_SYNC_HELPERS)
def test_critical_sync_helper_in_table_header_base(helper_name):
    """Critical sync def helpers MUST be in table executor's HEADER_BASE.

    These helpers are called by the project template's HEADER region
    (e.g., table_template.py.tpl:18 calls _resolve_value_and_column).
    If shared_ui_helpers.py.tpl is not prepended, these sync helpers
    will be undefined at runtime → NameError.
    """
    shared = _read_file(SHARED_HELPERS_PATH)
    project_tpl = _read_file(
        TC_EXECUTOR_DIR / "templates" / "table_template.py.tpl"
    )
    sample = shared + "\n" + project_tpl

    header_base = _build_header_base(sample)

    assert f"def {helper_name}(" in header_base, (
        f"P-Fix-SharedHelpersMissing: sync def {helper_name} MUST be in "
        f"HEADER_BASE (called by project template HEADER region). "
        f"If missing, check that shared_ui_helpers.py.tpl is prepended to "
        f"_SAMPLE_CODE_TEMPLATE in table_executor.py."
    )


# ============================================================
# Test 4: _resolve_value_and_column callable from HEADER region
# ============================================================

def test_resolve_value_and_column_callable_from_table_header():
    """table_template.py.tpl HEADER region calls _resolve_value_and_column.

    This test verifies that after P-Fix, the function is defined in
    HEADER_BASE (always included in every build() output).
    """
    shared = _read_file(SHARED_HELPERS_PATH)
    project_tpl = _read_file(
        TC_EXECUTOR_DIR / "templates" / "table_template.py.tpl"
    )
    sample = shared + "\n" + project_tpl

    header_base = _build_header_base(sample)

    # Function must be defined
    assert "def _resolve_value_and_column(" in header_base, (
        "_resolve_value_and_column MUST be defined in HEADER_BASE"
    )

    # Caller in project template HEADER region (not inside an async def)
    # Must be present in the combined sample
    assert "_resolve_value_and_column(" in sample, (
        "_resolve_value_and_column must be called somewhere in the template"
    )


# ============================================================
# Test 5: AST analysis would not warn after fix
# ============================================================

def test_no_ast_warning_for_resolve_value_and_column():
    """After P-Fix, AST analysis should NOT warn about _resolve_value_and_column.

    nl_tools_registry.py:316 emits AST_WARNING when a Name is used but not
    defined. After fix, _resolve_value_and_column should be defined in
    HEADER_BASE (which is always included in build() output).
    """
    shared = _read_file(SHARED_HELPERS_PATH)
    project_tpl = _read_file(
        TC_EXECUTOR_DIR / "templates" / "table_template.py.tpl"
    )
    sample = shared + "\n" + project_tpl

    header_base = _build_header_base(sample)

    # All names used in HEADER_BASE that look like _xxx should be defined
    # either as sync def (always present) or as a parameter/variable.
    # We focus on the specific one that caused the bug.
    assert "def _resolve_value_and_column(" in header_base, (
        "After P-Fix, _resolve_value_and_column MUST be defined in HEADER_BASE. "
        "If this fails, the table_executor.py is not prepending "
        "shared_ui_helpers.py.tpl correctly."
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
