"""P-SemanticFieldization (2026-09-05): unit tests for the explicit
``assertion_semantics`` field on normalized verify intents.

Covers:
  1. normalize_verify_intent emits "negative" / "filter" / "existence" from
     expectation keywords (fallback inference).
  2. An explicit raw.assertion_semantics wins over keyword inference.
  3. An invalid explicit value falls back to keyword inference.
  4. verify_runtime.py.tpl prefers the field and keeps the S5i keyword
     heuristics as a fallback branch (legacy intents persisted without the
     field must keep working).
  5. The field-first logic lives inside the row_filter_match branch (survives
     P-VerifySlice dispatch slicing).

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_semantic_fieldization.py -v
"""
from __future__ import annotations

import pathlib
import sys
import types
import unittest

_repo_root = pathlib.Path(__file__).resolve().parents[1]
_tpl_path = _repo_root / "src" / "mcp_server" / "verify_engine" / "templates" / "verify_runtime.py.tpl"

# Load verify_intent directly (bypass src.mcp_server __init__ chain, which
# imports playwright_tools — heavy and unnecessary for these tests).
sys.path.insert(0, str(_repo_root / "src"))
if "src" not in sys.modules:
    src_mod = types.ModuleType("src")
    src_mod.__path__ = [str(_repo_root / "src")]
    sys.modules["src"] = src_mod
if "src.mcp_server" not in sys.modules:
    ms_mod = types.ModuleType("src.mcp_server")
    ms_mod.__path__ = [str(_repo_root / "src" / "mcp_server")]
    sys.modules["src.mcp_server"] = ms_mod

from src.mcp_server.verify_engine.verify_intent import normalize_verify_intent  # noqa: E402


def _row_intent(expectation: str, extra: dict | None = None) -> dict:
    raw = {
        "target": {"type": "table"},
        "assertion": {"type": "row_filter_match", "expected": "AutoTest-token"},
    }
    if extra:
        raw.update(extra)
    return raw


class TestAssertionSemanticsInference(unittest.TestCase):
    """normalize_verify_intent infers semantics from expectation text."""

    def _sem(self, expectation: str, extra: dict | None = None) -> str:
        return normalize_verify_intent(_row_intent(expectation, extra), expectation=expectation).get("assertion_semantics")

    def test_negative_english(self):
        self.assertEqual(self._sem("Verify no row containing 'X' appears"), "negative")

    def test_negative_does_not_appear(self):
        self.assertEqual(self._sem("Verify the row does not appear after deletion"), "negative")

    def test_negative_chinese(self):
        self.assertEqual(self._sem("验证表格中无匹配 'X' 的行"), "negative")

    def test_filter_english(self):
        self.assertEqual(self._sem("Table is filtered to only show rows matching 'crm'"), "filter")

    def test_filter_chinese(self):
        self.assertEqual(self._sem("过滤后只显示包含 'X' 的行"), "filter")

    def test_existence_default(self):
        self.assertEqual(self._sem("Verify at least 1 row containing 'X' exists"), "existence")

    def test_existence_no_keyword_hit(self):
        self.assertEqual(self._sem("Verify the table shows the created row"), "existence")

    def test_explicit_field_wins(self):
        got = self._sem("Whatever the text says", {"assertion_semantics": "negative"})
        self.assertEqual(got, "negative")

    def test_invalid_explicit_falls_back_to_inference(self):
        got = self._sem("Table is filtered to only show rows matching 'x'", {"assertion_semantics": "bogus"})
        self.assertEqual(got, "filter")

    def test_case_insensitive_explicit(self):
        got = self._sem("Anything", {"assertion_semantics": "Existence"})
        self.assertEqual(got, "existence")


class TestTemplateFieldFirst(unittest.TestCase):
    """verify_runtime.py.tpl prefers the field; keywords are fallback only."""

    def setUp(self):
        self.tpl = _tpl_path.read_text(encoding="utf-8")

    def test_template_reads_field(self):
        self.assertIn('_intent.get("assertion_semantics")', self.tpl,
                      "template must read the explicit assertion_semantics field")

    def test_template_keeps_keyword_fallback(self):
        # Legacy intents (no field) must still go through the S5i heuristics.
        self.assertIn('"no row", "no data row", "not appear"', self.tpl)
        self.assertIn('"filtered to", "only shows rows"', self.tpl)

    def test_field_logic_inside_row_filter_match_branch(self):
        rf_idx = self.tpl.find('elif _assert_type == "row_filter_match":')
        # next branch after row_filter_match (or EOF)
        nxt = len(self.tpl)
        for marker in ('elif _assert_type ==', 'else:'):
            i = self.tpl.find(marker, rf_idx + 10)
            if i != -1:
                nxt = min(nxt, i)
        sem_idx = self.tpl.find('_intent.get("assertion_semantics")')
        self.assertGreater(rf_idx, 0, "row_filter_match branch not found")
        self.assertGreater(sem_idx, rf_idx, "field read must be inside row_filter_match branch")
        self.assertLess(sem_idx, nxt, "field read must be inside row_filter_match branch (before next branch)")

    def test_slice_preserves_field_read(self):
        """P-VerifySlice keeps the field-first logic when slicing for
        assert_type='row_filter_match'. Note: ast.unparse normalizes string
        quotes to single quotes, so the read assertion is quote-normalized."""
        from src.mcp_server.verify_engine import verify_executor as ve

        sliced = ve._slice_verify_dispatch(self.tpl, "row_filter_match")
        self.assertIn("_intent.get('assertion_semantics')", sliced.replace('"', "'"),
                      "sliced template dropped the assertion_semantics field read")
        self.assertIn("no row", sliced,
                      "sliced template dropped the keyword fallback (negative)")
        self.assertIn("filtered to", sliced,
                      "sliced template dropped the keyword fallback (filter)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
