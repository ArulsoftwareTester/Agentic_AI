"""P-Fix-EllipsisNormalization (2026-09-20) unit tests.

Root cause (DealForce TaskBoard, case 1020772536436264960, batch bf9d5727,
disposition = matcher defect):

The case asserts the label "Search tasks or assignees…" (U+2026 horizontal
ellipsis) while the runtime element renders
input[placeholder="Search tasks or assignees..."] (three ASCII dots).
get_by_placeholder with U+2026 matched 0 elements; the fallback chain
(bidirectional_substring) then misbound get_by_text("Search") to an
unrelated empty-state div ("Try a different search term...") → false
TEXT_MISMATCH.

Fix: normalize Unicode ellipsis U+2026 → ASCII "..." on BOTH sides
(expected string and actual attribute/text value) in the verify engine's
text-matching/normalization layer (verify_runtime.py.tpl):
  - new _ascii_ellipsis helper; _norm folds ellipsis (used by _match and
    every _norm-based equality);
  - _compare folds ellipsis on both sides (equals / equals_ignore_case /
    contains / ...);
  - the text branch folds _search_text once so the PRIMARY placeholder
    locator matches the DOM directly — no misbinding fallback is reached.

Tests below extract the ACTUAL function definitions from the template
(ast slice + exec) instead of hand-mirroring, so logic drift fails fast.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TPL_PATH = (_PROJECT_ROOT /
             "src/mcp_server/verify_engine/templates/verify_runtime.py.tpl")

_ELLIPSIS = "\u2026"  # '…'
_ASCII_DOTS = "..."


def _read_tpl_source() -> str:
    """Read verify_runtime.py.tpl with template placeholders stripped."""
    code = _TPL_PATH.read_text(encoding="utf-8")
    code = re.sub(r"\{[A-Z_]+\}", "1000", code)
    code = code.replace("__STEP_VARIABLES_JSON__", "{}")
    code = code.replace("__INTENT_JSON__", "{}")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
    return code


def _extract_funcs(*names: str) -> dict:
    """Slice the named top-level function defs out of the template and exec
    them in a shared namespace (they are pure — no Playwright/page refs)."""
    code = _read_tpl_source()
    tree = ast.parse(code)
    segments = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            segments.append(ast.get_source_segment(code, node))
    found = set()
    for seg in segments:
        found.add(re.match(r"def (\w+)\(", seg).group(1))
    missing = set(names) - found
    assert not missing, f"helper defs not found in template: {missing}"
    ns: dict = {}
    exec("\n\n".join(segments), ns)  # noqa: S102 - trusted repo source
    return ns


# ============================================================
# 1. Primary equals path: expected U+2026 vs actual ASCII dots
# ============================================================
def test_compare_equals_ellipsis_vs_ascii_dots():
    ns = _extract_funcs("_ascii_ellipsis", "_norm", "_compare")
    ok, _ = ns["_compare"]("Search tasks or assignees...",
                           "Search tasks or assignees" + _ELLIPSIS, "equals")
    assert ok, "expected '…' must equal actual '...' on the equals path"


def test_match_bidirectional_ellipsis_vs_ascii_dots():
    """The bidirectional_substring fallback matcher must also treat the
    ellipsis pair as equal (both sides normalized via _norm)."""
    ns = _extract_funcs("_ascii_ellipsis", "_norm", "_match")
    assert ns["_match"]("Search tasks or assignees...",
                        "Search tasks or assignees" + _ELLIPSIS)
    assert ns["_match"]("Search tasks or assignees" + _ELLIPSIS,
                        "Search tasks or assignees...")


def test_norm_folds_ellipsis():
    ns = _extract_funcs("_ascii_ellipsis", "_norm")
    assert ns["_ascii_ellipsis"]("a" + _ELLIPSIS + "b") == "a" + _ASCII_DOTS + "b"
    assert ns["_ascii_ellipsis"](None) == ""
    assert ns["_norm"]("X" + _ELLIPSIS) == "x" + _ASCII_DOTS


def test_compare_equals_ignore_case_folds_ellipsis():
    ns = _extract_funcs("_ascii_ellipsis", "_norm", "_compare")
    ok, _ = ns["_compare"]("SEARCH TASKS OR ASSIGNEES...",
                           "Search tasks or assignees" + _ELLIPSIS,
                           "equals_ignore_case")
    assert ok


# ============================================================
# 2. Regression: genuine non-ellipsis mismatch still fails
# ============================================================
def test_compare_genuine_mismatch_still_fails():
    ns = _extract_funcs("_ascii_ellipsis", "_norm", "_compare")
    ok, _ = ns["_compare"]("Filter tasks", "Search tasks", "equals")
    assert not ok
    # The misbound empty-state div text must NOT pass against the search
    # placeholder expectation (contains path — what the fallback relied on).
    ok, _ = ns["_compare"]("Try a different search term...",
                           "Search tasks or assignees" + _ELLIPSIS, "contains")
    assert not ok


def test_compare_non_ellipsis_dots_content_unchanged():
    """ASCII dots that are REAL content (e.g. 'No deals match...') keep
    comparing literally — normalization only folds U+2026."""
    ns = _extract_funcs("_ascii_ellipsis", "_norm", "_compare")
    ok, _ = ns["_compare"]("No deals match the current filters.",
                           "No deals match the current filters.", "equals")
    assert ok
    ok, _ = ns["_compare"]("No deals match the current filters.",
                           "No deals match", "contains")
    assert ok
    ok, _ = ns["_compare"]("No deals match the current filters.",
                           "All deals match", "contains")
    assert not ok


# ============================================================
# 3. Text branch: primary placeholder locator gets ASCII dots
# ============================================================
def _text_branch_source() -> str:
    code = _read_tpl_source()
    start = code.find('elif _assert_type == "text":')
    end = code.find('elif _assert_type == "visible":', start)
    assert start != -1 and end != -1
    return code[start:end]


def test_text_branch_search_text_normalized_before_locators():
    """The _search_text fold must run at assignment time — BEFORE the
    primary get_by_placeholder candidate — so the ellipsis pair never
    reaches the substring fallbacks."""
    branch = _text_branch_source()
    assign_idx = branch.find("_search_text = _ascii_ellipsis(")
    ph_idx = branch.find("ctx.get_by_placeholder(_search_text)")
    assert assign_idx != -1, (
        "text branch must fold U+2026 into _search_text at assignment")
    assert ph_idx != -1, "primary placeholder locator missing"
    assert assign_idx < ph_idx, (
        "ellipsis fold must precede the primary placeholder locator")


def test_primary_search_text_value_is_ascii_after_fold():
    """Exec the actual _search_text assignment line with the hint stubs —
    the value handed to the primary locator carries NO U+2026."""
    branch = _text_branch_source()
    m = re.search(r"^(\s*)_search_text = _ascii_ellipsis\(.*\)$",
                  branch, re.MULTILINE)
    assert m, "normalized _search_text assignment not found"
    line = m.group(0).strip()
    ns = _extract_funcs("_ascii_ellipsis")
    ns.update({"_expected": "Search tasks or assignees" + _ELLIPSIS,
               "_label": "", "_value": ""})
    exec(line, ns)  # noqa: S102 - trusted repo source
    assert ns["_search_text"] == "Search tasks or assignees" + _ASCII_DOTS
    assert _ELLIPSIS not in ns["_search_text"]


# ============================================================
# Template integrity
# ============================================================
def test_template_still_parses():
    ast.parse(_read_tpl_source())


def test_ellipsis_normalization_marker_present():
    code = _read_tpl_source()
    assert "P-Fix-EllipsisNormalization" in code
    assert '"\\u2026"' in code or "'\\u2026'" in code
