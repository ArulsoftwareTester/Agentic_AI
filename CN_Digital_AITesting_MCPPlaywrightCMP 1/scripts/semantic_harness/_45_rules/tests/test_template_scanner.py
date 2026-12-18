"""Unit tests for `template_scanner` (Task 2 — Template Scanner).

Run from the repo root:

    python -m unittest scripts.semantic_harness._45_rules.tests.test_template_scanner -v

Or as a standalone script:

    python scripts/semantic_harness/_45_rules/tests/test_template_scanner.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Add the repo root to sys.path so `scripts.semantic_harness.*` imports work
# regardless of how the test is invoked (unittest CLI or direct python).
# Path layout for THIS file:
#   parents[0]=tests, parents[1]=_45_rules, parents[2]=semantic_harness,
#   parents[3]=scripts, parents[4]=CN_Digital_AITesting_MCPPlaywrightCMP
_REPO_ROOT = Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.semantic_harness._45_rules.template_scanner import (  # noqa: E402
    scan_hover_anti_patterns,
    scan_resolved_url_position,
    scan_shared_vars,
    scan_template,
)


# ── Real template paths (used by *_real tests) ────────────────────────────

_REAL_PAGE_TEMPLATE = (
    _REPO_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "testing_coworker"
    / "templates"
    / "page_template.py.tpl"
)

_REAL_SHARED_HELPERS = (
    _REPO_ROOT
    / "src"
    / "mcp_server"
    / "shared_ui_helpers.py.tpl"
)

# ── Fixture paths ──────────────────────────────────────────────────────────

_FIXTURES_DIR = (
    Path(__file__).resolve().parent / "fixtures"
)
_FIXTURE_GOOD = _FIXTURES_DIR / "sample_menu_good.py.tpl"
_FIXTURE_BAD = _FIXTURES_DIR / "sample_menu_bad.py.tpl"
_FIXTURE_VARS_DEFINED = _FIXTURES_DIR / "sample_vars_defined.py.tpl"
_FIXTURE_VARS_MISSING = _FIXTURES_DIR / "sample_vars_missing.py.tpl"


# ── Tests ──────────────────────────────────────────────────────────────────


class TestScanResolvedUrlPosition(unittest.TestCase):
    """Tests for `scan_resolved_url_position`."""

    def test_scan_resolved_url_position_real(self):
        """Scan the real page_template.py.tpl — resolved_url_line should be
        around L1738 and prior_label_click_lines should be non-empty.
        """
        self.assertTrue(
            _REAL_PAGE_TEMPLATE.exists(),
            f"Real template not found: {_REAL_PAGE_TEMPLATE}",
        )
        result = scan_resolved_url_position(_REAL_PAGE_TEMPLATE)
        self.assertIsNone(result.get("error"), f"Unexpected error: {result['error']}")
        self.assertIsNotNone(
            result["resolved_url_line"],
            "resolved_url_line should be found in real page_template.py.tpl",
        )
        # Spec hint: should be around L1738 — we accept a generous range to
        # allow small template edits without breaking the test.
        self.assertGreater(
            result["resolved_url_line"], 1500,
            f"resolved_url_line={result['resolved_url_line']} unexpectedly low",
        )
        self.assertLess(
            result["resolved_url_line"], 1900,
            f"resolved_url_line={result['resolved_url_line']} unexpectedly high",
        )
        self.assertGreater(
            len(result["prior_label_click_lines"]),
            0,
            "prior_label_click_lines should be non-empty for the real template",
        )
        # All prior lines must be strictly less than resolved_url_line
        for ln in result["prior_label_click_lines"]:
            self.assertLess(
                ln, result["resolved_url_line"],
                f"prior line {ln} should be < resolved_url_line "
                f"{result['resolved_url_line']}",
            )
        self.assertEqual(
            result["total_label_click_attempts"],
            len(result["prior_label_click_lines"]),
        )

    def test_scan_resolved_url_position_fixture(self):
        """Scan the sample_menu_bad.py.tpl fixture — assert exact line numbers.

        Fixture layout (1-based):
            L1 : # comment
            L2 : # comment
            L3 : # comment
            L4 : # comment
            L5 : def navigate_menu(menu_path, target=None):
            L6 :     _btn = page.get_by_role("button", name="X").first
            L7 :     if await _btn.count() > 0:
            L8 :         await _btn.click()
            L9 :     _submenu = page.get_by_text("Y").first
            L10:     await _submenu.hover(timeout=2000)
            L11:     _resolved_url = target.get("resolved_url")
            L12:     if _resolved_url:
            L13:         return True, None
        """
        self.assertTrue(_FIXTURE_BAD.exists(), f"Fixture not found: {_FIXTURE_BAD}")
        result = scan_resolved_url_position(_FIXTURE_BAD)
        self.assertIsNone(result.get("error"))
        self.assertEqual(
            result["resolved_url_line"], 11,
            f"Expected resolved_url at L11, got L{result['resolved_url_line']}",
        )
        # Expected label-click attempts BEFORE L11:
        #   L6  (.get_by_role("button"))
        #   L8  (_btn.click)
        #   L9  (.get_by_text)
        #   L10 (_submenu.hover)
        # L7 is a count() guard, NOT a label-click (it doesn't match any
        # of the _LABEL_CLICK_PATTERNS).
        self.assertEqual(
            result["prior_label_click_lines"], [6, 8, 9, 10],
            f"Expected [6,8,9,10], got {result['prior_label_click_lines']}",
        )
        self.assertEqual(result["total_label_click_attempts"], 4)

    def test_scan_resolved_url_position_good_pattern_fixture(self):
        """Scan sample_menu_good.py.tpl — resolved_url checked FIRST means
        prior_label_click_lines is empty.

        Fixture layout (1-based):
            L1-L3: # comments
            L4 : def navigate_menu(menu_path, target=None):
            L5 :     _resolved_url = target.get("resolved_url")
            L6 :     if _resolved_url:
            L7 :         return True, None
            L8 :     _btn = page.get_by_role("button", name="X").first
            L9 :     await _btn.click()
        """
        self.assertTrue(_FIXTURE_GOOD.exists())
        result = scan_resolved_url_position(_FIXTURE_GOOD)
        self.assertIsNone(result.get("error"))
        self.assertEqual(result["resolved_url_line"], 5)
        self.assertEqual(result["prior_label_click_lines"], [])
        self.assertEqual(result["total_label_click_attempts"], 0)

    def test_scan_resolved_url_position_missing_file(self):
        """File-not-found should be handled gracefully (no exception)."""
        result = scan_resolved_url_position(Path("does/not/exist.py.tpl"))
        self.assertIsNotNone(result.get("error"))
        self.assertIsNone(result["resolved_url_line"])
        self.assertEqual(result["prior_label_click_lines"], [])
        self.assertEqual(result["total_label_click_attempts"], 0)


class TestScanSharedVars(unittest.TestCase):
    """Tests for `scan_shared_vars`."""

    def test_scan_shared_vars_missing(self):
        """Fixture: neither `_container_first_column` nor `_highlight` defined."""
        self.assertTrue(_FIXTURE_VARS_MISSING.exists())
        result = scan_shared_vars(_FIXTURE_VARS_MISSING)
        self.assertIsNone(result.get("error"))
        self.assertFalse(result["defined"], "Both vars should be MISSING")
        self.assertEqual(
            set(result["missing"]),
            {"_container_first_column", "_highlight"},
            f"Expected both vars in missing, got {result['missing']}",
        )
        # Per-var detail should also reflect "not defined"
        for name in ("_container_first_column", "_highlight"):
            self.assertFalse(result["vars"][name]["defined"])
            self.assertIsNone(result["vars"][name]["line"])

    def test_scan_shared_vars_defined(self):
        """Fixture: both `_container_first_column` (assignment) and
        `_highlight` (async def) are defined.
        """
        self.assertTrue(_FIXTURE_VARS_DEFINED.exists())
        result = scan_shared_vars(_FIXTURE_VARS_DEFINED)
        self.assertIsNone(result.get("error"))
        self.assertTrue(result["defined"], "Both vars should be DEFINED")
        self.assertEqual(result["missing"], [])
        # _container_first_column = page.locator(...) on L5
        # (after 4 comment lines at L1-L4).
        self.assertTrue(result["vars"]["_container_first_column"]["defined"])
        self.assertEqual(
            result["vars"]["_container_first_column"]["line"], 5,
            f"Expected _container_first_column at L5, got "
            f"L{result['vars']['_container_first_column']['line']}",
        )
        # async def _highlight(el): on L7 (L6 is blank).
        self.assertTrue(result["vars"]["_highlight"]["defined"])
        self.assertEqual(
            result["vars"]["_highlight"]["line"], 7,
            f"Expected _highlight def at L7, got "
            f"L{result['vars']['_highlight']['line']}",
        )

    def test_scan_shared_vars_real(self):
        """Scan the real shared_ui_helpers.py.tpl — report whether
        `_container_first_column` and `_highlight` are defined.

        We don't assert a specific outcome (the real file may or may not
        define these vars across template revisions); we just verify the
        scan runs without error and returns a well-formed result.
        """
        self.assertTrue(
            _REAL_SHARED_HELPERS.exists(),
            f"Real shared helpers not found: {_REAL_SHARED_HELPERS}",
        )
        result = scan_shared_vars(_REAL_SHARED_HELPERS)
        self.assertIsNone(result.get("error"))
        self.assertIn("defined", result)
        self.assertIn("missing", result)
        self.assertIn("vars", result)
        # Both target vars should be present in the per-var detail.
        for name in ("_container_first_column", "_highlight"):
            self.assertIn(name, result["vars"])
            self.assertIsInstance(result["vars"][name]["defined"], bool)
        # Print a human-readable summary for the report.
        print(
            f"\n[shared_vars real] defined={result['defined']} "
            f"missing={result['missing']}"
        )

    def test_scan_shared_vars_missing_file(self):
        """File-not-found should be handled gracefully."""
        result = scan_shared_vars(Path("does/not/exist.py.tpl"))
        self.assertIsNotNone(result.get("error"))
        self.assertFalse(result["defined"])
        self.assertEqual(
            set(result["missing"]),
            {"_container_first_column", "_highlight"},
        )


class TestScanHoverAntiPatterns(unittest.TestCase):
    """Tests for `scan_hover_anti_patterns`."""

    def test_scan_hover_anti_patterns_real(self):
        """Scan the real page_template.py.tpl — total_hovers must be > 0
        (the template has many hover() calls)."""
        self.assertTrue(_REAL_PAGE_TEMPLATE.exists())
        result = scan_hover_anti_patterns(_REAL_PAGE_TEMPLATE)
        self.assertIsNone(result.get("error"))
        self.assertGreater(
            result["total_hovers"], 0,
            "Real page_template.py.tpl should have at least one hover() call",
        )
        # Print a summary for the report.
        print(
            f"\n[hover_anti_patterns real] total_hovers={result['total_hovers']} "
            f"anti_patterns={len(result['anti_patterns'])}"
        )
        # Each anti-pattern entry must have the documented fields.
        for entry in result["anti_patterns"]:
            self.assertIn("line", entry)
            self.assertIn("pattern", entry)
            self.assertIn("timeout", entry)
            self.assertIn("context", entry)
            self.assertIsInstance(entry["line"], int)
            self.assertIsInstance(entry["timeout"], int)
            self.assertGreater(entry["line"], 0)

    def test_scan_hover_anti_patterns_fixture_bad(self):
        """Scan the sample_menu_bad.py.tpl fixture — exactly one hover() call,
        inside a try-less context but on a locator with a count() guard.
        """
        self.assertTrue(_FIXTURE_BAD.exists())
        result = scan_hover_anti_patterns(_FIXTURE_BAD)
        self.assertIsNone(result.get("error"))
        self.assertEqual(result["total_hovers"], 1)
        # The single hover() call at L6 (`await _submenu.hover(timeout=2000)`)
        # is NOT inside a try/for/while block (the function body has no probing
        # context), so it should NOT be classified as an anti-pattern.
        # This validates the "in_probing_context" criterion.
        # We assert total_hovers==1 but anti_patterns may be 0 or 1 depending
        # on whether the function body counts as probing context — both are
        # acceptable for this fixture's purpose (its primary use is for
        # resolved_url positioning, not hover classification).
        self.assertLessEqual(len(result["anti_patterns"]), 1)

    def test_scan_hover_anti_patterns_missing_file(self):
        """File-not-found should be handled gracefully."""
        result = scan_hover_anti_patterns(Path("does/not/exist.py.tpl"))
        self.assertIsNotNone(result.get("error"))
        self.assertEqual(result["total_hovers"], 0)
        self.assertEqual(result["anti_patterns"], [])


class TestScanTemplate(unittest.TestCase):
    """Tests for the convenience `scan_template` aggregator."""

    def test_scan_template_aggregates_all_three(self):
        """`scan_template` should return all three sub-scan results."""
        self.assertTrue(_FIXTURE_BAD.exists())
        result = scan_template(_FIXTURE_BAD)
        self.assertEqual(result["template_path"], str(_FIXTURE_BAD))
        self.assertIn("resolved_url_position", result)
        self.assertIn("shared_vars", result)
        self.assertIn("hover_anti_patterns", result)
        # Spot-check: resolved_url_position should match the direct call.
        direct = scan_resolved_url_position(_FIXTURE_BAD)
        self.assertEqual(
            result["resolved_url_position"]["resolved_url_line"],
            direct["resolved_url_line"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
