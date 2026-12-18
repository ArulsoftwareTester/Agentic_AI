"""Unit tests for semantic_extractor — LMSL P2.

Tests:
    1. extract_categories splits raw DOM into 3 categories correctly
    2. build_db_rows produces 0-3 rows based on data presence
    3. Empty categories are omitted (not written as empty rows)
    4. SnapshotJson contains only category fields (no prefix)
    5. UrlHash is consistent for same URL
"""
import json
import unittest

from src.mcp_server.semantic_extractor import (
    extract_categories,
    build_db_rows,
    sha256,
)


SAMPLE_RAW_DOM = {
    "framework": "AntDesign",
    "form": {
        "container": ".ant-form",
        "item_label": ".ant-form-item-label",
        "input_field": ".ant-input",
    },
    "table": {
        "container": ".ant-table",
        "row": ".ant-table-row",
    },
    "icon": {"impl": ".anticon"},
    "button": {"primary": ".ant-btn-primary"},
    "url": "https://flow-qa.centific.com/task_edit",
    "title": "Task Edit",
}


class TestSemanticExtractor(unittest.TestCase):

    def test_extract_categories_returns_3_categories(self):
        """Full raw DOM → 3 category payloads."""
        result = extract_categories(SAMPLE_RAW_DOM)
        self.assertIn("page", result)
        self.assertIn("table", result)
        self.assertIn("form", result)

    def test_page_category_includes_framework(self):
        """page category includes top-level framework + menu.sidebar."""
        result = extract_categories(SAMPLE_RAW_DOM)
        self.assertEqual(result["page"]["framework"], "AntDesign")

    def test_table_category_has_no_prefix(self):
        """table payload fields are without 'table.' prefix."""
        result = extract_categories(SAMPLE_RAW_DOM)
        self.assertEqual(result["table"]["container"], ".ant-table")
        self.assertEqual(result["table"]["row"], ".ant-table-row")
        # No 'table.' prefix
        self.assertNotIn("table.container", result["table"])

    def test_form_category_has_no_prefix(self):
        """form payload fields are without 'form.' prefix."""
        result = extract_categories(SAMPLE_RAW_DOM)
        self.assertEqual(result["form"]["container"], ".ant-form")
        self.assertEqual(result["form"]["item_label"], ".ant-form-item-label")
        self.assertNotIn("form.container", result["form"])

    def test_empty_categories_omitted(self):
        """If table is missing, result has no 'table' key (not empty dict)."""
        raw_dom = {
            "framework": "ElementUI",
            "form": {"container": ".el-form"},
            # no table
        }
        result = extract_categories(raw_dom)
        self.assertIn("page", result)
        self.assertIn("form", result)
        self.assertNotIn("table", result)

    def test_build_db_rows_produces_correct_count(self):
        """Full raw DOM → 3 rows. Missing table → 2 rows."""
        rows = build_db_rows(
            project="flow",
            page_key="task_edit",
            page_url="https://flow-qa.centific.com/task_edit",
            run_guid="run-1",
            raw_dom=SAMPLE_RAW_DOM,
        )
        self.assertEqual(len(rows), 3)
        categories = {r["Category"] for r in rows}
        self.assertEqual(categories, {"page", "table", "form"})

        # Missing table → 2 rows
        raw_dom_no_table = dict(SAMPLE_RAW_DOM)
        raw_dom_no_table["table"] = {}
        rows2 = build_db_rows("flow", "task_edit", "url", "run-1", raw_dom_no_table)
        self.assertEqual(len(rows2), 2)
        cats2 = {r["Category"] for r in rows2}
        self.assertEqual(cats2, {"page", "form"})

    def test_build_db_rows_snapshot_json_format(self):
        """SnapshotJson is valid JSON, contains only category fields."""
        rows = build_db_rows("flow", "task_edit", "url", "run-1", SAMPLE_RAW_DOM)
        form_row = next(r for r in rows if r["Category"] == "form")
        payload = json.loads(form_row["SnapshotJson"])
        self.assertEqual(payload["container"], ".ant-form")
        self.assertEqual(payload["item_label"], ".ant-form-item-label")
        # No 'table' or 'page' fields in form payload
        self.assertNotIn("row", payload)

    def test_build_db_rows_urlhash_consistent(self):
        """Same URL → same UrlHash."""
        rows1 = build_db_rows("flow", "task_edit", "https://example.com/x", "run-1", SAMPLE_RAW_DOM)
        rows2 = build_db_rows("flow", "task_edit", "https://example.com/x", "run-2", SAMPLE_RAW_DOM)
        self.assertEqual(rows1[0]["UrlHash"], rows2[0]["UrlHash"])

    def test_build_db_rows_runguid_distinguishes(self):
        """Different RunGuid → rows have different RunGuid (allows history)."""
        rows1 = build_db_rows("flow", "task_edit", "url", "run-1", SAMPLE_RAW_DOM)
        rows2 = build_db_rows("flow", "task_edit", "url", "run-2", SAMPLE_RAW_DOM)
        self.assertNotEqual(rows1[0]["RunGuid"], rows2[0]["RunGuid"])

    def test_extract_categories_empty_input(self):
        """Empty input → empty dict."""
        self.assertEqual(extract_categories({}), {})
        self.assertEqual(extract_categories(None), {})

    def test_sha256_consistency(self):
        """SHA256 produces consistent hash."""
        h1 = sha256("https://example.com")
        h2 = sha256("https://example.com")
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)  # SHA256 hex length


if __name__ == "__main__":
    unittest.main()
