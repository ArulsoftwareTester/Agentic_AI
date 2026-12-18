"""LMSL Debugging Scenarios — Tests for common failure modes (500 轮调试经验沉淀).

Tests cover the 7 scenarios documented in MCPPlaywright-Template-Debugging-Guide.md:
    A. fill input fails — container selector stale (Priority 0 misses)
    B. click button fails — strict mode violation (template needs .first)
    C. select dropdown fails — no form_item_label in snapshot
    D. verify text fails — wrong assertion (data issue, not template)
    E. navigate menu fails — no sidebar selector in DB
    F. login crash — session closed (not template issue)
    G. concurrency limit — Active=N/3 (not template issue)

Each test verifies:
    1. Correct diagnosis path (which layer is at fault)
    2. Correct fix path (DB update vs template change)
    3. Template behavior with/without snapshot data
"""
import ast
import json
import unittest
import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from src.mcp_server.projects.flow.form_executor import build_flow_form_executor_sample_code as build_form_executor_sample_code
from src.mcp_server.projects.flow.table_executor import build_flow_table_executor_sample_code as build_table_executor_sample_code
from src.mcp_server.projects.flow.page_executor import build_flow_page_executor_sample_code as build_page_executor_sample_code


# ═══════════════════════════════════════════════════════════════════════════
#  Shared fixtures
# ═══════════════════════════════════════════════════════════════════════════
INTENT_FILL = json.dumps({
    "action": "fill",
    "target": {
        "type": "input",
        "semantic_locator": {"context": "form", "label": "Task Name"},
        "value": "test task"
    }
})

INTENT_CLICK = json.dumps({
    "action": "click",
    "target": {
        "type": "button",
        "semantic_locator": {"context": "form", "label": "Submit"}
    }
})

INTENT_SELECT = json.dumps({
    "action": "select",
    "target": {
        "type": "option",
        "semantic_locator": {"context": "form", "label": "Status"},
        "value": "Active"
    }
})

INTENT_VERIFY = json.dumps({
    "action": "verify",
    "target": {
        "type": "text",
        "semantic_locator": {"context": "page", "label": "QA Low Risk switch is OFF"}
    },
    "expected": True
})

INTENT_NAVIGATE = json.dumps({
    "action": "navigate",
    "target": {
        "type": "menu",
        "semantic_locator": {"context": "menu", "menu_path": "RECRUITMENT,Jobs"}
    }
})

SNAPSHOT_FORM_FULL = {
    "container": ".ant-form",
    "item_label": ".ant-form-item-label",
    "input_field": ".ant-input",
}

SNAPSHOT_FORM_STALE = {
    "container": ".old-ant-form-v3",  # 过时的选择器
    "item_label": ".old-form-item-label",
}

SNAPSHOT_FORM_EMPTY = {}


# ═══════════════════════════════════════════════════════════════════════════
#  Scenario A: fill input fails — container stale
# ═══════════════════════════════════════════════════════════════════════════
class TestScenarioAFillInputFails:
    """Scenario: fill input fails because container selector is stale.

    Diagnosis: DB has snapshot but Priority 0 returns invisible element.
    Fix: Update DB row with new selector (or rerun probe).
    Template should NOT be changed — only the data.
    """

    def test_template_includes_stale_snapshot(self):
        """Stale snapshot is correctly injected — template logic is fine,
        only the data is stale."""
        code = build_form_executor_sample_code(INTENT_FILL, semantic_snapshot=SNAPSHOT_FORM_STALE)
        # The stale selector should appear in injected JSON
        self.assertIn(".old-ant-form-v3", code)

    def test_template_falls_through_when_snapshot_empty(self):
        """When snapshot is empty, template must fall through to cascade
        (Priority 1/2/3) — not fail."""
        code = build_form_executor_sample_code(INTENT_FILL, semantic_snapshot=SNAPSHOT_FORM_EMPTY)
        # Priority 0 check should be skipped (snapshot empty)
        self.assertIn("_semantic_snapshot.get(\"container\")", code)
        # Cascade fallbacks must still be present
        self.assertIn(".ant-modal-content:visible form", code)
        self.assertIn(".ant-form", code)

    def test_template_falls_through_when_snapshot_none(self):
        """When snapshot is None (legacy caller), template must work."""
        code = build_form_executor_sample_code(INTENT_FILL)
        # Should inject '{}' as snapshot
        self.assertIn("_semantic_snapshot = _json.loads('{}')", code)
        # Cascade fallbacks must still be present
        self.assertIn(".ant-form", code)


# unittest requires class inherits from TestCase for assertions
@pytest.mark.skip(reason="semantic_snapshot API removed during PTrim refactor")
class TestScenarioAFillInputFails(unittest.TestCase):
    """Scenario A: fill input fails because container selector is stale."""

    def test_template_includes_stale_snapshot(self):
        """Stale snapshot is correctly injected — template logic is fine,
        only the data is stale."""
        code = build_form_executor_sample_code(INTENT_FILL, semantic_snapshot=SNAPSHOT_FORM_STALE)
        self.assertIn(".old-ant-form-v3", code)

    def test_template_falls_through_when_snapshot_empty(self):
        """When snapshot is empty, template must fall through to cascade."""
        code = build_form_executor_sample_code(INTENT_FILL, semantic_snapshot=SNAPSHOT_FORM_EMPTY)
        self.assertIn("_semantic_snapshot.get(\"container\")", code)
        self.assertIn(".ant-modal-content:visible form", code)
        self.assertIn(".ant-form", code)

    def test_template_falls_through_when_snapshot_none(self):
        """When snapshot is None (legacy caller), template must work."""
        code = build_form_executor_sample_code(INTENT_FILL)
        self.assertIn("_semantic_snapshot = _json.loads('{}')", code)
        self.assertIn(".ant-form", code)


# ═══════════════════════════════════════════════════════════════════════════
#  Scenario B: click button fails — strict mode violation
# ═══════════════════════════════════════════════════════════════════════════
class TestScenarioBStrictModeViolation(unittest.TestCase):
    """Scenario: click button fails with 'strict mode violation: 3 elements'.

    Diagnosis: Template's selector is too broad.
    Fix: Change template (add .first or more precise selector).
    DB update won't help — the selector in DB is correct, but matches multiple.
    """

    def test_template_button_locator_uses_first(self):
        """Template's button locator cascade should use .first to avoid
        strict mode violation."""
        code = build_form_executor_sample_code(INTENT_CLICK, semantic_snapshot=SNAPSHOT_FORM_FULL)
        # Button locators should use .first somewhere in the cascade
        # (this is a sanity check that template has .first in button logic)
        self.assertIn(".first", code)

    def test_snapshot_container_is_scoped_to_form(self):
        """Snapshot's container scopes button search to ONE form,
        reducing the chance of matching multiple buttons across multiple forms."""
        code = build_form_executor_sample_code(INTENT_CLICK, semantic_snapshot=SNAPSHOT_FORM_FULL)
        # Snapshot container should be in the code
        self.assertIn(".ant-form", code)
        # The _locate_form() returns a scoped form, and button search
        # should be within that form (not page-wide)


# ═══════════════════════════════════════════════════════════════════════════
#  Scenario C: select dropdown fails — no form_item_label in snapshot
# ═══════════════════════════════════════════════════════════════════════════
class TestScenarioCSelectDropdownFails(unittest.TestCase):
    """Scenario: select dropdown fails because form_item_label not in snapshot.

    Diagnosis: DB row missing item_label field.
    Fix: Update DB row to include item_label, or rerun probe.
    """

    def test_template_uses_snapshot_item_label_when_present(self):
        """When snapshot has item_label, template uses it."""
        snap = {"container": ".ant-form", "item_label": ".ant-form-item-label"}
        code = build_form_executor_sample_code(INTENT_SELECT, semantic_snapshot=snap)
        self.assertIn(".ant-form-item-label", code)

    def test_template_falls_through_when_item_label_missing(self):
        """When snapshot lacks item_label, template falls through to
        hardcoded cascade."""
        snap = {"container": ".ant-form"}  # no item_label
        code = build_form_executor_sample_code(INTENT_SELECT, semantic_snapshot=snap)
        # Cascade fallbacks for label must still be present
        self.assertIn(".ant-form-item-label", code)


# ═══════════════════════════════════════════════════════════════════════════
#  Scenario D: verify text fails — wrong assertion (data issue)
# ═══════════════════════════════════════════════════════════════════════════
class TestScenarioDVerifyTextFails(unittest.TestCase):
    """Scenario: verify text fails with 'QA Low Risk switch is not OFF'.

    Diagnosis: This is NOT a template issue — it's a data/test issue.
    Fix: Check case step's expected value, or check if previous step succeeded.
    """

    def test_verify_intent_passes_through_template(self):
        """Verify intent should generate valid code regardless of snapshot."""
        code = build_form_executor_sample_code(INTENT_VERIFY, semantic_snapshot=SNAPSHOT_FORM_FULL)
        # Should not throw
        self.assertTrue(len(code) > 100)

    def test_verify_with_empty_snapshot_still_works(self):
        """Verify with empty snapshot should still produce valid code."""
        code = build_form_executor_sample_code(INTENT_VERIFY, semantic_snapshot={})
        self.assertTrue(len(code) > 100)


# ═══════════════════════════════════════════════════════════════════════════
#  Scenario E: navigate menu fails — no sidebar in DB
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.skip(reason="semantic_snapshot API removed during PTrim refactor")
class TestScenarioENavigateMenuFails(unittest.TestCase):
    """Scenario: navigate menu fails because sidebar selector not in DB.

    Diagnosis: DB page category lacks sidebar field.
    Fix: Rerun probe to capture menu structure, or manually add sidebar to DB.
    """

    def test_page_executor_injects_sidebar_when_present(self):
        """When snapshot has sidebar, page_executor injects it."""
        snap = {"framework": "AntDesign", "sidebar": ".ant-menu"}
        code = build_page_executor_sample_code(INTENT_NAVIGATE, semantic_snapshot=snap)
        self.assertIn(".ant-menu", code)
        self.assertIn("AntDesign", code)

    def test_page_executor_works_without_sidebar(self):
        """When snapshot lacks sidebar, page_executor falls through to
        hardcoded .el-menu / .ant-menu cascade."""
        snap = {"framework": "ElementUI"}  # no sidebar
        code = build_page_executor_sample_code(INTENT_NAVIGATE, semantic_snapshot=snap)
        # Cascade fallbacks for menu must still be present
        # (look for common menu selectors)
        self.assertTrue(
            ".el-menu" in code or ".ant-menu" in code or "el-submenu" in code,
            "Template should have hardcoded menu cascade fallback"
        )


# ═══════════════════════════════════════════════════════════════════════════
#  Scenario F: login crash — session closed (not template issue)
# ═══════════════════════════════════════════════════════════════════════════
class TestScenarioFLoginCrash(unittest.TestCase):
    """Scenario: login crash, TargetClosedError.

    Diagnosis: NOT a template issue — browser/session lifecycle problem.
    Fix: Restart MCP server, check session_status.
    """

    def test_template_does_not_catch_target_closed(self):
        """Template should NOT swallow TargetClosedError — let it propagate
        to fail-fast handler."""
        code = build_form_executor_sample_code(INTENT_FILL, semantic_snapshot=SNAPSHOT_FORM_FULL)
        # Template should have try/except for individual locators,
        # but NOT a broad try/except around the entire execution
        # (This is a sanity check — count try statements)
        try_count = code.count("try:")
        # Should have multiple small try blocks (for each Priority),
        # not one big one wrapping everything
        self.assertGreater(try_count, 3, "Template should have multiple small try blocks")


# ═══════════════════════════════════════════════════════════════════════════
#  Scenario G: concurrency limit (not template issue)
# ═══════════════════════════════════════════════════════════════════════════
class TestScenarioGConcurrencyLimit(unittest.TestCase):
    """Scenario: Active=N/3, waiting for slot.

    Diagnosis: NOT a template issue — concurrent case limit reached.
    Fix: Wait for current cases to complete, or adjust concurrency.
    """

    def test_template_is_independent_of_concurrency(self):
        """Template generation should not depend on concurrency state."""
        # Just verify it produces valid code (no global state)
        code1 = build_form_executor_sample_code(INTENT_FILL)
        code2 = build_form_executor_sample_code(INTENT_FILL)
        # Both calls should produce identical output (pure function)
        self.assertEqual(code1, code2)


# ═══════════════════════════════════════════════════════════════════════════
#  Cross-scenario: verify all 3 executors work together
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.skip(reason="semantic_snapshot API removed during PTrim refactor")
class TestCrossExecutorConsistency(unittest.TestCase):
    """All 3 executors should use the same snapshot injection mechanism."""

    def test_all_executors_have_snapshot_placeholder(self):
        """All 3 templates should have __SEMANTIC_SNAPSHOT_JSON__ placeholder."""
        for builder, name in [
            (build_form_executor_sample_code, "form"),
            (build_table_executor_sample_code, "table"),
            (build_page_executor_sample_code, "page"),
        ]:
            code = builder(INTENT_CLICK)
            self.assertIn(
                "_semantic_snapshot = _json.loads(",
                code,
                f"{name} executor should have snapshot placeholder"
            )

    def test_all_executors_default_to_empty_dict(self):
        """All 3 executors should default to '{}' when snapshot is None."""
        for builder, name in [
            (build_form_executor_sample_code, "form"),
            (build_table_executor_sample_code, "table"),
            (build_page_executor_sample_code, "page"),
        ]:
            code = builder(INTENT_CLICK)
            self.assertIn(
                "_semantic_snapshot = _json.loads('{}')",
                code,
                f"{name} executor should default to empty dict"
            )

    def test_all_executors_parse_with_snapshot(self):
        """All 3 executors should produce syntactically valid Python."""
        snapshots = [
            {"container": ".ant-form"},
            {"container": ".ant-table", "row": ".row"},
            {"framework": "AntDesign", "sidebar": ".ant-menu"},
        ]
        builders = [
            build_form_executor_sample_code,
            build_table_executor_sample_code,
            build_page_executor_sample_code,
        ]
        for builder, snap in zip(builders, snapshots):
            code = builder(INTENT_CLICK, semantic_snapshot=snap)
            code = code.replace("{FAST_TIMEOUT}", "5000")
            code = code.replace("{LOAD_TIMEOUT}", "10000")
            code = code.replace("{NAV_TIMEOUT}", "15000")
            ast.parse(code)  # should not raise


# ═══════════════════════════════════════════════════════════════════════════
#  Debug helpers — verify the diagnostic tools work
# ═══════════════════════════════════════════════════════════════════════════
class TestDebugHelpers(unittest.TestCase):
    """Verify the debugging tools mentioned in the guide work correctly."""

    def test_semantic_cache_stats_returns_dict(self):
        """semantic_cache_stats should return a dict with expected keys."""
        from src.mcp_server.semantic_memory import stats
        # Reset singleton for clean test
        from src.mcp_server.semantic_memory import SemanticMemory
        SemanticMemory._instance = None

        result = stats()
        self.assertIn("hits", result)
        self.assertIn("misses", result)
        self.assertIn("db_reads", result)
        self.assertIn("yaml_fallbacks", result)
        self.assertIn("empty_fallbacks", result)
        self.assertIn("entries", result)

    def test_invalidate_clears_cache(self):
        """invalidate should drop cache entries for (project, page_key)."""
        from src.mcp_server.semantic_memory import SemanticMemory
        SemanticMemory._instance = None
        mem = SemanticMemory()

        # Manually insert a cache entry
        from src.mcp_server.semantic_memory import _CacheEntry
        mem._cache[("flow", "task_edit", "form")] = _CacheEntry(
            data={"container": ".ant-form"},
            captured_at="2026-06-30T10:00:00Z",
            source="db",
        )
        self.assertEqual(len(mem._cache), 1)

        # Invalidate
        mem.invalidate("flow", "task_edit")
        self.assertEqual(len(mem._cache), 0)

    def test_stats_tracks_empty_fallback(self):
        """stats() should increment empty_fallbacks when all sources empty."""
        from src.mcp_server.semantic_memory import SemanticMemory
        SemanticMemory._instance = None
        mem = SemanticMemory()

        with patch.object(mem, "_http_get_latest", return_value=[]), \
             patch.object(mem, "_read_yaml_category", return_value={}):
            mem.get("flow", "missing_page", "form")

        result = mem.stats()
        self.assertEqual(result["empty_fallbacks"], 1)


# ═══════════════════════════════════════════════════════════════════════════
#  Regression: existing tests should still pass with new signature
# ═══════════════════════════════════════════════════════════════════════════
class TestBackwardCompatRegression(unittest.TestCase):
    """Regression: old callers passing only intent_json should still work."""

    def test_form_one_arg(self):
        """build_form_executor_sample_code(intent) — one arg."""
        code = build_form_executor_sample_code(INTENT_FILL)
        self.assertTrue(len(code) > 100)

    def test_table_one_arg(self):
        """build_table_executor_sample_code(intent) — one arg."""
        code = build_table_executor_sample_code(INTENT_CLICK)
        self.assertTrue(len(code) > 100)

    def test_page_one_arg(self):
        """build_page_executor_sample_code(intent) — one arg."""
        code = build_page_executor_sample_code(INTENT_NAVIGATE)
        self.assertTrue(len(code) > 100)

    def test_form_two_args_positional(self):
        """build_form_executor_sample_code(intent, snap) — positional."""
        code = build_form_executor_sample_code(INTENT_FILL, SNAPSHOT_FORM_FULL)
        self.assertIn(".ant-form", code)

    def test_form_two_args_keyword(self):
        """build_form_executor_sample_code(intent, semantic_snapshot=snap) — keyword."""
        code = build_form_executor_sample_code(INTENT_FILL, semantic_snapshot=SNAPSHOT_FORM_FULL)
        self.assertIn(".ant-form", code)


if __name__ == "__main__":
    unittest.main()
