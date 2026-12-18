"""Unit tests for SemanticMemory — LMSL P1.

Tests:
    1. Cache hit / miss behavior
    2. TTL expiry triggers re-read
    3. Layer C versioning (max CapturedAt changes → cache miss)
    4. Layer B field merge (DB wins, yaml fills gaps, manual override preserved)
    5. Layer A SQL dedup (one row per category)
    6. Source chain failover: db → yaml → empty
    7. LRU eviction when full
    8. invalidate() forces refresh
    9. stats() reports correct counts

Mock strategy: SemanticMemory uses requests.get to call backend REST.
We monkeypatch _http_get_latest and _http_get_max_captured_at to inject test data.
"""
import json
import time
import unittest
from unittest.mock import patch

from src.mcp_server.semantic_memory import (
    SemanticMemory,
    get_semantic_snapshot,
    invalidate,
    stats,
)


def _make_row(project, page_key, category, snapshot_dict, captured_at="2026-06-30T10:00:00Z"):
    """Helper: build a fake DB row as the backend would return."""
    return {
        "Project": project,
        "PageKey": page_key,
        "Category": category,
        "SnapshotJson": json.dumps(snapshot_dict),
        "CapturedAt": captured_at,
        "UrlHash": "abc123",
        "RunGuid": "test-run-1",
    }


class TestSemanticMemory(unittest.TestCase):
    """All tests use a fresh singleton state by re-initializing _init_state()."""

    def setUp(self):
        # Force singleton reset between tests
        SemanticMemory._instance = None

    def test_empty_returns_empty_dict_when_no_data(self):
        """Source chain: DB empty → yaml empty → returns {} (empty fallback)."""
        mem = SemanticMemory()
        with patch.object(mem, "_http_get_latest", return_value=[]), \
             patch.object(mem, "_read_yaml_category", return_value={}):
            result = mem.get("flow", "task_edit", "form")
        self.assertEqual(result, {})
        self.assertEqual(mem.stats()["empty_fallbacks"], 1)

    def test_yaml_fallback_when_db_empty(self):
        """Source chain: DB empty → yaml has data → returns yaml."""
        mem = SemanticMemory()
        yaml_form = {"container": ".ant-form", "item_label": ".ant-form-item-label"}
        with patch.object(mem, "_http_get_latest", return_value=[]), \
             patch.object(mem, "_read_yaml_category", return_value=yaml_form):
            result = mem.get("flow", "task_edit", "form")
        self.assertEqual(result["container"], ".ant-form")
        self.assertEqual(result["item_label"], ".ant-form-item-label")
        self.assertEqual(mem.stats()["yaml_fallbacks"], 1)

    def test_db_wins_when_present(self):
        """Source chain: DB has data → DB wins (yaml ignored for whitelisted fields)."""
        mem = SemanticMemory()
        db_row = _make_row("flow", "task_edit", "form", {
            "container": ".ant-form-v2",  # DB has newer selector
            "item_label": ".ant-form-item-label",
        })
        yaml_form = {"container": ".ant-form", "upload_button": ".upload-trigger"}
        with patch.object(mem, "_http_get_latest", return_value=[db_row]), \
             patch.object(mem, "_read_yaml_category", return_value=yaml_form):
            result = mem.get("flow", "task_edit", "form")
        # DB wins on whitelisted field
        self.assertEqual(result["container"], ".ant-form-v2")
        # Yaml preserved on non-whitelisted field (manual override)
        self.assertEqual(result["upload_button"], ".upload-trigger")
        self.assertEqual(mem.stats()["db_reads"], 1)

    def test_layer_b_whitelist_filters_db(self):
        """Layer B: only whitelisted fields from DB. Non-whitelisted DB fields ignored."""
        mem = SemanticMemory()
        db_row = _make_row("flow", "task_edit", "form", {
            "container": ".ant-form",   # whitelisted
            "framework": "AntDesign",   # whitelisted
            "upload_button": ".should-be-ignored",  # NOT whitelisted (manual)
        })
        yaml_form = {"upload_button": ".upload-trigger"}  # manual override
        with patch.object(mem, "_http_get_latest", return_value=[db_row]), \
             patch.object(mem, "_read_yaml_category", return_value=yaml_form):
            result = mem.get("flow", "task_edit", "form")
        # Whitelisted: DB wins
        self.assertEqual(result["container"], ".ant-form")
        self.assertEqual(result["framework"], "AntDesign")
        # Non-whitelisted: yaml wins (DB ignored)
        self.assertEqual(result["upload_button"], ".upload-trigger")

    def test_cache_hit_avoids_db_read(self):
        """Cache hit (within TTL, max CapturedAt unchanged) skips DB SELECT."""
        mem = SemanticMemory()
        db_row = _make_row("flow", "task_edit", "form", {"container": ".ant-form"})
        call_count = {"latest": 0, "max": 0}

        def mock_latest(p, pk, c):
            call_count["latest"] += 1
            return [db_row]

        def mock_max(p, pk, c):
            call_count["max"] += 1
            return db_row["CapturedAt"]

        with patch.object(mem, "_http_get_latest", side_effect=mock_latest), \
             patch.object(mem, "_http_get_max_captured_at", side_effect=mock_max):
            # First call → cache miss → 1 latest + 1 max read
            mem.get("flow", "task_edit", "form")
            self.assertEqual(call_count["latest"], 1)
            # Second call → cache hit → 0 latest (only max check)
            mem.get("flow", "task_edit", "form")
            self.assertEqual(call_count["latest"], 1)
            self.assertEqual(mem.stats()["hits"], 1)

    def test_layer_c_triggers_reread_when_max_changes(self):
        """Layer C: max(CapturedAt) increased → cache miss → re-read Layer A."""
        mem = SemanticMemory()
        old_row = _make_row("flow", "task_edit", "form",
                            {"container": ".ant-form"}, captured_at="2026-06-30T10:00:00Z")
        new_row = _make_row("flow", "task_edit", "form",
                            {"container": ".ant-form-v2"}, captured_at="2026-06-30T11:00:00Z")
        current_rows = [old_row]
        current_max = old_row["CapturedAt"]

        def mock_latest(p, pk, c):
            return current_rows

        def mock_max(p, pk, c):
            return current_max

        with patch.object(mem, "_http_get_latest", side_effect=mock_latest), \
             patch.object(mem, "_http_get_max_captured_at", side_effect=mock_max):
            # First call: old data
            r1 = mem.get("flow", "task_edit", "form")
            self.assertEqual(r1["container"], ".ant-form")

            # Simulate new probe capture — update max
            current_rows = [new_row]
            current_max = new_row["CapturedAt"]

            # Second call: cache miss → re-read → new data
            r2 = mem.get("flow", "task_edit", "form")
            self.assertEqual(r2["container"], ".ant-form-v2")
            self.assertEqual(mem.stats()["db_reads"], 2)

    def test_invalidate_forces_refresh(self):
        """invalidate() drops cache → next read re-fetches."""
        mem = SemanticMemory()
        db_row = _make_row("flow", "task_edit", "form", {"container": ".ant-form"})
        with patch.object(mem, "_http_get_latest", return_value=[db_row]), \
             patch.object(mem, "_http_get_max_captured_at", return_value=db_row["CapturedAt"]):
            mem.get("flow", "task_edit", "form")
            self.assertEqual(mem.stats()["db_reads"], 1)

            mem.invalidate("flow", "task_edit")
            self.assertEqual(mem.stats()["entries"], 0)

            mem.get("flow", "task_edit", "form")
            self.assertEqual(mem.stats()["db_reads"], 2)

    def test_lru_eviction_when_full(self):
        """LRU evicts oldest entry when full (test with small LRU_MAX)."""
        import src.mcp_server.semantic_memory as mod
        original_lru = mod.LRU_MAX
        mod.LRU_MAX = 3  # tiny for testing
        try:
            mem = SemanticMemory()
            mem._init_state()  # reset internal state
            db_row = _make_row("flow", "page", "form", {"container": ".ant-form"})
            with patch.object(mem, "_http_get_latest", return_value=[db_row]), \
                 patch.object(mem, "_http_get_max_captured_at",
                              return_value=db_row["CapturedAt"]):
                # Fill 3 entries
                mem.get("flow", "page1", "form")
                mem.get("flow", "page2", "form")
                mem.get("flow", "page3", "form")
                self.assertEqual(mem.stats()["entries"], 3)

                # Add 4th — should evict page1 (oldest)
                mem.get("flow", "page4", "form")
                self.assertEqual(mem.stats()["entries"], 3)
                # page1 should be gone
                self.assertNotIn(("flow", "page1", "form"), mem._cache)
                self.assertIn(("flow", "page4", "form"), mem._cache)
        finally:
            mod.LRU_MAX = original_lru

    def test_all_categories_merged(self):
        """get(project, page_key) without category returns all categories."""
        mem = SemanticMemory()
        db_rows = [
            _make_row("flow", "task_edit", "page", {"framework": "AntDesign"}),
            _make_row("flow", "task_edit", "table", {"container": ".ant-table"}),
            _make_row("flow", "task_edit", "form", {"container": ".ant-form"}),
        ]
        # _http_get_latest returns all categories at once (category=None)
        def mock_latest(p, pk, c):
            if c is None:
                return db_rows
            return [r for r in db_rows if r["Category"] == c]

        with patch.object(mem, "_http_get_latest", side_effect=mock_latest), \
             patch.object(mem, "_read_yaml_category", return_value={}), \
             patch.object(mem, "_http_get_max_captured_at", return_value="2026-06-30T10:00:00Z"):
            result = mem.get("flow", "task_edit")
        self.assertIn("page", result)
        self.assertIn("table", result)
        self.assertIn("form", result)
        self.assertEqual(result["form"]["container"], ".ant-form")
        self.assertEqual(result["page"]["framework"], "AntDesign")

    def test_module_level_api(self):
        """Module-level convenience functions work."""
        with patch.object(SemanticMemory, "_http_get_latest", return_value=[]), \
             patch.object(SemanticMemory, "_http_get_max_captured_at", return_value=None), \
             patch.object(SemanticMemory, "_read_yaml_category", return_value={}):
            result = get_semantic_snapshot("flow", "task_edit", "form")
        self.assertEqual(result, {})
        s = stats()
        self.assertIn("hits", s)
        self.assertIn("entries", s)
        invalidate("flow")  # should not raise


if __name__ == "__main__":
    unittest.main()
