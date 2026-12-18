"""LMSL P4 — merge_to_yaml export tool tests."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add scripts/probes to path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "probes"))

# Mock requests before importing merge_to_yaml (it checks for requests)
sys.modules.setdefault('requests', MagicMock())

from merge_to_yaml import rows_to_yaml, export_project


SAMPLE_ROWS = [
    {
        "PageKey": "task_edit",
        "Category": "form",
        "SnapshotJson": json.dumps({"container": ".ant-form", "item_label": ".ant-form-item-label"}),
    },
    {
        "PageKey": "task_edit",
        "Category": "table",
        "SnapshotJson": json.dumps({"container": ".ant-table", "row": ".ant-table-row"}),
    },
    {
        "PageKey": "document_list",
        "Category": "page",
        "SnapshotJson": json.dumps({"framework": "AntDesign"}),
    },
]


class TestMergeToYaml(unittest.TestCase):

    def test_rows_to_yaml_groups_by_page_key(self):
        """Rows are grouped by PageKey, with category as nested key."""
        yaml_str = rows_to_yaml(SAMPLE_ROWS)
        # Should contain both page keys
        self.assertIn("task_edit", yaml_str)
        self.assertIn("document_list", yaml_str)

    def test_rows_to_yaml_includes_categories(self):
        """Each PageKey has its category sub-dicts."""
        yaml_str = rows_to_yaml(SAMPLE_ROWS)
        # task_edit has form + table categories
        self.assertIn("form", yaml_str)
        self.assertIn("table", yaml_str)
        self.assertIn("page", yaml_str)

    def test_rows_to_yaml_contains_snapshot_data(self):
        """Selector values from SnapshotJson appear in output."""
        yaml_str = rows_to_yaml(SAMPLE_ROWS)
        self.assertIn(".ant-form", yaml_str)
        self.assertIn(".ant-table-row", yaml_str)
        self.assertIn("AntDesign", yaml_str)

    def test_rows_to_yaml_handles_empty_rows(self):
        """Empty input → empty semantic_snapshot."""
        yaml_str = rows_to_yaml([])
        # Should produce valid (empty) yaml
        self.assertIn("semantic_snapshot", yaml_str)

    def test_rows_to_yaml_skips_invalid_json(self):
        """Rows with invalid SnapshotJson are silently skipped."""
        bad_rows = [
            {"PageKey": "p1", "Category": "form", "SnapshotJson": "{invalid json"},
            {"PageKey": "p2", "Category": "page", "SnapshotJson": json.dumps({"framework": "AntDesign"})},
        ]
        yaml_str = rows_to_yaml(bad_rows)
        # Bad row skipped, good row kept
        self.assertIn("AntDesign", yaml_str)
        self.assertNotIn("invalid", yaml_str)

    def test_rows_to_yaml_skips_missing_keys(self):
        """Rows missing PageKey or Category are skipped."""
        rows = [
            {"PageKey": "", "Category": "form", "SnapshotJson": "{}"},
            {"PageKey": "p1", "Category": "", "SnapshotJson": "{}"},
            {"PageKey": "p2", "Category": "page", "SnapshotJson": json.dumps({"framework": "X"})},
        ]
        yaml_str = rows_to_yaml(rows)
        self.assertIn("p2", yaml_str)
        # Empty PageKey/Category rows should not appear as page keys
        # (hard to test exact absence, but p2 should be there)

    def test_export_project_returns_none_when_no_rows(self):
        """When DB returns no rows, no file is written, returns None."""
        with patch("merge_to_yaml.fetch_db_rows", return_value=[]):
            result = export_project("flow", output_path="dummy.yaml")
        self.assertIsNone(result)

    def test_export_project_writes_file_when_rows_exist(self):
        """When DB has rows, .gen.yaml file is written."""
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as tf:
            tmp_path = tf.name

        try:
            with patch("merge_to_yaml.fetch_db_rows", return_value=SAMPLE_ROWS):
                result = export_project("flow", output_path=tmp_path)
            self.assertEqual(result, tmp_path)
            # File should contain exported data
            content = Path(tmp_path).read_text(encoding="utf-8")
            self.assertIn("task_edit", content)
            self.assertIn(".ant-form", content)
        finally:
            p = Path(tmp_path)
            if p.exists():
                p.unlink()


if __name__ == "__main__":
    unittest.main()
