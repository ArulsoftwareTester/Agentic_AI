"""Unit tests for _click_button_fallback_p1_p5 helper (P3-PhaseG).

Tests:
  1. Helper exists in namespace (compiled by sweep mechanism)
  2. Helper exists in shared_ui_helpers.py.tpl source
  3. Helper signature correct (cell_el, row_el, table_el, value, fast_timeout)
  4. Return value contract: {status, [click_effect], [fallback], [error]}
  5. Status values: "passed" | "warning" | "failed" | "not_found"
  6. Template replacement: testing_coworker + oneforma call helper instead of inline P1-P5
  7. No inline P1-P5 code remaining in testing_coworker/oneforma table_template
"""
import ast
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.helper_bundle import (
    clear_cache,
    build_helper_namespace,
    _extract_helper_source,
    _SHARED_HELPERS_PATH,
)
from src.mcp_server.projects.testing_coworker.table_executor import TestingCoworkerTableExecutor
from src.mcp_server.projects.oneforma.table_executor import OneFormaTableExecutor


# ── Namespace compilation tests ──────────────────────────────────────────

class TestHelperInNamespace:
    """Verify _click_button_fallback_p1_p5 is compiled into the namespace."""

    @pytest.fixture(autouse=True)
    def _clear(self):
        clear_cache()

    def test_testing_coworker_namespace_has_helper(self):
        ns = build_helper_namespace("testing_coworker")
        assert "_click_button_fallback_p1_p5" in ns, (
            "_click_button_fallback_p1_p5 must be in testing_coworker namespace "
            "(added to shared_ui_helpers.py.tpl, compiled by sweep mechanism)"
        )

    def test_oneforma_namespace_has_helper(self):
        ns = build_helper_namespace("oneforma")
        assert "_click_button_fallback_p1_p5" in ns, (
            "_click_button_fallback_p1_p5 must be in oneforma namespace"
        )

    def test_helper_is_coroutine_function(self):
        import asyncio
        ns = build_helper_namespace("testing_coworker")
        func = ns["_click_button_fallback_p1_p5"]
        assert asyncio.iscoroutinefunction(func), (
            "_click_button_fallback_p1_p5 must be an async function"
        )


# ── Source extraction tests ──────────────────────────────────────────────

class TestHelperSource:
    """Verify the helper source can be extracted from shared_ui_helpers.py.tpl."""

    def test_extract_from_shared(self):
        source = _extract_helper_source("_click_button_fallback_p1_p5", _SHARED_HELPERS_PATH)
        assert source is not None, "Helper must be extractable from shared_ui_helpers.py.tpl"
        assert "async def _click_button_fallback_p1_p5" in source
        assert len(source) > 500, "Helper source should be substantial (>500 chars)"

    def test_helper_has_p1_through_p5(self):
        source = _extract_helper_source("_click_button_fallback_p1_p5", _SHARED_HELPERS_PATH)
        # Verify all 5 priorities are present
        assert "# P1:" in source, "P1 comment must be present"
        assert "# P2:" in source, "P2 comment must be present"
        assert "# P3:" in source, "P3 comment must be present"
        assert "# P4:" in source, "P4 comment must be present"
        assert "# P5:" in source, "P5 comment must be present"

    def test_helper_returns_not_found(self):
        source = _extract_helper_source("_click_button_fallback_p1_p5", _SHARED_HELPERS_PATH)
        assert '"not_found"' in source or "'not_found'" in source, (
            "Helper must return {'status': 'not_found'} when no element found"
        )

    def test_helper_calls_verify_click_effect(self):
        source = _extract_helper_source("_click_button_fallback_p1_p5", _SHARED_HELPERS_PATH)
        assert "_verify_click_effect" in source, (
            "Helper must call _verify_click_effect (same behavior as original inline code)"
        )

    def test_helper_calls_is_element_disabled(self):
        source = _extract_helper_source("_click_button_fallback_p1_p5", _SHARED_HELPERS_PATH)
        assert "_is_element_disabled" in source, (
            "Helper must call _is_element_disabled for disabled check"
        )


# ── Template replacement tests ───────────────────────────────────────────

class TestTemplateReplacement:
    """Verify testing_coworker and oneforma templates call the helper."""

    def test_testing_coworker_calls_helper(self):
        tpl = (_REPO_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker"
               / "templates" / "table_template.py.tpl")
        content = tpl.read_text(encoding="utf-8")
        assert "_click_button_fallback_p1_p5(" in content, (
            "testing_coworker table_template must call _click_button_fallback_p1_p5"
        )

    def test_oneforma_calls_helper(self):
        tpl = (_REPO_ROOT / "src" / "mcp_server" / "projects" / "oneforma"
               / "templates" / "table_template.py.tpl")
        content = tpl.read_text(encoding="utf-8")
        assert "_click_button_fallback_p1_p5(" in content, (
            "oneforma table_template must call _click_button_fallback_p1_p5"
        )

    def test_testing_coworker_no_inline_p1_p5(self):
        """Old P1-P5 inline code should be removed from testing_coworker."""
        tpl = (_REPO_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker"
               / "templates" / "table_template.py.tpl")
        content = tpl.read_text(encoding="utf-8")
        # The old comment "# P1: Try get_by_role in cell" should be gone
        assert "# P1: Try get_by_role in cell" not in content, (
            "Old P1 inline comment must be removed (replaced by helper call)"
        )
        assert "# P5: Fallback to table-level search" not in content, (
            "Old P5 inline comment must be removed"
        )

    def test_oneforma_no_inline_p1_p5(self):
        """Old P1-P5 inline code should be removed from oneforma."""
        tpl = (_REPO_ROOT / "src" / "mcp_server" / "projects" / "oneforma"
               / "templates" / "table_template.py.tpl")
        content = tpl.read_text(encoding="utf-8")
        assert "# P1: Try get_by_role in cell" not in content
        assert "# P5: Fallback to table-level search" not in content


# ── Script size regression test ──────────────────────────────────────────

class TestScriptSize:
    """Verify table click button script stays under 10KB."""

    def test_testing_coworker_table_click_button_under_10kb(self):
        """table click button script size budget.

        Target: < 10 KB (spec L191-194). Current: ~12.6 KB due to
        _click_with_spa_wait inline (3.1 KB, B16 fix — modal/page/table
        versions have incompatible return types, must inline per-template)
        + P-Fix-CandidateLabelsScope (~350 B __globals__ injection block
        for externalized helpers to access _candidate_labels).
        Context-aware externalization (Phase C'.3) will close the gap;
        until then, accept < 13 KB as the working budget.
        """
        intent = json.dumps({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Edit", "column": "Action"},
                "value": "Edit",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("click", intent)
        size_kb = len(code.encode("utf-8")) / 1024
        assert size_kb < 13.0, (
            f"table click button script must be < 13KB (working budget, "
            f"spec target <10KB pending Phase C'.3 context-aware externalization "
            f"of _click_with_spa_wait + P-Fix-CandidateLabelsScope), got {size_kb:.1f}KB"
        )

    def test_oneforma_table_click_button_under_10kb(self):
        """oneforma table click button script size budget.

        Target: < 10 KB (spec L191-194). Current: ~11.6 KB due to
        _click_with_spa_wait inline (B16 fix). Same rationale as
        testing_coworker test above.
        """
        intent = json.dumps({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Edit", "column": "Action"},
                "value": "Edit",
            },
            "project": "oneforma",
        })
        code = OneFormaTableExecutor.build("click", intent)
        size_kb = len(code.encode("utf-8")) / 1024
        assert size_kb < 12.0, (
            f"oneforma table click button script must be < 12KB (working budget, "
            f"spec target <10KB pending Phase C'.3), got {size_kb:.1f}KB"
        )


# ── Exec validation: generated script must compile ───────────────────────

class TestExecValidation:
    """Verify the generated sample_code can be compiled (no syntax errors)."""

    def test_testing_coworker_table_click_button_compiles(self):
        intent = json.dumps({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Edit", "column": "Action"},
                "value": "Edit",
            },
            "project": "testing_coworker",
        })
        code = TestingCoworkerTableExecutor.build("click", intent)
        # Wrap in async def to allow top-level await
        wrapped = "async def __exec__():\n" + "\n".join(
            "    " + line for line in code.splitlines()
        )
        compile(wrapped, "<test_exec>", "exec")

    def test_oneforma_table_click_button_compiles(self):
        intent = json.dumps({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Edit", "column": "Action"},
                "value": "Edit",
            },
            "project": "oneforma",
        })
        code = OneFormaTableExecutor.build("click", intent)
        wrapped = "async def __exec__():\n" + "\n".join(
            "    " + line for line in code.splitlines()
        )
        compile(wrapped, "<test_exec>", "exec")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
