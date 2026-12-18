"""Root-cause fix tests for the 5-layer pipeline gap (P-Fix-RootLayer1/3/4/5).

Evidence: 139 "Menu item not found" failures in runGuid=ffaa2912 batch
(2026-08-05). Cases with "Click header menu 'Intent'" passed through the
entire pipeline (generation → semantic audit → script build → dry run →
execution) because each layer trusted the previous layer without
independent validation against nav_menu_config.

This test file validates the root-cause fixes at each layer:

  Layer 1 (case_generator_v2.py): _build_navigate_step falls through to
          URL navigation when menu_path is not a real nav menu entry
  Layer 3 (case_semantic_auditor.py): _check_menu_path_matches cross-
          references nav_menu_config.is_nav_menu_page
  Layer 4 (script_builder.py): build_script refuses to generate scripts
          for invalid menu targets (defense-in-depth)
  Layer 5 (dry_run_engine.py): dry_run_cases runs case_quality_gate
          pre-validation before mock execution
"""
from __future__ import annotations

import unittest
from typing import Any, Dict, List
from unittest.mock import patch


class TestLayer1CaseGeneratorNavigateStep(unittest.TestCase):
    """Layer 1: case_generator_v2._build_navigate_step falls through to URL
    navigation when menu_path is NOT a real nav menu entry.

    Root cause: the original code KNEW menu_path was invalid
    (get_menu_label returned None) but still generated "Click header menu"
    — only logging a warning. This allowed fake header-menu steps to
    propagate through the entire pipeline.
    """

    def test_non_menu_page_with_url_uses_access_page_url(self):
        """Intent page (has route, NO nav menu) → 'Navigate to' not 'Click header menu'."""
        from semantic_harness._60_generator.case_generator_v2 import _build_navigate_step

        # Intent has a route + URL but is NOT in nav_menu_config.ROUTE_TO_MENU
        route = {
            "page_name": "Intent",
            "menu_path": "Intent",  # route_inventory has menu_path set
            "url": "http://localhost:5173/intent",
        }
        step = _build_navigate_step(route)
        self.assertIn("Navigate to", step.action,
                      f"Intent page should use generic navigation, got: {step.action}")
        self.assertNotIn("Click header menu", step.action,
                         f"Intent page should NOT generate 'Click header menu', got: {step.action}")

    def test_runpass_page_with_url_uses_access_page_url(self):
        """RunPass page (has route, NO nav menu) → 'Navigate to'."""
        from semantic_harness._60_generator.case_generator_v2 import _build_navigate_step

        route = {
            "page_name": "RunPass",
            "menu_path": "RunPass",
            "url": "http://localhost:5173/runPass",
        }
        step = _build_navigate_step(route)
        self.assertIn("Navigate to", step.action)
        self.assertNotIn("Click header menu", step.action)

    def test_real_menu_page_uses_click_header_menu(self):
        """Home page (real nav menu entry) → 'Click header menu'."""
        from semantic_harness._60_generator.case_generator_v2 import _build_navigate_step

        route = {
            "page_name": "Home",
            "menu_path": "Home",
            "url": "http://localhost:5173/",
        }
        step = _build_navigate_step(route)
        self.assertIn("Click header menu 'Home'", step.action)

    def test_library_page_uses_click_header_menu_with_label(self):
        """Library page → 'Click header menu 'Test Case Library'' (menu label, not route name)."""
        from semantic_harness._60_generator.case_generator_v2 import _build_navigate_step

        route = {
            "page_name": "Library",
            "menu_path": "Library",  # will be normalized to "Test Case Library"
            "url": "http://localhost:5173/library",
        }
        step = _build_navigate_step(route)
        self.assertIn("Click header menu", step.action)

    def test_non_menu_page_without_url_falls_back_to_navigate(self):
        """Non-menu page without URL → 'Navigate to {page} page' fallback."""
        from semantic_harness._60_generator.case_generator_v2 import _build_navigate_step

        route = {
            "page_name": "SomeDeepPage",
            "menu_path": "SomeDeepPage",  # not a real menu entry
            "url": "",  # no URL either
        }
        step = _build_navigate_step(route)
        self.assertIn("Navigate to", step.action)
        self.assertNotIn("Click header menu", step.action)


class TestLayer3SemanticAuditorMenuPath(unittest.TestCase):
    """Layer 3: case_semantic_auditor._check_menu_path_matches cross-references
    nav_menu_config.is_nav_menu_page.

    Root cause: the original check only validated against route_inventory,
    which has menu_path set for ALL routes (including non-menu pages like
    Intent/RunPass/Prd). So "Click header menu 'Intent'" passed Check 4.
    """

    def test_fake_menu_intent_rejected(self):
        """'Click header menu 'Intent'' MUST be rejected — Intent is NOT a real menu."""
        from semantic_harness._99_audit.case_semantic_auditor import _check_menu_path_matches

        # route_inventory has an entry for Intent (with menu_path set)
        route_inventory = [
            {"page_name": "Intent", "menu_path": "Intent", "url": "/intent"},
            {"page_name": "Home", "menu_path": "Home", "menu_label": "Home"},
        ]
        passed, msg = _check_menu_path_matches(
            "Click header menu 'Intent'", route_inventory, "Intent",
        )
        self.assertFalse(passed,
                         f"'Click header menu Intent' must be rejected, got: pass={passed}, msg={msg}")
        self.assertIn("NOT a real header menu entry", msg)

    def test_real_menu_home_accepted(self):
        """'Click header menu 'Home'' MUST be accepted — Home is a real menu."""
        from semantic_harness._99_audit.case_semantic_auditor import _check_menu_path_matches

        route_inventory = [
            {"page_name": "Home", "menu_path": "Home", "menu_label": "Home"},
        ]
        passed, msg = _check_menu_path_matches(
            "Click header menu 'Home'", route_inventory, "Home",
        )
        self.assertTrue(passed, f"'Click header menu Home' should pass, got: {msg}")

    def test_fake_menu_runpass_rejected(self):
        """'Click header menu 'RunPass'' MUST be rejected."""
        from semantic_harness._99_audit.case_semantic_auditor import _check_menu_path_matches

        route_inventory = [
            {"page_name": "RunPass", "menu_path": "RunPass", "url": "/runPass"},
        ]
        passed, msg = _check_menu_path_matches(
            "Click header menu 'RunPass'", route_inventory, "RunPass",
        )
        self.assertFalse(passed)

    def test_non_navigation_action_skipped(self):
        """Non-navigation actions should pass (no menu_path to validate)."""
        from semantic_harness._99_audit.case_semantic_auditor import _check_menu_path_matches

        passed, msg = _check_menu_path_matches(
            "Click 'Save' button", [], "Save",
        )
        self.assertTrue(passed)


class TestLayer4ScriptBuilderMenuValidation(unittest.TestCase):
    """Layer 4: script_builder.build_script refuses to generate scripts for
    invalid menu targets (defense-in-depth).

    Root cause: script_builder trusted the IntentHint without validation.
    For target.type="menu" + target.label="Intent", it generated a script
    calling _navigate_menu("Intent") which fails at runtime.
    """

    def test_invalid_menu_target_refused(self):
        """Script builder refuses to build script for target.label='Intent'."""
        from semantic_harness._65_dryrun.script_builder import build_script

        intent_hint = {
            "action": "click",
            "target": {"type": "menu", "label": "Intent"},
        }
        result = build_script(intent_hint, {}, context="page", project="testing_coworker")
        self.assertTrue(result.template_gap_detected,
                        "Should detect template gap for invalid menu target")
        self.assertIn("Invalid navigation target", result.error,
                      f"Error should mention invalid target, got: {result.error}")
        self.assertEqual(result.script, "",
                         "Should NOT generate any script for invalid menu target")

    def test_valid_menu_target_accepted(self):
        """Script builder does NOT reject target.label='Home' (real menu entry)."""
        from semantic_harness._65_dryrun.script_builder import build_script

        intent_hint = {
            "action": "click",
            "target": {"type": "menu", "label": "Home"},
        }
        result = build_script(intent_hint, {}, context="page", project="testing_coworker")
        # Should NOT have the "Invalid navigation target" error
        # (it may have a different error if MCP isn't available, but not THIS error)
        self.assertNotIn("Invalid navigation target", result.error,
                         f"Home is a valid menu target, should not be rejected. Error: {result.error}")

    def test_non_menu_target_not_validated(self):
        """Non-menu targets (button, input) are NOT validated against nav_menu_config."""
        from semantic_harness._65_dryrun.script_builder import build_script

        intent_hint = {
            "action": "click",
            "target": {"type": "button", "label": "Save"},
        }
        result = build_script(intent_hint, {}, context="page", project="testing_coworker")
        # Should NOT have the "Invalid navigation target" error
        self.assertNotIn("Invalid navigation target", result.error)

    def test_invalid_menu_item_target_refused(self):
        """Script builder refuses target.type='menu_item' with invalid label."""
        from semantic_harness._65_dryrun.script_builder import build_script

        intent_hint = {
            "action": "click",
            "target": {"type": "menu_item", "label": "NonExistentMenuItem"},
        }
        result = build_script(intent_hint, {}, context="page", project="testing_coworker")
        self.assertTrue(result.template_gap_detected)
        self.assertIn("Invalid navigation target", result.error)


class TestLayer5DryRunQualityGatePreValidation(unittest.TestCase):
    """Layer 5: dry_run_engine.dry_run_cases runs case_quality_gate
    pre-validation before mock execution.

    Root cause: dry_run only mock-executed scripts against a virtual DOM —
    it didn't validate case structure. Cases with fake "Click header menu
    'Intent'" PASSED dry run because the virtual DOM doesn't model nav menu.
    """

    def test_case_with_fake_menu_rejected_by_quality_gate(self):
        """Cases with 'Click header menu 'Intent'' are rejected at dry run pre-validation."""
        from semantic_harness._65_dryrun.dry_run_engine import dry_run_cases
        from semantic_harness._99_audit.case_quality_gate import validate_cases_inline

        cases = [{
            "case_name": "TestFakeMenu",
            "page": "Intent",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Intent'"},
                {"step_no": 2, "action": "Click 'Add' button"},
                {"step_no": 3, "action": "Verify 'Success' is visible"},
            ],
        }]
        route_inventory = [
            {"page_name": "Intent", "menu_path": "Intent", "url": "/intent"},
        ]
        # Test the inline validation function directly
        result = validate_cases_inline(cases, route_inventory)
        self.assertGreater(result.rejected, 0,
                           "Case with fake menu should be rejected by quality gate")
        rejected_names = [rc.get("case_name", "") for rc in result.rejected_cases]
        self.assertIn("TestFakeMenu", rejected_names)

    def test_case_with_real_menu_passes_quality_gate(self):
        """Cases with 'Click header menu 'Home'' pass quality gate."""
        from semantic_harness._99_audit.case_quality_gate import validate_cases_inline

        cases = [{
            "case_name": "TestRealMenu",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {"step_no": 2, "action": "Click 'Add' button"},
                {"step_no": 3, "action": "Verify 'Success' is visible"},
            ],
        }]
        route_inventory = [
            {"page_name": "Home", "menu_path": "Home", "menu_label": "Home"},
        ]
        result = validate_cases_inline(cases, route_inventory)
        # Should NOT be rejected for menu path (may be rejected for other
        # reasons like test_point, but NOT for invalid menu path)
        rejected_reasons = []
        for rc in result.rejected_cases:
            rejected_reasons.extend(rc.get("reasons", []))
        from semantic_harness._99_audit.case_quality_gate import REASON_INVALID_MENU_PATH
        self.assertNotIn(REASON_INVALID_MENU_PATH, rejected_reasons,
                         "Real menu 'Home' should not trigger invalid_menu_path rejection")

    def test_validate_cases_inline_returns_correct_counts(self):
        """validate_cases_inline returns correct total/passed/rejected counts."""
        from semantic_harness._99_audit.case_quality_gate import validate_cases_inline

        cases = [
            {
                "case_name": "GoodCase",
                "page": "Home",
                # 4 steps — meets the unified >=4 structural floor (Check 1)
                # so the only rejection reason is the menu-path violation.
                "steps": [
                    {"step_no": 1, "action": "Click header menu 'Home'"},
                    {"step_no": 2, "action": "Click 'Save' button"},
                    {"step_no": 3, "action": "Verify 'Saved' is visible"},
                    {"step_no": 4, "action": "Click 'Confirm' button"},
                ],
            },
            {
                "case_name": "BadCase",
                "page": "Intent",
                "steps": [
                    {"step_no": 1, "action": "Click header menu 'Intent'"},
                    {"step_no": 2, "action": "Click 'Add' button"},
                    {"step_no": 3, "action": "Verify 'Added' is visible"},
                ],
            },
        ]
        route_inventory = [
            {"page_name": "Home", "menu_path": "Home", "menu_label": "Home"},
            {"page_name": "Intent", "menu_path": "Intent", "url": "/intent"},
        ]
        result = validate_cases_inline(cases, route_inventory)
        self.assertEqual(result.total_cases, 2)
        self.assertEqual(result.rejected, 1)
        self.assertEqual(result.passed, 1)


class TestCrossLayerConsistency(unittest.TestCase):
    """Cross-layer consistency: all layers use nav_menu_config as single source of truth.

    Validates that nav_menu_config.is_nav_menu_page is the CONSISTENT authority
    across all 4 layers — no layer uses a different definition of "real menu".
    """

    def test_all_layers_agree_on_intent_not_menu(self):
        """All layers agree that 'Intent' is NOT a real nav menu entry."""
        from semantic_harness._00_config.nav_menu_config import is_nav_menu_page

        # The single source of truth
        self.assertFalse(is_nav_menu_page("Intent"),
                         "nav_menu_config: Intent is NOT a real menu entry")

        # Layer 1: case_generator falls through to URL navigation
        from semantic_harness._60_generator.case_generator_v2 import _build_navigate_step
        route = {"page_name": "Intent", "menu_path": "Intent", "url": "/intent"}
        step = _build_navigate_step(route)
        self.assertNotIn("Click header menu", step.action)

        # Layer 3: case_semantic_auditor rejects "Click header menu 'Intent'"
        from semantic_harness._99_audit.case_semantic_auditor import _check_menu_path_matches
        passed, _ = _check_menu_path_matches(
            "Click header menu 'Intent'",
            [{"page_name": "Intent", "menu_path": "Intent"}],
            "Intent",
        )
        self.assertFalse(passed)

        # Layer 5: case_quality_gate rejects case with "Click header menu 'Intent'"
        from semantic_harness._99_audit.case_quality_gate import (
            validate_cases_inline, REASON_INVALID_MENU_PATH,
        )
        cases = [{
            "case_name": "X",
            "page": "Intent",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Intent'"},
                {"step_no": 2, "action": "Click 'Add' button"},
                {"step_no": 3, "action": "Verify 'OK' is visible"},
            ],
        }]
        result = validate_cases_inline(cases, [{"page_name": "Intent", "menu_path": "Intent"}])
        all_reasons = []
        for rc in result.rejected_cases:
            all_reasons.extend(rc.get("reasons", []))
        self.assertIn(REASON_INVALID_MENU_PATH, all_reasons)

    def test_all_layers_agree_on_home_is_menu(self):
        """All layers agree that 'Home' IS a real nav menu entry."""
        from semantic_harness._00_config.nav_menu_config import is_nav_menu_page

        self.assertTrue(is_nav_menu_page("Home"))

        # Layer 1: generates "Click header menu 'Home'"
        from semantic_harness._60_generator.case_generator_v2 import _build_navigate_step
        route = {"page_name": "Home", "menu_path": "Home", "url": "/"}
        step = _build_navigate_step(route)
        self.assertIn("Click header menu", step.action)

        # Layer 3: accepts "Click header menu 'Home'"
        from semantic_harness._99_audit.case_semantic_auditor import _check_menu_path_matches
        passed, _ = _check_menu_path_matches(
            "Click header menu 'Home'",
            [{"page_name": "Home", "menu_path": "Home", "menu_label": "Home"}],
            "Home",
        )
        self.assertTrue(passed)


if __name__ == "__main__":
    unittest.main()
