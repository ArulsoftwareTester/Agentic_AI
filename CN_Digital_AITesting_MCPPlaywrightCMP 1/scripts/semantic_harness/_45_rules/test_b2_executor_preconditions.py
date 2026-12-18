"""Unit tests for B2 executor preconditions consumption (Task 1.2 / spec §2.3).

String-assertion tests verifying ``page_template.py.tpl`` consumes
``navigation.preconditions`` *before* the ``resolved_url`` fast-path. The
``.tpl`` is a template (not importable Python due to ``__INTENT_JSON__``
placeholders), so we read its source text and assert the required code
fragments are present.

Covers spec §2.3 deliverables:
  1. ``_wait_precondition`` helper is defined (polling contract).
  2. ``_navigate_menu`` contains a B2-Preconditions branch reading
     ``target.get("navigation_preconditions")`` and calling
     ``_wait_precondition`` BEFORE ``_early_resolved_url`` (so bounce-back
     is prevented systemically, not patched with a blind ``sleep(1.0)``).
  3. Timeout returns ``False`` (not raise / not hang).
  4. Backward compat: when preconditions absent the branch is skipped and
     the resolved_url fast-path runs unchanged (spec §2.4, zero regression).

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._45_rules.test_b2_executor_preconditions -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# parents: [_45_rules, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP (repo root with src/)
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
    """Read the page_template.py.tpl source text (template is not importable)."""
    return _PAGE_TEMPLATE_TPL.read_text(encoding="utf-8")


class TestB2ExecutorPreconditions(unittest.TestCase):
    """Spec §2.3 — executor consumes navigation.preconditions before goto.

    All assertions are string-based against the ``.tpl`` source text.
    """

    def setUp(self):
        self.src = _read_tpl_source()

    def test_template_file_exists(self):
        self.assertTrue(_PAGE_TEMPLATE_TPL.exists(), f"{_PAGE_TEMPLATE_TPL} missing")

    def test_wait_precondition_function_defined(self):
        """Spec §2.3 — ``_wait_precondition`` helper must be defined."""
        self.assertIn("async def _wait_precondition(", self.src)

    def test_wait_precondition_defined_before_navigate_menu(self):
        """Helper must precede ``_navigate_menu`` so it is resolvable at call site."""
        wp_idx = self.src.find("async def _wait_precondition(")
        nav_idx = self.src.find("async def _navigate_menu(")
        self.assertGreater(wp_idx, -1, "_wait_precondition not found")
        self.assertGreater(nav_idx, -1, "_navigate_menu not found")
        self.assertLess(
            wp_idx, nav_idx,
            "_wait_precondition must be defined before _navigate_menu",
        )

    def test_wait_precondition_polling_contract(self):
        """Polling contract elements: deadline, detect, locator.count, sleep."""
        self.assertIn("import time as _t", self.src)
        self.assertIn("_deadline", self.src)
        self.assertIn("_detect", self.src)
        self.assertIn("page.locator(_detect).count()", self.src)
        self.assertIn("await _asyncio.sleep(0.5)", self.src)

    def test_wait_precondition_timeout_returns_false(self):
        """On timeout the helper must return False (not raise / not hang)."""
        wp_idx = self.src.find("async def _wait_precondition(")
        nav_idx = self.src.find("async def _navigate_menu(")
        self.assertGreater(wp_idx, -1, "_wait_precondition not found")
        self.assertGreater(nav_idx, -1, "_navigate_menu not found")
        body = self.src[wp_idx:nav_idx]
        self.assertIn(
            "return False", body,
            "_wait_precondition must return False on timeout",
        )

    def test_preconditions_branch_reads_navigation_preconditions_key(self):
        """B2 branch must read ``target['navigation_preconditions']``."""
        self.assertIn('target.get("navigation_preconditions")', self.src)

    def test_preconditions_branch_calls_wait_precondition(self):
        """Branch must call ``_wait_precondition`` per spec §2.3."""
        self.assertIn("await _wait_precondition(", self.src)

    def test_preconditions_branch_precedes_resolved_url_fast_path(self):
        """Spec §2.3 — preconditions await BEFORE ``_early_resolved_url`` goto.

        Ordering is load-bearing: awaiting preconditions before goto is the
        systemic fix for U2 bounce-back (the blind ``sleep(1.0)`` was only a
        point patch).
        """
        b2_idx = self.src.find('target.get("navigation_preconditions")')
        resolved_idx = self.src.find(
            '_early_resolved_url = target.get("resolved_url")'
        )
        self.assertGreater(b2_idx, -1, "B2 preconditions branch not found")
        self.assertGreater(resolved_idx, -1, "resolved_url fast-path not found")
        self.assertLess(
            b2_idx, resolved_idx,
            "preconditions must precede resolved_url fast-path to prevent bounce-back",
        )

    def test_preconditions_unmet_returns_false_tuple(self):
        """Unmet precondition must abort the fast-path with (False, error)."""
        self.assertIn('return False, f"precondition ', self.src)
        self.assertIn("bounce-back risk, aborting fast-path", self.src)

    def test_preconditions_all_met_logs_proceeding(self):
        """When all preconditions met, log a proceeding message (then goto)."""
        self.assertIn("preconditions met, proceeding", self.src)

    def test_preconditions_guard_skips_when_absent(self):
        """When navigation_preconditions is absent, branch skipped (zero regression)."""
        self.assertIn("if _preconditions:", self.src)

    def test_resolved_url_fast_path_preserved(self):
        """Backward compat (spec §2.4): original resolved_url fast-path unchanged."""
        self.assertIn(
            '_early_resolved_url = target.get("resolved_url")', self.src
        )
        self.assertIn("Fast-path: using resolved_url", self.src)

    def test_wait_precondition_normalizes_pydantic_models(self):
        """Spec §2.3 — _wait_precondition must normalize pydantic models to
        dict so .get() works uniformly. Verifies the normalization code is
        present in the template (type-归一 fix for NavigationPrecondition)."""
        wp_idx = self.src.find("async def _wait_precondition(")
        nav_idx = self.src.find("async def _navigate_menu(")
        self.assertGreater(wp_idx, -1, "_wait_precondition not found")
        self.assertGreater(nav_idx, -1, "_navigate_menu not found")
        body = self.src[wp_idx:nav_idx]
        self.assertIn(
            "model_dump", body,
            "_wait_precondition must normalize pydantic models via model_dump()",
        )
        # The normalization must come BEFORE the _detect read so detect is
        # extracted from the normalized dict, not lost when pc is a pydantic obj.
        norm_idx = body.find('hasattr(pc, "model_dump")')
        detect_idx = body.find('_detect = pc.get("detect"')
        self.assertGreater(norm_idx, -1, "normalization guard not found")
        self.assertGreater(detect_idx, -1, "_detect read not found")
        self.assertLess(
            norm_idx, detect_idx,
            "pydantic normalization must precede the _detect read",
        )


# ════════════════════════════════════════════════════════════════════════
# Behavioral test: pydantic-like pc object handled by _wait_precondition
# (exec'd from the .tpl so we exercise the actual shipping code)
# ════════════════════════════════════════════════════════════════════════


def _extract_top_level_async_func_source(tpl_text: str, func_name: str) -> str:
    """Extract a top-level ``async def <func_name>`` source slice from the .tpl.

    The .tpl as a whole is NOT valid Python (it contains ``__INTENT_JSON__``
    placeholders), but individual function bodies are. We locate the
    ``async def <func_name>(`` line and read forward until the next non-blank
    line that starts at column 0 (which marks the start of the next top-level
    statement). Mirrors the helper in test_b2_navigation_preconditions_executor.
    """
    marker = f"async def {func_name}("
    lines = tpl_text.splitlines(keepends=True)
    start_idx = None
    for i, line in enumerate(lines):
        if line.startswith(marker):
            start_idx = i
            break
    if start_idx is None:
        raise AssertionError(f"async def {func_name}( not found in template")
    end_idx = start_idx + 1
    while end_idx < len(lines):
        line = lines[end_idx]
        if line.strip() == "":
            end_idx += 1
            continue
        if line[0] in (" ", "\t"):
            end_idx += 1
            continue
        break
    return "".join(lines[start_idx:end_idx])


class _PydanticLikePrecondition:
    """Stand-in for a pydantic NavigationPrecondition model.

    Has a ``model_dump()`` method (pydantic v2 convention) returning the
    precondition as a plain dict. Used to verify ``_wait_precondition``
    normalizes pydantic objects before calling ``.get('detect')``.
    """

    def __init__(self, **fields):
        self._fields = dict(fields)

    def model_dump(self):
        return dict(self._fields)


class _MockLocator:
    """Mock Playwright locator whose .count() always reports a hit."""

    def __init__(self):
        self.call_count = 0

    async def count(self):
        self.call_count += 1
        return 1  # non-zero → ready


class _MockPage:
    """Mock Playwright Page recording the selector passed to locator()."""

    def __init__(self):
        self.locator_calls = []

    def locator(self, selector):  # noqa: D401 (Playwright API parity)
        self.locator_calls.append(selector)
        return _MockLocator()


class _MockAsyncio:
    """Mock asyncio with a no-op async sleep that records calls."""

    def __init__(self):
        self.sleep_calls = []

    async def sleep(self, seconds):
        self.sleep_calls.append(seconds)


class TestWaitPreconditionPydanticNormalization(unittest.TestCase):
    """Spec §2.3 — _wait_precondition must read ``detect`` correctly even when
    ``pc`` is a pydantic-like object (with ``model_dump``) instead of a dict.

    Without the type-归一 fix, a pydantic ``NavigationPrecondition`` would
    bypass the ``isinstance(pc, dict)`` check, leaving ``_detect`` empty and
    silently disabling the DOM probe. This test exec's the actual
    ``_wait_precondition`` source from the shipping .tpl to prove the
    normalization works end-to-end.
    """

    def setUp(self):
        import ast
        import logging as _logging
        self._ast = ast
        self._logging = _logging
        self.src = _read_tpl_source()

    def _exec_wait_precondition(self, page, mock_asyncio):
        """Extract _wait_precondition from the .tpl and exec it in a ns."""
        func_src = _extract_top_level_async_func_source(self.src, "_wait_precondition")
        self._ast.parse(func_src)  # proves the slice is well-formed Python
        ns = {
            "page": page,
            "_asyncio": mock_asyncio,
            "logger": self._logging.getLogger("test_b2"),
        }
        exec(func_src, ns)  # noqa: S102 (exec of trusted, locally-extracted src)
        return ns["_wait_precondition"]

    def test_pydantic_pc_detect_is_read(self):
        """A pydantic-like pc with ``detect='.x'`` must probe that selector.

        If normalization were missing, ``_detect`` would be empty (isinstance
        check fails for non-dict) and ``page.locator`` would never be called
        — the test fails by asserting locator_calls is non-empty.
        """
        import asyncio
        from unittest.mock import patch
        page = _MockPage()
        mock_asyncio = _MockAsyncio()
        wp = self._exec_wait_precondition(page, mock_asyncio)
        pc = _PydanticLikePrecondition(
            type="project_context_ready",
            detect=".project-selector .active",
            timeout_ms=5000,
        )
        # Fix time so the deadline (1005.0) is never reached — first probe
        # returns count=1 → True immediately.
        with patch("time.time", return_value=1000.0):
            result = asyncio.get_event_loop().run_until_complete(wp(pc))
        self.assertTrue(result, "_wait_precondition should return True when detect hits")
        self.assertEqual(
            page.locator_calls, [".project-selector .active"],
            "pydantic pc's detect selector must be probed after normalization",
        )

    def test_pydantic_pc_without_detect_returns_true(self):
        """A pydantic-like pc with no ``detect`` conservatively returns True
        (resolved_url fast-path will still verify the URL post-goto)."""
        import asyncio
        from unittest.mock import patch
        page = _MockPage()
        mock_asyncio = _MockAsyncio()
        wp = self._exec_wait_precondition(page, mock_asyncio)
        pc = _PydanticLikePrecondition(type="project_context_ready", timeout_ms=5000)
        with patch("time.time", return_value=1000.0):
            result = asyncio.get_event_loop().run_until_complete(wp(pc))
        self.assertTrue(result, "no-detect pc should conservatively return True")
        self.assertEqual(page.locator_calls, [], "no detect → no probe")


if __name__ == "__main__":
    unittest.main(verbosity=2)
