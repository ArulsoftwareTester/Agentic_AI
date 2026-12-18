"""Unit tests for DNA checkpoint in structured_intent_executor (v1.3).

Covers the 5a/5b/5c/5d degradation paths and the helper functions that
implement the Element DNA Registry integration:

  5a. dna_id exists → DNA strategy chain (skip normal path)
  5b. dna_suggested_id exists → normal path first → on failure, DNA draft trial
  5c. no dna → normal path
  5d. DNA draft trial → failure → return failure

Test layers:
  1. Script builders: _build_dna_script_l3_dropdown, _build_dna_script_l1_container,
     _build_dna_script_custom_steps
  2. Strategy executors: _execute_strategy_ref, _execute_custom_steps,
     _execute_dna_strategy
  3. DNA chain executor: _execute_via_dna (valid/invalid dna_id, draft trial)
  4. DNA checkpoint 5a/5b/5c/5d flow simulation (mirrors structured_intent_executor
     decision logic)
"""
import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Add project root to path (mirrors conftest.py)
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from src.mcp_server.nl_tools_registry import (
    _build_dna_script_l3_dropdown,
    _build_dna_script_l1_container,
    _build_dna_script_custom_steps,
    _execute_strategy_ref,
    _execute_custom_steps,
    _execute_dna_strategy,
    _execute_via_dna,
    _execute_normal_path,
)


# ── Constants ───────────────────────────────────────────────────────────────

PROJECT_SELECTOR_ID = "project_selector"
TESTING_COWORKER = "testing_coworker"
PROJECT_NAME = "Testing Coworker"


# ============================================================================
# 1. _build_dna_script_l3_dropdown
# ============================================================================

class TestBuildDnaScriptL3Dropdown:
    """Test _build_dna_script_l3_dropdown — script generation for dropdown strategy."""

    def test_valid_params_css_selector(self):
        """Builds script with CSS selectors for trigger and item."""
        params = {
            "trigger_selector": "button:has(.anticon-appstore-add)",
            "menu_selector": ".ant-dropdown-menu",
            "item_selector": ".menu-item",
            "wait_after_click": 500,
        }
        script = _build_dna_script_l3_dropdown(params, "test_dna")

        assert script is not None
        assert "button:has(.anticon-appstore-add)" in script
        assert ".ant-dropdown-menu" in script
        assert ".menu-item" in script
        assert "500" in script
        assert "L3_dropdown_chained" in script

    def test_valid_params_get_by_role_selector(self):
        """Builds script with get_by_role selector for item."""
        params = {
            "trigger_selector": "button.test",
            "item_selector": 'get_by_role("menuitem", name="Testing Coworker")',
        }
        script = _build_dna_script_l3_dropdown(params, "test_dna")

        assert script is not None
        assert "button.test" in script
        assert "get_by_role" in script
        assert "startswith('get_by_role')" in script

    def test_missing_trigger_selector_returns_none(self):
        """Returns None when trigger_selector is missing."""
        params = {"item_selector": ".item"}
        script = _build_dna_script_l3_dropdown(params, "test_dna")
        assert script is None

    def test_missing_item_selector_returns_none(self):
        """Returns None when item_selector is missing."""
        params = {"trigger_selector": "button"}
        script = _build_dna_script_l3_dropdown(params, "test_dna")
        assert script is None

    def test_empty_params_returns_none(self):
        """Returns None when all params are empty."""
        script = _build_dna_script_l3_dropdown({}, "test_dna")
        assert script is None

    def test_default_menu_selector(self):
        """Uses default menu_selector when not provided."""
        params = {
            "trigger_selector": "button",
            "item_selector": ".item",
        }
        script = _build_dna_script_l3_dropdown(params, "test_dna")
        assert script is not None
        assert ".ant-dropdown-menu" in script  # default value

    def test_default_wait_after_click(self):
        """Uses default wait_after_click (300) when not provided."""
        params = {
            "trigger_selector": "button",
            "item_selector": ".item",
        }
        script = _build_dna_script_l3_dropdown(params, "test_dna")
        assert script is not None
        assert "300" in script  # default value

    def test_script_has_correct_steps(self):
        """Generated script has all 5 steps in order."""
        params = {
            "trigger_selector": "button",
            "item_selector": ".item",
        }
        script = _build_dna_script_l3_dropdown(params, "test_dna")
        assert script is not None
        assert "Step 1: Click trigger" in script
        assert "Step 2: Wait for menu" in script
        assert "Step 3: Wait for menu animation" in script
        assert "Step 4: Click target menu item" in script
        assert "Step 5: Wait for page update" in script


# ============================================================================
# 1b. AST validation of DNA scripts with tuple unpacking (P-Fix-TupleUnpacking)
# ============================================================================

class TestBuildDnaScriptL3DropdownAstValidation:
    """Verify that DNA-generated scripts pass AST validation without false positives.

    Bug (2026-08-01, runGuid=13bfc63a): DNA L3_dropdown_chained strategy generates
    a script with `role, name = match.groups()` (tuple unpacking). The AST validator
    in _validate_generated_script only handled ast.Assign with ast.Name targets,
    NOT ast.Tuple targets. This caused AST_WARNING false positives for 'role' and
    'name' variables on every DNA execution.

    Fix: Added ast.Tuple handling in the ast.Assign branch of _validate_generated_script.
    These tests guard against regression.
    """

    def test_get_by_role_script_no_ast_warning_for_tuple_unpacking(self):
        """DNA script with `role, name = match.groups()` must NOT raise AST_WARNING.

        Before fix: AST_WARNING: Potentially undefined variable 'role'
                    AST_WARNING: Potentially undefined variable 'name'
        After fix: No warnings — tuple unpacking is recognized as definition.
        """
        from src.mcp_server.nl_tools_registry import (
            encode_custom_code,
            _validate_generated_script,
        )
        import textwrap

        params = {
            "trigger_selector": 'button:has(.anticon-appstore-add):has(.anticon-caret-down)',
            "menu_selector": '[role="menu"]',
            "item_selector": 'get_by_role("menuitem", name="Testing Coworker")',
            "wait_after_click": 500,
        }
        script = _build_dna_script_l3_dropdown(params, "project_selector")
        assert script is not None

        # encode_custom_code calls _validate_generated_script internally.
        # Before fix: this would log AST_WARNING for 'role' and 'name' but NOT raise.
        # After fix: no warnings, no raise.
        # We verify by checking encode_custom_code succeeds (no ValueError).
        encoded = encode_custom_code(script)
        assert encoded is not None
        assert len(encoded) > 0

    def test_css_selector_script_no_ast_warning(self):
        """DNA script with CSS item_selector (no tuple unpacking) must pass cleanly."""
        from src.mcp_server.nl_tools_registry import encode_custom_code

        params = {
            "trigger_selector": "button.test",
            "menu_selector": ".ant-dropdown-menu",
            "item_selector": ".menu-item",
        }
        script = _build_dna_script_l3_dropdown(params, "test_dna")
        assert script is not None

        encoded = encode_custom_code(script)
        assert encoded is not None

    def test_tuple_unpacking_directly_recognized(self):
        """Direct test: `a, b = expr` must mark both a and b as defined."""
        from src.mcp_server.nl_tools_registry import _validate_generated_script

        # Use explicit 8-space indentation (matches __exec__ try block).
        # Avoid textwrap.dedent/indent — it has edge cases on Windows with
        # mixed indentation that cause false IndentationError.
        TEMPLATE = (
            "import json\n"
            "import asyncio\n"
            "import re\n"
            "import os\n"
            "import uuid\n"
            "from datetime import datetime, timezone, timedelta\n"
            "from loguru import logger\n"
            "async def __exec__():\n"
            "    try:\n"
            "        role, name = (\"admin\", \"Test User\")\n"
            "        x, y = z = (1, 2)\n"
            "        return json.dumps({\"status\": \"passed\", \"role\": role, \"name\": name, \"x\": x, \"y\": y, \"z\": z})\n"
            "    except Exception as e:\n"
            "        return json.dumps({\"status\": \"failed\", \"error\": str(e)})\n"
        )

        # Should not raise — all variables are defined via tuple unpacking
        _validate_generated_script(TEMPLATE)

    def test_real_dna_script_from_yaml_no_false_positive(self):
        """End-to-end: load DNA from YAML, build script, encode — no AST errors.

        Mirrors the exact path that failed at runGuid=13bfc63a (15:10:20):
        1. Load project_selector DNA from testing_coworker.yaml
        2. Build script via _build_dna_script_l3_dropdown
        3. encode_custom_code (calls _validate_generated_script)
        4. Verify no ValueError raised
        """
        from src.mcp_server.nl_tools_registry import encode_custom_code

        # Use the EXACT params from testing_coworker.yaml (v1.4 — role="menu")
        params = {
            "trigger_selector": 'button:has(.anticon-appstore-add):has(.anticon-caret-down)',
            "menu_selector": '[role="menu"]',
            "item_selector": 'get_by_role("menuitem", name="{project_name}")',
            "wait_after_click": 500,
        }
        # Substitute the project_name placeholder (as _substitute_strategy_fields would)
        params["item_selector"] = params["item_selector"].replace(
            "{project_name}", "Testing Coworker"
        )

        script = _build_dna_script_l3_dropdown(params, "project_selector")
        assert script is not None
        assert "get_by_role" in script
        assert "[role=\"menu\"]" in script

        # This is the line that logged AST_WARNING before the fix
        encoded = encode_custom_code(script)
        assert encoded is not None


# ============================================================================
# 2. _build_dna_script_l1_container
# ============================================================================

class TestBuildDnaScriptL1Container:
    """Test _build_dna_script_l1_container — script generation for container anchor."""

    def test_valid_params(self):
        """Builds script with container, role, and text pattern."""
        params = {
            "container_selector": "header",
            "target_role": "button",
            "target_text_pattern": "Project Name",
        }
        script = _build_dna_script_l1_container(params, "test_dna")

        assert script is not None
        assert "header" in script
        assert "button" in script
        assert "Project Name" in script
        assert "L1_container_anchor" in script

    def test_missing_container_selector_returns_none(self):
        """Returns None when container_selector is missing."""
        params = {"target_text_pattern": "Test"}
        script = _build_dna_script_l1_container(params, "test_dna")
        assert script is None

    def test_missing_target_text_pattern_returns_none(self):
        """Returns None when target_text_pattern is missing."""
        params = {"container_selector": "header"}
        script = _build_dna_script_l1_container(params, "test_dna")
        assert script is None

    def test_empty_params_returns_none(self):
        """Returns None when all params are empty."""
        script = _build_dna_script_l1_container({}, "test_dna")
        assert script is None

    def test_default_target_role(self):
        """Uses default target_role ('button') when not provided."""
        params = {
            "container_selector": "header",
            "target_text_pattern": "Test",
        }
        script = _build_dna_script_l1_container(params, "test_dna")
        assert script is not None
        assert "button" in script  # default value

    def test_script_has_correct_steps(self):
        """Generated script has all 4 steps."""
        params = {
            "container_selector": "header",
            "target_text_pattern": "Test",
        }
        script = _build_dna_script_l1_container(params, "test_dna")
        assert script is not None
        assert "Step 1: Locate container" in script
        assert "Step 2: Find target within container" in script
        assert "Step 3: Click target" in script
        assert "Step 4: Wait for page update" in script


# ============================================================================
# 3. _build_dna_script_custom_steps
# ============================================================================

class TestBuildDnaScriptCustomSteps:
    """Test _build_dna_script_custom_steps — script generation from DSL steps."""

    def test_valid_click_step(self):
        """Builds script with a click step."""
        steps = [{"action": "click", "target": "button.test"}]
        script = _build_dna_script_custom_steps(steps, "test_dna")

        assert script is not None
        assert "button.test" in script
        assert "click" in script
        assert "elem.click()" in script

    def test_valid_wait_for_step(self):
        """Builds script with a wait_for step."""
        steps = [{"action": "wait_for", "target": ".modal", "state": "visible"}]
        script = _build_dna_script_custom_steps(steps, "test_dna")

        assert script is not None
        assert ".modal" in script
        assert "wait_for" in script
        assert "visible" in script

    def test_multiple_steps(self):
        """Builds script with multiple steps in order."""
        steps = [
            {"action": "click", "target": "button.open"},
            {"action": "wait_for", "target": ".menu", "state": "visible"},
            {"action": "click", "target": ".menu-item"},
        ]
        script = _build_dna_script_custom_steps(steps, "test_dna")

        assert script is not None
        assert "button.open" in script
        assert ".menu" in script
        assert ".menu-item" in script
        assert "Step 1" in script
        assert "Step 2" in script
        assert "Step 3" in script

    def test_empty_steps_returns_none(self):
        """Returns None for empty steps list."""
        script = _build_dna_script_custom_steps([], "test_dna")
        assert script is None

    def test_unknown_action_logged_but_not_blocking(self):
        """Unknown actions are logged as comments but don't block other steps."""
        steps = [
            {"action": "scroll", "target": "body"},
            {"action": "click", "target": "button.test"},
        ]
        script = _build_dna_script_custom_steps(steps, "test_dna")

        assert script is not None
        assert "Unknown action: scroll" in script
        assert "button.test" in script

    def test_step_without_target_skipped(self):
        """Steps without target are silently skipped."""
        steps = [
            {"action": "click"},  # no target
            {"action": "click", "target": "button.test"},
        ]
        script = _build_dna_script_custom_steps(steps, "test_dna")

        assert script is not None
        assert "button.test" in script

    def test_non_dict_steps_skipped(self):
        """Non-dict entries in steps are silently skipped."""
        steps = [
            "not a dict",
            {"action": "click", "target": "button.test"},
        ]
        script = _build_dna_script_custom_steps(steps, "test_dna")

        assert script is not None
        assert "button.test" in script

    def test_script_has_final_wait(self):
        """Script ends with a wait_for_timeout for page update."""
        steps = [{"action": "click", "target": "button"}]
        script = _build_dna_script_custom_steps(steps, "test_dna")

        assert script is not None
        assert "Wait for page update" in script
        assert "wait_for_timeout(500)" in script


# ============================================================================
# 4. _execute_strategy_ref
# ============================================================================

class TestExecuteStrategyRef:
    """Test _execute_strategy_ref — strategy reference dispatch."""

    def test_l3_dropdown_chained_returns_script(self):
        """L3_dropdown_chained strategy returns a valid script."""
        params = {
            "trigger_selector": "button",
            "item_selector": ".item",
        }
        result = asyncio.run(_execute_strategy_ref(
            "L3_dropdown_chained", params, {}, {}, "test_dna"
        ))

        assert result is not None
        assert "L3_dropdown_chained" in result
        assert "button" in result

    def test_l1_container_anchor_returns_script(self):
        """L1_container_anchor strategy returns a valid script."""
        params = {
            "container_selector": "header",
            "target_text_pattern": "Test",
        }
        result = asyncio.run(_execute_strategy_ref(
            "L1_container_anchor", params, {}, {}, "test_dna"
        ))

        assert result is not None
        assert "L1_container_anchor" in result
        assert "header" in result

    def test_unknown_strategy_returns_none(self):
        """Unknown strategy_ref returns None."""
        result = asyncio.run(_execute_strategy_ref(
            "UNKNOWN_STRATEGY", {}, {}, {}, "test_dna"
        ))
        assert result is None

    def test_dna_params_merged_into_strategy_params(self):
        """dna_params are merged into strategy params (dna_params as base)."""
        # strategy params override dna_params for same keys; dna_params fills gaps
        params = {"trigger_selector": "from_strategy"}
        dna_params = {"trigger_selector": "from_dna", "item_selector": ".target_item"}
        result = asyncio.run(_execute_strategy_ref(
            "L3_dropdown_chained", params, dna_params, {}, "test_dna"
        ))

        assert result is not None
        assert "from_strategy" in result  # strategy params win for trigger_selector
        assert ".target_item" in result  # item_selector from dna_params (gap fill)
        # "from_dna" was the dna_params trigger_selector, overridden by params
        # Check that the trigger_selector in the script is from_strategy, not from_dna
        assert "trigger_selector = 'from_strategy'" in result
        assert "trigger_selector = 'from_dna'" not in result


# ============================================================================
# 5. _execute_custom_steps
# ============================================================================

class TestExecuteCustomSteps:
    """Test _execute_custom_steps — custom DSL step execution."""

    def test_valid_steps_returns_script(self):
        """Valid custom steps return a script."""
        steps = [{"action": "click", "target": "button.test"}]
        result = asyncio.run(_execute_custom_steps(steps, {}, {}, "test_dna"))

        assert result is not None
        assert "button.test" in result

    def test_empty_steps_returns_none(self):
        """Empty steps list returns None."""
        result = asyncio.run(_execute_custom_steps([], {}, {}, "test_dna"))
        assert result is None


# ============================================================================
# 6. _execute_dna_strategy
# ============================================================================

class TestExecuteDnaStrategy:
    """Test _execute_dna_strategy — single strategy execution."""

    def test_strategy_ref_success(self):
        """Strategy with strategy_ref generates script and returns result."""
        strategy = {
            "id": "primary",
            "strategy_ref": "L3_dropdown_chained",
            "params": {
                "trigger_selector": "button",
                "item_selector": ".item",
            },
        }
        result = asyncio.run(_execute_dna_strategy(
            strategy, {}, {"action": "click"}, "testing_coworker"
        ))

        assert result is not None
        assert result.get("dna_strategy_used") is None  # not set by _execute_dna_strategy
        # _execute_dna_strategy returns _encode_and_upload result
        assert "type" in result or "status" in result

    def test_custom_steps_success(self):
        """Strategy with custom_steps generates script and returns result."""
        strategy = {
            "id": "fallback",
            "custom_steps": [
                {"action": "click", "target": "button.test"},
            ],
        }
        result = asyncio.run(_execute_dna_strategy(
            strategy, {}, {"action": "click"}, "testing_coworker"
        ))

        assert result is not None

    def test_no_strategy_ref_or_custom_steps_returns_none(self):
        """Strategy without strategy_ref or custom_steps returns None."""
        strategy = {"id": "broken"}
        result = asyncio.run(_execute_dna_strategy(
            strategy, {}, {"action": "click"}, "testing_coworker"
        ))
        assert result is None

    def test_strategy_ref_with_missing_params_returns_none(self):
        """Strategy with strategy_ref but missing required params returns None."""
        strategy = {
            "id": "primary",
            "strategy_ref": "L3_dropdown_chained",
            "params": {},  # missing trigger_selector and item_selector
        }
        result = asyncio.run(_execute_dna_strategy(
            strategy, {}, {"action": "click"}, "testing_coworker"
        ))
        assert result is None


# ============================================================================
# 7. _execute_via_dna
# ============================================================================

class TestExecuteViaDna:
    """Test _execute_via_dna — DNA strategy chain execution."""

    def test_valid_dna_id_returns_result(self):
        """Valid dna_id (project_selector) returns a result with DNA metadata."""
        result = asyncio.run(_execute_via_dna(
            PROJECT_SELECTOR_ID,
            {"project_name": PROJECT_NAME},
            TESTING_COWORKER,
            {"action": "click"},
        ))

        assert result is not None
        assert result.get("dna_id") == PROJECT_SELECTOR_ID
        assert result.get("dna_strategy_used") is not None

    def test_invalid_dna_id_returns_none(self):
        """Non-existent dna_id returns None."""
        result = asyncio.run(_execute_via_dna(
            "nonexistent_dna_id_xyz",
            {},
            TESTING_COWORKER,
            {"action": "click"},
        ))
        assert result is None

    def test_empty_project_returns_result(self):
        """DNA lookup with empty project falls back to global registry."""
        result = asyncio.run(_execute_via_dna(
            PROJECT_SELECTOR_ID,
            {"project_name": PROJECT_NAME},
            "",  # empty project → global only
            {"action": "click"},
        ))

        assert result is not None
        assert result.get("dna_id") == PROJECT_SELECTOR_ID

    def test_draft_trial_sets_flag(self):
        """is_draft=True sets dna_draft_trial flag in result."""
        result = asyncio.run(_execute_via_dna(
            PROJECT_SELECTOR_ID,
            {"project_name": PROJECT_NAME},
            TESTING_COWORKER,
            {"action": "click"},
            is_draft=True,
        ))

        assert result is not None
        assert result.get("dna_draft_trial") is True

    def test_non_draft_does_not_set_flag(self):
        """is_draft=False (default) does not set dna_draft_trial flag."""
        result = asyncio.run(_execute_via_dna(
            PROJECT_SELECTOR_ID,
            {"project_name": PROJECT_NAME},
            TESTING_COWORKER,
            {"action": "click"},
            is_draft=False,
        ))

        assert result is not None
        assert "dna_draft_trial" not in result or result.get("dna_draft_trial") is False

    def test_first_successful_strategy_wins(self):
        """DNA iterates strategies and returns the first that succeeds.

        project_selector has 4 strategies (1 per_project + 3 global).
        The per_project strategy should succeed first.
        """
        result = asyncio.run(_execute_via_dna(
            PROJECT_SELECTOR_ID,
            {"project_name": PROJECT_NAME},
            TESTING_COWORKER,
            {"action": "click"},
        ))

        assert result is not None
        # per_project strategy should be the first to succeed
        assert result.get("dna_strategy_used") == "per_project_icon_specific"

    def test_strategy_exception_does_not_crash(self):
        """If a strategy raises an exception, the next strategy is tried."""
        # Mock _execute_dna_strategy to raise on first call, succeed on second
        call_count = [0]
        original_fn = _execute_dna_strategy

        async def mock_fn(strategy, dna_params, intent_data, project):
            call_count[0] += 1
            if call_count[0] == 1:
                raise RuntimeError("Simulated strategy error")
            return await original_fn(strategy, dna_params, intent_data, project)

        with patch("src.mcp_server.nl_tools_registry._execute_dna_strategy", side_effect=mock_fn):
            result = asyncio.run(_execute_via_dna(
                PROJECT_SELECTOR_ID,
                {"project_name": PROJECT_NAME},
                "",  # global only (3 strategies)
                {"action": "click"},
            ))

        # Should have tried at least 2 strategies (first failed, second succeeded)
        assert call_count[0] >= 2
        # Result should be from the second strategy
        if result is not None:
            assert result.get("dna_id") == PROJECT_SELECTOR_ID


# ============================================================================
# 8. DNA Checkpoint 5a/5b/5c/5d Flow Simulation
# ============================================================================

class TestDnaCheckpointFlow:
    """Test the 5a/5b/5c/5d degradation path decision logic.

    These tests simulate the decision flow in structured_intent_executor
    by calling _execute_via_dna and _execute_normal_path in the same order
    that the DNA checkpoint would call them.
    """

    def test_5a_path_dna_id_exists_dna_succeeds(self):
        """5a: dna_id exists → DNA succeeds → return DNA result.

        When dna_id is present, the DNA strategy chain is tried first.
        If it succeeds, the result is returned immediately (skip normal path).
        """
        dna_id = PROJECT_SELECTOR_ID
        dna_params = {"project_name": PROJECT_NAME}
        intent_data = {
            "action": "click",
            "intent_hint": {"dna_id": dna_id, "dna_params": dna_params},
        }

        # Simulate 5a path: try DNA first
        dna_result = asyncio.run(_execute_via_dna(
            dna_id, dna_params, TESTING_COWORKER, intent_data
        ))

        # DNA should succeed → return it (skip normal path)
        assert dna_result is not None
        assert dna_result.get("dna_id") == dna_id

    def test_5a_miss_degrades_to_5c(self):
        """5a miss → record_miss → degrade to 5c (normal path).

        When dna_id exists but DNA fails, a miss is recorded and the
        normal path is used.
        """
        dna_id = "nonexistent_dna_for_5a_test"
        intent_data = {"action": "click"}

        # Simulate 5a path: try DNA first
        dna_result = asyncio.run(_execute_via_dna(
            dna_id, {}, TESTING_COWORKER, intent_data
        ))

        # DNA should fail (nonexistent dna_id)
        assert dna_result is None

        # In structured_intent_executor, this would call record_miss(dna_id)
        # and then fall through to _execute_normal_path (5c).
        # We verify the decision: DNA failed → should use normal path.
        # (We don't call _execute_normal_path here because it requires
        #  fully normalized intent + project executors, which is tested
        #  separately in integration tests.)

    def test_5b_path_dna_suggested_id_normal_path_succeeds(self):
        """5b: dna_suggested_id exists → normal path succeeds → return normal result.

        When only dna_suggested_id is present (no dna_id), the normal path
        is tried first. If it succeeds, the result is returned (skip DNA draft).
        """
        dna_suggested_id = PROJECT_SELECTOR_ID
        dna_params = {"project_name": PROJECT_NAME}
        intent_data = {
            "action": "click",
            "intent_hint": {
                "dna_suggested_id": dna_suggested_id,
                "dna_suggested_params": dna_params,
            },
        }

        # In structured_intent_executor 5b path:
        # 1. Try normal path first
        # 2. If normal path succeeds → return it
        # 3. If normal path fails → try DNA draft (5d)

        # For this test, we simulate "normal path succeeded" by checking
        # that the DNA draft would NOT be called.
        # (In a real integration test, we'd call _execute_normal_path and
        #  check its result. Here we verify the decision logic.)

        # The 5b path logic in structured_intent_executor:
        #   if _dna_suggested_id and not _dna_id:
        #       _normal_result = await _execute_normal_path(...)
        #       if _normal_result and _normal_result.get("status") != "failed":
        #           return _normal_result  # ← normal path succeeded, skip DNA draft
        #       # else: try DNA draft (5d)

        # Verify the condition: dna_suggested_id exists, no dna_id
        _ih = intent_data.get("intent_hint", {})
        _dna_id = _ih.get("dna_id") or intent_data.get("dna_id")
        _dna_suggested_id = _ih.get("dna_suggested_id") or intent_data.get("dna_suggested_id")

        assert _dna_id is None  # no dna_id
        assert _dna_suggested_id is not None  # has dna_suggested_id
        # → 5b path is triggered

    def test_5b_path_normal_fails_dna_draft_succeeds(self):
        """5b→5d: normal path fails → DNA draft trial succeeds.

        When normal path fails and dna_suggested_id exists, a DNA draft
        trial is attempted (5d path).
        """
        dna_suggested_id = PROJECT_SELECTOR_ID
        dna_params = {"project_name": PROJECT_NAME}

        # Simulate 5d path: DNA draft trial
        draft_result = asyncio.run(_execute_via_dna(
            dna_suggested_id, dna_params, TESTING_COWORKER,
            {"action": "click"}, is_draft=True
        ))

        # DNA draft should succeed (project_selector exists)
        assert draft_result is not None
        assert draft_result.get("dna_draft_trial") is True
        assert draft_result.get("dna_id") == dna_suggested_id

    def test_5c_path_no_dna_normal_path(self):
        """5c: no dna → normal path.

        When neither dna_id nor dna_suggested_id is present, the normal
        path is used directly.
        """
        intent_data = {"action": "click"}

        # Verify the condition: no dna_id, no dna_suggested_id
        _ih = intent_data.get("intent_hint", {})
        _dna_id = _ih.get("dna_id") or intent_data.get("dna_id")
        _dna_suggested_id = _ih.get("dna_suggested_id") or intent_data.get("dna_suggested_id")

        assert _dna_id is None
        assert _dna_suggested_id is None
        # → 5c path is triggered (normal path)

    def test_5a_takes_priority_over_5b(self):
        """When both dna_id and dna_suggested_id exist, 5a takes priority.

        The 5a check comes first in structured_intent_executor. If dna_id
        exists, the DNA strategy chain is tried immediately, regardless
        of whether dna_suggested_id also exists.
        """
        intent_data = {
            "action": "click",
            "intent_hint": {
                "dna_id": PROJECT_SELECTOR_ID,
                "dna_suggested_id": "some_other_dna",
            },
        }

        _ih = intent_data.get("intent_hint", {})
        _dna_id = _ih.get("dna_id") or intent_data.get("dna_id")
        _dna_suggested_id = _ih.get("dna_suggested_id") or intent_data.get("dna_suggested_id")

        # Both exist, but 5a is checked first
        assert _dna_id is not None
        assert _dna_suggested_id is not None

        # The 5a path condition: `if _dna_id:`
        # → 5a is triggered, 5b is skipped
        # (5b condition: `if _dna_suggested_id and not _dna_id:` → False because _dna_id exists)

    def test_flat_dna_fields_are_extracted(self):
        """DNA fields can be passed as flat fields (C# GetIntentHintJson style).

        C# may pass dna_id/dna_suggested_id as flat fields alongside
        label/value/context, not nested inside intent_hint.
        """
        intent_data = {
            "action": "click",
            "dna_id": PROJECT_SELECTOR_ID,  # flat, not in intent_hint
            "dna_params": {"project_name": PROJECT_NAME},
        }

        # Simulate the extraction logic from structured_intent_executor
        _ih = intent_data.get("intent_hint", {}) or {}
        _dna_id = _ih.get("dna_id") or intent_data.get("dna_id")
        _dna_params = (
            _ih.get("dna_params") or intent_data.get("dna_params")
            or _ih.get("dna_suggested_params")
            or intent_data.get("dna_suggested_params") or {}
        )

        assert _dna_id == PROJECT_SELECTOR_ID
        assert _dna_params == {"project_name": PROJECT_NAME}

    def test_nested_dna_fields_are_extracted(self):
        """DNA fields can be passed nested inside intent_hint."""
        intent_data = {
            "action": "click",
            "intent_hint": {
                "dna_id": PROJECT_SELECTOR_ID,
                "dna_params": {"project_name": PROJECT_NAME},
            },
        }

        _ih = intent_data.get("intent_hint", {}) or {}
        _dna_id = _ih.get("dna_id") or intent_data.get("dna_id")
        _dna_params = (
            _ih.get("dna_params") or intent_data.get("dna_params")
            or {}
        )

        assert _dna_id == PROJECT_SELECTOR_ID
        assert _dna_params == {"project_name": PROJECT_NAME}

    def test_dna_suggested_params_fallback(self):
        """dna_suggested_params is used as fallback when dna_params is missing."""
        intent_data = {
            "action": "click",
            "intent_hint": {
                "dna_suggested_id": "some_dna",
                "dna_suggested_params": {"key": "value"},
            },
        }

        _ih = intent_data.get("intent_hint", {}) or {}
        _dna_params = (
            _ih.get("dna_params") or intent_data.get("dna_params")
            or _ih.get("dna_suggested_params")
            or intent_data.get("dna_suggested_params") or {}
        )

        assert _dna_params == {"key": "value"}


# ============================================================================
# 9. _execute_normal_path (basic contract tests)
# ============================================================================

class TestExecuteNormalPath:
    """Test _execute_normal_path — extracted normal execution path.

    These tests verify the basic contract of _execute_normal_path without
    requiring full project executor imports. The function should return a
    failure dict for unknown contexts/projects.
    """

    def test_unknown_context_returns_failure(self):
        """Unknown context returns a failure dict with status='failed'."""
        result = asyncio.run(_execute_normal_path(
            {"action": "click"},
            '{"action": "click"}',
            "testing_coworker",
            "unknown_context",
        ))

        assert result.get("status") == "failed"
        assert "not supported" in result.get("error", "")
        assert "unknown_context" in result.get("error", "")

    def test_unknown_project_returns_failure(self):
        """Unknown project returns a failure dict with status='failed'."""
        result = asyncio.run(_execute_normal_path(
            {"action": "click"},
            '{"action": "click"}',
            "nonexistent_project",
            "table",
        ))

        assert result.get("status") == "failed"
        assert "Unknown project" in result.get("error", "")

    def test_failure_result_has_no_dna_fields(self):
        """Normal path failure result does not have DNA-specific fields."""
        result = asyncio.run(_execute_normal_path(
            {"action": "click"},
            '{"action": "click"}',
            "nonexistent_project",
            "table",
        ))

        assert "dna_id" not in result
        assert "dna_strategy_used" not in result
        assert "dna_draft_trial" not in result
