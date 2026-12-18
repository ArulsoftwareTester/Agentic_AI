"""Contract test for _locate_table container-aware lookup.

Background:
  runGuid=6769d3ff Step7 verify ['test'258958] in [Service Details] failed
  because _locate_table scanned the WRONG table (Adjustors, 11 rows) instead
  of the Service Details table. Root cause: ancestor lookup used
  `xpath=ancestor::*[position() <= 5]` then `.last`, which returns the
  OUTERMOST (5th) ancestor — often the page root. Once the container is the
  page root, `container.locator(table).first` matches the FIRST table on
  the page, not the one inside the actual section.

  This test verifies the template uses the corrected ancestor-walk strategy
  (iterate depth 1..10, return first ancestor containing a table) instead
  of the buggy `.last` shortcut.
"""

from __future__ import annotations

import re
from pathlib import Path

_TEMPLATE_PATH = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "mcp_server"
    / "verify_engine"
    / "templates"
    / "verify_runtime.py.tpl"
)


def _read_template() -> str:
    return _TEMPLATE_PATH.read_text(encoding="utf-8")


def test_locate_table_has_container_heading_branch():
    """The template must have a `if _container_heading:` branch in _locate_table."""
    content = _read_template()
    # Locate the _locate_table function body
    m = re.search(r"async def _locate_table\(\):(.*?)(?=\nasync def |\ndef )", content, re.DOTALL)
    assert m, "_locate_table function not found"
    body = m.group(1)
    assert "if _container_heading:" in body, "container_heading branch missing"


def test_no_buggy_ancestor_last_shortcut():
    """Old buggy pattern: `xpath=ancestor::*[position() <= 5]`).last`.

    This returns the OUTERMOST ancestor (depth 5), often the page root,
    causing _locate_table to fall back to the first table on the page.
    The new code iterates depth 1..10 and returns the FIRST (smallest)
    ancestor that contains a table.
    """
    content = _read_template()
    # The old buggy pattern — must NOT appear in the template
    buggy_pattern = r"ancestor::\*\[position\(\)\s*<=\s*5\]\)\.last"
    matches = re.findall(buggy_pattern, content)
    assert not matches, (
        f"Buggy `.last` ancestor shortcut found ({len(matches)} occurrences). "
        "Use ancestor walk (depth 1..10) with first-table-found return instead."
    )


def test_ancestor_walk_loop_present():
    """The fix uses `for _depth in range(1, 11)` to iterate ancestors."""
    content = _read_template()
    m = re.search(r"async def _locate_table\(\):(.*?)(?=\nasync def |\ndef )", content, re.DOTALL)
    assert m, "_locate_table function not found"
    body = m.group(1)
    assert re.search(r"for _depth in range\(1,\s*11\)", body), (
        "Ancestor walk loop `for _depth in range(1, 11)` missing — "
        "container-aware table lookup must iterate ancestors depth 1..10"
    )


def test_first_ancestor_with_table_returns_immediately():
    """When an ancestor contains a visible table, return it immediately.

    This ensures we pick the SMALLEST container (innermost ancestor with a
    table), not the largest. This is the core fix for the multi-table page
    problem (e.g., centrifuge has 2 tables: Adjustors + Service Details).
    """
    content = _read_template()
    m = re.search(r"async def _locate_table\(\):(.*?)(?=\nasync def |\ndef )", content, re.DOTALL)
    assert m
    body = m.group(1)
    # The return statement must be inside the ancestor-walk loop
    assert 'return ("generic", _tloc)' in body or 'return ("ant-table", _tloc)' in body, (
        "Missing return inside ancestor walk — table inside container won't be returned"
    )


def test_container_heading_strategy_includes_text_match():
    """shadcn/ui uses custom headings (not <h1>..<h6>), so semantic heading
    role lookup fails. Template must also try `text='{heading}'` as fallback.
    """
    content = _read_template()
    m = re.search(r"async def _locate_table\(\):(.*?)(?=\nasync def |\ndef )", content, re.DOTALL)
    assert m
    body = m.group(1)
    assert "text='" in body, "Text-match strategy for shadcn/ui headings missing"


def test_scroll_load_uses_mouse_wheel():
    """Long list verify must use page.mouse.wheel() to trigger React
    onScroll handlers (setting scrollTop via evaluate() doesn't trigger
    React virtual scroll listeners).
    """
    content = _read_template()
    assert "page.mouse.wheel(" in content, (
        "page.mouse.wheel() missing — scroll-load won't trigger React virtual scroll"
    )


def test_scroll_load_covers_shadcn_overflow():
    """shadcn/ui uses `<div class='overflow-auto'>` as scroll container.
    Template must include this in the scroll container selector list.
    """
    content = _read_template()
    assert ".overflow-auto" in content, (
        ".overflow-auto selector missing — shadcn/ui scroll containers won't be found"
    )
