"""Integration tests for Task 11: table_template.py.tpl anchor integration.

Background:
    Task 10 added _locate_table_with_anchor() to shared_ui_helpers.py.tpl.
    Task 11 updates each project's table_template.py.tpl to CALL it before
    falling back to the existing cascade. This test verifies:
      1. _locate_table_with_anchor is called in each project's table template
      2. The container_anchor / first_column check is present
      3. The existing cascade selectors are preserved (backward compat)
      4. The anchor check appears BEFORE the cascade (key principle: anchor first)
      5. Each .tpl file remains syntactically valid Python

    intune has no table_template.py.tpl and is skipped (sanity-checked separately).
"""
import os
import ast

import pytest

# ── Locate project table_template.py.tpl files ──────────────────────────
_PROJECTS_ROOT = os.path.normpath(os.path.join(
    os.path.dirname(__file__), '..', '..',
    'src', 'mcp_server', 'projects',
))

# (project_name, relative_path, representative_cascade_selectors)
# The cascade selectors are a few key selectors that MUST remain in the file
# to confirm the existing fallback cascade was not removed.
#   - testing_coworker: cascade uses _TABLE_SEL (snapshot-derived .ai-testing-table),
#     NOT a bare .ant-table, so .ant-table is intentionally absent from its list.
#   - centrifuge_pricing: uses _locate_list_container (card-based shadcn layout),
#     not an HTML table cascade; selectors are the container scope probes.
_PROJECT_TABLE_TEMPLATES = [
    (
        "testing_coworker",
        os.path.join("testing_coworker", "templates", "table_template.py.tpl"),
        [".pro-list-table", ".el-table", ".vxe-table"],
    ),
    (
        "oneforma",
        os.path.join("oneforma", "templates", "table_template.py.tpl"),
        [".pro-list-table", ".ant-table", ".el-table", ".vxe-table"],
    ),
    (
        "flow",
        os.path.join("flow", "templates", "table_template.py.tpl"),
        [".pro-list-table", ".ant-table", ".el-table", ".vxe-table"],
    ),
    (
        "ups",
        os.path.join("ups", "templates", "table_template.py.tpl"),
        [".pro-list-table", ".ant-table", ".el-table", ".vxe-table"],
    ),
    (
        "centrifuge_pricing",
        os.path.join("centrifuge_pricing", "templates", "table_template.py.tpl"),
        ["main [role='tabpanel']", "[role='tabpanel']"],
    ),
]


def _read_template(rel_path):
    """Read a project table_template.py.tpl file; return content or None if missing."""
    _path = os.path.join(_PROJECTS_ROOT, rel_path)
    if not os.path.isfile(_path):
        return None
    with open(_path, encoding='utf-8') as _f:
        return _f.read()


# ── Per-project assertions ──────────────────────────────────────────────
@pytest.mark.parametrize(
    "project_name,rel_path,cascade_selectors", _PROJECT_TABLE_TEMPLATES
)
def test_calls_locate_table_with_anchor(project_name, rel_path, cascade_selectors):
    """Each project's table_template.py.tpl must call _locate_table_with_anchor."""
    _content = _read_template(rel_path)
    assert _content is not None, f"table_template.py.tpl missing for {project_name}"
    assert "_locate_table_with_anchor" in _content, (
        f"{project_name}: _locate_table_with_anchor call not found in table_template.py.tpl"
    )


@pytest.mark.parametrize(
    "project_name,rel_path,cascade_selectors", _PROJECT_TABLE_TEMPLATES
)
def test_has_container_anchor_check(project_name, rel_path, cascade_selectors):
    """Each project's table_template.py.tpl must check container_anchor / first_column."""
    _content = _read_template(rel_path)
    assert _content is not None, f"table_template.py.tpl missing for {project_name}"
    assert "container_anchor" in _content or "first_column" in _content, (
        f"{project_name}: container_anchor/first_column check not found in table_template.py.tpl"
    )


@pytest.mark.parametrize(
    "project_name,rel_path,cascade_selectors", _PROJECT_TABLE_TEMPLATES
)
def test_preserves_cascade_selectors(project_name, rel_path, cascade_selectors):
    """The existing cascade selectors must remain (backward compat)."""
    _content = _read_template(rel_path)
    assert _content is not None, f"table_template.py.tpl missing for {project_name}"
    for _sel in cascade_selectors:
        assert _sel in _content, (
            f"{project_name}: cascade selector '{_sel}' not found — "
            "existing cascade was modified"
        )


@pytest.mark.parametrize(
    "project_name,rel_path,cascade_selectors", _PROJECT_TABLE_TEMPLATES
)
def test_anchor_check_before_cascade(project_name, rel_path, cascade_selectors):
    """The anchor check must appear BEFORE the cascade (anchor-first principle)."""
    _content = _read_template(rel_path)
    assert _content is not None, f"table_template.py.tpl missing for {project_name}"
    _anchor_idx = _content.find("_locate_table_with_anchor")
    assert _anchor_idx >= 0, (
        f"{project_name}: _locate_table_with_anchor call not found"
    )
    # The first cascade selector must appear AFTER the anchor call.
    for _sel in cascade_selectors:
        _sel_idx = _content.find(_sel)
        assert _sel_idx > _anchor_idx, (
            f"{project_name}: cascade selector '{_sel}' appears at offset {_sel_idx} "
            f"but _locate_table_with_anchor appears at {_anchor_idx} — "
            "anchor check must come FIRST"
        )


@pytest.mark.parametrize(
    "project_name,rel_path,cascade_selectors", _PROJECT_TABLE_TEMPLATES
)
def test_template_is_valid_python_syntax(project_name, rel_path, cascade_selectors):
    """Each table_template.py.tpl must remain syntactically valid Python.

    .tpl files use {LOAD_TIMEOUT} / {FAST_TIMEOUT} placeholders which are valid
    Python set-display syntax, so ast.parse succeeds on the raw .tpl content.
    """
    _content = _read_template(rel_path)
    assert _content is not None, f"table_template.py.tpl missing for {project_name}"
    ast.parse(_content)


# ── intune sanity check ─────────────────────────────────────────────────
def test_intune_has_no_table_template():
    """intune does not have a table_template.py.tpl and must be skipped.

    If intune later adds one, update _PROJECT_TABLE_TEMPLATES to include it.
    """
    _intune_path = os.path.join(
        _PROJECTS_ROOT, "intune", "templates", "table_template.py.tpl"
    )
    assert not os.path.isfile(_intune_path), (
        "intune now has a table_template.py.tpl — "
        "update _PROJECT_TABLE_TEMPLATES to include it"
    )
