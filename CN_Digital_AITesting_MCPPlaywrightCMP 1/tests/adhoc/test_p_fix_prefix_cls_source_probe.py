"""Unit tests for P-Fix-PrefixCls: source_probe scans antdConfig.ts prefixCls.

Validates that snapshot_builder._detect_prefix_cls correctly extracts prefixCls
from antdConfig.ts (both literal and const-reference patterns), and that
_detect_framework_from_source applies the prefix to all selectors.

Evidence: runGuid=ec8acb37 Step6 — testing_coworker uses prefixCls='ai-testing'
but snapshot_builder generated .ant-table (wrong) → executor forced to
runtime-detect prefix → unreliable. This fix makes harness produce the correct
.ai-testing-table selector at source_probe time.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from semantic_harness._65_dryrun.snapshot_builder import (
    FrameworkDetection,
    _antd_sel,
    _detect_cell_selector,
    _detect_dialog_selector,
    _detect_framework_from_source,
    _detect_header_selector,
    _detect_input_field_selector,
    _detect_item_label_selector,
    _detect_pagination_selector,
    _detect_prefix_cls,
    _detect_row_selector,
    _detect_tabs_selector,
)


class TestDetectPrefixCls(unittest.TestCase):
    """Test _detect_prefix_cls function."""

    def test_detect_prefix_cls_from_real_testing_coworker(self):
        """Integration test: detect prefixCls from real testing_coworker source files."""
        # Real source files from testing_coworker element_registry
        source_files = [
            r"D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightWeb\src\pages\Home\Home.tsx",
            r"D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightWeb\src\pages\Account\components\AccountTable\AccountTable.tsx",
        ]
        result = _detect_prefix_cls(source_files)
        self.assertEqual(result, "ai-testing",
                         f"Expected 'ai-testing' from testing_coworker antdConfig.ts, got '{result}'")

    def test_detect_prefix_cls_empty_source_files(self):
        """Empty source_files → empty string (no crash)."""
        self.assertEqual(_detect_prefix_cls([]), "")
        self.assertEqual(_detect_prefix_cls([""]), "")

    def test_detect_prefix_cls_no_antd_config(self):
        """No antdConfig.ts found → empty string."""
        # Use a temp dir that doesn't have antdConfig.ts
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_src = Path(tmpdir) / "src"
            fake_src.mkdir()
            (fake_src / "pages").mkdir()
            (fake_src / "pages" / "Home.tsx").write_text("export const Home = () => null")
            result = _detect_prefix_cls([str(fake_src / "pages" / "Home.tsx")])
            self.assertEqual(result, "")

    def test_detect_prefix_cls_literal_value(self):
        """prefixCls: 'my-prefix' (literal string) → 'my-prefix'."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_src = Path(tmpdir) / "src"
            (fake_src / "config").mkdir(parents=True)
            (fake_src / "config" / "antdConfig.ts").write_text(
                "export const config = { prefixCls: 'my-prefix' };"
            )
            (fake_src / "pages").mkdir()
            (fake_src / "pages" / "App.tsx").write_text("export default () => null")
            result = _detect_prefix_cls([str(fake_src / "pages" / "App.tsx")])
            self.assertEqual(result, "my-prefix")

    def test_detect_prefix_cls_const_reference(self):
        """prefixCls: PROJECT_NAME (const reference) → resolved from constants.ts."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_src = Path(tmpdir) / "src"
            (fake_src / "config").mkdir(parents=True)
            (fake_src / "config" / "antdConfig.ts").write_text(
                "import { PROJECT_NAME } from '@/constants';\n"
                "export const config = { prefixCls: PROJECT_NAME };"
            )
            (fake_src / "constants.ts").write_text(
                "export const PROJECT_NAME = 'custom-prefix';"
            )
            (fake_src / "pages").mkdir()
            (fake_src / "pages" / "App.tsx").write_text("export default () => null")
            result = _detect_prefix_cls([str(fake_src / "pages" / "App.tsx")])
            self.assertEqual(result, "custom-prefix")


class TestAntdSelHelper(unittest.TestCase):
    """Test _antd_sel helper function."""

    def test_default_prefix(self):
        """No css_prefix → .ant-{suffix}."""
        fw = FrameworkDetection(label="antd", css_prefix="")
        self.assertEqual(_antd_sel(fw, "table"), ".ant-table")
        self.assertEqual(_antd_sel(fw, "form"), ".ant-form")

    def test_custom_prefix(self):
        """css_prefix='ai-testing' → .ai-testing-{suffix}."""
        fw = FrameworkDetection(label="antd", css_prefix="ai-testing")
        self.assertEqual(_antd_sel(fw, "table"), ".ai-testing-table")
        self.assertEqual(_antd_sel(fw, "form"), ".ai-testing-form")
        self.assertEqual(_antd_sel(fw, "table-row"), ".ai-testing-table-row")
        self.assertEqual(_antd_sel(fw, "modal"), ".ai-testing-modal")


class TestSelectorFunctionsUsePrefix(unittest.TestCase):
    """Test that all _detect_*_selector functions use css_prefix."""

    def _make_antd_with_prefix(self, prefix="ai-testing"):
        return FrameworkDetection(label="antd", css_prefix=prefix)

    def _make_antd_default(self):
        return FrameworkDetection(label="antd", css_prefix="")

    def test_dialog_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        sel = _detect_dialog_selector(fw)
        self.assertIn(".ai-testing-modal", sel)
        self.assertIn("[role='dialog']", sel)

    def test_dialog_selector_default(self):
        fw = self._make_antd_default()
        sel = _detect_dialog_selector(fw)
        self.assertIn(".ant-modal", sel)

    def test_table_row_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        self.assertEqual(_detect_row_selector(fw), ".ai-testing-table-row")

    def test_table_cell_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        self.assertEqual(_detect_cell_selector(fw), ".ai-testing-table-cell")

    def test_table_header_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        self.assertEqual(_detect_header_selector(fw), ".ai-testing-table-thead")

    def test_input_field_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        self.assertEqual(_detect_input_field_selector(fw), ".ai-testing-input")

    def test_form_item_label_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        self.assertEqual(_detect_item_label_selector(fw), ".ai-testing-form-item-label")

    def test_tabs_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        self.assertEqual(_detect_tabs_selector(fw), ".ai-testing-tabs")

    def test_pagination_selector_with_prefix(self):
        fw = self._make_antd_with_prefix()
        self.assertEqual(_detect_pagination_selector(fw), ".ai-testing-pagination")

    def test_all_selectors_default_prefix(self):
        """Default prefix (.ant-) still works when css_prefix is empty."""
        fw = self._make_antd_default()
        self.assertEqual(_detect_row_selector(fw), ".ant-table-row")
        self.assertEqual(_detect_cell_selector(fw), ".ant-table-cell")
        self.assertEqual(_detect_header_selector(fw), ".ant-table-thead")
        self.assertEqual(_detect_input_field_selector(fw), ".ant-input")
        self.assertEqual(_detect_item_label_selector(fw), ".ant-form-item-label")
        self.assertEqual(_detect_tabs_selector(fw), ".ant-tabs")
        self.assertEqual(_detect_pagination_selector(fw), ".ant-pagination")


class TestFrameworkDetectionFromSourceWithPrefix(unittest.TestCase):
    """Integration test: _detect_framework_from_source applies prefixCls."""

    def test_testing_coworker_detects_ai_testing_prefix(self):
        """Integration: real testing_coworker source → antd + css_prefix='ai-testing'."""
        source_files = [
            r"D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightWeb\src\pages\Home\Home.tsx",
        ]
        fw = _detect_framework_from_source(source_files)
        self.assertEqual(fw.label, "antd")
        self.assertEqual(fw.css_prefix, "ai-testing")
        self.assertEqual(fw.table_class, ".ai-testing-table")
        self.assertEqual(fw.form_class, ".ai-testing-form")
        self.assertEqual(fw.button_class, ".ai-testing-btn")


if __name__ == "__main__":
    unittest.main(verbosity=2)
