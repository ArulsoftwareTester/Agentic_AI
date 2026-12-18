"""B17 regression: helper_bundle must override probes' fallback functions.

Root cause (runGuid=ad6fce51 Step4):
  1. probes.py defines `_locate_input(label_or_placeholder)` — 1-arg fallback
     for LLM-generated page-context calls.
  2. `inject_probes_to_exec_env(loc)` is called BEFORE `exec()` — adds
     probes' 1-arg `_locate_input` to loc.
  3. `exec(wrapped_code, loc)` defines `__exec__()` (doesn't inline helpers
     in P2 mode).
  4. `inject_helpers_to_exec_env(loc, project)` is called AFTER exec() —
     should add helper_bundle's 6-arg `_locate_input` to loc.
  5. `await loc['__exec__']()` runs the script body — calls
     `_locate_input(form_type, form, label, placeholder, trail=..., index=...)`.

Bug: Step 4 used `if _k not in loc` which SKIPPED the override because
     `_locate_input` was already in loc (from probes). The script then
     called the 1-arg probes version with 6 args →
     TypeError: "got an unexpected keyword argument 'trail'".

Fix: helper_bundle now OVERRIDES loc entries (except protected runtime
     keys: page/browser/context/playwright) so project-specific helpers
     win over probes' basic fallbacks.

This test suite verifies:
  - Source contract: probes.py has 1-arg _locate_input; shared_ui_helpers
    has 6-arg version with trail/index
  - Injection contract: helper_bundle overrides pre-existing loc entries
  - Protected keys: page/browser/context/playwright are NOT overridden
  - Real-world verification: actual helper_bundle namespace has 6-arg
    _locate_input that accepts trail/index keyword arguments

Run: python -m pytest tests/adhoc/test_b17_helper_overrides_probes.py -v
"""
from __future__ import annotations

import inspect
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict
from unittest.mock import patch

import pytest

# Make src/ importable
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.helper_bundle import (  # noqa: E402
    _SHARED_HELPERS_PATH,
    _PROJECTS_DIR,
    build_helper_namespace,
    inject_helpers_to_exec_env,
    clear_cache,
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


# ── Source contract tests ──────────────────────────────────────────────────


class TestSourceContract:
    """Verify the source files have the expected signatures."""

    def test_probes_locate_input_is_1_arg(self):
        """probes.py PROBES_CODE defines _locate_input with 1 required param.

        This is the fallback that gets injected BEFORE exec() and shadows
        helper_bundle's 6-arg version if helper_bundle doesn't override.
        """
        probes_path = _REPO_ROOT / "src" / "mcp_server" / "probes.py"
        content = probes_path.read_text(encoding="utf-8")
        # Find _locate_input definition (inside PROBES_CODE string)
        m = re.search(
            r'async\s+def\s+_locate_input\s*\(([^)]*)\)',
            content,
        )
        assert m, "probes.py must define _locate_input"
        params = m.group(1)
        # Should be a single positional parameter (label_or_placeholder)
        # No 'trail' or 'index' keyword params
        assert "trail" not in params, (
            f"probes' _locate_input must NOT have trail param (it's a 1-arg "
            f"fallback). Got: {params}"
        )
        assert "index" not in params, (
            f"probes' _locate_input must NOT have index param (it's a 1-arg "
            f"fallback). Got: {params}"
        )

    def test_shared_locate_input_has_trail_and_index(self):
        """shared_ui_helpers.py.tpl defines _locate_input with trail + index.

        This is the canonical 6-arg version that helper_bundle externalizes
        and injects to override probes' 1-arg fallback.
        """
        content = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
        m = re.search(
            r'async\s+def\s+_locate_input\s*\(([^)]*)\)',
            content,
        )
        assert m, "shared_ui_helpers.py.tpl must define _locate_input"
        params = m.group(1)
        assert "trail" in params, (
            f"shared _locate_input must have trail param. Got: {params}"
        )
        assert "index" in params, (
            f"shared _locate_input must have index param. Got: {params}"
        )

    def test_testing_coworker_locate_input_has_trail_and_index(self):
        """testing_coworker/form_template defines _locate_input with trail + index.

        This is the project-specific OVERRIDDEN version that helper_bundle
        should prefer over the shared version.
        """
        path = (
            _PROJECTS_DIR
            / "testing_coworker"
            / "templates"
            / "form_template.py.tpl"
        )
        content = path.read_text(encoding="utf-8")
        m = re.search(
            r'async\s+def\s+_locate_input\s*\(([^)]*)\)',
            content,
        )
        assert m, "testing_coworker form_template must define _locate_input"
        params = m.group(1)
        assert "trail" in params, (
            f"testing_coworker _locate_input must have trail param. Got: {params}"
        )
        assert "index" in params, (
            f"testing_coworker _locate_input must have index param. Got: {params}"
        )


# ── Injection contract tests ───────────────────────────────────────────────


class TestInjectionOverridesProbes:
    """Verify inject_helpers_to_exec_env overrides probes' fallback functions."""

    def test_helper_overrides_probes_fallback(self, clean_env):
        """helper_bundle's version should override a pre-existing probes fallback.

        Simulates: probes injects _is_choice_checked (basic version) →
        helper_bundle injects _is_choice_checked (project-specific version).
        The project-specific version must win.
        """
        # Build the real namespace for testing_coworker
        loc: Dict[str, Any] = {"page": "mock_page"}
        # Pre-populate with a "probes fallback" (string, not callable)
        loc["_is_choice_checked"] = "probes_basic_fallback"
        # Inject helpers — should OVERRIDE the probes fallback
        inject_helpers_to_exec_env(loc, "testing_coworker")
        # The helper_bundle's callable version should have replaced the fallback
        assert loc["_is_choice_checked"] != "probes_basic_fallback", (
            "helper_bundle must override probes' fallback. "
            f"Got: {loc['_is_choice_checked']}"
        )
        assert callable(loc["_is_choice_checked"]), (
            "helper_bundle's _is_choice_checked must be callable"
        )

    def test_locate_input_in_namespace_accepts_trail_kwarg(self, clean_env):
        """helper_bundle's _locate_input must accept trail= keyword argument.

        This is the actual B17 regression test: the script calls
        `_locate_input(form_type, form, label, placeholder, trail=...,
        index=...)` and the loaded version must accept these kwargs.
        """
        # Build namespace for testing_coworker (which has _locate_input
        # defined in form_template.py.tpl)
        ns = build_helper_namespace("testing_coworker")
        assert "_locate_input" in ns, (
            "testing_coworker namespace must have _locate_input. "
            f"Keys: {sorted(k for k in ns if not k.startswith('_'))[:20]}..."
        )
        locate_input = ns["_locate_input"]
        assert callable(locate_input), "_locate_input must be callable"
        # Inspect signature — must accept trail and index keyword arguments
        sig = inspect.signature(locate_input)
        param_names = list(sig.parameters.keys())
        assert "trail" in param_names, (
            f"_locate_input must accept 'trail' kwarg. Params: {param_names}"
        )
        assert "index" in param_names, (
            f"_locate_input must accept 'index' kwarg. Params: {param_names}"
        )

    def test_locate_input_in_loc_after_inject_accepts_trail_kwarg(
        self, clean_env
    ):
        """After inject_helpers_to_exec_env, loc's _locate_input accepts trail.

        This verifies the END-TO-END injection path: even if probes injected
        a 1-arg _locate_input first, helper_bundle overrides it with the
        6-arg version that accepts trail/index.
        """
        loc: Dict[str, Any] = {"page": "mock_page"}
        # Simulate probes injecting 1-arg _locate_input
        async def _probes_locate_input(label_or_placeholder):
            return None

        loc["_locate_input"] = _probes_locate_input
        # Verify probes' version is 1-arg (no trail/index)
        probes_sig = inspect.signature(loc["_locate_input"])
        assert "trail" not in probes_sig.parameters, (
            "probes' _locate_input must NOT have trail (precondition)"
        )
        # Inject helpers — should override probes' 1-arg version
        inject_helpers_to_exec_env(loc, "testing_coworker")
        # Verify loc now has the 6-arg version
        assert loc["_locate_input"] is not _probes_locate_input, (
            "helper_bundle must override probes' _locate_input"
        )
        sig = inspect.signature(loc["_locate_input"])
        assert "trail" in sig.parameters, (
            f"loc's _locate_input must accept trail after inject. "
            f"Params: {list(sig.parameters.keys())}"
        )
        assert "index" in sig.parameters, (
            f"loc's _locate_input must accept index after inject. "
            f"Params: {list(sig.parameters.keys())}"
        )

    def test_protected_runtime_keys_not_overridden(self, clean_env):
        """page/browser/context/playwright must NOT be overridden by helpers.

        These are runtime objects owned by exec() and must be preserved
        even when helper_bundle has same-named keys (via loc→ns bridge).
        """
        loc = {
            "page": "my_page_obj",
            "browser": "my_browser_obj",
            "context": "my_context_obj",
            "playwright": "my_playwright_obj",
        }
        inject_helpers_to_exec_env(loc, "testing_coworker")
        assert loc["page"] == "my_page_obj"
        assert loc["browser"] == "my_browser_obj"
        assert loc["context"] == "my_context_obj"
        assert loc["playwright"] == "my_playwright_obj"

    def test_dunder_keys_not_injected_to_loc(self, clean_env):
        """__dunder__ namespace internals should not leak to loc.

        Only __HELPER_BUNDLE_VERSION__ is set explicitly (for sample_code
        verification). Other dunders like __bundle_version__, __builtins__
        should NOT be copied from ns to loc.
        """
        loc: Dict[str, Any] = {"page": "mock_page"}
        inject_helpers_to_exec_env(loc, "testing_coworker")
        # __HELPER_BUNDLE_VERSION__ is set explicitly
        assert "__HELPER_BUNDLE_VERSION__" in loc
        # __bundle_version__ (ns-internal) should NOT be in loc
        assert "__bundle_version__" not in loc


# ── Regression: source code contract ───────────────────────────────────────


class TestSourceCodeContract:
    """Verify helper_bundle.py source code has the override logic (not the
    old `if _k not in loc` skip logic that caused B17)."""

    def test_no_skip_if_key_in_loc(self):
        """helper_bundle.py must NOT have `if _k not in loc` skip logic.

        The old logic skipped helpers when probes had already injected a
        fallback, causing B17. The new logic overrides (except protected
        runtime keys).
        """
        bundle_path = _REPO_ROOT / "src" / "mcp_server" / "helper_bundle.py"
        content = bundle_path.read_text(encoding="utf-8")
        # The old buggy pattern: "if _k not in loc" inside the ns→loc copy loop
        # Should be GONE (replaced by override logic)
        # Find the ns→loc copy loop
        m = re.search(
            r'_PROTECTED_LOC_KEYS\s*=\s*frozenset\(\{[^}]+\}\)',
            content,
        )
        assert m, (
            "helper_bundle.py must define _PROTECTED_LOC_KEYS frozenset "
            "(B17 fix: explicit protected keys list, not `if _k not in loc`)"
        )

    def test_override_comment_present(self):
        """helper_bundle.py must have the B17 fix comment for traceability."""
        bundle_path = _REPO_ROOT / "src" / "mcp_server" / "helper_bundle.py"
        content = bundle_path.read_text(encoding="utf-8")
        # The fix comment should reference B17 and P-Fix-HelperOverridesProbes
        assert "P-Fix-HelperOverridesProbes" in content, (
            "helper_bundle.py must have P-Fix-HelperOverridesProbes comment"
        )
        assert "B17" in content, (
            "helper_bundle.py must reference B17 in comments for traceability"
        )

    def test_no_old_skip_pattern_in_ns_to_loc_loop(self):
        """The ns→loc copy loop must NOT use `if _k not in loc` skip pattern.

        This is the exact pattern that caused B17 — it must be removed.
        """
        bundle_path = _REPO_ROOT / "src" / "mcp_server" / "helper_bundle.py"
        content = bundle_path.read_text(encoding="utf-8")
        # Find the ns→loc copy loop (after the loc→ns bridge loop)
        # The bridge loop is: `for _k, _v in loc.items(): ... if not _k.startswith("__") and _k not in ns:`
        # The ns→loc loop follows it.
        # We're looking for the FORBIDDEN pattern: `if _k not in loc:` inside
        # the ns→loc copy loop.
        # After the fix, the ns→loc loop should use `if _k in _PROTECTED_LOC_KEYS: continue`
        # instead of `if _k not in loc: ... continue`.

        # Find the ns→loc copy section
        ns_to_loc_match = re.search(
            r'_PROTECTED_LOC_KEYS.*?loc\[_k\]\s*=\s*_v',
            content,
            re.DOTALL,
        )
        assert ns_to_loc_match, (
            "Could not find the ns→loc copy loop with _PROTECTED_LOC_KEYS. "
            "The B17 fix may have been reverted."
        )
        ns_to_loc_section = ns_to_loc_match.group(0)
        # The forbidden pattern: `if _k not in loc:` (skip-on-conflict)
        # should NOT be in this section
        assert "if _k not in loc" not in ns_to_loc_section, (
            "ns→loc copy loop must NOT use `if _k not in loc` skip pattern. "
            "This is the B17 root cause — it skips helpers when probes already "
            f"injected a fallback. Section:\n{ns_to_loc_section}"
        )
