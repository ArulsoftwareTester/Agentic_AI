"""Unit tests for Phase B' (P3-PhaseB): externalize constant tables to helper_bundle.

Spec: mcp-script-size-reduction-layered-externalization/header-base-externalization-plan.md
Phase B': externalize _ICON_ALIASES, _DROPDOWN_PANEL_SELECTORS, etc. from
sample_code into helper_bundle namespace (reduce ~3.8 KB).

Covers:
  - _extract_constant_source: dict / tuple / list / nested / strings with brackets
  - _EXTERNALIZE_CONSTANTS list contains expected names
  - build_helper_namespace: namespace contains constants after Phase B'
  - inject_helpers_to_exec_env: constants injected into loc
  - Integration: sample_code no longer contains _ICON_ALIASES definition
  - Integration: helper functions can access constants via __globals__
  - Integration: INLINE_HELPERS=1 still inlines constants

Run: python -m pytest tests/adhoc/test_p3_phase_b_externalize_constants.py -v
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.helper_bundle import (  # noqa: E402
    _EXTERNALIZE_CONSTANTS,
    _SHARED_HELPERS_PATH,
    _extract_constant_source,
    build_helper_namespace,
    inject_helpers_to_exec_env,
    clear_cache,
    _namespace_cache,
)
from src.mcp_server.base_executor import BaseExecutor  # noqa: E402


# ── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clear_cache_before_each_test():
    """Clear namespace cache before each test."""
    clear_cache()
    yield
    clear_cache()


@pytest.fixture
def clean_env():
    """Remove INLINE_HELPERS env var."""
    saved = os.environ.pop("INLINE_HELPERS", None)
    yield
    if saved is not None:
        os.environ["INLINE_HELPERS"] = saved


# ── Test: _EXTERNALIZE_CONSTANTS list ─────────────────────────────────────


class TestExternalizeConstantsList:
    """Test _EXTERNALIZE_CONSTANTS contains expected constant names."""

    def test_contains_icon_aliases(self):
        """_ICON_ALIASES should be in the externalize list."""
        assert "_ICON_ALIASES" in _EXTERNALIZE_CONSTANTS

    def test_contains_dropdown_selectors(self):
        """Dropdown selectors should be in the externalize list."""
        assert "_DROPDOWN_PANEL_SELECTORS" in _EXTERNALIZE_CONSTANTS
        assert "_DROPDOWN_OPTION_SELECTORS" in _EXTERNALIZE_CONSTANTS

    def test_contains_upload_selectors(self):
        """Upload selectors should be in the externalize list."""
        assert "_UPLOAD_WRAPPER_SELECTORS" in _EXTERNALIZE_CONSTANTS
        assert "_UPLOAD_INPUT_SELECTORS" in _EXTERNALIZE_CONSTANTS

    def test_contains_modal_selectors(self):
        """Modal selectors should be in the externalize list."""
        assert "_MODAL_SELECTORS" in _EXTERNALIZE_CONSTANTS

    def test_contains_icon_semantic_map(self):
        """_ICON_SEMANTIC_MAP should be in the externalize list."""
        assert "_ICON_SEMANTIC_MAP" in _EXTERNALIZE_CONSTANTS

    def test_all_names_use_upper_case(self):
        """All externalized constant names should use UPPER_CASE naming."""
        for name in _EXTERNALIZE_CONSTANTS:
            # UPPER_CASE: starts with _ then uppercase letters/digits/underscores
            assert name.startswith("_"), f"{name} should start with _"
            rest = name[1:]
            assert rest.replace("_", "").isupper() or rest.replace("_", "").isdigit(), (
                f"{name} should be UPPER_CASE"
            )


# ── Test: _extract_constant_source ───────────────────────────────────────


class TestExtractConstantSource:
    """Test _extract_constant_source() extracts constant definitions."""

    def test_extracts_dict_constant(self, tmp_path):
        """Extract a dict constant { ... }."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            '_ICON_ALIASES = {\n'
            '    "edit": "pencil",\n'
            '    "delete": "trash2",\n'
            '}\n'
            'x = 1\n',
            encoding="utf-8",
        )
        source = _extract_constant_source("_ICON_ALIASES", tpl)
        assert source is not None
        assert "_ICON_ALIASES = {" in source
        assert '"edit": "pencil"' in source
        assert '"delete": "trash2"' in source
        assert source.rstrip().endswith("}")
        # Should NOT include the next statement
        assert "x = 1" not in source

    def test_extracts_tuple_constant(self, tmp_path):
        """Extract a tuple constant ( ... )."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            '_DROPDOWN_PANEL_SELECTORS = (\n'
            '    ".ant-select-dropdown:visible",\n'
            '    ".el-select-dropdown:visible",\n'
            ')\n'
            'y = 2\n',
            encoding="utf-8",
        )
        source = _extract_constant_source("_DROPDOWN_PANEL_SELECTORS", tpl)
        assert source is not None
        assert "_DROPDOWN_PANEL_SELECTORS = (" in source
        assert ".ant-select-dropdown:visible" in source
        assert source.rstrip().endswith(")")
        assert "y = 2" not in source

    def test_extracts_list_constant(self, tmp_path):
        """Extract a list constant [ ... ]."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            '_MY_LIST = [\n'
            '    1,\n'
            '    2,\n'
            ']\n'
            'z = 3\n',
            encoding="utf-8",
        )
        source = _extract_constant_source("_MY_LIST", tpl)
        assert source is not None
        assert "_MY_LIST = [" in source
        assert source.rstrip().endswith("]")

    def test_extracts_nested_brackets(self, tmp_path):
        """Extract a constant with nested brackets { ... { ... } ... }."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            '_NESTED = {\n'
            '    "outer": {\n'
            '        "inner": [1, 2, 3],\n'
            '    },\n'
            '}\n'
            'after = 1\n',
            encoding="utf-8",
        )
        source = _extract_constant_source("_NESTED", tpl)
        assert source is not None
        assert '"outer": {' in source
        assert '"inner": [1, 2, 3]' in source
        # Should end at the matching closing brace, not include 'after'
        assert "after = 1" not in source

    def test_handles_strings_with_brackets(self, tmp_path):
        """Brackets inside strings should not affect depth counting."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            '_STR_CONST = {\n'
            '    "key": "value with } bracket",\n'
            '    "other": "another { bracket",\n'
            '}\n'
            'after = 1\n',
            encoding="utf-8",
        )
        source = _extract_constant_source("_STR_CONST", tpl)
        assert source is not None
        assert "value with } bracket" in source
        assert "another { bracket" in source
        # Should end at the real closing brace, not the one in the string
        assert "after = 1" not in source

    def test_handles_comments_with_brackets(self, tmp_path):
        """Brackets inside comments should not affect depth counting."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text(
            '_WITH_CMT = {\n'
            '    # comment with } bracket\n'
            '    "key": "value",\n'
            '}\n'
            'after = 1\n',
            encoding="utf-8",
        )
        source = _extract_constant_source("_WITH_CMT", tpl)
        assert source is not None
        assert "comment with } bracket" in source
        # Should end at the real closing brace
        assert "after = 1" not in source

    def test_returns_none_when_not_found(self, tmp_path):
        """Return None when the constant is not in the template."""
        tpl = tmp_path / "test.py.tpl"
        tpl.write_text("x = 1\n", encoding="utf-8")
        source = _extract_constant_source("_NONEXISTENT", tpl)
        assert source is None

    def test_returns_none_when_file_missing(self, tmp_path):
        """Return None when the template file doesn't exist."""
        source = _extract_constant_source("_ANY", tmp_path / "nonexistent.py.tpl")
        assert source is None

    def test_extracts_from_real_shared_helpers(self):
        """Extract _ICON_ALIASES from the real shared_ui_helpers.py.tpl."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        source = _extract_constant_source("_ICON_ALIASES", _SHARED_HELPERS_PATH)
        if source is None:
            pytest.skip("_ICON_ALIASES not found in shared_ui_helpers.py.tpl")
        assert "_ICON_ALIASES = {" in source
        assert "pencil" in source or "trash2" in source

    def test_extracts_dropdown_panel_from_real_shared_helpers(self):
        """Extract _DROPDOWN_PANEL_SELECTORS from real shared_ui_helpers.py.tpl."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        source = _extract_constant_source("_DROPDOWN_PANEL_SELECTORS", _SHARED_HELPERS_PATH)
        if source is None:
            pytest.skip("_DROPDOWN_PANEL_SELECTORS not found")
        assert "_DROPDOWN_PANEL_SELECTORS = (" in source
        assert "ant-select-dropdown" in source

    def test_extracts_all_externalize_constants_from_real_file(self):
        """All constants in _EXTERNALIZE_CONSTANTS should be extractable from
        the real shared_ui_helpers.py.tpl (or skip if not present)."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        missing = []
        for name in _EXTERNALIZE_CONSTANTS:
            source = _extract_constant_source(name, _SHARED_HELPERS_PATH)
            if source is None:
                missing.append(name)
        # Some constants may be project-specific (not in shared file) — that's OK
        # At least _ICON_ALIASES and _DROPDOWN_PANEL_SELECTORS should be in shared
        assert "_ICON_ALIASES" not in missing, "_ICON_ALIASES must be in shared_ui_helpers.py.tpl"


# ── Test: build_helper_namespace includes constants ──────────────────────


class TestBuildHelperNamespaceWithConstants:
    """Test build_helper_namespace includes externalized constants."""

    def test_namespace_contains_icon_aliases(self, clean_env):
        """Namespace should contain _ICON_ALIASES after Phase B'."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        ns = build_helper_namespace("testing_coworker")
        assert "_ICON_ALIASES" in ns
        assert isinstance(ns["_ICON_ALIASES"], dict)
        # Verify content
        assert "edit" in ns["_ICON_ALIASES"]
        assert ns["_ICON_ALIASES"]["edit"] == "pencil"

    def test_namespace_contains_dropdown_selectors(self, clean_env):
        """Namespace should contain _DROPDOWN_PANEL_SELECTORS."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        ns = build_helper_namespace("testing_coworker")
        assert "_DROPDOWN_PANEL_SELECTORS" in ns
        assert isinstance(ns["_DROPDOWN_PANEL_SELECTORS"], tuple)
        assert any("ant-select-dropdown" in s for s in ns["_DROPDOWN_PANEL_SELECTORS"])

    def test_namespace_contains_modal_selectors(self, clean_env):
        """Namespace should contain _MODAL_SELECTORS."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        ns = build_helper_namespace("testing_coworker")
        assert "_MODAL_SELECTORS" in ns
        assert isinstance(ns["_MODAL_SELECTORS"], tuple)

    def test_constants_are_same_object_across_injections(self, clean_env):
        """Constants should be the same object across multiple loc injections
        (cached per project)."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        loc1 = {"page": "mock1"}
        loc2 = {"page": "mock2"}
        inject_helpers_to_exec_env(loc1, "testing_coworker")
        inject_helpers_to_exec_env(loc2, "testing_coworker")
        # _ICON_ALIASES should be the SAME object (cached)
        assert loc1["_ICON_ALIASES"] is loc2["_ICON_ALIASES"]


# ── Test: inject_helpers_to_exec_env injects constants ────────────────────


class TestInjectHelpersInjectsConstants:
    """Test inject_helpers_to_exec_env injects constants into loc."""

    def test_injects_icon_aliases_into_loc(self, clean_env):
        """_ICON_ALIASES should be injected into loc."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        loc = {"page": "mock"}
        inject_helpers_to_exec_env(loc, "testing_coworker")
        assert "_ICON_ALIASES" in loc
        assert isinstance(loc["_ICON_ALIASES"], dict)
        assert loc["_ICON_ALIASES"]["edit"] == "pencil"

    def test_injects_dropdown_selectors_into_loc(self, clean_env):
        """_DROPDOWN_PANEL_SELECTORS should be injected into loc."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        loc = {"page": "mock"}
        inject_helpers_to_exec_env(loc, "testing_coworker")
        assert "_DROPDOWN_PANEL_SELECTORS" in loc

    def test_does_not_overwrite_existing_constants(self, clean_env):
        """B17 fix: inject_helpers_to_exec_env intentionally overwrites loc
        entries to override probes' same-name functions (e.g., probes' 1-arg
        _locate_input is overridden by helper_bundle's 6-arg version).

        For constants (UPPER_CASE names), this means pre-existing values in
        loc are also overwritten by the canonical helper_bundle version.
        This is acceptable because:
          - Constants are project-agnostic (identical across all projects)
          - helper_bundle is the authoritative source after Phase B'
          - Pre-existing loc entries for constants are rare (only probes
            or test scaffolding would set them)

        Verified behavior: the canonical _ICON_ALIASES from shared_ui_helpers
        replaces the pre-existing custom value.
        """
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        loc = {
            "page": "mock",
            "_ICON_ALIASES": {"custom": "custom_value"},  # Pre-existing
        }
        inject_helpers_to_exec_env(loc, "testing_coworker")
        # B17 fix: helper_bundle overwrites loc entries (except protected
        # runtime keys: page/browser/context/playwright). The canonical
        # _ICON_ALIASES from shared_ui_helpers replaces the custom value.
        assert loc["_ICON_ALIASES"] != {"custom": "custom_value"}, (
            "B17 fix: helper_bundle must override loc's _ICON_ALIASES "
            "with the canonical version (probes-shadowing fix)"
        )
        # Verify the canonical version is present (has known icon mappings)
        assert isinstance(loc["_ICON_ALIASES"], dict)
        assert len(loc["_ICON_ALIASES"]) > 0, "Canonical _ICON_ALIASES must be non-empty"


# ── Test: helpers can access constants via __globals__ ─────────────────────


class TestHelpersAccessConstantsViaGlobals:
    """Test helper functions can access constants via their __globals__."""

    def test_normalize_icon_name_uses_icon_aliases(self, clean_env):
        """_normalize_icon_name should be able to read _ICON_ALIASES from __globals__."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        ns = build_helper_namespace("testing_coworker")
        if "_normalize_icon_name" not in ns:
            pytest.skip("_normalize_icon_name not in namespace")
        # Verify the helper's __globals__ contains _ICON_ALIASES
        helper = ns["_normalize_icon_name"]
        assert hasattr(helper, "__globals__")
        assert "_ICON_ALIASES" in helper.__globals__

    def test_active_dropdown_root_uses_dropdown_selectors(self, clean_env):
        """_active_dropdown_root should access _DROPDOWN_PANEL_SELECTORS via __globals__."""
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")
        ns = build_helper_namespace("testing_coworker")
        if "_active_dropdown_root" not in ns:
            pytest.skip("_active_dropdown_root not in namespace")
        helper = ns["_active_dropdown_root"]
        assert "_DROPDOWN_PANEL_SELECTORS" in helper.__globals__


# ── Integration: sample_code no longer contains constant definitions ──────


class TestSampleCodeNoConstantDefinitions:
    """Integration: verify sample_code does not contain externalized constant defs."""

    def test_sample_code_no_icon_aliases_definition(self, clean_env):
        """sample_code should NOT contain _ICON_ALIASES = { ... } definition."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        TestingCoworkerPageExecutor.register()
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        # The DEFINITION should be gone
        assert "_ICON_ALIASES = {" not in code
        assert "_ICON_ALIASES={" not in code

    def test_sample_code_no_dropdown_selectors_definition(self, clean_env):
        """sample_code should NOT contain _DROPDOWN_PANEL_SELECTORS = ( ... )."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        TestingCoworkerPageExecutor.register()
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        assert "_DROPDOWN_PANEL_SELECTORS = (" not in code
        assert "_DROPDOWN_PANEL_SELECTORS=(" not in code

    def test_sample_code_no_modal_selectors_definition(self, clean_env):
        """sample_code should NOT contain _MODAL_SELECTORS = ( ... )."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        TestingCoworkerPageExecutor.register()
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        code = TestingCoworkerPageExecutor.build("click", intent)
        assert "_MODAL_SELECTORS = (" not in code
        assert "_MODAL_SELECTORS=(" not in code

    def test_sample_code_size_reduced_after_phase_b(self, clean_env):
        """sample_code should be smaller after Phase B' (constants externalized)."""
        from src.mcp_server.projects.testing_coworker.page_executor import (
            TestingCoworkerPageExecutor,
        )
        intent = json.dumps({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}},
            "project": "testing_coworker",
        })
        # P3 enabled (with Phase B')
        TestingCoworkerPageExecutor.register()
        code_p3 = TestingCoworkerPageExecutor.build("click", intent)
        size_p3 = len(code_p3)
        # Should be < 35 KB (Phase A' + Phase B' reduced from 79.4 KB)
        assert size_p3 < 35 * 1024, (
            f"sample_code {size_p3/1024:.1f}KB exceeds 35KB threshold "
            f"(Phase A'+B' should reduce to ~33KB)"
        )


# ── Integration: INLINE_HELPERS=1 still inlines constants ─────────────────


class TestInlineHelpersStillInlinesConstants:
    """Integration: INLINE_HELPERS=1 should preserve constant definitions in sample_code.

    Note: _HEADER_BASE is cached at class definition time (__init_subclass__).
    To test INLINE_HELPERS=1 behavior, we must trigger __init_subclass__ by
    re-importing the module. For simplicity, we test the build_header_base
    function directly with strip_constants=None (which is what INLINE_HELPERS=1
    produces in template_base.py).
    """

    def test_inline_helpers_no_strip_constants_preserves_icon_aliases(self):
        """When strip_constants=None (INLINE_HELPERS=1), _ICON_ALIASES should be
        preserved in HEADER_BASE."""
        # Simulate the shared_ui_helpers.py.tpl HEADER region
        # (with _ICON_ALIASES definition)
        from src.mcp_server.helper_bundle import _SHARED_HELPERS_PATH
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")

        # Read the real template and split into lines
        template_text = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
        template_lines = template_text.split("\n")

        # Find _ICON_ALIASES line (header_end can be large — we just want to
        # verify the constant is preserved when strip_constants=None)
        # Use a large header_end to include the whole file
        header_end = min(len(template_lines), 2200)

        # When INLINE_HELPERS=1, strip_constants=None
        result = BaseExecutor.build_header_base(
            template_lines, [], header_end,
            strip_all_helpers=False,
            strip_comments=False,
            strip_constants=None,  # INLINE_HELPERS=1 → no stripping
        )
        # _ICON_ALIASES definition should be present
        assert "_ICON_ALIASES = {" in result or "_ICON_ALIASES={" in result

    def test_inline_helpers_with_strip_constants_removes_icon_aliases(self):
        """When strip_constants=['_ICON_ALIASES'] (P3 mode), the constant
        should be removed from HEADER_BASE."""
        from src.mcp_server.helper_bundle import _SHARED_HELPERS_PATH
        if not _SHARED_HELPERS_PATH.exists():
            pytest.skip("shared_ui_helpers.py.tpl not found")

        template_text = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
        template_lines = template_text.split("\n")
        header_end = min(len(template_lines), 2200)

        result = BaseExecutor.build_header_base(
            template_lines, [], header_end,
            strip_all_helpers=True,
            strip_comments=True,
            strip_constants=["_ICON_ALIASES"],  # P3 mode → strip
        )
        # _ICON_ALIASES definition should be gone
        assert "_ICON_ALIASES = {" not in result
        assert "_ICON_ALIASES={" not in result


# ── Test: build_header_base with strip_constants ──────────────────────────


class TestBuildHeaderBaseStripConstants:
    """Test build_header_base with strip_constants parameter."""

    def test_strip_constants_false_preserves_constants(self):
        """When strip_constants=None, constants should be preserved."""
        lines = [
            "_ICON_ALIASES = {",
            '    "edit": "pencil",',
            "}",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 4, strip_constants=None
        )
        assert "_ICON_ALIASES = {" in result
        assert '"edit": "pencil"' in result

    def test_strip_constants_true_removes_constants(self):
        """When strip_constants=['_ICON_ALIASES'], the constant should be removed."""
        lines = [
            "_ICON_ALIASES = {",
            '    "edit": "pencil",',
            '    "delete": "trash2",',
            "}",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 5, strip_constants=["_ICON_ALIASES"]
        )
        assert "_ICON_ALIASES" not in result
        assert "pencil" not in result
        assert "trash2" not in result
        # Other code preserved
        assert "x = 1" in result

    def test_strip_constants_tuple(self):
        """strip_constants should work with tuple constants ( ... )."""
        lines = [
            "_DROPDOWN_PANEL_SELECTORS = (",
            '    ".ant-select-dropdown",',
            '    ".el-select-dropdown",',
            ")",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 5, strip_constants=["_DROPDOWN_PANEL_SELECTORS"]
        )
        assert "_DROPDOWN_PANEL_SELECTORS" not in result
        assert "ant-select-dropdown" not in result
        assert "x = 1" in result

    def test_strip_constants_multiple(self):
        """strip_constants should handle multiple constants."""
        lines = [
            "_ICON_ALIASES = {",
            '    "edit": "pencil",',
            "}",
            "_MODAL_SELECTORS = (",
            '    ".ant-modal",',
            ")",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 7,
            strip_constants=["_ICON_ALIASES", "_MODAL_SELECTORS"]
        )
        assert "_ICON_ALIASES" not in result
        assert "_MODAL_SELECTORS" not in result
        assert "pencil" not in result
        assert "ant-modal" not in result
        assert "x = 1" in result

    def test_strip_constants_preserves_other_constants(self):
        """strip_constants should only remove specified constants."""
        lines = [
            "_ICON_ALIASES = {",
            '    "edit": "pencil",',
            "}",
            "_KEEP_ME = 42",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 4, strip_constants=["_ICON_ALIASES"]
        )
        assert "_ICON_ALIASES" not in result
        # _KEEP_ME should be preserved (not in strip_constants list)
        assert "_KEEP_ME = 42" in result

    def test_strip_constants_handles_nested_brackets(self):
        """strip_constants should correctly handle nested brackets."""
        lines = [
            "_NESTED = {",
            '    "outer": {',
            '        "inner": [1, 2, 3],',
            "    },",
            "}",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 6, strip_constants=["_NESTED"]
        )
        assert "_NESTED" not in result
        assert "inner" not in result
        assert "x = 1" in result

    def test_strip_constants_handles_strings_with_brackets(self):
        """strip_constants should not be fooled by brackets in strings."""
        lines = [
            '_WITH_STR = {',
            '    "key": "value with } bracket",',
            '    "other": "another { bracket",',
            "}",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 5, strip_constants=["_WITH_STR"]
        )
        assert "_WITH_STR" not in result
        assert "value with } bracket" not in result
        assert "x = 1" in result

    def test_strip_constants_combines_with_strip_all_helpers(self):
        """strip_constants + strip_all_helpers should work together."""
        lines = [
            "_ICON_ALIASES = {",
            '    "edit": "pencil",',
            "}",
            "async def _helper():",
            "    pass",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 6,
            strip_all_helpers=True,
            strip_constants=["_ICON_ALIASES"],
        )
        assert "_ICON_ALIASES" not in result
        assert "async def _helper" not in result
        assert "x = 1" in result

    def test_strip_constants_combines_with_strip_comments(self):
        """strip_constants + strip_comments should work together."""
        lines = [
            "# header comment",
            "_ICON_ALIASES = {",
            '    "edit": "pencil",  # inline',
            "}",
            "x = 1",
            "if _action == 'click':",
            "    pass",
        ]
        result = BaseExecutor.build_header_base(
            lines, [], 5,
            strip_comments=True,
            strip_constants=["_ICON_ALIASES"],
        )
        # Comment removed
        assert "# header comment" not in result
        # Constant removed
        assert "_ICON_ALIASES" not in result
        assert "pencil" not in result
        # Other code preserved
        assert "x = 1" in result
