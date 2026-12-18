"""Contract pin tests for census_probe (spec migrate-census-probe-async Task 1).

Freezes the EXTERNAL contract of the census probe BEFORE the sync->async
migration so any accidental drift is caught immediately:
  - run_census signature (exactly 4 params, names frozen)
  - run_census return dict key fields (via the playwright-not-installed
    fallback path — behavioral, no browser needed)
  - _empty_inventory / _empty_test_points structure
    (skipped / skip_reason / login_succeeded)
  - artifact filenames (runtime_dom_inventory.json / test_points.json /
    storage_state.json)

These pins must stay green both pre- and post-migration (Task 3). The
_call_run_census helper drives run_census across the sync/async boundary so
the same behavioral assertions hold on both sides.
"""
import asyncio
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import semantic_harness._12_runtime_probe.census_probe as census_probe
import semantic_harness._12_runtime_probe.census_auth as census_auth
from semantic_harness._12_runtime_probe.census_probe import (
    _empty_inventory,
    _empty_test_points,
    _write_inventory,
    _write_test_points,
    run_census,
)


def _call_run_census(config, element_registry, static_probe_results, nav_menu_inventory):
    """Call run_census regardless of whether it is sync or async (Task 3)."""
    if inspect.iscoroutinefunction(run_census):
        return asyncio.run(
            run_census(config, element_registry, static_probe_results, nav_menu_inventory)
        )
    return run_census(config, element_registry, static_probe_results, nav_menu_inventory)


def _pin_config(output_dir: Path) -> SimpleNamespace:
    """Minimal config stub satisfying run_census's fallback paths."""
    return SimpleNamespace(project_name="contract_pin_project", output_dir=output_dir)


class TestRunCensusSignature(unittest.TestCase):
    """Pin the frozen external signature (containment guarantee #1)."""

    def test_run_census_has_exactly_four_params_with_frozen_names(self):
        sig = inspect.signature(run_census)
        self.assertEqual(
            list(sig.parameters),
            ["config", "element_registry", "static_probe_results", "nav_menu_inventory"],
        )

    def test_run_census_has_no_var_args_or_var_kwargs(self):
        sig = inspect.signature(run_census)
        for param in sig.parameters.values():
            self.assertNotIn(
                param.kind,
                (param.VAR_POSITIONAL, param.VAR_KEYWORD),
                "run_census must keep an explicit 4-param signature",
            )


class TestEmptyArtifactStructures(unittest.TestCase):
    """Pin _empty_inventory / _empty_test_points schemas (skip semantics)."""

    def test_empty_inventory_schema(self):
        inv = _empty_inventory("pin_project", login_succeeded=True)
        self.assertEqual(
            set(inv),
            {"project", "probe_time", "login_succeeded", "pages", "skipped", "skip_reason"},
        )
        self.assertEqual(inv["project"], "pin_project")
        self.assertTrue(inv["login_succeeded"])
        self.assertEqual(inv["pages"], {})
        self.assertTrue(inv["skipped"])
        self.assertIn("skip_reason", inv)

    def test_empty_test_points_schema(self):
        tp = _empty_test_points("pin_project", login_succeeded=False)
        self.assertEqual(
            set(tp),
            {
                "project", "probe_time", "login_succeeded", "total_test_points",
                "test_points", "skipped", "skip_reason",
            },
        )
        self.assertEqual(tp["project"], "pin_project")
        self.assertFalse(tp["login_succeeded"])
        self.assertEqual(tp["total_test_points"], 0)
        self.assertEqual(tp["test_points"], [])
        self.assertTrue(tp["skipped"])
        self.assertIn("skip_reason", tp)


class TestArtifactFilenames(unittest.TestCase):
    """Pin the on-disk artifact filenames (containment guarantee #2)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_dir = Path(self._tmp.name)

    def test_write_inventory_creates_runtime_dom_inventory_json(self):
        _write_inventory(_empty_inventory("pin_project"), self.tmp_dir)
        path = self.tmp_dir / "runtime_dom_inventory.json"
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["project"], "pin_project")

    def test_write_test_points_creates_test_points_json(self):
        _write_test_points(_empty_test_points("pin_project"), self.tmp_dir)
        path = self.tmp_dir / "test_points.json"
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["project"], "pin_project")

    def test_storage_state_filename_referenced_in_module(self):
        # storage_state.json is built inline in run_census (context storage
        # save path) — pin the filename via module source.
        source = inspect.getsource(census_probe)
        self.assertIn("storage_state.json", source)


class TestRunCensusFallbackReturnContract(unittest.TestCase):
    """Pin run_census's return dict via the playwright-unavailable fallback.

    This path needs no browser and no SUT: it exercises the real run_census
    entry (signature + return semantics + artifact writes) end to end.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp_dir = Path(self._tmp.name)

    def test_playwright_unavailable_returns_skipped_inventory_and_writes_artifacts(self):
        config = _pin_config(self.tmp_dir)
        with patch.object(census_probe, "PLAYWRIGHT_AVAILABLE", False):
            inventory = _call_run_census(config, [], {}, {})
        self.assertIsInstance(inventory, dict)
        for key in ("project", "probe_time", "login_succeeded", "pages", "skipped", "skip_reason"):
            self.assertIn(key, inventory)
        self.assertTrue(inventory["skipped"])
        self.assertEqual(inventory["skip_reason"], "playwright_not_installed")
        self.assertFalse(inventory["login_succeeded"])
        self.assertEqual(inventory["project"], "contract_pin_project")
        # Both artifacts written with the frozen filenames.
        inv_path = self.tmp_dir / "runtime_dom_inventory.json"
        tp_path = self.tmp_dir / "test_points.json"
        self.assertTrue(inv_path.exists())
        self.assertTrue(tp_path.exists())
        tp = json.loads(tp_path.read_text(encoding="utf-8"))
        self.assertTrue(tp["skipped"])
        self.assertEqual(tp["skip_reason"], "playwright_not_installed")


class TestAsyncMigrationPins(unittest.TestCase):
    """Source/coroutine pins for the Task 3 sync->async migration (SubTask 3.4).

    These pins freeze the async SHAPE of the migrated module so a regression
    back to the sync Playwright API fails immediately:
      - module source references async_playwright and never sync_playwright
      - run_census is a coroutine function
      - both census_auth providers expose an async ensure_authenticated
    """

    def test_module_source_has_no_sync_playwright_reference(self):
        # AST-based (word "sync_playwright" is a substring of
        # "async_playwright", so a naive text search would self-fail).
        import ast
        source = inspect.getsource(census_probe)
        tree = ast.parse(source)
        referenced = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                referenced.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                referenced.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.Attribute):
                referenced.append(node.attr)
            elif isinstance(node, ast.Name):
                referenced.append(node.id)
        self.assertNotIn(
            "sync_playwright", referenced,
            "census_probe must not reference the sync Playwright API",
        )

    def test_module_source_references_async_playwright(self):
        import ast
        source = inspect.getsource(census_probe)
        tree = ast.parse(source)
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "playwright.async_api":
                imported.extend(alias.name for alias in node.names)
        self.assertIn("async_playwright", imported)

    def test_run_census_is_coroutine_function(self):
        self.assertTrue(
            inspect.iscoroutinefunction(census_probe.run_census),
            "run_census must be async def after the Task 3 migration",
        )

    def test_auth_provider_ensure_authenticated_methods_are_coroutine_functions(self):
        self.assertTrue(
            inspect.iscoroutinefunction(census_auth.LegacyAuthProvider.ensure_authenticated),
            "LegacyAuthProvider.ensure_authenticated must be async",
        )
        self.assertTrue(
            inspect.iscoroutinefunction(census_auth.AdapterLoginProvider.ensure_authenticated),
            "AdapterLoginProvider.ensure_authenticated must be async",
        )


if __name__ == "__main__":
    unittest.main()
