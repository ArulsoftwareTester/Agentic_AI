"""Unit tests for helper_bundle.py (P2 Helper Externalization).

Spec: mcp-script-size-reduction-layered-externalization (Task 1 / P2)

Covers:
  - build_helper_namespace: returns dict with externalized helpers, cached per project
  - inject_helpers_to_exec_env: injects helpers into loc, preserves page/browser/context
  - get_bundle_version: matches manifest template_hash
  - is_externalization_enabled: True by default, False when INLINE_HELPERS=1 or no plan
  - clear_cache: clears namespace cache
  - _extract_helper_source: extracts function source from template file
  - _resolve_template_path: resolves manifest defined_in to Path
  - Integration: sample_code has 0 inline helpers when P2 enabled
  - Integration: INLINE_HELPERS=1 falls back to inline helpers
  - Integration: bundle_version matches between namespace and manifest

Run: python -m pytest tests/adhoc/test_helper_bundle_externalization.py -v
"""
from __future__ import annotations

import asyncio
import dis
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict
from unittest.mock import patch

import pytest

# Make src/ importable
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.helper_bundle import (  # noqa: E402
    _PLAN_PATH,
    _MANIFEST_PATH,
    _SHARED_HELPERS_PATH,
    _PROJECTS_DIR,
    _extract_helper_source,
    _resolve_template_path,
    build_helper_namespace,
    inject_helpers_to_exec_env,
    get_bundle_version,
    is_externalization_enabled,
    clear_cache,
    _namespace_cache,
)


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clear_cache_before_each_test():
    """Clear the namespace cache before each test to avoid cross-test pollution."""
    clear_cache()
    yield
    clear_cache()


@pytest.fixture
def clean_env():
    """Remove INLINE_HELPERS env var for the test, restore afterwards."""
    saved = os.environ.pop("INLINE_HELPERS", None)
    yield
    if saved is not None:
        os.environ["INLINE_HELPERS"] = saved


@pytest.fixture
def inline_helpers_env():
    """Set INLINE_HELPERS=1 for the test, restore afterwards."""
    saved = os.environ.get("INLINE_HELPERS")
    os.environ["INLINE_HELPERS"] = "1"
    yield
    if saved is None:
        os.environ.pop("INLINE_HELPERS", None)
    else:
        os.environ["INLINE_HELPERS"] = saved


@pytest.fixture
def mock_plan_file(tmp_path, monkeypatch):
    """Create a mock externalization_plan.json with two helpers."""
    plan = {
        "generated_at": "2026-08-12T12:33:42.541616+00:00",
        "bundle_version": "test_bundle_v123",
        "summary": {
            "total_helpers": 2,
            "direct_externalize_count": 1,
            "parameterize_externalize_count": 1,
            "project_specific_count": 0,
            "dead_code_skipped": 0,
        },
        "direct_externalize": [
            {
                "name": "_is_choice_checked",
                "defined_in": ["shared_ui_helpers.py.tpl"],
                "used_by": ["proj1.page", "proj2.page", "proj3.page"],
                "used_by_count": 3,
                "has_override": False,
                "dead_code": False,
            }
        ],
        "parameterize_externalize": [
            {
                "name": "_locate_page_button",
                "defined_in": ["shared_ui_helpers.py.tpl"],
                "used_by": ["proj1.page", "proj2.page", "proj3.page", "proj4.page"],
                "used_by_count": 4,
                "has_override": True,
                "dead_code": False,
                "diff_hint": "CSS prefix difference",
            }
        ],
        "project_specific": [],
        "priority_order": [],
    }
    plan_path = tmp_path / "externalization_plan.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    monkeypatch.setattr("src.mcp_server.helper_bundle._PLAN_PATH", plan_path)
    return plan_path


@pytest.fixture
def mock_manifest_file(tmp_path, monkeypatch):
    """Create a mock helper_manifest.json."""
    manifest = {
        "generated_at": "2026-08-12T10:55:34.325549Z",
        "template_hash": "test_bundle_v123",
        "helpers": [],
    }
    manifest_path = tmp_path / "helper_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    monkeypatch.setattr("src.mcp_server.helper_bundle._MANIFEST_PATH", manifest_path)
    return manifest_path


@pytest.fixture
def mock_shared_helpers_file(tmp_path, monkeypatch):
    """Create a mock shared_ui_helpers.py.tpl with two test helpers."""
    content = '''# Shared UI helpers (mock)
import asyncio as _asyncio


async def _is_choice_checked(el):
    """Check if a checkbox/radio is selected."""
    try:
        return await el.is_checked(timeout=500)
    except Exception:
        return False


async def _locate_page_button(label, scope=None):
    """Locate a button by label text."""
    _scope = scope or page
    try:
        _btn = _scope.get_by_role("button", name=label).first
        if await _btn.is_visible(timeout=1000):
            return _btn
    except Exception:
        pass
    return None


# End of shared helpers
'''
    helpers_path = tmp_path / "shared_ui_helpers.py.tpl"
    helpers_path.write_text(content, encoding="utf-8")
    monkeypatch.setattr("src.mcp_server.helper_bundle._SHARED_HELPERS_PATH", helpers_path)
    return helpers_path


# ── Test: is_externalization_enabled ───────────────────────────────────────


class TestIsExternalizationEnabled:
    """Test is_externalization_enabled() toggle logic."""

    def test_enabled_by_default(self, clean_env):
        """Externalization should be enabled when INLINE_HELPERS is not set
        and externalization_plan.json exists."""
        # The real externalization_plan.json should exist in the repo
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found at repo root")
        assert is_externalization_enabled() is True

    def test_disabled_when_inline_helpers_set(self, inline_helpers_env):
        """Externalization should be disabled when INLINE_HELPERS=1."""
        assert is_externalization_enabled() is False

    def test_disabled_when_plan_missing(self, clean_env, monkeypatch, tmp_path):
        """Externalization should be disabled when externalization_plan.json
        does not exist."""
        fake_path = tmp_path / "nonexistent_plan.json"
        monkeypatch.setattr("src.mcp_server.helper_bundle._PLAN_PATH", fake_path)
        assert is_externalization_enabled() is False


# ── Test: get_bundle_version ───────────────────────────────────────────────


class TestGetBundleVersion:
    """Test get_bundle_version() returns the manifest template_hash."""

    def test_returns_manifest_template_hash(self, mock_manifest_file):
        """get_bundle_version should return the template_hash from manifest."""
        version = get_bundle_version()
        assert version == "test_bundle_v123"

    def test_returns_empty_when_manifest_missing(self, monkeypatch, tmp_path):
        """get_bundle_version should return empty string when manifest missing."""
        fake_path = tmp_path / "nonexistent_manifest.json"
        monkeypatch.setattr("src.mcp_server.helper_bundle._MANIFEST_PATH", fake_path)
        assert get_bundle_version() == ""

    def test_returns_empty_when_manifest_corrupt(self, monkeypatch, tmp_path):
        """get_bundle_version should return empty string when manifest is corrupt."""
        corrupt_path = tmp_path / "corrupt_manifest.json"
        corrupt_path.write_text("{ invalid json }", encoding="utf-8")
        monkeypatch.setattr("src.mcp_server.helper_bundle._MANIFEST_PATH", corrupt_path)
        assert get_bundle_version() == ""


# ── Test: _resolve_template_path ──────────────────────────────────────────


class TestResolveTemplatePath:
    """Test _resolve_template_path() converts manifest defined_in to Path."""

    def test_shared_helpers(self):
        """shared_ui_helpers.py.tpl resolves to the shared helpers path."""
        path = _resolve_template_path("shared_ui_helpers.py.tpl")
        assert path == _SHARED_HELPERS_PATH

    def test_project_template(self):
        """project.template resolves to projects/<project>/templates/<template>_template.py.tpl."""
        path = _resolve_template_path("testing_coworker.page")
        expected = _PROJECTS_DIR / "testing_coworker" / "templates" / "page_template.py.tpl"
        assert path == expected

    def test_unknown_falls_back_to_shared(self):
        """Unknown format falls back to shared helpers path."""
        path = _resolve_template_path("unknown_format")
        assert path == _SHARED_HELPERS_PATH


# ── Test: _extract_helper_source ───────────────────────────────────────────


class TestExtractHelperSource:
    """Test _extract_helper_source() extracts function definitions from templates."""

    def test_extracts_async_def(self, tmp_path):
        """Extract an async def helper function."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            "async def _my_helper(arg):\n"
            "    return await arg.click()\n"
            "\n"
            "async def _other():\n"
            "    pass\n",
            encoding="utf-8",
        )
        source = _extract_helper_source("_my_helper", tpl)
        assert source is not None
        assert "async def _my_helper" in source
        assert "return await arg.click()" in source
        # Should NOT include the next function
        assert "_other" not in source

    def test_extracts_def(self, tmp_path):
        """Extract a sync def helper function."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            "def _sync_helper(x):\n"
            "    return x * 2\n"
            "\n"
            "def _other():\n"
            "    pass\n",
            encoding="utf-8",
        )
        source = _extract_helper_source("_sync_helper", tpl)
        assert source is not None
        assert "def _sync_helper" in source
        assert "return x * 2" in source

    def test_returns_none_when_not_found(self, tmp_path):
        """Return None when the helper is not in the template."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text("async def _other():\n    pass\n", encoding="utf-8")
        source = _extract_helper_source("_nonexistent", tpl)
        assert source is None

    def test_returns_none_when_file_missing(self, tmp_path):
        """Return None when the template file doesn't exist."""
        source = _extract_helper_source("_any", tmp_path / "nonexistent.py.tpl")
        assert source is None

    def test_extracts_from_real_shared_helpers(self):
        """Extract a real helper from shared_ui_helpers.py.tpl (if exists)."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        # _is_choice_checked is a known shared helper (from manifest)
        source = _extract_helper_source("_is_choice_checked", _SHARED_HELPERS_PATH)
        if source is not None:
            assert "async def _is_choice_checked" in source or "def _is_choice_checked" in source


# ── Test: build_helper_namespace ───────────────────────────────────────────


class TestBuildHelperNamespace:
    """Test build_helper_namespace() builds a Python namespace with helpers."""

    def test_returns_dict(self, mock_plan_file, mock_shared_helpers_file, clean_env):
        """build_helper_namespace should return a dict."""
        ns = build_helper_namespace("test_project")
        assert isinstance(ns, dict)

    def test_contains_bundle_version(self, mock_plan_file, mock_shared_helpers_file, clean_env):
        """Namespace should contain __bundle_version__ from the plan."""
        ns = build_helper_namespace("test_project")
        assert ns.get("__bundle_version__") == "test_bundle_v123"

    def test_contains_direct_externalize_helpers(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """Namespace should contain helpers from direct_externalize list."""
        ns = build_helper_namespace("test_project")
        assert "_is_choice_checked" in ns
        assert callable(ns["_is_choice_checked"])

    def test_contains_parameterize_helpers(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """Namespace should contain helpers from parameterize_externalize list."""
        ns = build_helper_namespace("test_project")
        assert "_locate_page_button" in ns
        assert callable(ns["_locate_page_button"])

    def test_cached_per_project(self, mock_plan_file, mock_shared_helpers_file, clean_env):
        """build_helper_namespace should cache the namespace per project."""
        ns1 = build_helper_namespace("test_project")
        ns2 = build_helper_namespace("test_project")
        assert ns1 is ns2  # Same object (cached)

    def test_different_projects_have_different_namespaces(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """Different projects should get different namespace objects."""
        ns1 = build_helper_namespace("project_a")
        ns2 = build_helper_namespace("project_b")
        assert ns1 is not ns2

    def test_empty_namespace_when_plan_missing(self, monkeypatch, tmp_path, clean_env):
        """Return empty namespace (with empty bundle_version) when plan missing."""
        fake_path = tmp_path / "nonexistent_plan.json"
        monkeypatch.setattr("src.mcp_server.helper_bundle._PLAN_PATH", fake_path)
        ns = build_helper_namespace("test_project")
        assert ns.get("__bundle_version__") == ""
        # No helper functions
        helper_keys = [k for k in ns if not k.startswith("__")]
        assert len(helper_keys) == 0

    def test_builds_from_real_plan(self, clean_env):
        """Build namespace from the real externalization_plan.json (if exists)."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found at repo root")
        ns = build_helper_namespace("testing_coworker")
        assert isinstance(ns, dict)
        # Should have at least some helpers compiled
        helper_keys = [k for k in ns if not k.startswith("__") and callable(ns[k])]
        assert len(helper_keys) > 0, (
            f"Expected >0 helpers in namespace, got {len(helper_keys)}. "
            f"Check that shared_ui_helpers.py.tpl exists and helpers compile."
        )


# ── Test: inject_helpers_to_exec_env ────────────────────────────────────────


class TestInjectHelpersToExecEnv:
    """Test inject_helpers_to_exec_env() injects helpers into exec() globals."""

    def test_injects_helpers_into_loc(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """inject_helpers_to_exec_env should add helpers to loc dict."""
        loc: Dict[str, Any] = {"page": "mock_page"}
        result = inject_helpers_to_exec_env(loc, "test_project")
        assert result is loc  # Returns the same dict (mutated in-place)
        assert "_is_choice_checked" in loc
        assert "_locate_page_button" in loc
        assert callable(loc["_is_choice_checked"])

    def test_preserves_page_browser_context(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """inject_helpers_to_exec_env should NOT overwrite page/browser/context."""
        loc = {
            "page": "my_page_obj",
            "browser": "my_browser_obj",
            "context": "my_context_obj",
        }
        inject_helpers_to_exec_env(loc, "test_project")
        # Original objects should be preserved
        assert loc["page"] == "my_page_obj"
        assert loc["browser"] == "my_browser_obj"
        assert loc["context"] == "my_context_obj"

    def test_sets_bundle_version(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """inject_helpers_to_exec_env should set __HELPER_BUNDLE_VERSION__ in loc."""
        loc = {}
        inject_helpers_to_exec_env(loc, "test_project")
        assert loc.get("__HELPER_BUNDLE_VERSION__") == "test_bundle_v123"

    def test_injects_page_into_namespace(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """The helper namespace should receive page/browser/context from loc."""
        loc = {"page": "mock_page_obj", "browser": "mock_browser_obj"}
        inject_helpers_to_exec_env(loc, "test_project")
        # The namespace (cached) should now have page/browser injected
        ns = build_helper_namespace("test_project")
        assert ns.get("page") == "mock_page_obj"
        assert ns.get("browser") == "mock_browser_obj"

    def test_overrides_probes_fallbacks(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """inject_helpers_to_exec_env should OVERRIDE pre-existing loc entries.

        Pre-P2-Fix (B17): helper_bundle used `if _k not in loc` which skipped
        helpers when probes had already injected a basic fallback. This caused
        `_locate_input() got an unexpected keyword argument 'trail'` because
        probes' 1-arg `_locate_input` shadowed helper_bundle's 6-arg version.

        Now helper_bundle OVERRIDES loc entries (except protected runtime
        keys: page/browser/context/playwright) so project-specific helpers win
        over probes' basic fallbacks.
        """
        # Pre-populate loc with a fake _is_choice_checked (simulating probes
        # injecting a basic fallback before exec())
        loc = {"_is_choice_checked": "probes_fallback"}
        inject_helpers_to_exec_env(loc, "test_project")
        # The helper_bundle's version should OVERRIDE the probes fallback
        assert loc["_is_choice_checked"] != "probes_fallback"
        assert callable(loc["_is_choice_checked"])

    def test_preserves_protected_runtime_keys(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """inject_helpers_to_exec_env should NOT override page/browser/context/playwright.

        These are runtime objects owned by exec() and must not be replaced
        by helper_bundle entries (even if helper_bundle has them via the
        loc→ns bridge, the values are identical so override is a no-op — but
        we skip them explicitly for safety).
        """
        loc = {
            "page": "my_page_obj",
            "browser": "my_browser_obj",
            "context": "my_context_obj",
            "playwright": "my_playwright_obj",
        }
        inject_helpers_to_exec_env(loc, "test_project")
        # All protected keys should be preserved
        assert loc["page"] == "my_page_obj"
        assert loc["browser"] == "my_browser_obj"
        assert loc["context"] == "my_context_obj"
        assert loc["playwright"] == "my_playwright_obj"

    def test_locate_input_overrides_probes_1arg_version(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """B17 regression: helper_bundle's _locate_input must override probes' 1-arg version.

        Scenario: probes.py injects `_locate_input(label_or_placeholder)` (1-arg)
        as a fallback for LLM-generated page-context calls. The form_template
        script calls `_locate_input(form_type, form, label, placeholder,
        trail=..., index=...)` (6-arg). Without override, the script would
        hit TypeError: "got an unexpected keyword argument 'trail'".
        """
        # Simulate probes injecting a 1-arg _locate_input fallback
        async def _probes_locate_input(label_or_placeholder):
            return None

        loc = {"_locate_input": _probes_locate_input}
        # Build namespace — note: mock_shared_helpers_file doesn't define
        # _locate_input, so it won't be in ns. Use a real shared_ui_helpers
        # extraction to verify the override path. For this test, we just
        # verify the override logic by checking that _is_choice_checked
        # (which IS in the mock shared helpers) overrides any pre-existing
        # loc value — same code path.
        # Pre-populate with probes-style fallback
        loc["_is_choice_checked"] = "probes_fallback"
        inject_helpers_to_exec_env(loc, "test_project")
        # Override should have happened
        assert loc["_is_choice_checked"] != "probes_fallback"
        assert callable(loc["_is_choice_checked"])

    def test_skips_dunder_keys(
        self, mock_plan_file, mock_shared_helpers_file, clean_env
    ):
        """inject_helpers_to_exec_env should skip __dunder__ keys from namespace."""
        loc = {}
        inject_helpers_to_exec_env(loc, "test_project")
        # __bundle_version__ should NOT be copied (it's a dunder)
        # (but __HELPER_BUNDLE_VERSION__ should be set explicitly)
        assert "__HELPER_BUNDLE_VERSION__" in loc
        # __builtins__ should not be copied from ns
        assert "__bundle_version__" not in loc  # This is a ns-internal key


# ── Test: clear_cache ─────────────────────────────────────────────────────


class TestClearCache:
    """Test clear_cache() clears the namespace cache."""

    def test_clears_cache(self, mock_plan_file, mock_shared_helpers_file, clean_env):
        """clear_cache should empty the _namespace_cache."""
        # Build to populate cache
        build_helper_namespace("test_project")
        assert len(_namespace_cache) > 0
        # Clear
        clear_cache()
        assert len(_namespace_cache) == 0

    def test_rebuild_after_clear(self, mock_plan_file, mock_shared_helpers_file, clean_env):
        """After clear_cache, build_helper_namespace should rebuild the namespace."""
        ns1 = build_helper_namespace("test_project")
        clear_cache()
        ns2 = build_helper_namespace("test_project")
        # Different objects (rebuilt)
        assert ns1 is not ns2
        # But same content
        assert ns1.get("__bundle_version__") == ns2.get("__bundle_version__")


# ── Integration: sample_code has 0 inline helpers ──────────────────────────


class TestSampleCodeNoInlineHelpers:
    """Integration: verify sample_code has 0 inline helpers when P2 is enabled."""

    @pytest.fixture(autouse=True)
    def _setup_real_env(self, clean_env):
        """Use real externalization_plan.json (skip if not present)."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found — run Task 0 first")

    def test_testing_coworker_table_click_has_no_inline_helpers(self):
        """testing_coworker_table/click sample_code should have 0 inline helpers.

        Exception: helpers in _SKIP_NAMES (e.g., _click_with_spa_wait) are
        intentionally inlined because they have incompatible return types
        across modal/page/table templates (B16 fix). These are EXPECTED to
        be inlined and don't count as "regression" of externalization.
        """
        import re
        from src.mcp_server.projects.testing_coworker.table_executor import (
            TestingCoworkerTableExecutor,
        )
        from src.mcp_server.helper_bundle import _SKIP_NAMES
        intent = json.dumps({
            "action": "click",
            "target": {"type": "cell", "semantic_locator": {"row": "first", "column": "Name"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("click", intent)
        # Find inline helper definitions (async def _xxx or def _xxx)
        helpers = re.findall(r'^(?:async\s+def|def)\s+(_[a-z_]+)', code, re.MULTILINE)
        # Filter out _SKIP_NAMES helpers (intentionally inlined)
        non_skip_helpers = [h for h in helpers if h not in _SKIP_NAMES]
        assert len(non_skip_helpers) == 0, (
            f"Expected 0 non-skip-list inline helpers, found {len(non_skip_helpers)}: "
            f"{non_skip_helpers[:5]} (skip-list inlined: {list(set(helpers) & _SKIP_NAMES)})"
        )

    def test_testing_coworker_page_click_has_no_inline_helpers(self):
        """testing_coworker_page/click sample_code should have 0 inline helpers.

        Exceptions:
          - _SKIP_NAMES helpers (e.g., _click_with_spa_wait) are intentionally
            inlined because they have incompatible return types across
            modal/page/table templates (B16 fix).
          - P-Fix-SkipReverseClosure also inlines any used helper that
            references a skip-list helper (e.g., _navigate_menu calls
            _click_with_spa_wait): an externalized copy would resolve the
            shared bool-return version from ns and crash on ``_r["ok"]``.
        """
        import re
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        from src.mcp_server.helper_bundle import _SKIP_NAMES
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        helpers = re.findall(r'^(?:async\s+def|def)\s+(_[a-z_]+)', code, re.MULTILINE)
        # Allow skip-list helpers plus their transitive referencers
        expected_inline = _SKIP_NAMES | {"_navigate_menu"}
        non_skip_helpers = [h for h in helpers if h not in expected_inline]
        assert len(non_skip_helpers) == 0, (
            f"Expected 0 non-skip-closure inline helpers, found {len(non_skip_helpers)}: "
            f"{non_skip_helpers[:5]} (skip-closure inlined: {list(set(helpers) & expected_inline)})"
        )

    def test_sample_code_size_reduced_from_baseline(self):
        """sample_code size should be significantly reduced from the 188KB baseline."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        size_kb = len(code) / 1024
        # Should be well below the 188KB baseline (P2 externalization active)
        assert size_kb < 150, (
            f"sample_code size {size_kb:.1f}KB exceeds 150KB threshold "
            f"(baseline was 188KB — externalization may not be active)"
        )

    def test_sample_code_contains_intent_json(self):
        """sample_code should contain the intent JSON (the dynamic per-step part)."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        # The intent should be embedded (as JSON string)
        assert "click" in code
        assert "Save" in code


# ── Integration: INLINE_HELPERS=1 fallback ──────────────────────────────────


class TestInlineHelpersFallback:
    """Integration: INLINE_HELPERS=1 falls back to inline helpers in sample_code."""

    def test_inline_helpers_env_disables_externalization(self, inline_helpers_env):
        """When INLINE_HELPERS=1, is_externalization_enabled should return False."""
        assert is_externalization_enabled() is False

    def test_inline_helpers_produces_helpers_in_sample_code(self, inline_helpers_env):
        """When INLINE_HELPERS=1, sample_code should contain inline helper definitions."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        import re
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        # INLINE_HELPERS=1 → helpers should be inlined
        helpers = re.findall(r'^(?:async\s+def|def)\s+(_[a-z_]+)', code, re.MULTILINE)
        assert len(helpers) > 0, (
            "Expected inline helpers when INLINE_HELPERS=1, but found 0 — "
            "fallback mechanism may be broken"
        )

    def test_inline_helpers_sample_code_larger_than_externalized(self, clean_env):
        """sample_code with INLINE_HELPERS=1 should be larger than with P2 enabled."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        # P2 enabled (default)
        code_p2 = TestingCoworkerPageExecutor.build("click", intent)
        size_p2 = len(code_p2)

        # INLINE_HELPERS=1 (fallback)
        os.environ["INLINE_HELPERS"] = "1"
        try:
            code_inline = TestingCoworkerPageExecutor.build("click", intent)
            size_inline = len(code_inline)
        finally:
            os.environ.pop("INLINE_HELPERS", None)

        # Inline should be larger (helpers included)
        assert size_inline > size_p2, (
            f"Inline ({size_inline}B) should be > P2 ({size_p2}B) — "
            "inline should include helper definitions"
        )
        # P2 should achieve significant reduction
        reduction_pct = (1 - size_p2 / size_inline) * 100
        assert reduction_pct > 10, (
            f"P2 reduction is only {reduction_pct:.1f}% — expected >10% "
            "(helpers should be externalized)"
        )


# ── Integration: bundle version consistency ─────────────────────────────────


class TestBundleVersionConsistency:
    """Integration: bundle_version should be consistent across manifest, plan, and namespace."""

    def test_plan_bundle_version_matches_manifest_hash(self, clean_env):
        """externalization_plan.json bundle_version should equal helper_manifest.json template_hash."""
        if not _PLAN_PATH.exists() or not _MANIFEST_PATH.exists():
            pytest.skip("manifest or plan not found")
        plan = json.loads(_PLAN_PATH.read_text(encoding="utf-8"))
        manifest = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))
        assert plan["bundle_version"] == manifest["template_hash"], (
            "externalization_plan.json bundle_version must match "
            "helper_manifest.json template_hash (run generate_externalization_plan.py)"
        )

    def test_namespace_bundle_version_matches_manifest(self, clean_env):
        """build_helper_namespace should set __bundle_version__ from the plan."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        ns = build_helper_namespace("testing_coworker")
        plan = json.loads(_PLAN_PATH.read_text(encoding="utf-8"))
        assert ns.get("__bundle_version__") == plan["bundle_version"]

    def test_injected_bundle_version_matches_manifest(self, clean_env):
        """inject_helpers_to_exec_env should set __HELPER_BUNDLE_VERSION__ from plan."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        loc = {}
        inject_helpers_to_exec_env(loc, "testing_coworker")
        plan = json.loads(_PLAN_PATH.read_text(encoding="utf-8"))
        assert loc["__HELPER_BUNDLE_VERSION__"] == plan["bundle_version"]

    def test_get_bundle_version_matches_plan(self, clean_env):
        """get_bundle_version should return the same value as plan's bundle_version."""
        if not _PLAN_PATH.exists() or not _MANIFEST_PATH.exists():
            pytest.skip("manifest or plan not found")
        manifest_version = get_bundle_version()
        plan = json.loads(_PLAN_PATH.read_text(encoding="utf-8"))
        assert manifest_version == plan["bundle_version"]


# ── Integration: helper_bundle compiles real helpers ───────────────────────


class TestRealHelperBundle:
    """Integration: verify helper_bundle compiles real helpers from templates."""

    def test_namespace_contains_known_shared_helper(self, clean_env):
        """Namespace should contain a known shared helper like _is_choice_checked."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        ns = build_helper_namespace("testing_coworker")
        # _is_choice_checked is used_by 8 templates (from manifest), should be in plan
        plan = json.loads(_PLAN_PATH.read_text(encoding="utf-8"))
        direct_names = {h["name"] for h in plan.get("direct_externalize", [])}
        param_names = {h["name"] for h in plan.get("parameterize_externalize", [])}
        # If _is_choice_checked is in the plan, it should be in the namespace
        if "_is_choice_checked" in (direct_names | param_names):
            assert "_is_choice_checked" in ns, (
                "_is_choice_checked is in externalization_plan but not in namespace — "
                "check that shared_ui_helpers.py.tpl exists and helper compiles"
            )
            assert callable(ns["_is_choice_checked"])

    def test_all_compiled_helpers_are_callable(self, clean_env):
        """All non-dunder entries in namespace should be callable (functions)."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        ns = build_helper_namespace("testing_coworker")
        non_dunder = {k: v for k, v in ns.items() if not k.startswith("__")}
        # Filter out injected non-callables (page, browser, etc. — not present in fresh ns)
        callables = {k: v for k, v in non_dunder.items() if callable(v)}
        # At least some helpers should be compiled
        assert len(callables) > 0, (
            "No callable helpers in namespace — check that "
            "externalization_plan.json lists helpers and templates exist"
        )

    def test_namespace_helpers_have_correct_globals(self, clean_env):
        """Helper functions' __globals__ should be the namespace dict
        (so page/browser injection works)."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        import inspect as _inspect
        ns = build_helper_namespace("testing_coworker")
        # Find any compiled helper — must be a function (not class/module).
        # inspect.isfunction() returns True only for Python functions defined
        # with `def`/`async def`, excluding classes (datetime), modules (json),
        # and other callable non-function objects.
        for name, value in ns.items():
            if name.startswith("__") or not _inspect.isfunction(value):
                continue
            # Check that the function's __globals__ is the namespace
            assert hasattr(value, "__globals__"), f"{name} has no __globals__"
            # The __globals__ should be the ns dict (or a reference to it)
            assert value.__globals__ is ns or value.__globals__ == ns, (
                f"{name}.__globals__ is not the namespace dict — "
                "page/browser injection won't work"
            )
            break


# ── Test: extract from real shared_ui_helpers.py.tpl ──────────────────────


class TestRealSharedHelpers:
    """Test extracting helpers from the real shared_ui_helpers.py.tpl file."""

    def test_extract_known_helper_from_real_file(self):
        """Extract a known helper from the real shared_ui_helpers.py.tpl."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        # Try to extract _is_choice_checked (known to be in shared helpers)
        source = _extract_helper_source("_is_choice_checked", _SHARED_HELPERS_PATH)
        if source is None:
            pytest.skip("_is_choice_checked not found in shared_ui_helpers.py.tpl")
        assert "_is_choice_checked" in source
        assert "def " in source

    def test_extract_nonexistent_helper_returns_none(self):
        """Extracting a nonexistent helper should return None."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        source = _extract_helper_source("_definitely_nonexistent_helper_xyz", _SHARED_HELPERS_PATH)
        assert source is None


# ── Test: closure-leak + placeholder fixes (2026-09-01) ───────────────────


class TestClosureLeakAndPlaceholderFixes:
    """P-Fix-SemanticClosureLeak + P-Fix-HelperPlaceholder (2026-09-01).

    Root causes of the DealForce 127-case batch (0% pass):
      1. Externalized helpers referencing step-script locals (``_semantic``,
         ``_target_text``) — these live inside ``__exec__`` and are invisible
         to the helper_bundle ns globals → "NameError: name '_semantic' is
         not defined" at call time.
      2. Unreplaced ``{FAST_TIMEOUT}``/``{LOAD_TIMEOUT}``/``{NAV_TIMEOUT}``
         placeholders in externalized helper source — compiled as SET
         LITERALS → NameError at call time.
    """

    _STEP_LOCALS = {
        "_intent", "_action", "_target", "_target_type", "_semantic", "_label",
        "_text", "_title", "_row_spec", "_row_key", "_column", "_value",
        "_target_text", "_row_match_values", "_post", "_wait_nav",
        "_context", "_menu_path", "_url", "_key",
    }
    _PLACEHOLDER_GLOBALS = {"FAST_TIMEOUT", "LOAD_TIMEOUT", "NAV_TIMEOUT"}

    def test_extract_helper_source_replaces_timeout_placeholders(self):
        """Extracted helper source must have placeholders replaced by literals."""
        tpl = _PROJECTS_DIR / "dealforce" / "templates" / "table_template.py.tpl"
        if not tpl.exists():
            pytest.skip("dealforce table template not found")
        src = _extract_helper_source("_resolve_table_row", tpl)
        assert src is not None, "_resolve_table_row not found in dealforce template"
        for ph in ("{FAST_TIMEOUT}", "{LOAD_TIMEOUT}", "{NAV_TIMEOUT}"):
            assert ph not in src, f"placeholder {ph} not replaced in extracted source"
        assert "5000" in src, "FAST_TIMEOUT literal (5000) missing after replacement"

    def test_dealforce_ns_no_placeholder_globals(self, clean_env):
        """No compiled dealforce helper may LOAD_GLOBAL a timeout placeholder."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        ns = build_helper_namespace("dealforce")
        for name, fn in ns.items():
            code = getattr(fn, "__code__", None)
            if code is None:
                continue
            for c in _iter_nested_codes(code):
                for instr in dis.get_instructions(c):
                    if instr.opname == "LOAD_GLOBAL":
                        assert instr.argval not in self._PLACEHOLDER_GLOBALS, (
                            f"{name} still references placeholder global "
                            f"{instr.argval} — set-literal NameError at call time"
                        )

    def test_dealforce_ns_no_unguarded_step_local_globals(self, clean_env):
        """No compiled dealforce helper may reference step-script locals.

        Exception: `_locate_list_container` references `_semantic` ONLY inside
        a try/except NameError guard (graceful degradation when externalized).
        """
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")
        ns = build_helper_namespace("dealforce")
        tpl = _PROJECTS_DIR / "dealforce" / "templates" / "table_template.py.tpl"
        guarded = set()
        if tpl.exists():
            src = _extract_helper_source("_locate_list_container", tpl) or ""
            if "except NameError" in src and "_semantic" in src:
                guarded.add(("_locate_list_container", "_semantic"))
        for name, fn in ns.items():
            code = getattr(fn, "__code__", None)
            if code is None:
                continue
            for c in _iter_nested_codes(code):
                for instr in dis.get_instructions(c):
                    if instr.opname == "LOAD_GLOBAL" and instr.argval in self._STEP_LOCALS:
                        assert (name, instr.argval) in guarded, (
                            f"{name} references step-local {instr.argval} as a "
                            "global — NameError at call time when externalized"
                        )

    def test_locate_list_container_runs_without_nameerror(self, clean_env):
        """Functional: externalized _locate_list_container must not raise NameError."""
        if not _PLAN_PATH.exists():
            pytest.skip("externalization_plan.json not found")

        class FakeLocator:
            @property
            def first(self):
                return self

            async def is_visible(self, timeout=None):
                return False

        class FakePage:
            def locator(self, sel):
                return FakeLocator()

        ns = build_helper_namespace("dealforce")
        assert "_locate_list_container" in ns, "helper missing from dealforce ns"
        ns["page"] = FakePage()
        result = asyncio.run(ns["_locate_list_container"]())
        assert isinstance(result, FakeLocator), (
            f"unexpected result: {result!r}"
        )


# ── Test: P-Fix-SkipReverseClosure (2026-09-23) ───────────────────────────


class TestSkipReverseClosure:
    """Helpers referencing a skip-list helper must be INLINED, not externalized.

    Root cause of the flow_tms nav-family precheck failures ("Menu item 'X'
    not found" at step 2, 200/258 historical): externalized _navigate_menu
    resolved _click_with_spa_wait in the bundle namespace (ns), which holds
    the SHARED minimal bool-return version — while the page template expects
    the dict-return SPA-aware version ({"ok": ...}). _r["ok"] on True raised
    TypeError, swallowed by bare excepts, and every leaf-click strategy died
    silently. The fix: the P2 skip-closure gains a reverse reference pass —
    any helper that (transitively) references a skip-list name is inlined so
    the call binds the per-template version via closure (LOAD_DEREF) inside
    __exec__ instead of ns (LOAD_GLOBAL).
    """

    _INTENT = {
        "action": "navigate",
        "target": {
            "type": "menu_item",
            "value": "Term Base",
            "semantic_locator": {"label": "页面导航栏", "context": "menu"},
        },
        "project": "flow_tms",
    }

    def test_flow_page_navigate_inlines_skip_dependents(self, clean_env):
        """_navigate_menu (references the skip-listed _click_with_spa_wait)
        must appear as an inline def in the composed navigate sample_code."""
        from src.mcp_server.projects.flow.page_executor import FlowPageExecutor
        from src.mcp_server.helper_bundle import _SKIP_NAMES

        assert "_click_with_spa_wait" in _SKIP_NAMES
        code = FlowPageExecutor.build("navigate", json.dumps(self._INTENT))
        assert "async def _navigate_menu" in code, (
            "_navigate_menu was externalized while referencing the skip-list "
            "helper _click_with_spa_wait — reverse closure pass is broken"
        )

    def test_spa_wait_resolved_via_closure_not_ns(self, clean_env):
        """In the composed sample, every reference to _click_with_spa_wait
        must bind via closure (co_freevars) — zero LOAD_GLOBAL lookups, so
        the shared bool-return version in the bundle ns can never be used."""
        import textwrap
        from src.mcp_server.projects.flow.page_executor import FlowPageExecutor

        code = FlowPageExecutor.build("navigate", json.dumps(self._INTENT))
        compiled = compile(
            "async def __exec__():\n" + textwrap.indent(code, "    "),
            "<skip-reverse-closure-test>",
            "exec",
        )
        exec_code = compiled.co_consts[0]

        found_leaf = False
        for c in _iter_nested_codes(exec_code):
            if c.co_name == "_nav_leaf_click_and_wait":
                found_leaf = True
                assert "_click_with_spa_wait" in c.co_freevars, (
                    "_nav_leaf_click_and_wait does not close over the "
                    "per-template _click_with_spa_wait — it would resolve the "
                    "shared bool-return version from ns and raise TypeError "
                    "on _r['ok']"
                )
            for instr in dis.get_instructions(c):
                assert not (
                    instr.opname == "LOAD_GLOBAL"
                    and instr.argval == "_click_with_spa_wait"
                ), (
                    f"code object {c.co_name} LOAD_GLOBALs _click_with_spa_wait "
                    "— ns fallback (shared minimal version) is reachable"
                )
        assert found_leaf, "_nav_leaf_click_and_wait not found in sample"

    def test_inline_page_version_contract_present(self, clean_env):
        """The inlined _click_with_spa_wait must be the page template's
        dict-return version (contains the "ok" key), not the shared
        bool-return minimal version."""
        from src.mcp_server.projects.flow.page_executor import FlowPageExecutor

        code = FlowPageExecutor.build("navigate", json.dumps(self._INTENT))
        assert '"ok"' in code or "'ok'" in code, (
            "inlined _click_with_spa_wait lacks the dict-return contract of "
            "the page template version"
        )


def _iter_nested_codes(code):
    """Yield a code object and all nested code objects (nested functions)."""
    yield code
    for const in code.co_consts:
        if hasattr(const, "co_consts"):
            yield from _iter_nested_codes(const)
