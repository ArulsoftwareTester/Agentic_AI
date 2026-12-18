"""P-Fix-NegativeRowFilterPass: negative row assertion expected=false + not-found ⇒ PASS.

Root cause being covered (batch 61e5e391, 5 P27 Per-Field Search failures):
  In the row_filter_match branch, a NEGATIVE assertion (``expected: false``)
  that matches 0 rows on a NON-EMPTY table fell through to the shared success
  tail WITHOUT setting any highlight element — the "all rows were empty-state"
  ``_verified_el = _table`` assignment requires BOTH matched and mismatched
  lists to be empty. The end-of-runtime ``_element_required`` guard then
  reported "Verification passed logic but no target element located"
  (ELEMENT_NOT_FOUND) for a logically-satisfied assertion.

  That guard fires exactly when the search filter did NOT collapse the table
  (other data rows remain, none contains the token) — the P27 pass condition.
  Tables that happened to be empty took the ``negative_expectation_zero_rows``
  early return and passed — explaining the flip-flop pass/fail across runs
  (05:52:34 passed, 05:52:45 failed for the same case).

  Fix: the negative-satisfied path now sets ``_verified_el = _table`` before
  falling through (highlight the region the target is absent from, same
  doctrine as P-Fix-NegationHighlight).

Test strategy: the FULL production verify script is built via
``build_verify_executor_sample_code`` (template slicing + helper
externalization — the same pipeline the runtime uses), executed against a
fake Playwright page with the ``__verify__`` helper namespace (production
injection path). ``_locate_table`` is overridden in the exec namespace to
return a fake table so the test drives the real row_filter_match branch.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p1_negative_row_filter_pass.py -v --tb=short
"""
from __future__ import annotations

import asyncio
import json
import sys
import textwrap
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
for _p in (str(_REPO_ROOT), str(_REPO_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from src.mcp_server.verify_engine.verify_executor import (  # noqa: E402
    build_verify_executor_sample_code,
)
from src.mcp_server.helper_bundle import inject_helpers_to_exec_env  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# Fake Playwright objects
# ─────────────────────────────────────────────────────────────────────────────


class _FakeRow:
    """A table data row whose inner_text does NOT contain the search token."""

    def __init__(self, text: str):
        self._text = text

    async def is_visible(self, timeout=None):
        return True

    async def inner_text(self, timeout=None):
        return self._text


class _FakeMatchedRow(_FakeRow):
    """A table data row that DOES contain the search token (violation)."""

    def __init__(self, text: str):
        super().__init__(text)


class _FakeRowListLocator:
    def __init__(self, rows):
        self._rows = rows

    async def all(self):
        return list(self._rows)


class _FakeOtherLocator:
    """Locator for anything but the row selector — empty (e.g. pagination Next)."""

    async def first(self):  # pragma: no cover — .first is a property in PW; kept defensive
        return self

    async def count(self):
        return 0

    async def is_visible(self, timeout=None):
        return False

    async def inner_text(self, timeout=None):
        return ""

    def locator(self, sel):
        return self

    @property
    def first(self):  # Playwright Locator.first property
        return self


class _FakeTable:
    """Fake table locator: exposes data rows via the tbody-tr row selector."""

    ROW_SELECTOR_MARKER = "ant-table-tbody tr"

    def __init__(self, rows):
        self._rows = rows
        self.evaluate_calls = 0

    def locator(self, sel: str):
        if "tbody tr" in sel or "vxe-body--row" in sel:
            return _FakeRowListLocator(self._rows)
        return _FakeOtherLocator()

    async def count(self):
        return len(self._rows)

    async def bounding_box(self):
        return None  # scroll-load skips mouse.move

    async def evaluate(self, script, *args):
        self.evaluate_calls += 1
        return None

    async def inner_text(self, timeout=None):
        return ""


class _FakeMouse:
    async def move(self, *a, **kw):
        return None

    async def wheel(self, *a, **kw):
        return None


class _FakePage:
    def __init__(self, table: _FakeTable):
        self._table = table
        self.mouse = _FakeMouse()

    async def wait_for_load_state(self, state=None, timeout=None):
        return None

    async def wait_for_timeout(self, ms):
        return None

    def locator(self, sel):
        return _FakeOtherLocator()

    async def evaluate(self, script, *args):
        return "1757400000000"  # highlight marker timestamp

    @property
    def frames(self):
        return []

    @property
    def main_frame(self):
        return self

    @property
    def url(self):
        return "http://localhost/app"

    @property
    def title(self):
        return "App"


# ─────────────────────────────────────────────────────────────────────────────
# Intent fixtures (mirrors the P27 normalized intent from the live probe)
# ─────────────────────────────────────────────────────────────────────────────

TOKEN = "AutoTest-{timestamp}"


def _intent(expected: bool, assertion_semantics: str,
            expected_values: list | None = None) -> str:
    assertion = {
        "type": "row_filter_match",
        "property": "textContent",
        "operator": "contains_all",
        "expected": [TOKEN],
        "filter_scope": "any",
    }
    if expected_values is not None:
        # CrossStepAutoLink injection (backend): prior-step values captured
        # from real DOM operations, keyed as assertion.expected_values.
        assertion["expected_values"] = expected_values
    return json.dumps({
        "action": "verify",
        "target": {
            "type": "text",
            "semantic_locator": {
                "context": "table",
                "label": TOKEN,
                "text": TOKEN,
            },
            "value": TOKEN,
        },
        "assertion": assertion,
        "expected": expected,
        "assertion_semantics": assertion_semantics,
        "highlight": True,
        "expectation": "",
    })


# ─────────────────────────────────────────────────────────────────────────────
# Runner: full production build + __verify__ namespace + _locate_table override
# ─────────────────────────────────────────────────────────────────────────────


def _run_verify(intent_json: str, page: _FakePage, table: _FakeTable) -> dict:
    sample_code = build_verify_executor_sample_code(intent_json)
    # Production bridge (helper_bundle.inject_helpers_to_exec_env, verify=True):
    # builds the __verify__ namespace AND seeds the verify-context variables
    # (_highlight, _container_anchor, ...) that externalized helpers read from
    # their __globals__. build_helper_namespace alone lacks those seeds
    # (P-Fix-VerifyCtxVars lives in the bridge, not the builder) — using it
    # directly raised NameError: name '_highlight' is not defined inside
    # _highlight_element. The fake page goes in loc so the bridge binds it as
    # the _ExecSessionProxy target (P7-ExecCtxIsolation) — externalized
    # helpers reference the bare `page` global; without the binding they
    # raise NameError: name 'page' is not defined.
    # Shallow copy: helpers' __globals__ stay bound to the cached namespace
    # (their internal cross-calls keep working); only the top-level dispatch
    # sees the overrides in the exec globals (this copy).
    ns = dict(inject_helpers_to_exec_env({"page": page}, "dealforce", verify=True))

    async def _mock_locate_table():
        return ("generic", table)

    ns["_locate_table"] = _mock_locate_table

    wrapped = "async def _verify_runtime(page):\n" + textwrap.indent(sample_code, "    ")
    exec(compile(wrapped, "<verify_runtime>", "exec"), ns)  # noqa: S102 — test-only
    return json.loads(asyncio.run(ns["_verify_runtime"](page)))


# ─────────────────────────────────────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────────────────────────────────────


class TestNegativeRowFilterPass:
    """P-Fix-NegativeRowFilterPass: expected=false + 0 matching rows ⇒ PASS."""

    def test_negative_satisfied_on_nonempty_table_passes(self):
        """THE fix: negative assertion + non-empty table (mismatched rows
        present) + 0 matching rows must PASS with the table highlighted.

        Pre-fix this died at the end-of-runtime _element_required guard with
        "Verification passed logic but no target element located" — the exact
        signature of the 5 P27 batch failures.
        """
        table = _FakeTable([
            _FakeRow("Quote ADJ-001 · Pending"),
            _FakeRow("Quote ADJ-002 · Active"),
            _FakeRow("Quote AI-SG-003 · Active"),
        ])
        page = _FakePage(table)
        result = _run_verify(_intent(False, "existence"), page, table)

        assert result["status"] == "passed", f"result={result}"
        verified = result.get("verified") or {}
        assert verified.get("negated") is True, f"result={result}"
        assert verified.get("matched_count") == 0, f"result={result}"

    def test_negative_violated_row_found_fails(self):
        """Regression: negative assertion + a row CONTAINING the token must
        still FAIL (leftover data is a genuine violation)."""
        table = _FakeTable([
            _FakeRow(f"Quote {TOKEN} · Pending"),
            _FakeRow("Quote ADJ-002 · Active"),
        ])
        page = _FakePage(table)
        result = _run_verify(_intent(False, "existence"), page, table)

        assert result["status"] == "failed", f"result={result}"
        assert result.get("_root_cause") == "FILTER_MISMATCH", f"result={result}"

    def test_negative_empty_table_passes_zero_rows(self):
        """Regression: negative assertion + ZERO data rows must PASS via the
        negative_expectation_zero_rows early return (P-Fix-ExpectedFalseZeroRows).
        """
        table = _FakeTable([])
        page = _FakePage(table)
        result = _run_verify(_intent(False, "existence"), page, table)

        assert result["status"] == "passed", f"result={result}"
        # via lives in the row_filter_match detail (verified.*), not the
        # top-level wrapper (whose via is always "universal_verify_engine").
        verified = result.get("verified") or {}
        assert verified.get("via") == "negative_expectation_zero_rows", f"result={result}"

    def test_positive_cross_step_link_tolerates_partial_match(self):
        """P27 POSITIVE-path production condition: 'verify row containing X
        appears' (trigger keyword) → backend CrossStepAutoLink injects
        assertion.expected_values → exists semantics: 1 matching row among
        other rows PASSES (S5i tolerance at the mismatch gate:
        ``not (_cross_step_values and _matched_rows)``).
        """
        table = _FakeTable([
            _FakeRow(f"Quote {TOKEN} · Pending"),
            _FakeRow("Quote ADJ-002 · Active"),
        ])
        page = _FakePage(table)
        result = _run_verify(
            _intent(True, "existence", expected_values=[TOKEN]), page, table)

        assert result["status"] == "passed", f"result={result}"
        verified = result.get("verified") or {}
        assert verified.get("negated") in (None, False), f"result={result}"
        assert verified.get("matched_count") == 1, f"result={result}"
        assert "cross-step" in str(verified.get("verified", "")), f"result={result}"

    def test_positive_strict_all_rows_match_without_cross_step(self):
        """S5i design guard (NOT a bug): positive row_filter_match with a
        SINGLE token, no container_anchor and NO cross_step_values means
        all-rows-must-match (filtered-results semantics, e.g. 'table filters
        to show only Active entries') — a partial match FAILS with
        FILTER_MISMATCH. Exists semantics requires the cross_step link (see
        test_positive_cross_step_link_tolerates_partial_match)."""
        table = _FakeTable([
            _FakeRow(f"Quote {TOKEN} · Pending"),
            _FakeRow("Quote ADJ-002 · Active"),
        ])
        page = _FakePage(table)
        result = _run_verify(_intent(True, "existence"), page, table)

        assert result["status"] == "failed", f"result={result}"
        assert result.get("_root_cause") == "FILTER_MISMATCH", f"result={result}"
        assert result.get("matched_count") == 1, f"result={result}"


class TestTemplateStructure:
    """Static guards: the fix must stay in place inside the template."""

    @pytest.fixture()
    def tpl(self) -> str:
        return (_REPO_ROOT / "src/mcp_server/verify_engine/templates/"
                "verify_runtime.py.tpl").read_text(encoding="utf-8")

    def test_negative_path_sets_table_element(self, tpl: str):
        """The negative-satisfied fall-through must set _verified_el = _table
        (P-Fix-NegativeRowFilterPass) — otherwise the end-of-runtime
        _element_required guard reports ELEMENT_NOT_FOUND."""
        neg_pos = tpl.find("if _neg_sem:")
        assert neg_pos > 0, "_neg_sem block not found"
        fix_pos = tpl.find("_verified_el = _table", neg_pos)
        assert fix_pos > 0, (
            "P-Fix-NegativeRowFilterPass: negative-satisfied path must set "
            "_verified_el = _table before falling through to the success tail"
        )
        fix_marker = tpl.rfind("P-Fix-NegativeRowFilterPass", neg_pos, fix_pos)
        assert fix_marker > 0, "fix must be annotated with its marker comment"

    def test_fix_precedes_filter_mismatch_block(self, tpl: str):
        """The fix must run BEFORE the mismatch-failure block so a negative
        pass is never misjudged by the positive filter-mismatch logic."""
        neg_pos = tpl.find("if _neg_sem:")
        fix_pos = tpl.find("_verified_el = _table", neg_pos)
        mm_pos = tpl.find("if _mismatched_rows and not _neg_sem", neg_pos)
        assert 0 < fix_pos < mm_pos, "fix must precede the mismatch block"

    def test_zero_rows_early_return_still_present(self, tpl: str):
        """negative_expectation_zero_rows early return (empty table) must stay."""
        assert "negative_expectation_zero_rows" in tpl, (
            "negative_expectation_zero_rows early return must remain"
        )

    def test_violation_return_still_present(self, tpl: str):
        """The negative-violation FILTER_MISMATCH return must stay — the fix
        must not turn leftover-data detection into a pass."""
        assert "Negative assertion violated" in tpl
