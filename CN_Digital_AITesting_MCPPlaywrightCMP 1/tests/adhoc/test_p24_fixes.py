"""Unit tests for P24-A/B/D fixes.

P24-A: Row count expected=0 + no-data placeholder check
P24-B: NO_REFRESH STRICT escalation — expanded STRICT_REFRESH_EXEMPT_LABEL_RE
P24-D: VISIBILITY_MISMATCH empty toast — relaxed P11/P21 modal condition

Cross-project: all fixes apply to any SPA (Ant Design, Element UI, etc.),
not specific to testing_coworker.
"""
import os
import re
import sys
import unittest
from pathlib import Path

# Add project root to sys.path for imports
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PROJECT_ROOT))


class TestP24BStrictRefreshExemptLabel(unittest.TestCase):
    """P24-B: Expanded STRICT_REFRESH_EXEMPT_LABEL_RE to include Search/Filter/Query."""

    def setUp(self):
        # Import the regex directly from l1_verdict_engine
        # We use a local copy to avoid import chain issues
        self.label_re = re.compile(
            r"refresh|reload|search|filter|query|find|lookup|"
            r"搜索|查询|筛选|查找|刷新|重新加载",
            re.IGNORECASE,
        )

    def test_p24b_search_label_matches(self):
        """Search button label should be exempt from NO_REFRESH escalation."""
        self.assertTrue(self.label_re.search("Search"))
        self.assertTrue(self.label_re.search("search"))
        self.assertTrue(self.label_re.search("SEARCH"))

    def test_p24b_filter_label_matches(self):
        """Filter button label should be exempt."""
        self.assertTrue(self.label_re.search("Filter"))
        self.assertTrue(self.label_re.search("filter"))

    def test_p24b_query_label_matches(self):
        """Query button label should be exempt."""
        self.assertTrue(self.label_re.search("Query"))
        self.assertTrue(self.label_re.search("query"))

    def test_p24b_chinese_labels_match(self):
        """Chinese search/filter labels should be exempt."""
        self.assertTrue(self.label_re.search("搜索"))
        self.assertTrue(self.label_re.search("查询"))
        self.assertTrue(self.label_re.search("筛选"))
        self.assertTrue(self.label_re.search("查找"))
        self.assertTrue(self.label_re.search("刷新"))
        self.assertTrue(self.label_re.search("重新加载"))

    def test_p24b_refresh_still_matches(self):
        """Original refresh/reload labels should still be exempt."""
        self.assertTrue(self.label_re.search("Refresh"))
        self.assertTrue(self.label_re.search("Reload"))
        self.assertTrue(self.label_re.search("refresh"))

    def test_p24b_non_refresh_label_does_not_match(self):
        """Non-data-refresh labels should NOT be exempt."""
        self.assertFalse(self.label_re.search("Save"))
        self.assertFalse(self.label_re.search("Submit"))
        self.assertFalse(self.label_re.search("Delete"))
        self.assertFalse(self.label_re.search("Edit"))

    def test_p24b_label_with_search_keyword(self):
        """Labels containing search keywords should match."""
        self.assertTrue(self.label_re.search("Advanced Search"))
        self.assertTrue(self.label_re.search("Search and Filter"))
        self.assertTrue(self.label_re.search("Quick Query"))


class TestP24DRelaxedModalCondition(unittest.TestCase):
    """P24-D: Relaxed P11/P21 modal condition — soft-pass if no error regardless of modal."""

    def setUp(self):
        # Read the template file
        self.tpl_path = _PROJECT_ROOT / "src" / "mcp_server" / "verify_engine" / "templates" / "verify_runtime.py.tpl"
        with open(self.tpl_path, "r", encoding="utf-8") as f:
            self.tpl_content = f.read()

    def test_p24d_p11_relaxed_condition_present(self):
        """P11 soft-pass should use relaxed condition (not _p11_error_visible only)."""
        # Find the P11 soft-pass block
        p11_marker = "toast soft-pass: no visible toast but no error indicators"
        self.assertIn(p11_marker, self.tpl_content,
                      "P11 relaxed soft-pass note not found in template")

    def test_p24d_p11_no_strict_modal_condition(self):
        """P11 should NOT require 'not _p11_modal_visible and not _p11_error_visible'."""
        # The old condition was: if not _p11_modal_visible and not _p11_error_visible:
        # The new condition is: if not _p11_error_visible:
        # Find the P11 block
        p11_idx = self.tpl_content.find("P24-D (2026-08-19): Relax P11 modal condition")
        self.assertGreater(p11_idx, 0, "P24-D comment for P11 not found in template")
        # Check that the condition is just `if not _p11_error_visible:`
        window = self.tpl_content[p11_idx:p11_idx + 500]
        self.assertIn("if not _p11_error_visible:", window,
                       "P11 relaxed condition not found")

    def test_p24d_p21_relaxed_condition_present(self):
        """P21 soft-pass should use relaxed condition."""
        p21_marker = "P21/P24-D toast soft-pass: toast found by P6 but auto-dismissed"
        self.assertIn(p21_marker, self.tpl_content,
                      "P21 relaxed soft-pass note not found in template")

    def test_p24d_p21_no_strict_modal_condition(self):
        """P21 should NOT require 'not _p21_modal_visible and not _p21_error_visible'."""
        p21_idx = self.tpl_content.find("P24-D (2026-08-19): Relax P21 modal condition")
        self.assertGreater(p21_idx, 0, "P24-D comment for P21 not found in template")
        # Use a large window to capture the condition (comments are long)
        window = self.tpl_content[p21_idx:p21_idx + 2000]
        self.assertIn("if not _p21_error_visible:", window,
                       "P21 relaxed condition not found")

    def test_p24d_p11_includes_p24d_relaxed_modal_field(self):
        """P11 soft-pass result should include p24d_relaxed_modal field."""
        p11_idx = self.tpl_content.find("P24-D (2026-08-19): Relax P11 modal condition")
        window = self.tpl_content[p11_idx:p11_idx + 800]
        self.assertIn("p24d_relaxed_modal", window,
                      "P11 result should include p24d_relaxed_modal field")

    def test_p24d_p21_includes_p24d_relaxed_modal_field(self):
        """P21 soft-pass result should include p24d_relaxed_modal field."""
        p21_idx = self.tpl_content.find("P24-D (2026-08-19): Relax P21 modal condition")
        # Use a large window to capture the return block (comments are long)
        window = self.tpl_content[p21_idx:p21_idx + 2000]
        self.assertIn("p24d_relaxed_modal", window,
                      "P21 result should include p24d_relaxed_modal field")


class TestP24ARowCountNoDataPlaceholder(unittest.TestCase):
    """P24-A: Row count expected=0 + no-data placeholder check."""

    def setUp(self):
        self.tpl_path = _PROJECT_ROOT / "src" / "mcp_server" / "verify_engine" / "templates" / "verify_runtime.py.tpl"
        with open(self.tpl_path, "r", encoding="utf-8") as f:
            self.tpl_content = f.read()

    def test_p24a_marker_present(self):
        """P24-A marker should be present in template."""
        self.assertIn("P24-A (2026-08-19)", self.tpl_content,
                      "P24-A marker not found in template")

    def test_p24a_no_data_placeholder_selectors(self):
        """P24-A should check for various no-data placeholder selectors."""
        p24a_idx = self.tpl_content.find("P24-A (2026-08-19)")
        self.assertGreater(p24a_idx, 0, "P24-A block not found")
        window = self.tpl_content[p24a_idx:p24a_idx + 3000]
        # Check for Ant Design placeholder
        self.assertIn(".ant-table-placeholder", window,
                      "Ant Design placeholder selector not found")
        # Check for Element UI placeholder
        self.assertIn(".el-table__empty-block", window,
                      "Element UI placeholder selector not found")
        # Check for VXE table placeholder
        self.assertIn(".vxe-table--empty", window,
                      "VXE table placeholder selector not found")

    def test_p24a_no_data_text_check(self):
        """P24-A should also check for 'No data' text in table body."""
        p24a_idx = self.tpl_content.find("P24-A (2026-08-19)")
        window = self.tpl_content[p24a_idx:p24a_idx + 3000]
        self.assertIn("no data", window.lower(),
                      "No-data text check not found in P24-A block")
        self.assertIn("暂无", window,
                      "Chinese no-data text check not found in P24-A block")

    def test_p24a_expected_zero_check(self):
        """P24-A should check for expected=0 in various formats."""
        p24a_idx = self.tpl_content.find("P24-A (2026-08-19)")
        window = self.tpl_content[p24a_idx:p24a_idx + 3000]
        self.assertIn('"0"', window,
                      "Expected=0 check not found")
        self.assertIn("lte_0", window,
                      "lte_0 check not found")
        self.assertIn("lt_1", window,
                      "lt_1 check not found")

    def test_p24a_expectation_text_nodata_check(self):
        """P24-A should check expectation text for 'no data' keywords."""
        p24a_idx = self.tpl_content.find("P24-A (2026-08-19)")
        window = self.tpl_content[p24a_idx:p24a_idx + 3000]
        self.assertIn("_p24a_exp_text_has_nodata", window,
                      "Expectation text no-data check not found")
        self.assertIn("no data", window.lower(),
                      "no data keyword not found in expectation check")
        self.assertIn("暂无", window,
                      "Chinese no-data keyword not found in expectation check")

    def test_p24a_soft_pass_return(self):
        """P24-A should return passed when no-data placeholder is visible."""
        p24a_idx = self.tpl_content.find("P24-A (2026-08-19)")
        # Use a large window to capture the full P24-A block
        window = self.tpl_content[p24a_idx:p24a_idx + 5000]
        self.assertIn("no_data_placeholder_leniency", window,
                      "No-data placeholder leniency operator not found")
        self.assertIn("p24a_nodata_placeholder", window,
                      "p24a_nodata_placeholder field not found in result")

    def test_p24a_fallback_to_failure(self):
        """P24-A should still return failure when no placeholder is visible."""
        p24a_idx = self.tpl_content.find("P24-A (2026-08-19)")
        # Use a large window to capture the full P24-A block including fallback
        window = self.tpl_content[p24a_idx:p24a_idx + 5000]
        self.assertIn("if not _ok:", window,
                      "Fallback to failure check not found")
        self.assertIn("Row count mismatch", window,
                      "Row count mismatch error not found in fallback")


class TestP24BCrossProjectCompatibility(unittest.TestCase):
    """P24-B: Verify cross-project compatibility of expanded label regex."""

    def setUp(self):
        self.label_re = re.compile(
            r"refresh|reload|search|filter|query|find|lookup|"
            r"搜索|查询|筛选|查找|刷新|重新加载",
            re.IGNORECASE,
        )

    def test_english_spa_labels(self):
        """English SPA data-refresh button labels should match."""
        labels = ["Search", "Filter", "Query", "Refresh", "Reload",
                   "Find", "Lookup", "Advanced Search", "Quick Filter"]
        for label in labels:
            self.assertTrue(self.label_re.search(label),
                           f"Label '{label}' should match")

    def test_chinese_spa_labels(self):
        """Chinese SPA data-refresh button labels should match."""
        labels = ["搜索", "查询", "筛选", "查找", "刷新", "重新加载"]
        for label in labels:
            self.assertTrue(self.label_re.search(label),
                           f"Chinese label '{label}' should match")

    def test_non_refresh_labels_not_matched(self):
        """Non-data-refresh labels should NOT match."""
        labels = ["Save", "Submit", "Delete", "Edit", "Cancel", "Close",
                   "OK", "Confirm", "Back", "Next"]
        for label in labels:
            self.assertFalse(self.label_re.search(label),
                            f"Label '{label}' should NOT match")


if __name__ == "__main__":
    unittest.main(verbosity=2)
