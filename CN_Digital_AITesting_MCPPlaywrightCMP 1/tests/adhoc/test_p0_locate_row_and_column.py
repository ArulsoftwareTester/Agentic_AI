"""Unit tests for Task 10 + Task 11 + Task 12: _locate_row / _locate_column
helpers and target.row_spec / target.column_spec click branches across all 5
project table_template.py.tpl files.

These are SOURCE STRUCTURE tests (string checks) — the files are .py.tpl
templates (not importable .py modules), so we verify the source contains the
expected function definitions, mapping dicts, and branch conditions rather
than executing them.
"""

from pathlib import Path

import pytest

# Repo root: CN_Digital_AITesting_MCPPlaywrightCMP/
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SHARED_HELPERS = _REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"

# The 4 chain-based projects use `elif _target_type == "row":` before the
# `else: Unsupported target type for click` branch. centrifuge_pricing has a
# structurally different click handler (card-based, no _target_type chain), so
# it uses `if _target_type == "row":` as an early-return guard.
_CHAIN_PROJECTS = ("testing_coworker", "oneforma", "flow", "ups")
_ALL_PROJECTS = _CHAIN_PROJECTS + ("centrifuge_pricing",)

_PROJECT_TEMPLATES = {
    proj: _REPO_ROOT / "src" / "mcp_server" / "projects" / proj / "templates" / "table_template.py.tpl"
    for proj in _ALL_PROJECTS
}


def _read(path: Path) -> str:
    assert path.exists(), f"Missing template file: {path}"
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Task 12: shared_ui_helpers.py.tpl — _locate_row + _locate_column
# ---------------------------------------------------------------------------


def test_locate_row_function_exists_in_shared():
    """_locate_row must be defined in shared_ui_helpers.py.tpl."""
    src = _read(_SHARED_HELPERS)
    assert "def _locate_row(" in src, "_locate_row function not found in shared_ui_helpers.py.tpl"


def test_locate_column_function_exists_in_shared():
    """_locate_column must be defined in shared_ui_helpers.py.tpl."""
    src = _read(_SHARED_HELPERS)
    assert "def _locate_column(" in src, "_locate_column function not found in shared_ui_helpers.py.tpl"


def test_locate_row_accepts_row_spec_parameter():
    """_locate_row signature must accept a row_spec parameter."""
    src = _read(_SHARED_HELPERS)
    assert "row_spec" in src, "row_spec parameter not found in _locate_row"


def test_locate_column_accepts_column_spec_parameter():
    """_locate_column signature must accept a column_spec parameter."""
    src = _read(_SHARED_HELPERS)
    assert "column_spec" in src, "column_spec parameter not found in _locate_column"


def test_row_spec_to_index_dict_contains_all_named_specs():
    """_ROW_SPEC_TO_INDEX must map first/last/second/third/fourth/fifth."""
    src = _read(_SHARED_HELPERS)
    assert "_ROW_SPEC_TO_INDEX" in src, "_ROW_SPEC_TO_INDEX dict not found"
    for _spec in ("first", "last", "second", "third", "fourth", "fifth"):
        assert _spec in src, f"row_spec value '{_spec}' not found in _ROW_SPEC_TO_INDEX"


def test_row_spec_N_digit_parsing_branch_exists():
    """_locate_row must handle digit-string row_spec (N -> index N-1)."""
    src = _read(_SHARED_HELPERS)
    assert "isdigit()" in src, "isdigit() branch for N parsing not found"
    assert "int(row_spec) - 1" in src, "int(row_spec) - 1 index mapping not found"


def test_col_spec_to_index_dict_contains_first_last():
    """_COL_SPEC_TO_INDEX must map first/last."""
    src = _read(_SHARED_HELPERS)
    assert "_COL_SPEC_TO_INDEX" in src, "_COL_SPEC_TO_INDEX dict not found"
    for _spec in ("first", "last"):
        assert _spec in src, f"column_spec value '{_spec}' not found in _COL_SPEC_TO_INDEX"


def test_tbody_tr_no_measure_sel_still_referenced_in_shared():
    """B13 fix: _TBODY_TR_NO_MEASURE_SEL must still be referenced in _locate_row."""
    src = _read(_SHARED_HELPERS)
    assert "_TBODY_TR_NO_MEASURE_SEL" in src, (
        "_TBODY_TR_NO_MEASURE_SEL not referenced in shared_ui_helpers.py.tpl (B13 fix lost?)"
    )


def test_locate_column_uses_thead_th_selector():
    """_locate_column must query <th> headers via 'thead th' selector."""
    src = _read(_SHARED_HELPERS)
    assert "thead th" in src, "'thead th' selector not found in _locate_column"


# ---------------------------------------------------------------------------
# Task 10: all 5 project table_template.py.tpl — target.type == "row" branch
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("project", _ALL_PROJECTS)
def test_row_target_type_branch_exists(project):
    """Each project table_template must have a _target_type == "row" click branch.

    Checks the branch condition substring (matches both `if` and `elif` forms).
    """
    src = _read(_PROJECT_TEMPLATES[project])
    assert '_target_type == "row"' in src, (
        f'_target_type == "row" branch not found in {project}/table_template.py.tpl'
    )


@pytest.mark.parametrize("project", _CHAIN_PROJECTS)
def test_row_branch_uses_elif_in_chain_projects(project):
    """The 4 ant-table projects must use `elif _target_type == "row":` before the else."""
    src = _read(_PROJECT_TEMPLATES[project])
    assert 'elif _target_type == "row":' in src, (
        f'elif _target_type == "row": not found in {project}/table_template.py.tpl '
        f"(expected in the ant-table if/elif/else chain)"
    )


@pytest.mark.parametrize("project", _ALL_PROJECTS)
def test_row_branch_clicks_row_element(project):
    """Each project row branch must click a row locator."""
    src = _read(_PROJECT_TEMPLATES[project])
    # The branch must contain a click call AND a "clicked" success payload with "row"
    assert '.click(' in src, f"No .click() call found in {project}/table_template.py.tpl"
    assert '"row"' in src, f'"row" key not found in click payload in {project}/table_template.py.tpl'


@pytest.mark.parametrize("project", _CHAIN_PROJECTS)
def test_row_branch_reads_semantic_row_spec(project):
    """The 4 ant-table projects must read the new semantic_locator.row_spec field."""
    src = _read(_PROJECT_TEMPLATES[project])
    assert '_semantic.get("row_spec")' in src, (
        f'_semantic.get("row_spec") not found in {project}/table_template.py.tpl'
    )


# ---------------------------------------------------------------------------
# Task 11: all 5 project table_template.py.tpl — target.type == "column" branch
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("project", _ALL_PROJECTS)
def test_column_target_type_branch_exists(project):
    """Each project table_template must have a _target_type == "column" click branch.

    Checks the branch condition substring (matches both `if` and `elif` forms).
    """
    src = _read(_PROJECT_TEMPLATES[project])
    assert '_target_type == "column"' in src, (
        f'_target_type == "column" branch not found in {project}/table_template.py.tpl'
    )


@pytest.mark.parametrize("project", _CHAIN_PROJECTS)
def test_column_branch_uses_elif_in_chain_projects(project):
    """The 4 ant-table projects must use `elif _target_type == "column":` before the else."""
    src = _read(_PROJECT_TEMPLATES[project])
    assert 'elif _target_type == "column":' in src, (
        f'elif _target_type == "column": not found in {project}/table_template.py.tpl '
        f"(expected in the ant-table if/elif/else chain)"
    )


def test_column_branch_uses_if_in_centrifuge_pricing():
    """centrifuge_pricing uses an `if _target_type == "column":` early-return guard
    (matching its row branch style — no elif chain)."""
    src = _read(_PROJECT_TEMPLATES["centrifuge_pricing"])
    assert 'if _target_type == "column":' in src, (
        'if _target_type == "column": not found in centrifuge_pricing/table_template.py.tpl '
        "(expected as early-return guard matching the row branch style)"
    )


@pytest.mark.parametrize("project", _ALL_PROJECTS)
def test_column_branch_calls_locate_column(project):
    """Each project column branch must call the shared _locate_column helper."""
    src = _read(_PROJECT_TEMPLATES[project])
    assert "await _locate_column(" in src, (
        f'"await _locate_column(" call not found in {project}/table_template.py.tpl'
    )


@pytest.mark.parametrize("project", _ALL_PROJECTS)
def test_column_branch_reads_semantic_column_spec(project):
    """Each project column branch must read semantic_locator.column_spec."""
    src = _read(_PROJECT_TEMPLATES[project])
    assert '_semantic.get("column_spec")' in src, (
        f'_semantic.get("column_spec") not found in {project}/table_template.py.tpl'
    )


@pytest.mark.parametrize("project", _ALL_PROJECTS)
def test_column_branch_clicks_column_element(project):
    """Each project column branch must click a column locator and emit a
    "column" key in the success payload."""
    src = _read(_PROJECT_TEMPLATES[project])
    assert '.click(' in src, f"No .click() call found in {project}/table_template.py.tpl"
    assert '"column"' in src, (
        f'"column" key not found in click payload in {project}/table_template.py.tpl'
    )


@pytest.mark.parametrize("project", _CHAIN_PROJECTS)
def test_column_branch_placed_before_else_in_chain_projects(project):
    """The 4 ant-table projects must place the column branch BEFORE the else
    fallback (Task 11 spec: place AFTER row branch, BEFORE else)."""
    src = _read(_PROJECT_TEMPLATES[project])
    _col_idx = src.find('elif _target_type == "column":')
    _else_idx = src.find('"Unsupported target type for click:')
    assert _col_idx != -1 and _else_idx != -1, (
        f"column branch or unsupported-target else not found in {project}/table_template.py.tpl"
    )
    assert _col_idx < _else_idx, (
        f"column branch must come BEFORE the unsupported-target else in {project}/table_template.py.tpl"
    )
