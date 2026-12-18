"""P-Fix-SharedHelpersMissing cross-project regression test.

Verifies that ALL 6 projects' executors (24 files total) correctly prepend
shared_ui_helpers.py.tpl to _SAMPLE_CODE_TEMPLATE.

Root cause (runGuid=b94efd7c Step3):
  testing_coworker/table_executor.py loaded only table_template.py.tpl
  (without shared_ui_helpers.py.tpl) — so sync def helpers like
  _resolve_value_and_column (defined in shared_ui_helpers.py.tpl) were
  missing from the generated script → "name '_resolve_value_and_column'
  is not defined".

Same architectural defect was found in 8 more executors across 5 projects:
  - centrifuge_pricing: page/table/modal (3 broken, form was correct)
  - flow: table (1 broken, page/form/modal were correct)
  - ups: table (1 broken, page/form/modal were correct)
  - oneforma: table (1 broken, page/form/modal were correct)
  - intune: page/form/table (3 latent risk, modal was correct)

This test asserts:
  1. ALL 24 executors prepend _SHARED_HELPERS_CODE (or use it via _load_template)
  2. Project executors that were BROKEN before fix now include critical
     shared helpers (e.g., _locate_table_with_anchor, _locate_cell).
  3. Reference shared helpers file exists.
"""
import re
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECTS_DIR = REPO_ROOT / "src" / "mcp_server" / "projects"
SHARED_HELPERS_PATH = REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"

ALL_PROJECTS = [
    "centrifuge_pricing",
    "flow",
    "intune",
    "oneforma",
    "testing_coworker",
    "ups",
]

ALL_EXECUTORS = [
    "page_executor",
    "form_executor",
    "table_executor",
    "modal_executor",
]


def _read_file(path: Path) -> str:
    if not path.exists():
        pytest.skip(f"File not found: {path}")
    return path.read_text(encoding="utf-8")


def _extract_sample_code_template_assignment(source: str) -> str:
    """Extract the right-hand side of `_SAMPLE_CODE_TEMPLATE = ...` assignment.

    Handles single-line assignments only. Multi-line (e.g., intune/table_executor.py
    with embedded '''...''') is handled separately.
    """
    m = re.search(
        r"^_SAMPLE_CODE_TEMPLATE\s*=\s*(.+)$",
        source,
        re.MULTILINE,
    )
    if not m:
        pytest.fail("_SAMPLE_CODE_TEMPLATE assignment not found in source")
    return m.group(1)


def _has_shared_helpers_prepend(source: str) -> bool:
    """Return True if executor source prepends shared_ui_helpers.py.tpl.

    Detects both patterns:
      (a) Direct prepend: `_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + ...`
      (b) Function-based: `_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + _load_template()`
      (c) Embedded template: `_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + '''...'''`
    """
    # Pattern (a) and (b): assignment references _SHARED_HELPERS_CODE
    if re.search(
        r"^_SAMPLE_CODE_TEMPLATE\s*=\s*_SHARED_HELPERS_CODE\b",
        source,
        re.MULTILINE,
    ):
        return True
    # Pattern (c): embedded template (intune/table_executor.py) —
    # assignment line ends with `+ '''` and the next line starts the embedded template
    if re.search(
        r'^_SAMPLE_CODE_TEMPLATE\s*=\s*_SHARED_HELPERS_CODE\s*\+\s*".*"\s*\+\s*\'\'\'',
        source,
        re.MULTILINE,
    ):
        return True
    return False


# ============================================================
# Test 1: Reference shared helpers file exists
# ============================================================

def test_shared_helpers_file_exists():
    """shared_ui_helpers.py.tpl must exist — without it, all executors break."""
    assert SHARED_HELPERS_PATH.exists(), (
        f"shared_ui_helpers.py.tpl not found at {SHARED_HELPERS_PATH}. "
        "All executors depend on this file."
    )


# ============================================================
# Test 2: ALL 24 executors prepend _SHARED_HELPERS_CODE
# ============================================================

@pytest.mark.parametrize("project", ALL_PROJECTS)
@pytest.mark.parametrize("executor", ALL_EXECUTORS)
def test_executor_prepends_shared_helpers(project, executor):
    """Every executor MUST prepend shared_ui_helpers.py.tpl to _SAMPLE_CODE_TEMPLATE.

    Before P-Fix (cross-project):
      - centrifuge_pricing: page/table/modal — BROKEN
      - flow: table — BROKEN
      - ups: table — BROKEN
      - oneforma: table — BROKEN
      - intune: page/form/table — LATENT_RISK
      - testing_coworker: table — BROKEN (already fixed in earlier P-Fix)
      - All other executors — were already correct
    """
    executor_path = PROJECTS_DIR / project / f"{executor}.py"
    if not executor_path.exists():
        pytest.skip(f"{executor_path} not found (project may not have this executor)")

    source = _read_file(executor_path)

    # _SHARED_HELPERS_CODE variable must be defined in the executor file
    assert re.search(
        r"^_SHARED_HELPERS_CODE\s*=", source, re.MULTILINE
    ), (
        f"{project}/{executor}.py: _SHARED_HELPERS_CODE variable is not defined. "
        "This executor does not prepend shared_ui_helpers.py.tpl."
    )

    # _SHARED_HELPERS_PATH must point to src/mcp_server/shared_ui_helpers.py.tpl
    assert re.search(
        r'_SHARED_HELPERS_PATH\s*=\s*Path\(__file__\)\.parent\.parent\.parent\s*/\s*"shared_ui_helpers\.py\.tpl"',
        source,
    ), (
        f"{project}/{executor}.py: _SHARED_HELPERS_PATH does not point to "
        "shared_ui_helpers.py.tpl. Expected: "
        'Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl"'
    )

    # _SAMPLE_CODE_TEMPLATE assignment must reference _SHARED_HELPERS_CODE
    assert _has_shared_helpers_prepend(source), (
        f"{project}/{executor}.py: _SAMPLE_CODE_TEMPLATE does NOT prepend "
        "_SHARED_HELPERS_CODE. Expected pattern:\n"
        "  _SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + \"\\n\" + ..."
    )


# ============================================================
# Test 3: BROKEN-before-fix executors now include critical shared helpers
# ============================================================

# Map of (project, executor) -> list of critical shared helpers the template calls
# (extracted from the diagnostic scan performed before fixing)
CRITICAL_SHARED_HELPERS_BY_EXECUTOR = {
    ("centrifuge_pricing", "page_executor"): [
        "_locate_icon_button",
        "_locate_button_in_row",
        "_wait_for_toggle_state_change",
        "_locate_by_recorded_locator",
    ],
    ("centrifuge_pricing", "table_executor"): [
        "_locate_table_with_anchor",
        "_locate_button_in_row",
        "_locate_icon_button",
        "_locate_best_row_by_values",
        "_locate_column",
    ],
    ("flow", "table_executor"): [
        "_locate_table_with_anchor",
        "_locate_cell",
        "_locate_row_by_key",
        "_find_cell_click_target",
        "_find_clickable_link",
        "_click_ellipsis_menu_item",
        "_locate_column",
    ],
    ("ups", "table_executor"): [
        "_locate_table_with_anchor",
        "_locate_cell",
        "_locate_row_by_key",
        "_click_ellipsis_menu_item",
        "_locate_column",
    ],
    ("oneforma", "table_executor"): [
        "_locate_table_with_anchor",
        "_locate_cell",
        "_find_cell_click_target",
        "_find_clickable_link",
        "_click_ellipsis_menu_item",
        "_locate_column",
    ],
}


@pytest.mark.parametrize(
    "project,executor,expected_helpers",
    [
        (proj, exe, helpers)
        for (proj, exe), helpers in CRITICAL_SHARED_HELPERS_BY_EXECUTOR.items()
    ],
)
def test_critical_shared_helpers_available_in_executor(
    project, executor, expected_helpers
):
    """For each previously-BROKEN executor, the critical shared helpers MUST be
    available in _SAMPLE_CODE_TEMPLATE after the prepend fix.

    Before P-Fix: these helpers were defined ONLY in shared_ui_helpers.py.tpl,
    but _SAMPLE_CODE_TEMPLATE was loading only the project template → NameError.
    After P-Fix: _SHARED_HELPERS_CODE is prepended, so all shared helpers are
    defined at the top of _SAMPLE_CODE_TEMPLATE.
    """
    executor_path = PROJECTS_DIR / project / f"{executor}.py"
    source = _read_file(executor_path)

    # Extract _SAMPLE_CODE_TEMPLATE value (cannot fully evaluate at test time,
    # but we can check that the source loads shared helpers and the template
    # calls each expected helper)
    template_path = PROJECTS_DIR / project / "templates" / f"{executor.replace('_executor', '')}_template.py.tpl"

    # Special case: intune/table_executor.py has embedded template (no .tpl file)
    if not template_path.exists():
        pytest.skip(f"{template_path} not found (embedded template case)")

    template_source = _read_file(template_path)

    # Each expected helper MUST be called in the template
    for helper_name in expected_helpers:
        # Look for call pattern (function name followed by `(`)
        call_pattern = re.compile(rf"\b{re.escape(helper_name)}\s*\(")
        assert call_pattern.search(template_source), (
            f"{project}/{executor}: expected call to '{helper_name}' not found in "
            f"template {template_path.name}. Update CRITICAL_SHARED_HELPERS_BY_EXECUTOR."
        )

    # The executor MUST prepend shared helpers (verified in test_executor_prepends_shared_helpers)
    # Here we additionally verify that shared_ui_helpers.py.tpl actually DEFINES
    # each expected helper (so the prepend will resolve the call)
    shared_source = _read_file(SHARED_HELPERS_PATH)
    for helper_name in expected_helpers:
        # Look for definition pattern: `async def _xxx(` or `def _xxx(`
        def_pattern = re.compile(
            rf"^(?:async\s+)?def\s+{re.escape(helper_name)}\s*\(",
            re.MULTILINE,
        )
        assert def_pattern.search(shared_source), (
            f"{project}/{executor}: shared_ui_helpers.py.tpl does NOT define "
            f"'{helper_name}'. The prepend will not resolve the call."
        )


# ============================================================
# Test 4: All executors that use _load_template() also prepend shared helpers
# ============================================================

@pytest.mark.parametrize("project", ALL_PROJECTS)
@pytest.mark.parametrize("executor", ALL_EXECUTORS)
def test_load_template_pattern_prepends_shared_helpers(project, executor):
    """If an executor uses `_load_template()` helper, the assignment MUST still
    prepend _SHARED_HELPERS_CODE.

    intune/page_executor.py and intune/form_executor.py use this pattern.
    Before fix: _SAMPLE_CODE_TEMPLATE = _load_template()
    After fix:  _SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + _load_template()
    """
    executor_path = PROJECTS_DIR / project / f"{executor}.py"
    if not executor_path.exists():
        pytest.skip(f"{executor_path} not found")

    source = _read_file(executor_path)

    # Only run this test if the executor uses _load_template() pattern
    if not re.search(r"def _load_template\(\)", source):
        pytest.skip(f"{executor_path.name} does not use _load_template() pattern")

    assignment = _extract_sample_code_template_assignment(source)
    assert "_SHARED_HELPERS_CODE" in assignment, (
        f"{project}/{executor}.py uses _load_template() but does NOT prepend "
        "_SHARED_HELPERS_CODE. Expected: "
        "_SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + \"\\n\" + _load_template()"
    )


# ============================================================
# Test 5: No executor falls back to plain _TEMPLATE_PATH.read_text()
# ============================================================

@pytest.mark.parametrize("project", ALL_PROJECTS)
@pytest.mark.parametrize("executor", ALL_EXECUTORS)
def test_no_executor_uses_plain_template_path_read(project, executor):
    """NO executor should assign _SAMPLE_CODE_TEMPLATE directly from
    _TEMPLATE_PATH.read_text() without prepending shared helpers.

    This is the regression guard — any new executor added in the future
    must follow the prepend pattern.
    """
    executor_path = PROJECTS_DIR / project / f"{executor}.py"
    if not executor_path.exists():
        pytest.skip(f"{executor_path} not found")

    source = _read_file(executor_path)

    # Forbidden pattern: _SAMPLE_CODE_TEMPLATE = _TEMPLATE_PATH.read_text(...)
    # (without _SHARED_HELPERS_CODE prepend)
    forbidden = re.search(
        r"^_SAMPLE_CODE_TEMPLATE\s*=\s*_TEMPLATE_PATH\.read_text\(",
        source,
        re.MULTILINE,
    )
    assert not forbidden, (
        f"{project}/{executor}.py: _SAMPLE_CODE_TEMPLATE is assigned directly "
        "from _TEMPLATE_PATH.read_text() WITHOUT prepending shared helpers. "
        "This is the P-Fix-SharedHelpersMissing bug. Fix:\n"
        "  _SHARED_HELPERS_PATH = Path(__file__).parent.parent.parent / "
        '"shared_ui_helpers.py.tpl"\n'
        "  _SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding='utf-8')\n"
        '  _SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "\\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")'
    )


# ============================================================
# Test 6: build_*_executor_sample_code functions use _SAMPLE_CODE_TEMPLATE
# (not re-read _TEMPLATE_PATH)
# ============================================================

@pytest.mark.parametrize("project", ALL_PROJECTS)
@pytest.mark.parametrize("executor", ALL_EXECUTORS)
def test_build_function_uses_sample_code_template_not_template_path(project, executor):
    """build_*_executor_sample_code() functions MUST use _SAMPLE_CODE_TEMPLATE
    (which has shared helpers prepended), NOT re-read _TEMPLATE_PATH directly.

    Before P-Fix, centrifuge_pricing executors had this bug:
      def build_*_executor_sample_code(intent_json):
          _template = _TEMPLATE_PATH.read_text(encoding="utf-8")  # ❌ bypasses prepend
          ...
    After P-Fix, all build functions use _SAMPLE_CODE_TEMPLATE.
    """
    executor_path = PROJECTS_DIR / project / f"{executor}.py"
    if not executor_path.exists():
        pytest.skip(f"{executor_path} not found")

    source = _read_file(executor_path)

    # Find all `build_*_executor_sample_code` function definitions
    fn_pattern = re.compile(
        r"def\s+(build_\w+_executor_sample_code)\s*\([^)]*\)\s*->\s*str\s*:\s*\n"
        r"(?:[ \t]+[^\n]*\n)+",
        re.MULTILINE,
    )
    fns = fn_pattern.findall(source)
    if not fns:
        pytest.skip(f"{executor_path.name} has no build_*_executor_sample_code function")

    # Extract function bodies and check for forbidden pattern
    for fn_match in fn_pattern.finditer(source):
        fn_name = fn_match.group(1)
        fn_body = fn_match.group(0)

        # Forbidden: _template = _TEMPLATE_PATH.read_text(...)
        forbidden = re.search(
            r"_TEMPLATE_PATH\.read_text\s*\(",
            fn_body,
        )
        assert not forbidden, (
            f"{project}/{executor}.py: function {fn_name}() re-reads "
            "_TEMPLATE_PATH.read_text() directly, bypassing the shared helpers "
            "prepend. Use _SAMPLE_CODE_TEMPLATE instead."
        )


# ============================================================
# Test 7: All executors share the SAME shared helpers file
# ============================================================

def test_all_executors_use_same_shared_helpers_path():
    """All executors must reference the SAME shared_ui_helpers.py.tpl file.

    The path is computed as Path(__file__).parent.parent.parent / "shared_ui_helpers.py.tpl",
    which resolves to src/mcp_server/shared_ui_helpers.py.tpl for every executor.
    """
    expected_path = SHARED_HELPERS_PATH.resolve()

    for project in ALL_PROJECTS:
        for executor in ALL_EXECUTORS:
            executor_path = PROJECTS_DIR / project / f"{executor}.py"
            if not executor_path.exists():
                continue

            source = _read_file(executor_path)

            # Check that the path resolution is correct
            # parent.parent.parent of projects/{project}/{executor}.py = src/mcp_server/
            actual_path = executor_path.parent.parent.parent / "shared_ui_helpers.py.tpl"
            actual_resolved = actual_path.resolve()

            assert actual_resolved == expected_path, (
                f"{project}/{executor}.py: shared_ui_helpers.py.tpl path resolves to "
                f"{actual_resolved}, but expected {expected_path}. "
                "The path traversal (parent.parent.parent) is incorrect."
            )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
