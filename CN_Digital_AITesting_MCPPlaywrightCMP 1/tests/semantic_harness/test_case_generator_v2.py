"""Unit tests for case_generator_v2.py — Phase G + regression tests for 4 known bugs.

Phase G tests (new, spec §13.24 — scenario-driven generation):
  - ``load_semantic_layers`` loads all 5 layers (URR, roles, intents, snapshot, locators)
  - ``generate_cases`` uses two-stage matching (Stage 1 deterministic + Stage 2 LLM fallback)
  - ``generate_cases`` produces scenario-tagged cases via SCENARIO_REGISTRY (P1-P27)
  - Supervision gate placeholder accepts all cases
  - Save cases serializes both new (scenario dict) + legacy (dataclass) cases

Regression tests (existing, spec §8.6.18 — 4 known bugs):
  1. Navigation URL in action text — should put URL in intent_hint.value
  2. Verify target is API route — should verify UI elements only
  3. page_name as nav target (no menu_path) — should use URL navigation
  4. TestId NULL on import — handled by case_importer, not generator
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest

from semantic_harness._60_generator.case_generator_v2 import (
    CaseGenerationError,
    _CREATE_FLOW_SIDS,
    _apply_nav_override,
    _get_create_form_submit,
    _is_layout_nomenu_route,
    _build_navigate_step,
    _build_click_step,
    _build_fill_step,
    _build_verify_title_step,
    _build_verify_columns_step,
    _build_verify_label_visible_step,
    _classify_page,
    _is_modal_opener,
    _scenario_steps_to_cases,
    _supervision_gate,
    GENERATION_PROFILES,
    filter_cases_for_profile,
    generate_cases,
    generate_cases_legacy,
    load_semantic_layers,
    save_cases,
    GeneratedStep,
    GeneratedCase,
)
from semantic_harness._50_scenarios.scenario_router import ScenarioAssignment
from semantic_harness._30_ast_rules.rule_schemas import BusinessRule, RuleCoverage
from semantic_harness._30_ast_rules.urr_serializer import URRDocument


# P-Fix-ExecutabilityGate (Phase G tests): the per-page fallback loop in
# ``generate_cases`` runs an "Executability Contract Gate" that calls
# ``_validate_step_executability(step, page, "testing_coworker")`` with a
# HARDCODED project name. The gate validates each case's first real action
# step against the real testing_coworker project's DOM (test_points.json) and
# DROPS the case when the label is not found there. Phase G tests use synthetic
# labels (e.g. "Add User") that don't exist in the real project, so every
# case would be dropped → "No cases generated for project 'test_project'".
#
# These tests exercise scenario routing/generation, NOT executability, so we
# stub the gate to always pass. The 4-tuple matches
# ``_validate_step_executability``'s contract:
# ``(passed, rewritten_target, failed_dimensions, repair_actions_taken)``.
_EXECUTABILITY_PASS = (True, None, [], [])


# ── Bug 1: Navigation URL in action text ─────────────────────────────────────

class TestBug1NavigationUrlInAction:
    """Bug 1: 'Navigate to http://localhost:5173/runpass' fails because
    executor can't find URLs as menu items.

    Spec harness-ontology-driven-breakthrough §1.3 P2 consolidation (Task 6):
    ALL navigation steps now use ONE of two unified formats — no special-case
    "Access page url" verb for menu-less pages. The URL is injected at runtime
    via ``intent_hint.value`` by the standardizer (per spec §8.6.18 bug fix
    #1 + #3), NOT embedded in the action text.

    Unified formats:
      - ``Click header menu 'X'``                       (top-level menu_path)
      - ``Hover 'Parent' header menu then click 'Child'`` (dropdown submenu)
      - ``Navigate to {page_name} page``                (no menu_path — unified)
    """

    def test_navigate_action_uses_unified_navigate_to_format(self):
        """Layout_nomenu pages with URL use 'Navigate to {page} page' format.

        P-Fix-NoUrlNav: non-menu pages with URLs use the unified
        'Navigate to {page_name} page' format. The URL is injected at
        runtime via ``intent_hint.value`` by the standardizer, NOT
        embedded in the action text.
        """
        route = {
            "page_name": "RunPass",
            "menu_path": "",
            "url": "http://localhost:5173/runpass",
            "layout": "nomenu",
        }
        step = _build_navigate_step(route)
        assert "Navigate to" in step.action, \
            f"Expected 'Navigate to' format for layout_nomenu WITH url, got: {step.action}"
        assert "RunPass" in step.action, \
            f"Page name must appear in action: {step.action}"
        assert "Click header menu" not in step.action, \
            f"Layout_nomenu must NOT use 'Click header menu': {step.action}"

    def test_navigate_action_with_menu_path_does_not_contain_url(self):
        """Menu-path navigation should NOT include URL in action text."""
        route = {
            "page_name": "Home",
            "menu_path": "Home",
            "url": "http://localhost:5173/home",
            "layout": "default",
        }
        step = _build_navigate_step(route)
        assert "http" not in step.action, \
            f"URL leaked into menu navigation: {step.action}"
        assert "Click header menu" in step.action

    def test_navigate_with_menu_path_uses_menu_path(self):
        route = {
            "page_name": "Home",
            "menu_path": "Home",
            "url": "/home",
            "layout": "default",
        }
        step = _build_navigate_step(route)
        # Should use menu click, not URL navigation
        assert "Home" in step.action
        assert "Click header menu" in step.action


# ── Bug 2: Verify target is API route ────────────────────────────────────────

class TestBug2VerifyApiRoute:
    """Bug 2: 'Verify GET TestCase/GetTestcase' fails because API routes are
    not visible on page.

    Fix: Verify UI elements only (title, table columns, form labels).
    """

    def test_verify_title_target_is_not_api_route(self):
        step = _build_verify_title_step("Projects", step_no=2)
        assert "GET" not in step.action
        assert "POST" not in step.action
        assert "TestCase/" not in step.action
        assert "Projects" in step.action

    def test_verify_columns_target_is_not_api_route(self):
        step = _build_verify_columns_step(["Name", "Email"], step_no=2)
        assert "GET" not in step.action
        assert "POST" not in step.action
        assert "TestCase/" not in step.action

    def test_verify_columns_contains_actual_column_names(self):
        step = _build_verify_columns_step(["Name", "Email", "Role"], step_no=2)
        assert "Name" in step.action
        assert "Email" in step.action
        assert "Role" in step.action


# ── Bug 3: page_name as nav target (no menu_path) ────────────────────────────

class TestBug3PageNameNavTarget:
    """Bug 3: 'Navigate to RunPassPage page' fails if no menu entry.

    Spec harness-ontology-driven-breakthrough §1.3 P2 consolidation (Task 6):
    Two-tier navigation strategy with UNIFIED action verb format:
      1. If menu_path exists → generate menu click step
         ("Click header menu 'X'" or "Hover 'P' header menu then click 'C'")
      2. If no menu_path (layout_nomenu) → generate unified nav step
         ("Navigate to {page_name} page") — URL injected via intent_hint.value
         at runtime, NOT embedded in action text.
    """

    def test_layout_nomenu_route_detected(self):
        route = {"page_name": "Login", "menu_path": "", "url": "/login",
                 "layout": "nomenu"}
        assert _is_layout_nomenu_route(route) is True

    def test_default_layout_route_not_nomenu(self):
        route = {"page_name": "Home", "menu_path": "Home", "url": "/home",
                 "layout": "default"}
        assert _is_layout_nomenu_route(route) is False

    def test_nomenu_route_generates_unified_navigate_step(self):
        """No-menu_path routes use 'Navigate to {page} page' unified format.

        P-Fix-NoUrlNav: non-menu pages with URLs use the unified
        'Navigate to {page_name} page' format. The URL is injected at
        runtime via ``intent_hint.value``, NOT embedded in the action text.
        """
        route = {"page_name": "Login", "menu_path": "", "url": "/login",
                 "layout": "nomenu"}
        step = _build_navigate_step(route)
        # Should NOT have "Click header menu" — that requires menu_path
        assert "Click header menu" not in step.action
        # P-Fix-NoUrlNav: layout_nomenu WITH url → "Navigate to {page} page"
        assert "Navigate to" in step.action, \
            f"Expected 'Navigate to' for nomenu WITH url, got: {step.action}"
        assert "Login" in step.action, \
            f"Page name must appear in action: {step.action}"
        assert "Access page url" not in step.action, \
            f"Old 'Access page url' format must not be used: {step.action}"


# ── _classify_page ───────────────────────────────────────────────────────────

class TestClassifyPage:
    """Test page template classification heuristics."""

    def test_form_only_classifies_as_form(self):
        intents = [
            {"action": "fill", "label": "Name", "label_type": "form_item"},
            {"action": "fill", "label": "Email", "label_type": "form_item"},
        ]
        assert _classify_page(intents) == "form"

    def test_table_columns_classifies_as_table(self):
        intents = [
            {"action": "verify_column", "label": "Name",
             "label_type": "table_column"},
            {"action": "verify_column", "label": "Email",
             "label_type": "table_column"},
        ]
        assert _classify_page(intents) == "table"

    def test_form_with_modal_opener_classifies_as_modal(self):
        """Form + modal opener button (New/Add/Edit) → modal."""
        intents = [
            {"action": "fill", "label": "Name", "label_type": "form_item"},
            {"action": "click", "label": "New", "label_type": "button"},
        ]
        assert _classify_page(intents) == "modal"

    def test_only_buttons_classifies_as_page(self):
        intents = [
            {"action": "click", "label": "Save", "label_type": "button"},
            {"action": "click", "label": "Cancel", "label_type": "button"},
        ]
        assert _classify_page(intents) == "page"

    def test_empty_intents_classifies_as_page(self):
        assert _classify_page([]) == "page"

    def test_modal_opener_keywords_all_trigger_modal(self):
        """New/Add/Create/Upload/Import are modal openers.

        NOTE: 'Edit' and 'Delete' are NOT modal openers — they open row-level
        edit/delete actions, not create-flow forms. Including them caused
        P1/P5/P16 to pick 'Edit' as the create-button, opening the wrong form.
        See case_generator_v2._MODAL_OPENER_KEYWORDS comment for rationale.
        """
        for keyword in ["New", "Add", "Create", "Upload", "Import"]:
            intents = [
                {"action": "fill", "label": "X", "label_type": "form_item"},
                {"action": "click", "label": keyword, "label_type": "button"},
            ]
            assert _classify_page(intents) == "modal", \
                f"Failed for keyword '{keyword}'"

    def test_edit_and_delete_are_not_modal_openers(self):
        """Edit/Delete should NOT classify page as modal (they are row actions)."""
        for keyword in ["Edit", "Delete"]:
            intents = [
                {"action": "fill", "label": "X", "label_type": "form_item"},
                {"action": "click", "label": keyword, "label_type": "button"},
            ]
            # With only Edit/Delete as click buttons (no New/Add/Create),
            # page classifies as 'form' (has form items, no modal opener)
            assert _classify_page(intents) == "form", \
                f"Edit/Delete should NOT be modal opener (got '{keyword}')"


# ── Step builders ────────────────────────────────────────────────────────────

class TestStepBuilders:
    def test_build_click_step(self):
        step = _build_click_step("Save", target_type="button", step_no=3)
        assert step.step_no == 3
        assert "Save" in step.action
        assert "button" in step.action.lower()

    def test_build_fill_step(self):
        step = _build_fill_step("Name", "John Doe", step_no=2)
        assert step.step_no == 2
        assert "Name" in step.action
        assert "John Doe" in step.action

    def test_build_verify_title_step(self):
        step = _build_verify_title_step("Projects", step_no=2)
        assert step.step_no == 2
        assert "Projects" in step.action
        assert "Verify" in step.action

    def test_build_verify_columns_step(self):
        step = _build_verify_columns_step(["A", "B"], step_no=2)
        assert step.step_no == 2
        assert "A" in step.action
        assert "B" in step.action
        assert "Verify" in step.action

    def test_build_verify_columns_step_empty(self):
        """Empty columns list should still produce a step (degenerate)."""
        step = _build_verify_columns_step([], step_no=2)
        assert step.step_no == 2


# ── Bug 5: Modal opener first-word match (spec §8.6.23) ──────────────────────

class TestBug5ModalOpenerFirstWordMatch:
    """Bug 5: "Add Intent" button didn't match exact set {"Add"} → IntentPage
    misclassified as "form" → case tried to fill hidden modal input.

    Fix: `_is_modal_opener` uses FIRST-WORD match instead of exact-label match.
    """

    def test_is_modal_opener_add_intent(self):
        """'Add Intent' → first word 'Add' → modal opener."""
        assert _is_modal_opener("Add Intent") is True

    def test_is_modal_opener_new_project(self):
        """'New Project' → first word 'New' → modal opener."""
        assert _is_modal_opener("New Project") is True

    def test_is_modal_opener_edit_user(self):
        """'Edit User' → first word 'Edit' → NOT a modal opener.

        Bug fix (2026-07-28): 'Edit' was removed from _MODAL_OPENER_KEYWORDS
        because it opens an edit form (row-level action), not a create form.
        Including it caused P1/P5/P16 to pick 'Edit' as the create-button.
        """
        assert _is_modal_opener("Edit User") is False

    def test_is_modal_opener_save(self):
        """'Save' is NOT a modal opener (first word 'Save' not in keywords)."""
        assert _is_modal_opener("Save") is False

    def test_is_modal_opener_address_book(self):
        """'Address Book' is NOT a modal opener — first word 'Address' not in
        keywords. This avoids false-positive on labels starting with 'Add'
        substring (e.g. 'Address')."""
        assert _is_modal_opener("Address Book") is False

    def test_is_modal_opener_empty(self):
        assert _is_modal_opener("") is False

    def test_is_modal_opener_none(self):
        assert _is_modal_opener(None) is False  # type: ignore[arg-type]

    def test_classify_intent_page_as_modal(self):
        """IntentPage has form 'Intent Name' + button 'Add Intent' → modal.

        This is the regression test for the actual user-reported failure:
        'Input not found (label=Intent Name)' — caused by misclassification
        as 'form' (case tried to fill hidden modal input).
        """
        intents = [
            {"action": "fill", "label": "Intent Name", "label_type": "form_item"},
            {"action": "fill", "label": "Selected Steps", "label_type": "form_item"},
            {"action": "click", "label": "Add Intent", "label_type": "button"},
        ]
        assert _classify_page(intents) == "modal"

    def test_classify_address_book_as_form(self):
        """Form with 'Address Book' button → form (NOT modal — 'Address' is
        not a modal opener keyword, even though it starts with 'Add')."""
        intents = [
            {"action": "fill", "label": "Name", "label_type": "form_item"},
            {"action": "click", "label": "Address Book", "label_type": "button"},
        ]
        assert _classify_page(intents) == "form"


# ── Phase G: load_semantic_layers (spec §13.24.2 step 1) ────────────────────

def _make_business_rule(rule_id: str = "R-001", rtype: str = "validation") -> BusinessRule:
    """Build a minimal valid BusinessRule for Phase G tests."""
    return BusinessRule(
        id=rule_id, source="ast", source_file="src/Test.tsx", source_line=10,
        condition="email === ''", action="setError('Email required')",
        type=rtype, severity="major", dependencies=["email"],
        precondition="form_loaded", postcondition="error_displayed",
        coverage=RuleCoverage(triggered_by="fill empty value", verified_by="check error"),
    )


def _make_layers(
    *,
    intent_hints: Dict[str, List[Dict[str, Any]]] = None,
    snapshot: Dict[str, Any] = None,
    rules: List[BusinessRule] = None,
    roles_config: Dict[str, Any] = None,
    project: str = "test_project",
) -> Dict[str, Any]:
    """Build a minimal semantic-layers dict (matches load_semantic_layers output)."""
    return {
        "project": project,
        "config": None,
        "urr": URRDocument(project=project, rules=rules or []),
        "rules": list(rules or []),
        "roles_config": roles_config or {},
        "intent_hints": intent_hints or {},
        "snapshot": snapshot or {},
        "locator_assignments": {},
    }


class TestLoadSemanticLayers:
    """Spec §13.24.2 step 1: load_semantic_layers loads all 5 layers from disk."""

    def test_returns_dict_with_required_keys(self, tmp_path: Path):
        """load_semantic_layers returns dict with all 5 layer keys."""
        # Build a minimal project output_dir
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        # Layer 0 (URR/business_rules fallback)
        (output_dir / "business_rules.json").write_text(
            json.dumps({"project": "test", "rules": []}), encoding="utf-8",
        )
        # Layer 1 (intent_hints)
        bundle = output_dir / "semantic_layer_bundle"
        bundle.mkdir()
        (bundle / "intent_hints.json").write_text(
            json.dumps({"UserList": [{"action": "click", "label": "Add"}]}),
            encoding="utf-8",
        )
        # Layer 2 (snapshot)
        (bundle / "snapshot.json").write_text("{}", encoding="utf-8")

        # Mock ProjectConfig.load to return a config pointing at our tmp_path
        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test")
        fake_config.output_dir = output_dir

        with patch(
            "semantic_harness._60_generator.case_generator_v2.ProjectConfig.load",
            return_value=fake_config,
        ):
            layers = load_semantic_layers("test")

        assert "project" in layers
        assert "config" in layers
        assert "urr" in layers
        assert "rules" in layers
        assert "roles_config" in layers
        assert "intent_hints" in layers
        assert "snapshot" in layers
        assert "locator_assignments" in layers

    def test_missing_layers_default_to_empty(self, tmp_path:Path):
        """Missing layers default to empty values (not None) per spec."""
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        # No files at all — should default everything to empty
        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test")
        fake_config.output_dir = output_dir

        with patch(
            "semantic_harness._60_generator.case_generator_v2.ProjectConfig.load",
            return_value=fake_config,
        ):
            layers = load_semantic_layers("test")

        # All layers should be empty (truthy checks work, no None)
        assert layers["intent_hints"] == {}
        assert layers["snapshot"] == {}
        assert layers["roles_config"] == {}
        assert layers["rules"] == []


# ── Phase G: generate_cases (spec §13.24.2) ─────────────────────────────────

# ── Helpers for scenario-first routing tests ────────────────────────────────
# The scenario-first refactor replaced the two-stage selector
# (preselect_patterns + select_scenarios_with_llm_fallback) with
# route_page_to_scenarios. Tests now mock route_page_to_scenarios to return
# ScenarioAssignment objects with concrete params (extracted from
# element_registry by the real router, but supplied directly in tests).

def _make_p1_params() -> Dict[str, Any]:
    """Params for P1 (Create Entity) — needs add_button, 2+ form_fields, submit_button."""
    return {
        "add_button": "Add User",
        "form_fields": ["Name", "Email"],
        "submit_button": "Save",
        "verify_field": "Name",
    }


def _make_p9_params() -> Dict[str, Any]:
    """Params for P9 (Table Interaction) — needs table_columns."""
    return {"table_columns": ["Name"]}


def _make_p15_params() -> Dict[str, Any]:
    """Params for P15 (Progressive Validation) — empty (self-skips with no rules)."""
    return {}


def _patch_generate_cases_deps(
    layers: Dict[str, Any],
    *,
    element_registry: Optional[list] = None,
    overrides: Optional[dict] = None,
    route_return: Optional[List[ScenarioAssignment]] = None,
    route_side_effect: Optional[Any] = None,
    mock_supervision_gate: bool = True,
):
    """Patch generate_cases dependencies for the scenario-first flow.

    Returns a tuple of context managers (entered via ExitStack) — callers
    use it as ``with _patch_generate_cases_deps(layers, ...) as (mock_route, ...):``.
    """
    from contextlib import ExitStack
    from types import SimpleNamespace

    stack = ExitStack()
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.load_semantic_layers",
        return_value=layers,
    ))
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._load_element_registry",
        return_value=element_registry if element_registry is not None else [],
    ))
    mock_overrides = stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.load_overrides",
        return_value=overrides,
    ))
    mock_route = stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2.route_page_to_scenarios",
        return_value=route_return, side_effect=route_side_effect,
    ))
    mock_gate = None
    if mock_supervision_gate:
        mock_gate = stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._supervision_gate",
            side_effect=lambda cases, **kwargs: cases,
        ))
    # Stub the Executability Contract Gate so synthetic labels (e.g. "Add
    # User") are not dropped against the real testing_coworker project DOM.
    # See _EXECUTABILITY_PASS docstring above.
    stack.enter_context(patch(
        "semantic_harness._60_generator.case_generator_v2._validate_step_executability",
        return_value=_EXECUTABILITY_PASS,
    ))
    ns = SimpleNamespace(route=mock_route, overrides=mock_overrides, gate=mock_gate)
    return stack, ns


class TestGenerateCasesPhaseG:
    """Spec §13.24.2: scenario-driven generation flow."""

    def test_generate_cases_invokes_scenario_router(self):
        """generate_cases calls route_page_to_scenarios per page (scenario-first refactor).

        Replaces the old two-stage selector (preselect_patterns +
        select_scenarios_with_llm_fallback) which no longer exists.
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_generate_cases_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
        )
        with stack:
            generate_cases("test_project")

        assert ns.route.called, "route_page_to_scenarios must be called"
        # Verify called with (menu_label, element_registry, page_intents, overrides)
        args, _ = ns.route.call_args
        assert args[0] == "Home", f"menu_label must be 'Home', got {args[0]!r}"
        assert args[1] == [], "element_registry must be the mocked empty list"
        assert isinstance(args[2], list), "page_intents must be a list"
        assert args[3] is None, "overrides must be None (default)"

    def test_generate_cases_produces_scenario_tagged_cases(self):
        """Each generated case has scenario_id from SCENARIO_REGISTRY (P1-P27).

        Uses page name "Home" which is in ROUTE_TO_MENU so it passes the
        is_nav_menu_page filter (cases generated for nav-menu-reachable
        pages only).
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_generate_cases_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
        )
        with stack:
            cases = generate_cases("test_project")

        assert len(cases) > 0, "Expected at least 1 case for Home page"
        for c in cases:
            assert "scenario_id" in c, "Each case must have scenario_id"
            assert c["scenario_id"].startswith("P"), \
                f"scenario_id must be P-prefixed (P1-P27), got {c['scenario_id']}"
            assert "case_name" in c
            assert "steps" in c
            # Wave 2 Task 5: cases emit ``page_name`` (canonical route name),
            # not legacy ``page`` (menu label).
            assert "page_name" in c
            assert c["page_name"] == "Home"

    def test_generate_cases_produces_min_4_step_cases(self):
        """Spec §13.24.3: each case must have >=4 steps (no degenerate 2-3 step cases).

        Uses page name "Home" which is in ROUTE_TO_MENU.
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_generate_cases_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
        )
        with stack:
            cases = generate_cases("test_project")

        assert len(cases) > 0, "Expected at least 1 case"
        for c in cases:
            step_count = len(c["steps"])
            assert step_count >= 4, \
                f"Case {c['case_name']!r} (scenario {c['scenario_id']}) has only " \
                f"{step_count} steps — minimum is 4 per spec §13.24.3"

    def test_generate_cases_empty_intent_hints_returns_empty_list(self):
        """If no intent_hints loaded, generator returns [] (no crash)."""
        layers = _make_layers(intent_hints={})
        with patch(
            "semantic_harness._60_generator.case_generator_v2.load_semantic_layers",
            return_value=layers,
        ):
            cases = generate_cases("test_project")
        assert cases == []

    def test_generate_cases_skips_pages_with_no_candidates(self):
        """Pages where route_page_to_scenarios returns 0 assignments are skipped.

        Other pages with assignments still produce cases (no crash, no
        CaseGenerationError when at least one page produces cases).
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
            # "Library" is in ROUTE_TO_MENU (menu label "Test Case Library")
            "Library": [
                {"action": "verify", "label": "Unknown", "label_type": "unknown"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        def fake_route(page, element_registry, page_intents, overrides, ontology=None):
            if page == "Home":
                return [ScenarioAssignment("P1", _make_p1_params())]
            return []  # "Test Case Library" has no candidates

        stack, ns = _patch_generate_cases_deps(
            layers, route_side_effect=fake_route,
        )
        with stack:
            cases = generate_cases("test_project")

        # Home produces cases; Test Case Library is skipped (0 assignments)
        # Wave 2 Task 5: cases emit ``page_name`` (route name), so "Library"
        # is the route name (menu label was "Test Case Library").
        pages = {c["page_name"] for c in cases}
        assert "Home" in pages, "Home should produce cases"
        assert "Library" not in pages, \
            "Library should be skipped (0 assignments from route_page_to_scenarios)"

    def test_generate_cases_skips_scenario_with_zero_steps(self):
        """If a scenario returns 0 steps (e.g., P15 with no validation rules),
        it's skipped gracefully (spec §13.24.2 step 3c).

        Uses page name "Home" which is in ROUTE_TO_MENU. Mocks
        route_page_to_scenarios to return assignments for P1, P9, and P15.
        P15 with no validation rules returns [] → skipped.
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "click", "label": "Edit", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        # No validation rules → P15 returns []
        layers = _make_layers(intent_hints=intents, rules=[])

        def fake_route(page, element_registry, page_intents, overrides, ontology=None):
            return [
                ScenarioAssignment("P1", _make_p1_params()),
                ScenarioAssignment("P9", _make_p9_params()),
                ScenarioAssignment("P15", _make_p15_params()),
            ]

        stack, ns = _patch_generate_cases_deps(
            layers, route_side_effect=fake_route,
        )
        with stack:
            cases = generate_cases("test_project")

        # P15 with no validation rules → 0 steps → skipped
        scenario_ids = {c["scenario_id"] for c in cases}
        assert "P15" not in scenario_ids, \
            "P15 with no validation rules should be skipped (0 steps)"
        # Other patterns should still produce cases
        assert "P1" in scenario_ids, \
            "P1 should produce a case (has params + intents)"

    def test_generate_cases_raises_case_generation_error_when_zero_cases(self):
        """CaseGenerationError raised when route_page_to_scenarios returns 0 assignments.

        Spec (scenario-first refactor): prevents silent pipeline success
        when routing + supervision produce 0 cases.
        """
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
            ],
        }
        layers = _make_layers(intent_hints=intents)

        stack, ns = _patch_generate_cases_deps(
            layers,
            route_return=[],  # 0 assignments → 0 cases
            mock_supervision_gate=False,  # let real gate handle [] (returns [])
        )
        with stack:
            with pytest.raises(CaseGenerationError):
                generate_cases("test_project")

    def test_generate_cases_writes_scenario_assignment_json(self, tmp_path: Path):
        """scenario_assignment.json is written for human review."""
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
            ],
        }
        # Need a config with output_dir so scenario_assignment.json is written
        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test")
        fake_config.output_dir = tmp_path
        layers = _make_layers(intent_hints=intents)
        layers["config"] = fake_config

        stack, ns = _patch_generate_cases_deps(
            layers,
            route_return=[ScenarioAssignment("P1", _make_p1_params())],
        )
        with stack:
            cases = generate_cases("test_project")

        assignment_path = tmp_path / "scenario_assignment.json"
        assert assignment_path.exists(), \
            "scenario_assignment.json must be written for human review"
        data = json.loads(assignment_path.read_text(encoding="utf-8"))
        assert isinstance(data, list), "scenario_assignment.json must be a JSON list"
        assert len(data) > 0, "at least one assignment should be recorded"
        assert data[0]["page"] == "Home"
        assert data[0]["scenario_id"] == "P1"

    def test_generate_cases_uses_overrides(self):
        """scenario_overrides.yaml is loaded and passed to route_page_to_scenarios."""
        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
            ],
        }
        layers = _make_layers(intent_hints=intents)
        fake_overrides = {"Home": {"scenario": "P1", "params": _make_p1_params()}}

        stack, ns = _patch_generate_cases_deps(
            layers,
            overrides=fake_overrides,
            route_return=[ScenarioAssignment("P1", _make_p1_params(), source="override")],
        )
        with stack:
            generate_cases("test_project")

        # load_overrides called with project name
        ns.overrides.assert_called_once_with("test_project")
        # route_page_to_scenarios called with overrides
        args, _ = ns.route.call_args
        assert args[3] is fake_overrides, \
            "overrides must be passed to route_page_to_scenarios"


# ── Phase G: _scenario_steps_to_cases helper ────────────────────────────────

class TestScenarioStepsToCases:
    """Spec §13.24.2 step 3: invoke each scenario function and collect cases."""

    def test_invokes_each_scenario_function(self):
        """Each pattern ID in selected_patterns invokes its scenario function.

        Bug fix (2026-07-28): P1 SKIPs when no submit button is found, and
        P9 SKIPs when no row-action button (Edit/Delete/View/Remove/Actions/
        More) is available — even if a table_cell intent is present. Updated
        test intents to include a submit button (Save) for P1, a table_cell
        value (Alice) for P9's row locate, AND a row-action button (Edit)
        for P9's row-action click step, so P1+P9 both produce cases.
        """
        intents = [
            {"action": "click", "label": "Add User", "label_type": "button"},
            {"action": "click", "label": "Save", "label_type": "button"},  # P1 submit
            {"action": "click", "label": "Edit", "label_type": "button"},  # P9 row action
            {"action": "verify", "label": "Name", "label_type": "table_column"},
            {"action": "verify", "label": "Alice", "label_type": "table_cell"},  # P9 row value
            {"action": "fill", "label": "Name", "label_type": "form_item"},
            {"action": "fill", "label": "Search", "label_type": "form_item"},
        ]
        cases = _scenario_steps_to_cases(
            "UserList", ["P1", "P9"], intents, [], None,
        )
        assert len(cases) == 2, f"Expected 2 cases (P1+P9), got {len(cases)}"
        sids = {c["scenario_id"] for c in cases}
        assert sids == {"P1", "P9"}

    def test_unknown_pattern_is_skipped_with_warning(self):
        """Unknown pattern IDs (not in SCENARIO_REGISTRY) are skipped, not crash."""
        cases = _scenario_steps_to_cases(
            "Page", ["P1", "P999"], [], [], None,
        )
        # P1 may produce 0 steps with no intents, but P999 should be silently skipped
        assert all(c["scenario_id"] != "P999" for c in cases)

    def test_scenario_with_zero_steps_is_skipped(self):
        """P15 with no validation rules returns [] → case is skipped."""
        cases = _scenario_steps_to_cases(
            "Page", ["P15"], [], [], None,
        )
        # P15 with no validation rules → 0 steps → no case
        assert cases == []

    def test_module_name_prefix_in_case_name(self):
        """When module_name is provided, it's prefixed to case_name."""
        cases = _scenario_steps_to_cases(
            "UserList", ["P9"],
            [{"action": "verify", "label": "Name", "label_type": "table_column"}],
            [], None, module_name="UserManagement",
        )
        if cases:  # P9 should produce a case
            assert cases[0]["case_name"].startswith("[UserManagement] "), \
                f"case_name should have module prefix, got: {cases[0]['case_name']}"
            assert cases[0]["module"] == "UserManagement"

    def test_covers_rules_collected_from_steps(self):
        """covers_rules aggregates rule IDs from all steps (dedup, preserve order)."""
        # Use a real validation rule so P15 produces steps with covers_rules
        rule = _make_business_rule("R-001", rtype="validation")
        cases = _scenario_steps_to_cases(
            "UserForm", ["P15"],
            [{"action": "fill", "label": "Email", "label_type": "form_item"},
             {"action": "click", "label": "Save", "label_type": "button"}],
            [rule], None,
        )
        if cases:
            # P15 should cover the validation rule
            assert "R-001" in cases[0]["covers_rules"], \
                f"P15 should cover R-001, got covers_rules={cases[0]['covers_rules']}"


# ── Phase G: supervision gate placeholder (spec §13.24.2 step 4) ────────────

class TestSupervisionGateReal:
    """Spec §13.24.2 step 4: supervision gate (Phase V real implementation).

    Bug fix (2026-07-28): Replaced the Phase G placeholder that accepted all
    cases with a real call to run_supervision_gate. The gate now BLOCKS
    delivery (returns []) when ANY reject-severity check fails, and writes
    supervision_report.json to disk for debugging.
    """

    def test_supervision_gate_blocks_when_reject_check_fails(self):
        """Cases failing a reject-severity check (e.g., min step count)
        are blocked — gate returns []."""
        # 1-step case fails Check 4 (min 4 steps) → reject → blocked
        cases = [
            {"case_name": "Test 1", "scenario_id": "P1", "page": "Home",
             "steps": [{"step_no": 1, "action": "Click header menu 'Home'"}]},
        ]
        result = _supervision_gate(cases)
        assert result == [], "Gate must BLOCK delivery when reject check fails"

    def test_supervision_gate_passes_valid_cases(self):
        """Cases passing all reject checks are returned unchanged."""
        # Build a valid 5-step case (P9 MIN_STEPS=5) with nav + verify,
        # page ∈ ACTUAL_MENUS, verify ratio >= 0.18 (2/5=0.4)
        cases = [
            {"case_name": "Test 1", "scenario_id": "P8", "page": "Home",
             "steps": [
                 {"step_no": 1, "action": "Click header menu 'Home'"},
                 {"step_no": 2, "action": "Click 'Add' menu item"},
                 {"step_no": 3, "action": "Click 'Edit' submenu item"},
                 {"step_no": 4, "action": "Verify the page loads correctly"},
                 {"step_no": 5, "action": "Verify content is displayed"},
             ]},
        ]
        result = _supervision_gate(cases)
        assert len(result) == 1, f"Valid case should pass, got {len(result)}"

    def test_supervision_gate_empty_list_returns_empty(self):
        """Empty cases list → empty result (no crash)."""
        assert _supervision_gate([]) == []

    def test_supervision_gate_writes_report_to_disk(self, tmp_path):
        """Gate writes supervision_report.json to the given report_path."""
        cases = [
            {"case_name": "Bad", "scenario_id": "P1", "page": "Home",
             "steps": [{"step_no": 1, "action": "Click header menu 'Home'"}]},
        ]
        report_path = tmp_path / "supervision_report.json"
        _supervision_gate(cases, report_path=report_path)
        assert report_path.exists(), "Report must be written even on failure"
        import json
        data = json.loads(report_path.read_text(encoding="utf-8"))
        assert "blocked" in data
        assert data["blocked"] is True  # 1-step case → blocked


# ── Phase G: save_cases serialization (spec §13.23.3 output) ────────────────

class TestSaveCases:
    """Spec §13.23.3: save_cases serializes both new (scenario dict) + legacy
    (GeneratedCase dataclass) cases to JSON."""

    def test_save_cases_scenario_dict(self, tmp_path: Path):
        """New scenario-driven case dicts serialize correctly."""
        cases = [
            {
                "case_name": "Test - Create Entity (P1)",
                "scenario_id": "P1",
                "scenario_name": "Create Entity",
                "steps": [{"step_no": 1, "action": "Navigate", "expected": "page loads"}],
                "page": "UserList",
                "covers_rules": ["R-001"],
                "module": "",
            },
        ]
        out_path = tmp_path / "cases.json"
        save_cases(cases, out_path)
        assert out_path.exists()
        data = json.loads(out_path.read_text(encoding="utf-8"))
        assert data["case_count"] == 1
        assert data["cases"][0]["scenario_id"] == "P1"
        assert data["cases"][0]["case_name"] == "Test - Create Entity (P1)"

    def test_save_cases_legacy_dataclass(self, tmp_path: Path):
        """Legacy GeneratedCase dataclass instances serialize via .to_dict()."""
        cases = [
            GeneratedCase(
                case_id="",
                case_name="[Smoke] Page - navigate only",
                page_name="Page",
                template_type="page",
                description="Smoke test",
                steps=[GeneratedStep(step_no=1, action="Navigate to Page page")],
            ),
        ]
        out_path = tmp_path / "legacy.json"
        save_cases(cases, out_path)  # type: ignore[arg-type]
        assert out_path.exists()
        data = json.loads(out_path.read_text(encoding="utf-8"))
        assert data["case_count"] == 1
        assert data["cases"][0]["case_name"] == "[Smoke] Page - navigate only"

    def test_save_cases_mixed_list(self, tmp_path: Path):
        """Mixed list of dict + dataclass cases serializes correctly."""
        cases = [
            {"case_name": "Dict case", "scenario_id": "P1", "steps": []},
            GeneratedCase(
                case_id="", case_name="Dataclass case", page_name="P",
                template_type="page", description="d",
            ),
        ]
        out_path = tmp_path / "mixed.json"
        save_cases(cases, out_path)  # type: ignore[arg-type]
        data = json.loads(out_path.read_text(encoding="utf-8"))
        assert data["case_count"] == 2

    def test_save_cases_creates_parent_dir(self, tmp_path: Path):
        """save_cases creates parent directory if it doesn't exist."""
        out_path = tmp_path / "subdir" / "nested" / "cases.json"
        save_cases([], out_path)
        assert out_path.exists()


# ── Phase G: generate_cases_legacy backward compat ──────────────────────────

class TestGenerateCasesLegacyCompat:
    """Spec §13.24 backward compat: generate_cases_legacy still works for old callers."""

    def test_legacy_simple_mode_produces_navigate_only_cases(self):
        """Legacy --mode simple produces 1-step navigate-only smoke cases."""
        intents = {"Home": [{"action": "click", "label": "Save", "label_type": "button"}]}
        routes = [{"page_name": "Home", "menu_path": "Home", "url": "/home"}]
        cases = generate_cases_legacy(intents, routes, mode="simple")
        assert len(cases) == 1
        assert cases[0].template_type == "page"
        # Smoke case has only 1 step (navigate)
        assert len(cases[0].steps) == 1

    def test_legacy_full_mode_form_page_produces_form_case(self):
        """Legacy --mode full produces a form case for form-classified pages."""
        intents = {
            "FormPage": [
                {"action": "fill", "label": "Name", "label_type": "form_item"},
                {"action": "click", "label": "Save", "label_type": "button"},
            ],
        }
        routes = [{"page_name": "FormPage", "menu_path": "", "url": "/form"}]
        cases = generate_cases_legacy(intents, routes, mode="full")
        # Form page → form-template case
        form_cases = [c for c in cases if c.template_type == "form"]
        assert len(form_cases) == 1
        # Form case has >=2 steps (navigate + fill or navigate + fill + submit)
        assert len(form_cases[0].steps) >= 2


# ── Task 6: test_points.json consumption (spec harness-ontology-driven-breakthrough §2.2 B2) ──

from semantic_harness._60_generator.case_generator_v2 import (
    _ACTION_VERB_TO_SCENARIO,
    _load_test_points,
    _match_scenario_by_action_verb,
    _generate_cases_from_test_points,
)


class TestActionVerbToScenarioMapping:
    """Spec SubTask 6.3: action_verb → scenario_id mapping (P1-P7)."""

    def test_create_maps_to_p1(self):
        assert _ACTION_VERB_TO_SCENARIO["Create"] == "P1"

    def test_edit_maps_to_p2(self):
        assert _ACTION_VERB_TO_SCENARIO["Edit"] == "P2"

    def test_delete_maps_to_p3(self):
        assert _ACTION_VERB_TO_SCENARIO["Delete"] == "P3"

    def test_search_and_filter_both_map_to_p4(self):
        """Search and Filter both map to P4 (Search/Filter scenario)."""
        assert _ACTION_VERB_TO_SCENARIO["Search"] == "P4"
        assert _ACTION_VERB_TO_SCENARIO["Filter"] == "P4"

    def test_export_maps_to_p13(self):
        assert _ACTION_VERB_TO_SCENARIO["Export"] == "P13"

    def test_navigate_maps_to_p9(self):
        assert _ACTION_VERB_TO_SCENARIO["Navigate"] == "P9"


class TestMatchScenarioByActionVerb:
    """Spec SubTask 6.3: match test_point to scenario template by action_verb."""

    def test_create_verb_returns_p1(self):
        tp = {"action_verb": "Create", "label": "Add User", "page": "UserList"}
        assert _match_scenario_by_action_verb(tp) == "P1"

    def test_delete_verb_returns_p3(self):
        tp = {"action_verb": "Delete", "label": "Remove", "page": "UserList"}
        assert _match_scenario_by_action_verb(tp) == "P3"

    def test_empty_verb_returns_none(self):
        tp = {"action_verb": "", "label": "X", "page": "P"}
        assert _match_scenario_by_action_verb(tp) is None

    def test_unknown_verb_returns_none(self):
        """Unknown action_verb (not in mapping) → None (skipped, not fatal)."""
        tp = {"action_verb": "Unknown", "label": "X", "page": "P"}
        assert _match_scenario_by_action_verb(tp) is None

    def test_missing_verb_key_returns_none(self):
        tp = {"label": "X", "page": "P"}  # no action_verb key
        assert _match_scenario_by_action_verb(tp) is None


class TestLoadTestPoints:
    """Spec SubTask 6.2: load test_points.json from project output_dir."""

    def test_missing_file_returns_empty_list(self, tmp_path):
        """When test_points.json doesn't exist, returns [] (fallback to element_registry)."""
        result = _load_test_points("test_proj", None)
        assert result == []

    def test_valid_file_returns_test_points_list(self, tmp_path):
        """Valid test_points.json with full dict format → list of test points."""
        # Build a minimal config with output_dir
        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test_proj")
        fake_config.output_dir = tmp_path

        test_data = {
            "project": "test_proj",
            "test_points": [
                {"page": "Home", "label": "Add", "action_verb": "Create", "type": "button"},
                {"page": "Home", "label": "Search", "action_verb": "Search", "type": "input"},
            ],
            "total_test_points": 2,
        }
        (tmp_path / "test_points.json").write_text(
            json.dumps(test_data), encoding="utf-8",
        )

        result = _load_test_points("test_proj", fake_config)
        assert len(result) == 2
        assert result[0]["action_verb"] == "Create"
        assert result[1]["action_verb"] == "Search"

    def test_direct_list_format_returns_list(self, tmp_path):
        """Direct list format (legacy/tests) → list of test points."""
        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test_proj")
        fake_config.output_dir = tmp_path

        test_data = [
            {"page": "Home", "label": "Add", "action_verb": "Create"},
        ]
        (tmp_path / "test_points.json").write_text(
            json.dumps(test_data), encoding="utf-8",
        )

        result = _load_test_points("test_proj", fake_config)
        assert len(result) == 1
        assert result[0]["action_verb"] == "Create"

    def test_invalid_json_returns_empty_list(self, tmp_path):
        """Invalid JSON → returns [] (WARNING logged, fallback to element_registry)."""
        from semantic_harness._00_config.project_config import ProjectConfig
        fake_config = ProjectConfig(project_name="test_proj")
        fake_config.output_dir = tmp_path

        (tmp_path / "test_points.json").write_text(
            "not valid json {{{", encoding="utf-8",
        )

        result = _load_test_points("test_proj", fake_config)
        assert result == []


class TestGenerateCasesFromTestPoints:
    """Spec SubTask 6.4-6.5: generate cases from test_points.json."""

    def test_empty_test_points_returns_empty_list(self):
        """No test points → returns [] (caller falls back to element_registry)."""
        cases = _generate_cases_from_test_points(
            test_points=[],
            project="test",
            intent_hints={},
            rules=[],
            locator_assignments={},
            search_inventory=None,
            navigation_edge_targets=set(),
            ontology=None,
        )
        assert cases == []

    def test_no_routable_test_points_returns_empty_list(self):
        """Test points with unknown action_verb → not routable → returns []."""
        tp = [{"page": "Home", "label": "X", "action_verb": "Unknown"}]
        cases = _generate_cases_from_test_points(
            test_points=tp,
            project="test",
            intent_hints={},
            rules=[],
            locator_assignments={},
            search_inventory=None,
            navigation_edge_targets=set(),
            ontology=None,
        )
        assert cases == []

    def test_test_points_without_page_skipped(self):
        """Test points with no 'page' field → skipped."""
        tp = [
            {"label": "Add", "action_verb": "Create"},  # no page
            {"page": "", "label": "Add", "action_verb": "Create"},  # empty page
        ]
        cases = _generate_cases_from_test_points(
            test_points=tp,
            project="test",
            intent_hints={},
            rules=[],
            locator_assignments={},
            search_inventory=None,
            navigation_edge_targets=set(),
            ontology=None,
        )
        assert cases == []


# ── Task 6.5: pattern_selector unified search_inventory format ──────────────

from semantic_harness._50_scenarios.pattern_selector import _extract_signals


class TestSearchInventoryUnifiedFormat:
    """Spec Task 6.5: search_inventory uses ONE canonical format (full dict).

    Canonical format (produced by search_discoverer):
        {"pages": {PageName: {...}}, "project": "..."}

    The bidirectional menu-label/route-name lookup and the "pages dict"
    format compat were eliminated (P-Fix-SearchSignal removed).
    """

    def test_canonical_full_dict_format_detected(self):
        """Full dict format {"pages": {...}, "project": "..."} is the canonical format."""
        semantic_layer = {
            "page": "UserList",
            "intents": [],
            "search_inventory": {
                "project": "test",
                "pages": {
                    "UserList": {"has_search": True, "search_boxes": ["sb_1"]},
                },
            },
        }
        signals = _extract_signals(semantic_layer)
        assert signals["has_search_input"] is True

    def test_page_with_no_search_returns_false(self):
        """Page in inventory but has_search=False → has_search_input=False."""
        semantic_layer = {
            "page": "UserList",
            "intents": [],
            "search_inventory": {
                "project": "test",
                "pages": {
                    "UserList": {"has_search": False},
                    "OtherPage": {"has_search": True},
                },
            },
        }
        signals = _extract_signals(semantic_layer)
        assert signals["has_search_input"] is False

    def test_page_not_in_inventory_returns_false(self):
        """Page not in search_inventory → has_search_input=False."""
        semantic_layer = {
            "page": "MissingPage",
            "intents": [],
            "search_inventory": {
                "project": "test",
                "pages": {
                    "UserList": {"has_search": True},
                },
            },
        }
        signals = _extract_signals(semantic_layer)
        assert signals["has_search_input"] is False

    def test_empty_search_inventory_returns_false(self):
        """Empty search_inventory → has_search_input=False."""
        semantic_layer = {
            "page": "UserList",
            "intents": [],
            "search_inventory": {},
        }
        signals = _extract_signals(semantic_layer)
        assert signals["has_search_input"] is False

    def test_no_search_inventory_key_returns_false(self):
        """No search_inventory key → has_search_input=False."""
        semantic_layer = {
            "page": "UserList",
            "intents": [],
        }
        signals = _extract_signals(semantic_layer)
        assert signals["has_search_input"] is False

    def test_fill_intent_with_search_keyword_still_detected(self):
        """Fill intent with 'search' in label → has_search_input=True (primary signal)."""
        semantic_layer = {
            "page": "UserList",
            "intents": [
                {"action": "fill", "label": "Search by name", "label_type": "form_item"},
            ],
        }
        signals = _extract_signals(semantic_layer)
        assert signals["has_search_input"] is True


# ── Task 6.7: case_semantic_auditor unified action verb format ──────────────

from semantic_harness._99_audit.case_semantic_auditor import (
    _extract_action_verb,
    _check_action_text_unambiguous,
    _intent_label,
    _intent_target_type,
    _intent_label_type,
)


class TestAuditorUnifiedActionVerbFormat:
    """Spec Task 6.7: auditor handles ONLY the unified action verb format.

    Eliminated patches:
      - P-Fix-AuditNestedFormat (multi-format intent_hint compat)
      - P-Fix-LayoutNomenu (Access page url special case)
      - P-Fix-DropdownCascade (Hover...then click cascade)
    """

    def test_navigate_to_page_is_navigate(self):
        """Unified format: 'Navigate to X page' → navigate."""
        assert _extract_action_verb("Navigate to Login page") == "navigate"

    def test_click_header_menu_is_navigate(self):
        """Unified format: 'Click header menu X' → navigate."""
        assert _extract_action_verb("Click header menu 'Home'") == "navigate"

    def test_hover_header_menu_then_click_is_navigate(self):
        """Unified format: 'Hover X header menu then click Y' → navigate (dropdown cascade)."""
        assert _extract_action_verb(
            "Hover 'Docs' header menu then click 'Coach Once'"
        ) == "navigate"

    def test_access_page_url_no_longer_navigate(self):
        """Old 'Access page url' format is NO LONGER recognized as navigate."""
        assert _extract_action_verb("Access page url /login") == ""

    def test_access_page_url_fails_ambiguity_check(self):
        """Old 'Access page url' format FAILS Check 11 (not a standard verb)."""
        passed, _ = _check_action_text_unambiguous("Access page url /login")
        assert not passed

    def test_navigate_to_page_passes_ambiguity_check(self):
        """Unified 'Navigate to X page' PASSES Check 11."""
        passed, _ = _check_action_text_unambiguous("Navigate to Login page")
        assert passed

    def test_hover_cascade_passes_ambiguity_check(self):
        """Unified 'Hover X header menu then click Y' PASSES Check 11."""
        passed, _ = _check_action_text_unambiguous(
            "Hover 'Docs' header menu then click 'Coach Once'"
        )
        assert passed


class TestAuditorIntentAccessors:
    """Spec Task 6.7: intent accessors work with both nested and flat formats.

    The P-Fix-AuditNestedFormat marker was eliminated, but the accessors
    still support both producer outputs (single accessor surface, no
    caller-side branching).
    """

    def test_intent_label_flat_format(self):
        """Flat format: intent.label → label."""
        intent = {"action": "click", "label": "Save", "label_type": "button"}
        assert _intent_label(intent) == "Save"

    def test_intent_label_nested_format(self):
        """Nested format: intent.target.label → label."""
        intent = {
            "action": "click",
            "target": {"type": "button", "label": "Save"},
        }
        assert _intent_label(intent) == "Save"

    def test_intent_label_nested_semantic_locator(self):
        """Nested format: intent.target.semantic_locator.label → label."""
        intent = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Save"},
            },
        }
        assert _intent_label(intent) == "Save"

    def test_intent_target_type_flat_format(self):
        """Flat format: intent.target_type → target_type."""
        intent = {"action": "click", "label": "Save", "target_type": "button"}
        assert _intent_target_type(intent) == "button"

    def test_intent_target_type_nested_format(self):
        """Nested format: intent.target.type → target_type."""
        intent = {
            "action": "click",
            "target": {"type": "button", "label": "Save"},
        }
        assert _intent_target_type(intent) == "button"

    def test_intent_label_type_flat_format(self):
        """Flat format: intent.label_type → label_type."""
        intent = {"action": "click", "label": "Save", "label_type": "form_item"}
        assert _intent_label_type(intent) == "form_item"

    def test_intent_label_type_nested_format(self):
        """Nested format: intent.target.type → label_type (element_type aligned)."""
        intent = {
            "action": "click",
            "target": {"type": "form_item", "label": "Save"},
        }
        assert _intent_label_type(intent) == "form_item"

    def test_intent_label_empty_intent(self):
        """Empty intent dict → empty string."""
        assert _intent_label({}) == ""

    def test_intent_label_none_target(self):
        """intent with target=None → falls back to intent.label."""
        intent = {"action": "click", "label": "Save", "target": None}
        assert _intent_label(intent) == "Save"


# ── P-Fix-EmojiMenuLabels (2026-09-04): emoji nav labels no longer skip pages ─

from semantic_harness._60_generator.case_generator_v2 import (
    _has_non_english_letters,
    _is_valid_label,
)


class TestHasNonEnglishLetters:
    """Letter-based English-only check, mirroring supervision Check 7
    (P-Fix-UnicodeLabels): non-ASCII LETTERS fail; symbols/emoji pass."""

    @pytest.mark.parametrize(
        "label",
        [
            "TaskBoard",                # plain ASCII
            "✅TaskBoard",              # emoji prefix (DealForce live label)
            "🗂️ Deals",                 # emoji + variation selector
            "⚙️Configuration",
            "✓ Approve",                # symbol button label
            "Submit Scorecard →",       # arrow suffix
            "🔍 Search",                # magnifier prefix
            "📊 Intelligence Hub",
        ],
    )
    def test_symbols_and_emoji_pass(self, label):
        assert _has_non_english_letters(label) is False

    @pytest.mark.parametrize(
        "label",
        [
            "技术分享",                 # pure CJK
            "工作原理",
            "Teams 团队",               # mixed English + CJK
            "Русский",                  # Cyrillic
        ],
    )
    def test_non_english_letters_fail(self, label):
        assert _has_non_english_letters(label) is True

    def test_empty_string_passes(self):
        assert _has_non_english_letters("") is False


class TestIsValidLabelEmojiSymbols:
    """_is_valid_label accepts symbol-bearing labels, rejects CJK labels."""

    @pytest.mark.parametrize(
        "label",
        [
            "✓ Approve",
            "Submit Scorecard →",
            "🔍 Search",
            "⟳ Update Tracker",
        ],
    )
    def test_symbol_labels_valid(self, label):
        """Symbols/emoji in real UI labels no longer invalidate the label."""
        assert _is_valid_label(label) is True

    @pytest.mark.parametrize(
        "label",
        [
            "技术分享",
            "工作原理",
        ],
    )
    def test_cjk_labels_invalid(self, label):
        """Non-English letters still violate the English-only rule."""
        assert _is_valid_label(label) is False


class TestEmojiMenuLabelPageGeneration:
    """Behavioral test: a page whose live nav menu label carries an emoji
    prefix (e.g. DealForce "✅TaskBoard") must still generate cases.

    P-Fix-EmojiMenuLabels (2026-09-04): the old pure-ASCII menu-label filter
    skipped 12/14 DealForce pages (all live labels carry emoji), leaving
    DictionaryPage with 15 test points but 0 cases. Only pages with
    non-English LETTERS (e.g. "技术分享") are skipped now.
    """

    def _make_tp(self) -> Dict[str, Any]:
        return {
            "page": "TaskBoardPage",
            "label": "Add Task",
            "action_verb": "Create",
            "type": "button",
        }

    def _stub_steps(self, page: str) -> List[Dict[str, Any]]:
        return [
            {"step_no": 1, "action": f"Navigate to {page} page",
             "expected": "page loads", "scenario_id": "P1",
             "scenario_name": "Create Entity", "covers_rules": [],
             "parameter": "", "contractType": 0},
            {"step_no": 2, "action": "Click 'Add Task' button",
             "expected": "Form appears", "scenario_id": "P1",
             "scenario_name": "Create Entity", "covers_rules": [],
             "parameter": "", "contractType": 0},
            {"step_no": 3, "action": "Fill 'Task title' with 'Test task'",
             "expected": "Value entered", "scenario_id": "P1",
             "scenario_name": "Create Entity", "covers_rules": [],
             "parameter": "", "contractType": 0},
            {"step_no": 4, "action": "Verify the task is created",
             "expected": "Task visible", "scenario_id": "P1",
             "scenario_name": "Create Entity", "covers_rules": [],
             "parameter": "", "contractType": 0},
        ]

    def _run_generation(self, monkeypatch, menu_label: str) -> List[Dict[str, Any]]:
        import semantic_harness._60_generator.case_generator_v2 as gen
        from semantic_harness._00_config import nav_menu_config

        # Nav menu config: every page resolves to the given (live) label.
        monkeypatch.setattr(
            nav_menu_config, "is_nav_menu_page", lambda page: True,
        )
        monkeypatch.setattr(
            nav_menu_config, "get_menu_label", lambda page: menu_label,
        )
        monkeypatch.setattr(
            nav_menu_config, "get_dropdown_parent", lambda label: None,
        )
        # Registry-backed resolvers: no on-disk registry in unit tests.
        monkeypatch.setattr(gen, "_load_element_registry", lambda *a, **k: [])
        monkeypatch.setattr(
            gen, "_resolve_page_create_button_label", lambda *a, **k: "",
        )
        monkeypatch.setattr(
            gen, "_resolve_page_submit_button_label", lambda *a, **k: "",
        )
        # Scenario functions: stub a well-formed 4-step P1 output.
        monkeypatch.setattr(
            gen, "_call_scenario_function",
            lambda func, page, intents, rules, locators, search, params=None, **kw:
                self._stub_steps(page),
        )
        # Executability gate: always pass (see _EXECUTABILITY_PASS above).
        monkeypatch.setattr(
            gen, "_validate_step_executability",
            lambda *a, **k: _EXECUTABILITY_PASS,
        )

        return _generate_cases_from_test_points(
            test_points=[self._make_tp()],
            project="emoji_label_test",
            intent_hints={"TaskBoardPage": []},
            rules=[],
            locator_assignments={},
            search_inventory=None,
            navigation_edge_targets=set(),
            ontology=None,
        )

    def test_emoji_menu_label_page_generates_cases(self, monkeypatch):
        """DealForce-style emoji label "✅TaskBoard" → page NOT skipped."""
        cases = self._run_generation(monkeypatch, "✅TaskBoard")
        assert cases, "Page with emoji menu label must generate cases"
        first = cases[0]
        steps = first.get("steps") or []
        assert steps, "Generated case must have steps"
        # KNOT-D1-4: step 1 is overridden with the verbatim menu label —
        # emoji included (required for runtime label matching).
        assert steps[0]["action"] == "Click header menu '✅TaskBoard'"
        assert steps[0]["expected"] == "✅TaskBoard page loads"

    def test_cjk_menu_label_page_still_skipped(self, monkeypatch):
        """Pure-CJK label "技术分享" → page still skipped (English-only)."""
        cases = self._run_generation(monkeypatch, "技术分享")
        assert cases == [], (
            "Page with non-English (CJK) menu label must still be skipped"
        )


# ── P-Fix-NavHintStale (2026-09-04): step-1 nav override must re-derive hint ─
#
# Regression: KNOT-D1-4 overrode step 1's action text but left the intent_hint
# derived from the ORIGINAL action → degenerate {"action": "click"} with no
# target → executor clicked an empty label → "Button '' not found"
# (112 dealforce precheck failures 2026-09-04).

class TestNavHintRederive:
    """_apply_nav_override must update action AND intent_hint together."""

    def _steps(self, action="Navigate to Somewhere page"):
        return [{
            "step_no": 1,
            "action": action,
            "expected": "old expected",
            "intent_hint": {"action": "click"},  # degenerate (no target)
        }]

    def test_hint_rederived_from_override_action(self):
        steps = _apply_nav_override(
            self._steps(), "Click header menu '⭐ Reference Library'",
            "⭐ Reference Library",
        )
        hint = steps[0]["intent_hint"]
        assert hint["action"] == "click"
        target = hint.get("target") or {}
        assert target.get("type") == "menu"
        assert target.get("label") == "⭐ Reference Library", (
            "hint target must match the OVERRIDE action label, not stay degenerate"
        )

    def test_hover_variant_hint_carries_parent_menu(self):
        steps = _apply_nav_override(
            self._steps(),
            "Hover 'Docs' header menu then click 'Tips'",
            "Tips",
        )
        hint = steps[0]["intent_hint"]
        assert hint["action"] == "hover"
        target = hint.get("target") or {}
        assert target.get("type") == "menu"
        assert target.get("label") == "Docs"

    def test_other_steps_untouched(self):
        steps = self._steps()
        steps.append({"step_no": 2, "action": "Click 'Save' button",
                      "intent_hint": {"action": "click",
                                      "target": {"type": "button", "label": "Save"}}})
        out = _apply_nav_override(steps, "Click header menu 'Home'", "Home")
        assert out[1]["action"] == "Click 'Save' button"
        assert out[1]["intent_hint"]["target"]["label"] == "Save"

    def test_noop_on_empty_override_or_steps(self):
        assert _apply_nav_override(self._steps(), "", "X")[0]["action"] == \
            "Navigate to Somewhere page"
        assert _apply_nav_override([], "Click header menu 'X'", "X") == []


# ── P-Fix-CreateFormSubmit (2026-09-04): per-flow submit labels ──────────────
#
# Regression: DictionaryPage create flow submits via inline "Add Option"
# (opener == submit); "Save" only renders in row-EDIT mode. The generic
# resolver picked "Save" for EVERY flow, so P10/P19 create cases clicked a
# phantom "Save" (29 precheck failures "Button 'Save' not found").

class TestCreateFormSubmit:
    """Create-flow scenarios take the live-probed create submit label."""

    def test_dealforce_dictionary_page_resolves_add_option(self, monkeypatch):
        monkeypatch.setattr(
            "semantic_harness._00_config.nav_menu_config.get_current_project",
            lambda: "dealforce",
        )
        assert _get_create_form_submit("DictionaryPage", "⚙️Configuration") == "Add Option"

    def test_page_without_override_returns_empty(self, monkeypatch):
        monkeypatch.setattr(
            "semantic_harness._00_config.nav_menu_config.get_current_project",
            lambda: "dealforce",
        )
        assert _get_create_form_submit("HistoricalPage", "📊 Intelligence Hub") == ""
        assert _get_create_form_submit("UnknownPage", "") == ""

    def test_create_flow_sids_exclude_edit_and_delete(self):
        # Create-flow scenarios take the override...
        for sid in ("P1", "P10", "P15", "P16", "P19"):
            assert sid in _CREATE_FLOW_SIDS
        # ...edit/delete flows keep the generic (edit-row "Save") resolver.
        assert "P2" not in _CREATE_FLOW_SIDS
        assert "P3" not in _CREATE_FLOW_SIDS


# ── P-Fix-P19InlineForm (2026-09-04): inline-form error-state adaptation ─────
#
# Regression: inline-create-form pages (live-probed: dealforce DictionaryPage)
# DISABLE the submit while required fields are empty. The generic P19 tail
# (Click submit → verify error message → verify highlighted field) cannot
# execute there — the click times out on the disabled button and no error
# message ever renders. The adapted tail verifies the disabled state itself.

class TestP19InlineForm:
    """P19 on inline-create-form pages verifies the disabled submit."""

    def _run_p19(self, monkeypatch, page, route_to_menu, inline_pages):
        import semantic_harness._00_config.live_ui_overrides as luo
        import semantic_harness._00_config.nav_menu_config as nmc
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p19_error_state,
        )

        monkeypatch.setattr(nmc, "get_current_project", lambda: "dealforce")
        monkeypatch.setattr(nmc, "ROUTE_TO_MENU", route_to_menu)
        monkeypatch.setattr(
            luo, "get_inline_create_form_pages", lambda project: inline_pages,
        )
        params = {
            "form_fields": ["New client option"],
            "test_point_labels": ["New client option"],
            "submit_button": "Add Option",
        }
        return scenario_p19_error_state(page, [], params=params)

    def test_menu_label_page_generates_disabled_tail(self, monkeypatch):
        """``page`` arrives as the nav menu LABEL ("⚙️Configuration") from
        case_generator_v2 — the template must map it back to the component
        page name before the inline-form membership test."""
        steps = self._run_p19(
            monkeypatch,
            page="⚙️Configuration",
            route_to_menu={"DictionaryPage": "⚙️Configuration"},
            inline_pages=["DictionaryPage"],
        )
        actions = [s["action"] for s in steps]
        assert any("button is disabled" in a for a in actions), (
            "inline-form P19 must verify the disabled submit, not click it"
        )
        assert not any(a.startswith("Click 'Add Option'") for a in actions), (
            "inline-form P19 must NOT click the disabled submit"
        )
        assert not any(
            "validation error message" in a for a in actions
        ), "inline-form P19 must not expect an error message that never renders"
        assert len(steps) == 5, "adapted P19 must keep the >=5-step minimum"

    def test_component_page_name_also_matches(self, monkeypatch):
        """Callers that pass the component name directly must hit the same
        adaptation (the membership test covers both naming conventions)."""
        steps = self._run_p19(
            monkeypatch,
            page="DictionaryPage",
            route_to_menu={"DictionaryPage": "⚙️Configuration"},
            inline_pages=["DictionaryPage"],
        )
        actions = [s["action"] for s in steps]
        assert any("button is disabled" in a for a in actions)

    def test_non_inline_page_keeps_generic_tail(self, monkeypatch):
        """Pages WITHOUT the inline-form override keep the generic P19 tail
        (click submit → verify error message → verify highlighted field)."""
        steps = self._run_p19(
            monkeypatch,
            page="⚙️Configuration",
            route_to_menu={"DictionaryPage": "⚙️Configuration"},
            inline_pages=[],
        )
        actions = [s["action"] for s in steps]
        assert any(a == "Click 'Add Option' button" for a in actions), (
            "non-inline P19 keeps the submit click (button is enabled while empty)"
        )
        assert any("validation error message" in a for a in actions)


class TestGenerationProfileFilter:
    """Generation Profile (spec: generation-profile-ui-selection).

    debug keeps SIMPLE single-page cases only: cross-object (P50-P55), fault
    injection (P56-P59), composites (P60-P62) and journeys (P70+) plus
    cross_page-type matrix cases are dropped; standard/full keep everything
    (legacy behavior).
    """

    @staticmethod
    def _case(sid: str = "P1", case_type: str = "", name: str = "") -> Dict[str, Any]:
        case: Dict[str, Any] = {
            "case_name": name or f"case-{sid}",
            "scenario_id": sid,
            "steps": [],
        }
        if case_type:
            case["case_type"] = case_type
        return case

    def test_profiles_tuple(self):
        assert GENERATION_PROFILES == ("debug", "standard", "full")

    def test_debug_drops_complex_scenario_families(self):
        cases = [
            self._case("P50"),   # cross-object
            self._case("P53"),   # cross-page consistency journey
            self._case("P56"),   # fault injection
            self._case("P60"),   # composite
            self._case("P70"),   # full lifecycle journey
            self._case("P70-Wall"),
            self._case("P1"),    # simple create flow
            self._case("P19"),   # simple required-field flow
            self._case("P30"),   # element-level variant
            self._case("LLM-1"), # llm-tagged sid (only produced in full anyway)
        ]
        kept = filter_cases_for_profile(cases, "debug")
        kept_sids = {c["scenario_id"] for c in kept}
        assert kept_sids == {"P1", "P19", "P30", "LLM-1"}

    def test_debug_drops_cross_page_case_type(self):
        cases = [self._case("P99", case_type="cross_page", name="matrix-cross"),
                 self._case("P1")]
        kept = filter_cases_for_profile(cases, "debug")
        assert [c["case_name"] for c in kept] == ["case-P1"]

    def test_standard_and_full_keep_everything(self):
        cases = [self._case("P50"), self._case("P70"), self._case("P1"),
                 self._case("P99", case_type="cross_page")]
        for profile in ("standard", "full"):
            assert filter_cases_for_profile(cases, profile) is cases

    def test_passthrough_malformed_entries(self):
        cases: List[Any] = [None, "not-a-dict", self._case("P70")]
        kept = filter_cases_for_profile(cases, "debug")
        # non-dict entries pass through; only the P70 dict is dropped
        assert kept == [None, "not-a-dict"]

    def test_empty_cases_noop(self):
        assert filter_cases_for_profile([], "debug") == []

    def test_generate_cases_accepts_profile_kwarg(self):
        """Signature contract: run_pipeline passes generation_profile."""
        import inspect
        params = inspect.signature(generate_cases).parameters
        assert "generation_profile" in params
        assert params["generation_profile"].default == "full"
