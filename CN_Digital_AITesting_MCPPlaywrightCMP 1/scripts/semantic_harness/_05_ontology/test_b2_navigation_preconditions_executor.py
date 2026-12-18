"""Unit tests for B2 navigation.preconditions executor consumption (Task 1.2).

Verifies the executor-side deliverables per spec §2.3 (ontology-combat-map-
breakpoint-closure / B2 — Navigation Preconditions):

  1. ``page_template.py.tpl`` defines a ``_wait_precondition`` helper with the
     polling contract from spec §2.3 (detect > 0 → True; timeout → False;
     no detect → conservative True).
  2. ``_navigate_menu`` contains a B2-Preconditions branch that reads
     ``target.get("navigation_preconditions")`` and calls ``_wait_precondition``
     BEFORE the existing ``resolved_url`` fast-path (so bounce-back is
     prevented systemically, not just patched with ``sleep(1.0)``).
  3. Backward compatibility: when ``navigation_preconditions`` is absent the
     branch is skipped (``_preconditions`` is ``None``) and the resolved_url
     fast-path runs unchanged — zero regression per spec §2.4.
  4. ``_wait_precondition`` runtime behaviour (polling, timeout, fallback) is
     exercised directly by extracting the function source from the .tpl and
     exec'ing it in a controlled namespace with mocked ``page`` / ``_asyncio``
     / ``time`` (the template cannot be imported directly because of
     ``__INTENT_JSON__`` placeholders).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_b2_navigation_preconditions_executor.py -v
"""
from __future__ import annotations

import ast
import asyncio
import logging
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


# ── Template path ────────────────────────────────────────────────────────

# Path layout for THIS file:
#   parents[0]=_05_ontology, parents[1]=semantic_harness, parents[2]=scripts,
#   parents[3]=CN_Digital_AITesting_MCPPlaywrightCMP (contains src/)
_REPO_ROOT = Path(__file__).resolve().parents[3]
_PAGE_TEMPLATE_TPL = (
    _REPO_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "testing_coworker"
    / "templates"
    / "page_template.py.tpl"
)


def _read_tpl_source() -> str:
    """Read the page_template.py.tpl source text."""
    return _PAGE_TEMPLATE_TPL.read_text(encoding="utf-8")


def _extract_top_level_async_func_source(tpl_text: str, func_name: str) -> str:
    """Extract a top-level ``async def <func_name>`` source slice from the .tpl.

    The .tpl file as a whole is NOT valid Python (it contains
    ``__INTENT_JSON__`` placeholders), but individual function bodies are. We
    locate the ``async def <func_name>(`` line and read forward until the next
    non-blank line that starts at column 0 (which marks the start of the next
    top-level statement).
    """
    marker = f"async def {func_name}("
    lines = tpl_text.splitlines(keepends=True)
    start_idx = None
    for i, line in enumerate(lines):
        if line.startswith(marker):
            start_idx = i
            break
    if start_idx is None:
        raise AssertionError(
            f"async def {func_name}( not found in {_PAGE_TEMPLATE_TPL}"
        )
    # Walk forward collecting function-body lines (blank or indented).
    end_idx = start_idx + 1
    while end_idx < len(lines):
        line = lines[end_idx]
        if line.strip() == "":
            end_idx += 1
            continue
        if line[0] in (" ", "\t"):
            end_idx += 1
            continue
        # Non-blank, non-indented → end of function body.
        break
    return "".join(lines[start_idx:end_idx])


# ── Mock helpers for exec'd _wait_precondition ──────────────────────────


class _MockLocator:
    """Mock Playwright locator whose .count() returns scripted values."""

    def __init__(self, counts, exc=None):
        # counts: list of ints to return on successive .count() calls.
        self._counts = list(counts)
        self._exc = exc
        self.call_count = 0

    async def count(self):
        self.call_count += 1
        if self._exc is not None:
            raise self._exc
        if self.call_count - 1 < len(self._counts):
            return self._counts[self.call_count - 1]
        return 0  # default after scripted values exhausted


class _MockPage:
    """Mock Playwright Page recording locator() calls."""

    def __init__(self, counts=None, exc=None):
        # counts: list returned by .count() on the locator for each call.
        self._counts = counts if counts is not None else [0]
        self._exc = exc
        self.locator_calls = []

    def locator(self, selector):  # noqa: D401 (Playwright API parity)
        self.locator_calls.append(selector)
        # Cache the locator so call_count persists across iterations
        # (Playwright returns the same Locator object for the same selector).
        if not hasattr(self, "_cached_locator"):
            self._cached_locator = _MockLocator(self._counts, exc=self._exc)
        return self._cached_locator


class _MockAsyncio:
    """Mock asyncio with a no-op async sleep that records calls."""

    def __init__(self):
        self.sleep_calls = []

    async def sleep(self, seconds):
        self.sleep_calls.append(seconds)


class _TimeController:
    """Controller for time.time() returning scripted values.

    Each call to .time() returns the next value in ``values``; if exhausted,
    keeps returning the last value (so the deadline can be exceeded)."""

    def __init__(self, values):
        self._values = list(values)
        self._idx = 0

    def time(self):
        if self._idx < len(self._values):
            v = self._values[self._idx]
            self._idx += 1
            return v
        return self._values[-1] if self._values else 0


def _exec_wait_precondition(page, mock_asyncio):
    """Extract _wait_precondition from the .tpl and exec it in a controlled ns.

    Returns the callable ``_wait_precondition`` bound to the given mocked
    ``page`` and ``_asyncio`` globals. ``time.time`` is patchable per-test via
    ``unittest.mock.patch``.
    """
    src = _read_tpl_source()
    func_src = _extract_top_level_async_func_source(src, "_wait_precondition")
    # Sanity: the extracted source parses as valid Python.
    ast.parse(func_src)
    ns = {
        "page": page,
        "_asyncio": mock_asyncio,
        "logger": logging.getLogger("test_b2"),
    }
    exec(func_src, ns)  # noqa: S102 (exec of trusted, locally-extracted src)
    return ns["_wait_precondition"]


# ════════════════════════════════════════════════════════════════════════
# Part A — Static source checks (template shape, no exec)
# ════════════════════════════════════════════════════════════════════════


class TestTemplateDefinesWaitPrecondition(unittest.TestCase):
    """Spec §2.3 — page_template.py.tpl must define ``_wait_precondition``."""

    def test_template_file_exists(self):
        self.assertTrue(_PAGE_TEMPLATE_TPL.exists(), f"{_PAGE_TEMPLATE_TPL} missing")

    def test_template_defines_wait_precondition(self):
        src = _read_tpl_source()
        self.assertIn("async def _wait_precondition(", src)

    def test_wait_precondition_extractable_and_parseable(self):
        """The extracted function source is valid Python (parses via ast)."""
        src = _read_tpl_source()
        func_src = _extract_top_level_async_func_source(src, "_wait_precondition")
        # Must contain the contract elements from spec §2.3.
        self.assertIn("import time as _t", func_src)
        self.assertIn("_deadline", func_src)
        self.assertIn("_detect", func_src)
        self.assertIn("page.locator(_detect).count()", func_src)
        self.assertIn("await _asyncio.sleep(0.5)", func_src)
        # ast.parse must succeed (proves the slice is well-formed Python).
        ast.parse(func_src)

    def test_wait_precondition_default_timeout_5000(self):
        src = _read_tpl_source()
        func_src = _extract_top_level_async_func_source(src, "_wait_precondition")
        # Default signature must keep timeout_ms=5000 per spec §2.3.
        self.assertIn("async def _wait_precondition(pc, timeout_ms=5000):", func_src)


class TestNavigateMenuB2Branch(unittest.TestCase):
    """Spec §2.3 — _navigate_menu must contain the B2-Preconditions branch."""

    def setUp(self):
        self.src = _read_tpl_source()

    def test_branch_reads_navigation_preconditions_key(self):
        # Spec §2.3 uses the ``navigation_preconditions`` key name on target.
        self.assertIn('target.get("navigation_preconditions")', self.src)

    def test_branch_calls_wait_precondition(self):
        self.assertIn("await _wait_precondition(", self.src)

    def test_branch_returns_failure_tuple_on_unmet(self):
        # Spec §2.3: return False, f"precondition {_pc.get('type')} not met"
        self.assertIn('return False, f"precondition ', self.src)

    def test_branch_logs_warning_on_unmet(self):
        self.assertIn("[NavMenu] precondition", self.src)
        self.assertIn("bounce-back risk, aborting fast-path", self.src)

    def test_branch_logs_success_message(self):
        self.assertIn("preconditions met, proceeding", self.src)

    def test_b2_branch_precedes_resolved_url_fast_path(self):
        """Spec §2.3 — the B2 branch must come BEFORE the resolved_url fast-path
        so preconditions are awaited before page.goto."""
        b2_idx = self.src.find('target.get("navigation_preconditions")')
        resolved_idx = self.src.find(
            "_early_resolved_url = target.get(\"resolved_url\")"
        )
        self.assertGreater(b2_idx, -1, "B2 branch not found")
        self.assertGreater(resolved_idx, -1, "resolved_url fast-path not found")
        self.assertLess(
            b2_idx,
            resolved_idx,
            "B2-Preconditions branch must precede the resolved_url fast-path",
        )

    def test_b2_branch_guard_skips_when_preconditions_absent(self):
        """Spec §2.4 — when target has no navigation_preconditions,
        _preconditions is None and the branch is skipped (zero regression)."""
        # The branch is guarded by ``if _preconditions:`` so a None value
        # (target.get returns None for missing key) skips the entire block.
        self.assertIn("if _preconditions:", self.src)

    def test_resolved_url_fast_path_preserved(self):
        """Backward compat: the original resolved_url fast-path still exists."""
        self.assertIn("_early_resolved_url = target.get(\"resolved_url\")", self.src)
        self.assertIn("Fast-path: using resolved_url", self.src)


# ════════════════════════════════════════════════════════════════════════
# Part B — _wait_precondition runtime behaviour (exec'd function under mock)
# ════════════════════════════════════════════════════════════════════════


class TestWaitPreconditionRuntime(unittest.TestCase):
    """Spec §2.3 — _wait_precondition polling contract (exec'd from .tpl)."""

    def _run(self, coro):
        return asyncio.run(coro)

    def test_detect_ready_returns_true_immediately(self):
        """When page.locator(detect).count() > 0 on first probe, return True."""
        page = _MockPage(counts=[1])
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        with patch("time.time", return_value=1000.0):
            result = self._run(wp({"detect": ".project-selector .active"}))
        self.assertTrue(result)
        self.assertEqual(page.locator_calls, [".project-selector .active"])
        # Should not have slept since we returned on first probe.
        self.assertEqual(mock_asyncio.sleep_calls, [])

    def test_detect_returns_true_after_retry(self):
        """When count() returns 0 then > 0, retry once and return True."""
        page = _MockPage(counts=[0, 1])
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        # Use _TimeController (monotonically increasing) so the deadline
        # (1005.0) is never reached — the 2nd probe returns 1 → True.
        # CRITICAL: Cannot use return_value=1000.0 (fixed) because Python
        # 3.13 asyncio event loop calls time.time() internally; a fixed value
        # causes select() timeout=0 → busy loop → hang.
        with patch("time.time", side_effect=_TimeController([
            1000.0,  # deadline = 1005.0
            1000.0,  # first probe: count=0 → sleep
            1000.5,  # second probe: count=1 → return True
        ]).time):
            result = self._run(wp({"detect": ".x"}))
        self.assertTrue(result)
        self.assertEqual(mock_asyncio.sleep_calls, [0.5])

    def test_detect_timeout_returns_false(self):
        """When count() is always 0 and deadline elapses, return False."""
        page = _MockPage(counts=[0, 0, 0, 0, 0])
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        # Simulate time advancing past the 5000ms deadline across iterations.
        # deadline = t0 + 5.0; first probe at t0=1000, then 1000.5, 1001.0 ...
        # The loop continues while time < deadline.
        with patch(
            "time.time",
            side_effect=_TimeController([
                1000.0,   # deadline computed: 1005.0
                1000.0,   # first probe: 1000 < 1005 → check (count=0) → sleep
                1001.0,   # 1001 < 1005 → check (count=0) → sleep
                1002.0,   # 1002 < 1005 → check (count=0) → sleep
                1006.0,   # 1006 >= 1005 → exit loop → return False
            ]).time,
        ):
            result = self._run(wp({"detect": ".x"}, timeout_ms=5000))
        self.assertFalse(result)
        # Should have probed 3 times before the deadline elapsed.
        self.assertGreaterEqual(mock_asyncio.sleep_calls.__len__(), 1)

    def test_no_detect_returns_true_immediately(self):
        """Spec §2.3 — when ``detect`` is empty, conservatively return True
        (resolved_url fast-path will still verify the URL post-goto)."""
        page = _MockPage(counts=[])
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        with patch("time.time", return_value=1000.0):
            result = self._run(wp({"type": "project_context_ready"}))
        self.assertTrue(result)
        # Should NOT have called page.locator (no detect expression).
        self.assertEqual(page.locator_calls, [])
        self.assertEqual(mock_asyncio.sleep_calls, [])

    def test_detect_missing_key_treated_as_empty(self):
        """A precondition dict without 'detect' key is treated as no-detect."""
        page = _MockPage(counts=[])
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        with patch("time.time", return_value=1000.0):
            result = self._run(wp({"type": "prior_modal_closed", "wait_for": "modal gone"}))
        self.assertTrue(result)
        self.assertEqual(page.locator_calls, [])

    def test_locator_raises_swallowed_and_times_out(self):
        """When page.locator raises, the exception is swallowed and polling
        continues until the deadline, then returns False."""
        page = _MockPage(counts=[], exc=RuntimeError("frame detached"))
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        with patch(
            "time.time",
            side_effect=_TimeController([
                1000.0,   # deadline: 1001.0
                1000.0,   # probe → raises → swallowed → sleep
                1000.5,   # 1000.5 < 1001 → probe → raises → swallowed → sleep
                1002.0,   # 1002 >= 1001 → exit → return False
            ]).time,
        ):
            result = self._run(wp({"detect": ".x"}, timeout_ms=1000))
        self.assertFalse(result)

    def test_non_dict_pc_treated_as_no_detect(self):
        """Defensive: a non-dict pc (e.g. None or a string) is coerced to
        empty detect and conservatively returns True (no crash)."""
        page = _MockPage(counts=[])
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        with patch("time.time", return_value=1000.0):
            result = self._run(wp(None))
        self.assertTrue(result)
        self.assertEqual(page.locator_calls, [])

    def test_custom_timeout_ms_respected(self):
        """A non-default timeout_ms is honoured (smaller timeout → faster fail)."""
        page = _MockPage(counts=[0, 0, 0, 0, 0, 0])
        mock_asyncio = _MockAsyncio()
        wp = _exec_wait_precondition(page, mock_asyncio)
        # deadline = 1000 + 100/1000 = 1000.1
        with patch(
            "time.time",
            side_effect=_TimeController([
                1000.0,   # deadline: 1000.1
                1000.0,   # probe count=0 → sleep
                1000.5,   # 1000.5 >= 1000.1 → exit → return False
            ]).time,
        ):
            result = self._run(wp({"detect": ".x"}, timeout_ms=100))
        self.assertFalse(result)


# ════════════════════════════════════════════════════════════════════════
# Part C — B2 branch logic simulation (mirrors _navigate_menu's branch)
# ════════════════════════════════════════════════════════════════════════


class TestB2BranchLogic(unittest.TestCase):
    """Spec §2.3 / §2.4 — simulate the B2 branch in _navigate_menu.

    We can't render the template (it needs __INTENT_JSON__ placeholders), so
    we mirror the branch's control flow with the exec'd ``_wait_precondition``
    to prove the branch behaviour end-to-end:
      - all preconditions met → branch completes, would proceed to resolved_url
      - any precondition fails → returns (False, "precondition <type> not met")
      - no preconditions → branch skipped (backward compat)
    """

    def _run(self, coro):
        return asyncio.run(coro)

    def _b2_branch(self, target, page, mock_asyncio):
        """Mirror of the B2-Preconditions branch from page_template.py.tpl."""
        wp = _exec_wait_precondition(page, mock_asyncio)
        _preconditions = target.get("navigation_preconditions") if isinstance(target, dict) else None
        if _preconditions:
            for _pc in _preconditions:
                _ok = self._run(wp(_pc, timeout_ms=_pc.get("timeout_ms", 5000) if isinstance(_pc, dict) else 5000))
                if not _ok:
                    _type = _pc.get("type") if isinstance(_pc, dict) else "unknown"
                    return False, f"precondition {_type} not met"
            # All preconditions met — would proceed to resolved_url fast-path.
            return True, None
        # No preconditions — branch skipped, proceed to resolved_url fallback.
        return "SKIP_TO_RESOLVED_URL", None

    def test_all_preconditions_met_proceeds(self):
        """When all preconditions return True, B2 branch completes and the
        caller would proceed to the resolved_url fast-path."""
        page = _MockPage(counts=[1, 1])
        mock_asyncio = _MockAsyncio()
        target = {
            "navigation_preconditions": [
                {"type": "project_context_ready", "detect": ".project-selector .active"},
                {"type": "prior_modal_closed", "detect": ".modal-closed"},
            ]
        }
        with patch("time.time", return_value=1000.0):
            ok, err = self._b2_branch(target, page, mock_asyncio)
        self.assertTrue(ok)
        self.assertIsNone(err)
        # Both detect selectors were probed.
        self.assertEqual(
            page.locator_calls,
            [".project-selector .active", ".modal-closed"],
        )

    def test_first_precondition_fails_aborts(self):
        """When the first precondition fails, the B2 branch aborts with
        (False, 'precondition <type> not met') and does NOT proceed to goto."""
        page = _MockPage(counts=[0, 0, 0])  # always 0
        mock_asyncio = _MockAsyncio()
        target = {
            "navigation_preconditions": [
                {"type": "project_context_ready", "detect": ".x"},
                {"type": "prior_modal_closed", "detect": ".y"},
            ]
        }
        # Time advances past the 5000ms deadline (1005.0). _TimeController
        # returns the last value (1006.0) when exhausted, so asyncio internals
        # calling time.time() won't raise StopIteration.
        tc = _TimeController([1000.0, 1000.0, 1001.0, 1002.0, 1006.0])
        with patch("time.time", side_effect=tc.time):
            ok, err = self._b2_branch(target, page, mock_asyncio)
        self.assertFalse(ok)
        self.assertIn("precondition project_context_ready not met", err)
        # Second precondition's detect should NOT have been probed (abort early).
        self.assertNotIn(".y", page.locator_calls)

    def test_second_precondition_fails_aborts(self):
        """When the first precondition passes but the second fails, the B2
        branch aborts with the second precondition's type in the error."""
        page = _MockPage(counts=[1, 0, 0, 0])  # first passes, second always 0
        mock_asyncio = _MockAsyncio()
        target = {
            "navigation_preconditions": [
                {"type": "project_context_ready", "detect": ".x"},
                {"type": "prior_modal_closed", "detect": ".y"},
            ]
        }
        # P1 (.x) deadline = 1005.0; P2 (.y) deadline = 1005.0.
        # _TimeController returns last value (1006.0) when exhausted → no
        # StopIteration; 1006.0 >= 1005.0 → P2 times out → returns False.
        tc = _TimeController([1000.0, 1000.0, 1000.0, 1000.0, 1001.0, 1006.0])
        with patch("time.time", side_effect=tc.time):
            ok, err = self._b2_branch(target, page, mock_asyncio)
        self.assertFalse(ok)
        self.assertIn("precondition prior_modal_closed not met", err)

    def test_no_preconditions_skips_branch_backward_compat(self):
        """Spec §2.4 — when target has no navigation_preconditions field,
        the branch is skipped and the caller falls through to the
        resolved_url fast-path unchanged (zero regression)."""
        page = _MockPage(counts=[])
        mock_asyncio = _MockAsyncio()
        target = {"resolved_url": "/account"}  # no navigation_preconditions
        with patch("time.time", return_value=1000.0):
            ok, err = self._b2_branch(target, page, mock_asyncio)
        # Sentinel returned by the simulation indicating branch was skipped.
        self.assertEqual(ok, "SKIP_TO_RESOLVED_URL")
        self.assertIsNone(err)
        # No locator probes happened — branch skipped entirely.
        self.assertEqual(page.locator_calls, [])

    def test_empty_preconditions_list_skips_branch(self):
        """An empty preconditions list is falsy → branch skipped (backward compat)."""
        page = _MockPage(counts=[])
        mock_asyncio = _MockAsyncio()
        target = {"navigation_preconditions": []}
        with patch("time.time", return_value=1000.0):
            ok, err = self._b2_branch(target, page, mock_asyncio)
        # Empty list is falsy → ``if _preconditions:`` is False → skip.
        self.assertEqual(ok, "SKIP_TO_RESOLVED_URL")
        self.assertEqual(page.locator_calls, [])

    def test_target_not_dict_skips_branch(self):
        """When target is not a dict (legacy/corrupt), _preconditions is None
        and the branch is skipped."""
        page = _MockPage(counts=[])
        mock_asyncio = _MockAsyncio()
        with patch("time.time", return_value=1000.0):
            ok, err = self._b2_branch("not_a_dict", page, mock_asyncio)
        self.assertEqual(ok, "SKIP_TO_RESOLVED_URL")
        self.assertEqual(page.locator_calls, [])


if __name__ == "__main__":
    unittest.main()
