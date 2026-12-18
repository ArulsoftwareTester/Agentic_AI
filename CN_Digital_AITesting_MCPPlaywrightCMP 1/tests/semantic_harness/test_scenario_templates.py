"""Unit tests for Phase S (Scenario Template Library) — spec §12.1.1, §13.12, §13.13.

Covers:
  - 23 registered scenario functions (P1-P9, P11-P14, P15-P17, P20-P25, P27)
  - P15 Progressive Validation (CRITICAL: iterates validation rules)
  - P27 Per-Field Search (iterates searchable fields)
  - preselect_patterns (Stage 1 deterministic selector)
  - dedup_overlapping_patterns (P1 vs P7, P4 vs P27)
  - generate_module_suite (15-20 cases for typical CRUD module)
  - select_scenarios_with_llm_fallback (Stage 2 LLM fallback)
"""
from __future__ import annotations

import pytest

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule, RuleCoverage
from semantic_harness._50_scenarios.pattern_selector import (
    _extract_signals,
    preselect_patterns,
    select_scenarios_with_llm_fallback,
)
from semantic_harness._50_scenarios.per_module_suite import (
    detect_module_type,
    generate_module_suite,
)
from semantic_harness._48_action_handlers.helpers.step_builder import (
    is_negative_verify_action,
    validate_negative_verify_guard,
)
from semantic_harness._50_scenarios.scenario_templates import (
    MIN_STEPS,
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
    _derive_intent_hint_from_action,
    dedup_overlapping_patterns,
    scenario_p1_create_entity,
    scenario_p15_progressive_validation,
    scenario_p16_cancel_no_side_effect,
    scenario_p17_bidirectional_sort,
    scenario_p23_confirmation_both_paths,
    scenario_p27_per_field_search,
    scenario_p2_update_entity,
    scenario_p3_delete_entity,
    scenario_p4_search_filter,
    scenario_p5_modal_operation,
    scenario_p6_upload_file,
    scenario_p7_multi_step_form,
    scenario_p8_chained_navigation,
    scenario_p9_table_interaction,
    # Phase 1 Task 5: NEW templates
    scenario_p10_form_submit_verify,
    scenario_p18_empty_state,
    scenario_p19_error_state,
    scenario_p26_navigation_breadcrumb,
    scenario_p28_modal_crud,
    scenario_p29_bulk_select_action,
    # Phase 4: Cross-object scenarios
    scenario_p50_create_parent_create_child,
    scenario_p51_delete_parent_cascade,
    scenario_p52_navigate_parent_to_child,
    # Phase P3: Fault-injection write templates
    scenario_p56_duplicate_name_create,
    scenario_p57_required_field_empty_submit,
    scenario_p58_boundary_value_submit,
    scenario_p59_illegal_format_submit,
)


# ── Test fixtures ───────────────────────────────────────────────────────────

def _make_rule(
    rule_id: str = "R-001",
    rtype: str = "validation",
    condition: str = "email === ''",
    action: str = "setError('Email required')",
    dependencies=None,
    postcondition: str = "error_displayed",
) -> BusinessRule:
    """Build a minimal valid BusinessRule for tests."""
    return BusinessRule(
        id=rule_id,
        source="ast",
        source_file="src/Test.tsx",
        source_line=10,
        condition=condition,
        action=action,
        type=rtype,
        severity="major",
        dependencies=list(dependencies or ["email"]),
        precondition="form_loaded",
        postcondition=postcondition,
        coverage=RuleCoverage(triggered_by="fill empty value", verified_by="check error"),
    )


def _typical_intents() -> list:
    """Intents for a typical CRUD page (table + Add + form + search + delete + sort)."""
    return [
        {"action": "click", "label": "Add User", "label_type": "button"},
        {"action": "click", "label": "Edit", "label_type": "button"},
        {"action": "click", "label": "Delete", "label_type": "button"},
        {"action": "click", "label": "Save", "label_type": "button"},
        {"action": "click", "label": "Cancel", "label_type": "button"},
        {"action": "click", "label": "Confirm", "label_type": "button"},
        {"action": "click", "label": "Next", "label_type": "button"},
        {"action": "click", "label": "Sort", "label_type": "sorticon"},
        # P29 needs a bulk action button (Bulk Delete / Delete Selected / etc.)
        {"action": "click", "label": "Bulk Delete", "label_type": "button"},
        {"action": "fill", "label": "Name", "label_type": "form_item"},
        {"action": "fill", "label": "Email", "label_type": "form_item"},
        {"action": "fill", "label": "Search", "label_type": "form_item"},
        {"action": "fill", "label": "Filter by Name", "label_type": "form_item"},
        {"action": "verify", "label": "Name", "label_type": "table_column"},
        {"action": "verify", "label": "Email", "label_type": "table_column"},
        # P9 needs a real row value to locate — table_cell intent provides it.
        # Without this, P9 SKIPs (returns []) because it has no real row data.
        {"action": "verify", "label": "Alice", "label_type": "table_cell"},
        # P8 needs 3+ navigate/menu intents for chained navigation.
        # Without these, P8 SKIPs (returns []) because it requires 3 menu items.
        # P26 (Navigation Breadcrumb) needs at least one navigate intent with
        # a "Parent > Child" path — these intents satisfy both P8 and P26.
        {"action": "navigate", "label": "Admin", "menu_path": "Admin > Users"},
        {"action": "navigate", "label": "Settings", "menu_path": "Settings > Profile"},
        {"action": "navigate", "label": "Reports", "menu_path": "Reports > Analytics"},
    ]


# ── P1-P9 step count tests ──────────────────────────────────────────────────

class TestP1CreateEntity:
    def test_produces_at_least_8_steps(self):
        steps = scenario_p1_create_entity("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P1"], f"P1 must produce >=8 steps, got {len(steps)}"
        # All steps have required fields
        for s in steps:
            assert s["scenario_id"] == "P1"
            assert s["scenario_name"] == "Create Entity"
            assert "step_no" in s and "action" in s and "expected" in s
            assert "covers_rules" in s

    def test_cleanup_uses_params_delete_button_when_provided(self):
        """Bug fix (2026-08-02): P1 cleanup step uses params['delete_button']
        when provided (scenario-first routing). Previously hardcoded
        'Click 'Delete' button' which falsely failed audit check 2/10 on
        pages without a Delete button (e.g. Terminology only has Reset).
        """
        params = {
            "add_button": "Create",
            "form_fields": ["Name", "Description"],
            "submit_button": "Save",
            "verify_field": "Name",
            "delete_button": "Remove",  # page uses 'Remove' not 'Delete'
        }
        steps = scenario_p1_create_entity("UserList", _typical_intents(), [], params=params)
        # Last step is the cleanup — should reference 'Remove' (from params)
        cleanup_step = steps[-1]
        assert "Click 'Remove' button" in cleanup_step["action"], (
            f"cleanup should use params['delete_button']='Remove', "
            f"got: {cleanup_step['action']}"
        )

    def test_cleanup_skips_when_no_delete_button_in_params(self):
        """Bug fix (2026-08-02): P1 cleanup self-skips when params['delete_button']
        is None (page has no Delete/Remove button). Previously hardcoded
        'Delete' which falsely failed audit on read-only pages.
        """
        params = {
            "add_button": "Create",
            "form_fields": ["Name", "Description"],
            "submit_button": "Save",
            "verify_field": "Name",
            "delete_button": None,  # page has no Delete/Remove button
        }
        steps = scenario_p1_create_entity("UserList", _typical_intents(), [], params=params)
        # Cleanup step is skipped → total steps = 7 (no step 8).
        # RC2 (P-SubmitOutcomeGate 2026-09-06): the submit step is now followed
        # by a submit-outcome verify step, so the pre-RC2 count of 7 became 8.
        assert len(steps) == 8, f"expected 8 steps (cleanup skipped), got {len(steps)}"
        # No step should reference 'Delete' button
        for s in steps:
            assert "Click 'Delete' button" not in s["action"], (
                f"cleanup should be skipped, but found: {s['action']}"
            )


class TestP2UpdateEntity:
    def test_produces_at_least_6_steps(self):
        steps = scenario_p2_update_entity("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P2"], f"P2 must produce >=6 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P2"
            assert s["scenario_name"] == "Update Entity"


class TestP2InlineEditModel:
    """P2-InlineEditModel (2026-09-11): row-inline edit pages (DictionaryPage).

    Live probe (_p40_dict_rowedit_probe.json): row Edit swaps the row cell
    for an inline INPUT (pre-filled current value, NO label/placeholder) and
    renders row-level Save/Cancel. The old form-field model filled the
    CREATE input ('New client option…') — a guaranteed no-op in the edit
    state (13 privileged P2 batch failures) — and clicked 'Add Option',
    which is disabled in edit state.
    """

    def _inline_params(self) -> dict:
        return {
            "edit_button": "Edit",
            "form_fields": ["New client option…"],
            "submit_button": "Save",
            "verify_field": "New client option…",
            "table_columns": ["Value", "Actions"],
            "edit_inline": True,
        }

    def _steps(self, params: dict) -> list:
        return scenario_p2_update_entity(
            "DictionaryPage", _typical_intents(), [], params=params)

    def test_inline_fill_targets_row_input_by_column(self):
        steps = self._steps(self._inline_params())
        fill = next(s for s in steps if s["action"].startswith("Fill "))
        # Row-anchored action text, NOT the CREATE-form label fill
        assert "in 'Value' input of the first row" in fill["action"]
        assert "New client option" not in fill["action"]
        hint = fill["intent_hint"]
        assert hint["action"] == "fill"
        assert hint["value"]
        sem = hint["target"]["semantic_locator"]
        assert sem["column"] == "Value"
        assert sem["row_spec"] == "first"
        # Executor contract: dealforce table_template fallback reads
        # semantic.row; shared helpers read semantic.row_spec.
        assert sem["row"] == "first"

    def test_inline_save_is_row_scoped(self):
        steps = self._steps(self._inline_params())
        save = next(
            s for s in steps
            if s["action"].startswith("Click ") and "Save" in s["action"]
        )
        assert save["action"] == "Click 'Save' button on the first row"
        sem = save["intent_hint"]["target"]["semantic_locator"]
        assert sem["row_spec"] == "first"
        # NOT the CREATE-flow submit
        assert "Add Option" not in save["action"]

    def test_inline_edit_click_is_row_scoped(self):
        steps = self._steps(self._inline_params())
        edit = next(s for s in steps if s["action"].startswith("Click "))
        assert "Edit" in edit["action"]
        sem = edit["intent_hint"]["target"]["semantic_locator"]
        assert sem["row_spec"] == "first"

    def test_inline_verify_uses_census_column(self):
        steps = self._steps(self._inline_params())
        verify = next(
            s for s in steps if s["action"].startswith("Verify the row")
        )
        assert "'Value'" in verify["action"]
        assert "New client option" not in verify["action"]

    def test_inline_still_meets_min_steps(self):
        steps = self._steps(self._inline_params())
        assert len(steps) >= MIN_STEPS["P2"]

    def test_form_mode_unchanged_without_edit_inline(self):
        """Regression guard: pages WITHOUT edit_inline keep the form model."""
        params = {
            "edit_button": "Edit",
            "form_fields": ["Name"],
            "submit_button": "Save",
            "verify_field": "Name",
            "table_columns": ["Name", "Email"],
        }
        steps = self._steps(params)
        fill = next(s for s in steps if s["action"].startswith("Fill "))
        assert "into the input field with label or placeholder 'Name'" in fill["action"]
        assert "input of the first row" not in fill["action"]
        save = next(
            s for s in steps
            if s["action"].startswith("Click ") and "Save" in s["action"]
        )
        assert save["action"] == "Click 'Save' button"

    def test_row_fill_action_text_derives_row_scoped_hint(self):
        hint = _derive_intent_hint_from_action(
            "Fill 'updated_1' in 'Value' input of the first row")
        assert hint["action"] == "fill"
        assert hint["value"] == "updated_1"
        sem = hint["target"]["semantic_locator"]
        assert sem["column"] == "Value"
        assert sem["row_spec"] == "first"
        assert sem["row"] == "first"

    def test_row_click_action_text_derives_row_scoped_hint(self):
        hint = _derive_intent_hint_from_action("Click 'Cancel' button on the first row")
        assert hint["action"] == "click"
        assert hint["target"]["label"] == "Cancel"
        sem = hint["target"]["semantic_locator"]
        assert sem["row_spec"] == "first"

    def test_form_fill_action_text_still_derives_label_hint(self):
        hint = _derive_intent_hint_from_action(
            "Fill 'x' into the input field with label or placeholder 'Name'")
        assert hint["action"] == "fill"
        assert hint["target"]["label"] == "Name"
        assert "semantic_locator" not in hint["target"]


class TestP3DeleteEntity:
    def test_produces_at_least_5_steps(self):
        steps = scenario_p3_delete_entity("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P3"], f"P3 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P3"
            assert s["scenario_name"] == "Delete Entity"


class TestP4SearchFilter:
    def test_produces_at_least_5_steps(self):
        steps = scenario_p4_search_filter("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P4"], f"P4 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P4"
            assert s["scenario_name"] == "Search/Filter"


class TestP5ModalOperation:
    def test_produces_at_least_6_steps(self):
        steps = scenario_p5_modal_operation("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P5"], f"P5 must produce >=6 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P5"
            assert s["scenario_name"] == "Modal Operation"


class TestP6UploadFile:
    def test_produces_at_least_5_steps(self):
        steps = scenario_p6_upload_file("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P6"], f"P6 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P6"
            assert s["scenario_name"] == "Upload File"


class TestP7MultiStepForm:
    def test_produces_at_least_8_steps(self):
        steps = scenario_p7_multi_step_form("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P7"], f"P7 must produce >=8 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P7"
            assert s["scenario_name"] == "Multi-step Form"


class TestP8ChainedNavigation:
    def test_produces_at_least_4_steps(self):
        steps = scenario_p8_chained_navigation("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P8"], f"P8 must produce >=4 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P8"
            assert s["scenario_name"] == "Chained Navigation"


class TestP9TableInteraction:
    def test_produces_at_least_5_steps(self):
        steps = scenario_p9_table_interaction("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P9"], f"P9 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P9"
            assert s["scenario_name"] == "Table Interaction"


# ── P15 Progressive Validation (CRITICAL) ───────────────────────────────────

class TestP15ProgressiveValidation:
    """P15 is the MOST CRITICAL — covers Layer 0 validation rules."""

    def test_three_validation_rules_produces_at_least_6_steps(self):
        """Given 3 validation rules → produces >=6 steps (trigger+verify per rule).

        Per spec §13.12: P15 creates a (trigger, verify-error, fill-field)
        triple per validation rule. 3 rules → 3*3=9 rule-steps + 4 base
        steps (navigate, open form, final submit, verify success) = 13.
        """
        rules = [
            _make_rule("R-001", condition="name === ''", action="setError('Name required')",
                       dependencies=["name"]),
            _make_rule("R-002", condition="email === ''", action="setError('Email required')",
                       dependencies=["email"]),
            _make_rule("R-003", condition="!email.includes('@')",
                       action="setError('Invalid email')", dependencies=["email"]),
        ]
        steps = scenario_p15_progressive_validation("UserForm", _typical_intents(), rules)
        # 3 rules * 2 steps (trigger+verify) = 6 minimum (we produce 3 per rule = 9 + 4 base = 13)
        assert len(steps) >= 6, f"P15 with 3 rules must produce >=6 steps, got {len(steps)}"
        # All rule IDs should be covered
        covered = set()
        for s in steps:
            covered.update(s.get("covers_rules", []))
        assert "R-001" in covered, "R-001 must be covered"
        assert "R-002" in covered, "R-002 must be covered"
        assert "R-003" in covered, "R-003 must be covered"
        for s in steps:
            assert s["scenario_id"] == "P15"
            assert s["scenario_name"] == "Progressive Validation"

    def test_zero_validation_rules_returns_empty_list(self):
        """Given 0 validation rules → returns empty list (graceful no-op)."""
        # Only non-validation rules
        rules = [
            _make_rule("R-100", rtype="business_logic"),
            _make_rule("R-101", rtype="api_guard"),
        ]
        steps = scenario_p15_progressive_validation("UserForm", _typical_intents(), rules)
        assert steps == [], f"P15 with 0 validation rules must return [], got {steps}"

    def test_empty_rules_returns_empty_list(self):
        """Given None/empty rules → returns empty list."""
        assert scenario_p15_progressive_validation("Page", [], None) == []
        assert scenario_p15_progressive_validation("Page", [], []) == []


# ── P16, P17, P23, P27 ──────────────────────────────────────────────────────

class TestP16CancelNoSideEffect:
    def test_produces_at_least_8_steps(self):
        steps = scenario_p16_cancel_no_side_effect("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P16"], f"P16 must produce >=8 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P16"
            assert s["scenario_name"] == "Cancel No Side Effect"


class TestP17BidirectionalSort:
    def test_produces_at_least_6_steps(self):
        steps = scenario_p17_bidirectional_sort("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P17"], f"P17 must produce >=6 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P17"
            assert s["scenario_name"] == "Bidirectional Sort"


class TestP23ConfirmationBothPaths:
    def test_produces_at_least_8_steps(self):
        steps = scenario_p23_confirmation_both_paths("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P23"], f"P23 must produce >=8 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P23"
            assert s["scenario_name"] == "Confirmation Both Paths"


class TestP27PerFieldSearch:
    def test_two_searchable_fields_produces_at_least_8_steps(self):
        """Given 2 searchable fields → produces >=8 steps (4 per field).

        Per spec §13.12: P27 verifies each searchable field independently.
        2 fields * 4 steps (search, verify, clear, verify) + 1 navigate = 9.
        """
        intents = [
            {"action": "fill", "label": "Search by Name", "label_type": "form_item"},
            {"action": "fill", "label": "Search by Email", "label_type": "form_item"},
        ]
        steps = scenario_p27_per_field_search("UserList", intents, [])
        # 1 navigate + 2 fields * 4 steps = 9 (>=8 required)
        assert len(steps) >= 8, f"P27 with 2 fields must produce >=8 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P27"
            assert s["scenario_name"] == "Per-Field Search"

    def test_no_search_fields_falls_back_to_single_search(self):
        """If no searchable fields found, falls back to 1 'Search' field (5 steps)."""
        steps = scenario_p27_per_field_search("Page", [], [])
        # 1 navigate + 1 field * 4 steps = 5
        assert len(steps) == 5, f"P27 fallback should produce 5 steps, got {len(steps)}"


# ── Phase 1 Task 5 (spec §2.3): NEW template tests ──────────────────────────

class TestP10FormSubmitVerify:
    """P10 Form Submit + Verify — Navigate → Fill → Submit → Verify success msg.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.3): min 5 steps.
    """

    def test_produces_at_least_5_steps(self):
        steps = scenario_p10_form_submit_verify("Settings", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P10"], f"P10 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P10"
            assert s["scenario_name"] == "Form Submit + Verify"
            assert "step_no" in s and "action" in s and "expected" in s
            assert "covers_rules" in s

    def test_uses_params_when_provided(self):
        """Scenario-first mode: params['form_fields'] + params['submit_button']
        must override intent-based discovery."""
        params = {
            "form_fields": ["Theme"],
            "submit_button": "Apply",
        }
        steps = scenario_p10_form_submit_verify("Settings", [], [], params=params)
        assert len(steps) >= MIN_STEPS["P10"], f"P10 with params must produce >=5 steps, got {len(steps)}"
        # Step 2 (fill) must reference the param-supplied field
        fill_step = next(s for s in steps if "Fill" in s["action"])
        assert "Theme" in fill_step["action"], (
            f"P10 fill step must use params['form_fields'][0]='Theme', got: {fill_step['action']}"
        )
        # Step 3 (submit) must reference the param-supplied button
        submit_step = next(s for s in steps if "Click" in s["action"] and "button" in s["action"])
        assert "Apply" in submit_step["action"], (
            f"P10 submit step must use params['submit_button']='Apply', got: {submit_step['action']}"
        )

    def test_self_skips_when_no_form_fields_in_params(self):
        """P10 must self-skip (return []) when params has empty form_fields."""
        params = {
            "form_fields": [],
            "submit_button": "Apply",
        }
        steps = scenario_p10_form_submit_verify("Settings", [], [], params=params)
        assert steps == [], f"P10 must self-skip when no form_fields, got {len(steps)} steps"

    def test_self_skips_when_no_submit_button_in_params(self):
        """P10 must self-skip when params has no submit_button."""
        params = {
            "form_fields": ["Name"],
            "submit_button": None,
        }
        steps = scenario_p10_form_submit_verify("Settings", [], [], params=params)
        assert steps == [], f"P10 must self-skip when no submit_button, got {len(steps)} steps"

    def test_self_skips_when_no_fill_intents_and_no_params(self):
        """P10 must self-skip when there are no fill intents and no params."""
        steps = scenario_p10_form_submit_verify("Settings", [{"action": "click", "label": "Save"}], [])
        assert steps == [], f"P10 must self-skip when no fill field discoverable, got {len(steps)} steps"

    def test_step_4_verifies_success_message(self):
        """Step 4 must verify a success message / toast appears."""
        params = {"form_fields": ["Email"], "submit_button": "Save"}
        steps = scenario_p10_form_submit_verify("Profile", [], [], params=params)
        # Find the verify-success step
        success_steps = [s for s in steps if "success" in s["action"].lower()]
        assert len(success_steps) >= 1, "P10 must have at least 1 verify-success step"


class TestP18EmptyState:
    """P18 Empty State — Navigate → Search non-existent → Verify empty state.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.6): min 4 steps.
    """

    def test_produces_at_least_4_steps(self):
        steps = scenario_p18_empty_state("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P18"], f"P18 must produce >=4 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P18"
            assert s["scenario_name"] == "Empty State"

    def test_uses_params_search_input(self):
        """Scenario-first mode: params['search_input'] must override discovery."""
        params = {"search_input": "Find by Name"}
        steps = scenario_p18_empty_state("UserList", [], [], params=params)
        assert len(steps) >= MIN_STEPS["P18"], f"P18 with params must produce >=4 steps, got {len(steps)}"
        # Step 2 (fill) must reference the param-supplied search input
        fill_step = next(s for s in steps if "Fill" in s["action"])
        assert "Find by Name" in fill_step["action"], (
            f"P18 fill step must use params['search_input']='Find by Name', got: {fill_step['action']}"
        )

    def test_self_skips_when_no_search_input_in_params(self):
        """P18 must self-skip when params has empty search_input."""
        params = {"search_input": ""}
        steps = scenario_p18_empty_state("UserList", [], [], params=params)
        assert steps == [], f"P18 must self-skip when no search_input, got {len(steps)} steps"

    def test_self_skips_when_no_search_intents(self):
        """P18 must self-skip when intents have no Search/Filter/Find/Query labels."""
        intents = [
            {"action": "fill", "label": "Name", "label_type": "form_item"},
            {"action": "click", "label": "Save", "label_type": "button"},
        ]
        steps = scenario_p18_empty_state("UserList", intents, [])
        assert steps == [], f"P18 must self-skip when no search input, got {len(steps)} steps"

    def test_falls_back_to_filter_keyword(self):
        """P18 must discover 'Filter' as alternative to 'Search' keyword."""
        intents = [
            {"action": "fill", "label": "Filter by Name", "label_type": "form_item"},
        ]
        steps = scenario_p18_empty_state("UserList", intents, [])
        assert len(steps) >= MIN_STEPS["P18"], (
            f"P18 must use 'Filter' keyword as fallback, got {len(steps)} steps"
        )


class TestP19ErrorState:
    """P19 Error State — Navigate → Fill invalid → Submit → Verify error.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.7): min 5 steps.
    """

    def test_produces_at_least_5_steps(self):
        steps = scenario_p19_error_state("UserForm", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P19"], f"P19 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P19"
            assert s["scenario_name"] == "Error State"

    def test_uses_params_when_provided(self):
        """Scenario-first mode: params form_fields + submit_button override discovery."""
        params = {
            "form_fields": ["Email"],
            "submit_button": "Submit",
        }
        steps = scenario_p19_error_state("UserForm", [], [], params=params)
        assert len(steps) >= MIN_STEPS["P19"], f"P19 with params must produce >=5 steps, got {len(steps)}"
        # The fill step must reference the param-supplied field
        fill_step = next(s for s in steps if "Fill" in s["action"])
        assert "Email" in fill_step["action"], (
            f"P19 fill step must use params['form_fields'][0]='Email', got: {fill_step['action']}"
        )

    def test_self_skips_when_no_form_fields_in_params(self):
        """P19 must self-skip when params has empty form_fields."""
        params = {"form_fields": [], "submit_button": "Save"}
        steps = scenario_p19_error_state("UserForm", [], [], params=params)
        assert steps == [], f"P19 must self-skip when no form_fields, got {len(steps)} steps"

    def test_self_skips_when_no_submit_button_in_params(self):
        """P19 must self-skip when params has no submit_button."""
        params = {"form_fields": ["Name"], "submit_button": None}
        steps = scenario_p19_error_state("UserForm", [], [], params=params)
        assert steps == [], f"P19 must self-skip when no submit_button, got {len(steps)} steps"

    def test_step_2_fills_empty_value(self):
        """Step 2 must intentionally fill an empty/invalid value to trigger validation."""
        params = {"form_fields": ["Email"], "submit_button": "Save"}
        steps = scenario_p19_error_state("UserForm", [], [], params=params)
        fill_step = next(s for s in steps if "Fill" in s["action"])
        # Empty value (intentional) to trigger required-field validation
        assert "''" in fill_step["action"] or "empty" in fill_step["action"].lower(), (
            f"P19 fill step must intentionally use empty value, got: {fill_step['action']}"
        )

    def test_step_4_verifies_validation_error(self):
        """Step 4 must verify a validation error message appears."""
        params = {"form_fields": ["Email"], "submit_button": "Save"}
        steps = scenario_p19_error_state("UserForm", [], [], params=params)
        # Find the verify-error step
        error_steps = [s for s in steps if "validation" in s["action"].lower() or "error" in s["action"].lower()]
        assert len(error_steps) >= 1, "P19 must have at least 1 verify-error step"


class TestP26NavigationBreadcrumb:
    """P26 Navigation Breadcrumb — Navigate deep → Verify breadcrumb → Click parent.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.8): min 5 steps.
    """

    def test_produces_at_least_5_steps(self):
        # _typical_intents includes "Admin > Users" navigate intent
        steps = scenario_p26_navigation_breadcrumb("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P26"], f"P26 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P26"
            assert s["scenario_name"] == "Navigation Breadcrumb"

    def test_self_skips_when_no_deep_navigation_intent(self):
        """P26 must self-skip when no navigate intent has a " > " path."""
        intents = [
            {"action": "navigate", "label": "Users"},  # No " > " separator
            {"action": "click", "label": "Save"},
        ]
        steps = scenario_p26_navigation_breadcrumb("UserList", intents, [])
        assert steps == [], f"P26 must self-skip when no deep nav intent, got {len(steps)} steps"

    def test_self_skips_when_no_navigate_intents(self):
        """P26 must self-skip when intents have no navigate/menu actions."""
        intents = [
            {"action": "click", "label": "Save", "label_type": "button"},
            {"action": "fill", "label": "Name", "label_type": "form_item"},
        ]
        steps = scenario_p26_navigation_breadcrumb("UserList", intents, [])
        assert steps == [], f"P26 must self-skip when no navigate intents, got {len(steps)} steps"

    def test_uses_first_segment_as_parent_breadcrumb(self):
        """P26 must click the FIRST segment of the breadcrumb path (parent)."""
        intents = [{"action": "navigate", "label": "Admin > Users", "menu_path": "Admin > Users"}]
        steps = scenario_p26_navigation_breadcrumb("UserList", intents, [])
        assert len(steps) >= MIN_STEPS["P26"]
        # Step 4 clicks the parent (first) segment
        click_step = next(s for s in steps if "Click" in s["action"] and "breadcrumb" in s["action"].lower())
        assert "Admin" in click_step["action"], (
            f"P26 must click first segment 'Admin', got: {click_step['action']}"
        )

    def test_handles_menu_path_attribute(self):
        """P26 must use menu_path attribute when label is missing."""
        intents = [{"action": "menu", "menu_path": "Settings > Profile > Edit"}]
        steps = scenario_p26_navigation_breadcrumb("Profile", intents, [])
        assert len(steps) >= MIN_STEPS["P26"], (
            f"P26 must use menu_path, got {len(steps)} steps"
        )
        # Step 3 verifies breadcrumb shows the full path
        verify_path_step = next(s for s in steps if "breadcrumb" in s["action"].lower() and "path" in s["action"].lower())
        assert "Settings" in verify_path_step["action"] and "Profile" in verify_path_step["action"], (
            f"P26 must verify full breadcrumb path, got: {verify_path_step['action']}"
        )


class TestP28ModalCRUD:
    """P28 Modal CRUD — Navigate → Open modal → Fill → Submit → Verify row → Close.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.1): min 7 steps.
    """

    def test_produces_at_least_7_steps(self):
        steps = scenario_p28_modal_crud("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P28"], f"P28 must produce >=7 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P28"
            assert s["scenario_name"] == "Modal CRUD"

    def test_uses_params_when_provided(self):
        """Scenario-first mode: params add_button + form_fields + submit_button."""
        params = {
            "add_button": "Create User",
            "form_fields": ["Username"],
            "submit_button": "Save",
        }
        steps = scenario_p28_modal_crud("UserList", [], [], params=params)
        assert len(steps) >= MIN_STEPS["P28"], f"P28 with params must produce >=7 steps, got {len(steps)}"
        # Step 2 (open modal) must use the param-supplied Add button
        open_step = next(s for s in steps if "Click" in s["action"] and "Create User" in s["action"])
        assert open_step is not None, "P28 must use params['add_button'] for open-modal step"
        # Step 4 (fill) must use the param-supplied field
        fill_step = next(s for s in steps if "Fill" in s["action"])
        assert "Username" in fill_step["action"], (
            f"P28 fill step must use params['form_fields'][0]='Username', got: {fill_step['action']}"
        )

    def test_self_skips_when_no_add_button_in_params(self):
        """P28 must self-skip when params has no add_button."""
        params = {
            "add_button": None,
            "form_fields": ["Name"],
            "submit_button": "Save",
        }
        steps = scenario_p28_modal_crud("UserList", [], [], params=params)
        assert steps == [], f"P28 must self-skip when no add_button, got {len(steps)} steps"

    def test_self_skips_when_no_form_fields_in_params(self):
        """P28 must self-skip when params has empty form_fields."""
        params = {
            "add_button": "Add",
            "form_fields": [],
            "submit_button": "Save",
        }
        steps = scenario_p28_modal_crud("UserList", [], [], params=params)
        assert steps == [], f"P28 must self-skip when no form_fields, got {len(steps)} steps"

    def test_self_skips_when_no_submit_button_in_params(self):
        """P28 must self-skip when params has no submit_button."""
        params = {
            "add_button": "Add",
            "form_fields": ["Name"],
            "submit_button": None,
        }
        steps = scenario_p28_modal_crud("UserList", [], [], params=params)
        assert steps == [], f"P28 must self-skip when no submit_button, got {len(steps)} steps"

    def test_step_3_verifies_modal_opened(self):
        """Step 3 must verify the modal dialog is open."""
        params = {"add_button": "Add", "form_fields": ["Name"], "submit_button": "Save"}
        steps = scenario_p28_modal_crud("UserList", [], [], params=params)
        verify_open_step = next(
            (s for s in steps if "Verify" in s["action"] and "modal" in s["action"].lower()),
            None,
        )
        assert verify_open_step is not None, "P28 must have a verify-modal-open step"

    def test_step_6_verifies_modal_closed(self):
        """Step 6 must verify the modal dialog closed after submit."""
        params = {"add_button": "Add", "form_fields": ["Name"], "submit_button": "Save"}
        steps = scenario_p28_modal_crud("UserList", [], [], params=params)
        verify_close_step = next(
            (s for s in steps if "Verify" in s["action"] and "closed" in s["action"].lower()),
            None,
        )
        assert verify_close_step is not None, "P28 must have a verify-modal-closed step"


class TestP29BulkSelectAction:
    """P29 Bulk Select + Action — Select row1 + row2 → Bulk action → Verify.

    Spec §2.3 (Phase 1 B3-core Task 5 SubTask 5.4): min 6 steps.
    """

    def test_produces_at_least_6_steps(self):
        # _typical_intents includes "Bulk Delete" button
        steps = scenario_p29_bulk_select_action("UserList", _typical_intents(), [])
        assert len(steps) >= MIN_STEPS["P29"], f"P29 must produce >=6 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P29"
            assert s["scenario_name"] == "Bulk Select + Action"

    def test_self_skips_when_no_bulk_action_button(self):
        """P29 must self-skip when intents have no bulk action button."""
        intents = [
            {"action": "click", "label": "Save", "label_type": "button"},
            {"action": "click", "label": "Delete", "label_type": "button"},
        ]
        steps = scenario_p29_bulk_select_action("UserList", intents, [])
        assert steps == [], f"P29 must self-skip when no bulk action button, got {len(steps)} steps"

    def test_finds_bulk_delete_keyword(self):
        """P29 must discover 'Bulk Delete' as a bulk action button."""
        intents = [{"action": "click", "label": "Bulk Delete", "label_type": "button"}]
        steps = scenario_p29_bulk_select_action("UserList", intents, [])
        assert len(steps) >= MIN_STEPS["P29"]
        # Step 5 must reference the bulk action button
        bulk_step = next(s for s in steps if "Bulk Delete" in s["action"])
        assert bulk_step is not None, "P29 must find 'Bulk Delete' button"

    def test_finds_delete_selected_keyword(self):
        """P29 must discover 'Delete Selected' as a bulk action button."""
        intents = [{"action": "click", "label": "Delete Selected", "label_type": "button"}]
        steps = scenario_p29_bulk_select_action("UserList", intents, [])
        assert len(steps) >= MIN_STEPS["P29"], (
            f"P29 must use 'Delete Selected' keyword, got {len(steps)} steps"
        )

    def test_finds_generic_bulk_keyword(self):
        """P29 must discover 'Bulk Archive' via generic 'Bulk' keyword fallback."""
        intents = [{"action": "click", "label": "Bulk Archive", "label_type": "button"}]
        steps = scenario_p29_bulk_select_action("UserList", intents, [])
        assert len(steps) >= MIN_STEPS["P29"], (
            f"P29 must use 'Bulk' keyword fallback, got {len(steps)} steps"
        )

    def test_step_3_clicks_row1_checkbox(self):
        """Step 3 must click checkbox on row 1 (individual selection)."""
        intents = [{"action": "click", "label": "Bulk Delete", "label_type": "button"}]
        steps = scenario_p29_bulk_select_action("UserList", intents, [])
        row1_step = next(
            (s for s in steps if "checkbox" in s["action"].lower() and "first row" in s["action"].lower()),
            None,
        )
        assert row1_step is not None, "P29 must have a click-checkbox-row-1 step"

    def test_step_4_clicks_row2_checkbox(self):
        """Step 4 must click checkbox on row 2 (second individual selection)."""
        intents = [{"action": "click", "label": "Bulk Delete", "label_type": "button"}]
        steps = scenario_p29_bulk_select_action("UserList", intents, [])
        row2_step = next(
            (s for s in steps if "checkbox" in s["action"].lower() and "second row" in s["action"].lower()),
            None,
        )
        assert row2_step is not None, "P29 must have a click-checkbox-row-2 step"


# ── Phase P3: Fault-injection write templates (P56-P59) ─────────────────────

# Canonical tokens shared by every fault family: the anti-vacuous precondition
# establishes "{existing_value}" (resolved at execution time) and the trailing
# negative verify asserts its absence with the SAME token.
_FAULT_PRECONDITION = (
    "Verify the table shows at least 1 row containing '{existing_value}'"
)
_FAULT_NEGATIVE_PREFIX = "Verify no new row containing '{existing_value}'"

# Fields with NO detectable error-feedback affordance: no required marker,
# no email label, no typed-input census entry, no live-probe hit.
_FAULT_PLAIN_FIELD = "Note"


@pytest.fixture
def _fault_env(monkeypatch):
    """Deterministic config env for the P56-P59 fault templates.

    The templates consult live-probe/census config at generation time:
      - live_ui_overrides.get_inline_create_form_pages / get_disabled_submit_pages
        (the P19-style disabled-submit probe)
      - live_ui_overrides.get_form_field_input_types (typed-input census)
      - nav_menu_config.get_current_project (project scoping)
      - options_census.pick_option_value (constrained-control fill values)
    Patch all four to controlled values so tests do not depend on the real
    project's override data. The returned dict is the live
    ``form_field_input_types`` map — tests mutate it to simulate typed fields.
    """
    import semantic_harness._00_config.live_ui_overrides as luo
    import semantic_harness._00_config.nav_menu_config as nmc
    import semantic_harness._00_config.options_census as oc

    field_types: dict = {}
    monkeypatch.setattr(luo, "get_inline_create_form_pages", lambda project: [])
    monkeypatch.setattr(luo, "get_disabled_submit_pages", lambda project: [])
    monkeypatch.setattr(
        luo, "get_form_field_input_types", lambda project: field_types
    )
    monkeypatch.setattr(nmc, "get_current_project", lambda: "test_fault_project")
    monkeypatch.setattr(
        oc, "pick_option_value", lambda page, label, project: ("", "")
    )
    return field_types


def _fault_params(
    add: str = "Add",
    submit: str = "Save",
    fields=None,
) -> dict:
    """Build the shared P56-P59 params shape (add/submit/form_fields)."""
    return {
        "add_button": add,
        "submit_button": submit,
        "form_fields": list(fields or ["Name *"]),
    }


def _assert_fault_skeleton(steps, sid: str, sname: str, inline: bool = False):
    """Shared skeleton assertions: navigate → precondition → [opener] → fault."""
    expected_len = 6 if inline else 7
    assert len(steps) == expected_len, (
        f"{sid} expected {expected_len} steps (inline={inline}), got {len(steps)}: "
        f"{[s['action'] for s in steps]}"
    )
    for s in steps:
        assert s["scenario_id"] == sid
        assert s["scenario_name"] == sname
        assert "step_no" in s and "action" in s and "expected" in s
        assert "covers_rules" in s
    # Contiguous 1-based numbering
    assert [s["step_no"] for s in steps] == list(range(1, len(steps) + 1))
    # 1. Navigate
    assert steps[0]["action"] == "Navigate to FaultPage page"
    # 2. Anti-vacuous precondition (SAME token as the trailing negative verify)
    assert steps[1]["action"] == _FAULT_PRECONDITION
    # 3. Opener only when the create form has a distinct opener button
    if inline:
        assert not any("Click 'Add' button" == s["action"] for s in steps)
    else:
        assert steps[2]["action"] == "Click 'Add' button"
    # Trailing negative verify (data-unchanged)
    assert steps[-1]["action"].startswith(_FAULT_NEGATIVE_PREFIX)


class TestP56DuplicateNameCreate:
    """P56 Duplicate-Name Create — create with an ALREADY-EXISTING value.

    Spec Phase P3 family 1: fill the first form field with '{existing_value}'
    → expect duplicate-entry error AND no second row (negative verify).
    """

    def test_produces_expected_step_skeleton_with_opener(self, _fault_env):
        steps = scenario_p56_duplicate_name_create(
            "FaultPage", [], params=_fault_params()
        )
        _assert_fault_skeleton(steps, "P56", "Duplicate-Name Create")
        # Fault fill: the EXISTING value placeholder into the first field
        fill = steps[3]
        assert fill["action"] == (
            "Fill '{existing_value}' into the input field with label or "
            "placeholder 'Name *'"
        )
        assert fill["parameter"] == "P56_Name *"
        # Submit then duplicate-error verify precede the negative verify
        assert steps[4]["action"] == "Click 'Save' button"
        assert steps[5]["action"] == (
            "Verify a duplicate entry error message is displayed in the form"
        )

    def test_inline_form_omits_opener(self, _fault_env):
        """add_button == submit_button → no distinct opener step (P1 idiom)."""
        steps = scenario_p56_duplicate_name_create(
            "FaultPage", [], params=_fault_params(add="Save", submit="Save")
        )
        _assert_fault_skeleton(steps, "P56", "Duplicate-Name Create", inline=True)

    def test_self_skips_without_params(self):
        assert scenario_p56_duplicate_name_create("FaultPage", []) == []

    @pytest.mark.parametrize("params", [
        {},
        {"add_button": "Add", "submit_button": "Save"},
        {"add_button": "Add", "form_fields": ["Name *"]},
        {"submit_button": "Save", "form_fields": ["Name *"]},
        {"add_button": "Add", "submit_button": "Save", "form_fields": []},
    ])
    def test_self_skips_with_incomplete_params(self, params):
        assert scenario_p56_duplicate_name_create("FaultPage", [], params=params) == []

    def test_resolvability_gate_skips_page_without_error_feedback(
        self, _fault_env, caplog
    ):
        """No required marker / typed census / email label / live probe → skip."""
        with caplog.at_level("INFO"):
            steps = scenario_p56_duplicate_name_create(
                "FaultPage", [], params=_fault_params(fields=[_FAULT_PLAIN_FIELD])
            )
        assert steps == []
        assert "no detectable error-feedback affordance" in caplog.text

    def test_negative_verify_is_guarded_by_precondition(self, _fault_env):
        steps = scenario_p56_duplicate_name_create(
            "FaultPage", [], params=_fault_params()
        )
        assert validate_negative_verify_guard(steps) is None

    def test_guard_rejection_skips_case(self, _fault_env, monkeypatch):
        """Fail-visible: an unresolvable guard token SKIPS the case ([])."""
        import semantic_harness._50_scenarios.scenario_templates as st

        def _raise(steps, make_step, **kwargs):
            raise ValueError("anti-vacuous guard: token unresolvable (test)")

        monkeypatch.setattr(st, "ensure_negative_verify_precondition", _raise)
        steps = scenario_p56_duplicate_name_create(
            "FaultPage", [], params=_fault_params()
        )
        assert steps == []


class TestP57RequiredFieldEmptySubmit:
    """P57 Required-Field Empty Submit — submit with a required field empty.

    Spec Phase P3 family 2: leave the target required field empty (other
    required fields prefilled) → expect validation error AND data unchanged.
    """

    def test_produces_expected_step_skeleton(self, _fault_env):
        steps = scenario_p57_required_field_empty_submit(
            "FaultPage", [], params=_fault_params()
        )
        _assert_fault_skeleton(steps, "P57", "Required Field Empty Submit")
        # Fault fill: the target required field left intentionally empty
        empty_fill = steps[3]
        assert empty_fill["action"] == (
            "Fill '' into the input field with label or placeholder "
            "'Name *' (intentionally empty)"
        )
        assert empty_fill["parameter"] == "P57_Name *"
        assert steps[4]["action"] == "Click 'Save' button"
        assert steps[5]["action"] == (
            "Verify a validation error message is displayed for the 'Name *' field"
        )

    def test_prefills_other_required_fields_before_the_empty_fill(self, _fault_env):
        """Every OTHER required field is prefilled so the fault is the sole trigger."""
        steps = scenario_p57_required_field_empty_submit(
            "FaultPage", [], params=_fault_params(fields=["Age *", "Name *"])
        )
        empty_fill = next(
            (s for s in steps if "(intentionally empty)" in s["action"]), None
        )
        assert empty_fill is not None, "P57 must emit the intentional empty fill"
        assert "Age *" in empty_fill["action"], (
            f"P57 must target the FIRST required field 'Age *', got: {empty_fill['action']}"
        )
        prefill_idx = next(
            (i for i, s in enumerate(steps) if "'Name *'" in s["action"] and "Fill" in s["action"]),
            -1,
        )
        assert prefill_idx != -1, "P57 must prefill the other required field 'Name *'"
        assert prefill_idx < steps.index(empty_fill), (
            "P57 prefill must run BEFORE the intentional empty fill"
        )
        assert len(steps) == 8

    def test_disabled_submit_page_swaps_click_for_disabled_verify(
        self, _fault_env, monkeypatch
    ):
        """Live-probed disabled-submit pages: the disabled submit IS the feedback.

        The click step would time out on a disabled button (P19 inline tail) —
        the click+error-verify pair is swapped for disabled + no-toast verifies.
        """
        import semantic_harness._00_config.live_ui_overrides as luo

        monkeypatch.setattr(
            luo, "get_inline_create_form_pages", lambda project: ["FaultPage"]
        )
        steps = scenario_p57_required_field_empty_submit(
            "FaultPage", [], params=_fault_params()
        )
        # The click step is swapped for the disabled-submit + no-toast verifies
        assert not any(s["action"] == "Click 'Save' button" for s in steps)
        assert any(
            s["action"] == "Verify 'Save' button is disabled" for s in steps
        )
        assert any(
            "no success message or toast notification" in s["action"]
            for s in steps
        )
        # Skeleton otherwise intact (opener still present, negative verify last)
        assert len(steps) == 7
        assert steps[-1]["action"].startswith(_FAULT_NEGATIVE_PREFIX)
        assert validate_negative_verify_guard(steps) is None

    def test_falls_back_to_first_field_without_required_marker(self, _fault_env):
        """No '*' marker (P19 fallback): target = first form field.

        'Email' still passes the resolvability gate via its format semantics.
        """
        steps = scenario_p57_required_field_empty_submit(
            "FaultPage", [], params=_fault_params(fields=["Email"])
        )
        _assert_fault_skeleton(steps, "P57", "Required Field Empty Submit")
        assert "'Email' (intentionally empty)" in steps[3]["action"]

    def test_self_skips_without_params(self):
        assert scenario_p57_required_field_empty_submit("FaultPage", []) == []

    def test_self_skips_with_incomplete_params(self):
        params = {"add_button": "Add", "submit_button": "Save", "form_fields": []}
        assert scenario_p57_required_field_empty_submit("FaultPage", [], params=params) == []

    def test_resolvability_gate_skips_page_without_error_feedback(
        self, _fault_env, caplog
    ):
        with caplog.at_level("INFO"):
            steps = scenario_p57_required_field_empty_submit(
                "FaultPage", [], params=_fault_params(fields=[_FAULT_PLAIN_FIELD])
            )
        assert steps == []
        assert "no detectable error-feedback affordance" in caplog.text

    def test_negative_verify_is_guarded_by_precondition(self, _fault_env):
        steps = scenario_p57_required_field_empty_submit(
            "FaultPage", [], params=_fault_params()
        )
        assert validate_negative_verify_guard(steps) is None

    def test_guard_rejection_skips_case(self, _fault_env, monkeypatch):
        import semantic_harness._50_scenarios.scenario_templates as st

        def _raise(steps, make_step, **kwargs):
            raise ValueError("anti-vacuous guard: token unresolvable (test)")

        monkeypatch.setattr(st, "ensure_negative_verify_precondition", _raise)
        assert scenario_p57_required_field_empty_submit(
            "FaultPage", [], params=_fault_params()
        ) == []


class TestP58BoundaryValueSubmit:
    """P58 Boundary Value Submit — submit a boundary fault (overlong/negative).

    Spec Phase P3 family 3: number-typed census field → '-1'; otherwise an
    overlong string (300 chars — exceeds common 255/256 column limits).
    """

    def test_number_typed_field_uses_negative_boundary(self, _fault_env):
        _fault_env["FaultPage"] = {"Count": "number"}
        steps = scenario_p58_boundary_value_submit(
            "FaultPage", [], params=_fault_params(fields=["Count"])
        )
        _assert_fault_skeleton(steps, "P58", "Boundary Value Submit")
        assert steps[3]["action"] == (
            "Fill '-1' into the input field with label or placeholder 'Count'"
        )
        assert "negative number" in steps[3]["expected"]
        assert steps[5]["action"] == (
            "Verify a validation error message is displayed for the 'Count' field"
        )

    def test_defaults_to_overlong_string_without_census_type(self, _fault_env):
        steps = scenario_p58_boundary_value_submit(
            "FaultPage", [], params=_fault_params()
        )
        _assert_fault_skeleton(steps, "P58", "Boundary Value Submit")
        assert ("A" * 300) in steps[3]["action"], (
            f"P58 fault fill must carry the 300-char overlong value, got: "
            f"{steps[3]['action'][:120]}..."
        )
        assert "overlong string" in steps[3]["expected"]

    def test_prefills_other_required_fields_before_the_boundary_fill(
        self, _fault_env
    ):
        """Required marker strips for the census lookup; others get prefilled."""
        _fault_env["FaultPage"] = {"Count": "number"}
        steps = scenario_p58_boundary_value_submit(
            "FaultPage", [], params=_fault_params(fields=["Count *", "Note *"])
        )
        boundary_fill = next(s for s in steps if "Fill '-1'" in s["action"])
        assert "'Count *'" in boundary_fill["action"]
        prefill_idx = next(
            (i for i, s in enumerate(steps) if "'Note *'" in s["action"] and "Fill" in s["action"]),
            -1,
        )
        assert prefill_idx != -1, "P58 must prefill the other required field"
        assert prefill_idx < steps.index(boundary_fill)
        assert len(steps) == 8

    def test_self_skips_without_params(self):
        assert scenario_p58_boundary_value_submit("FaultPage", []) == []

    def test_self_skips_with_incomplete_params(self):
        params = {"add_button": "Add", "submit_button": "Save", "form_fields": []}
        assert scenario_p58_boundary_value_submit("FaultPage", [], params=params) == []

    def test_resolvability_gate_skips_page_without_error_feedback(
        self, _fault_env, caplog
    ):
        with caplog.at_level("INFO"):
            steps = scenario_p58_boundary_value_submit(
                "FaultPage", [], params=_fault_params(fields=[_FAULT_PLAIN_FIELD])
            )
        assert steps == []
        assert "no detectable error-feedback affordance" in caplog.text

    def test_negative_verify_is_guarded_by_precondition(self, _fault_env):
        steps = scenario_p58_boundary_value_submit(
            "FaultPage", [], params=_fault_params()
        )
        assert validate_negative_verify_guard(steps) is None

    def test_guard_rejection_skips_case(self, _fault_env, monkeypatch):
        import semantic_harness._50_scenarios.scenario_templates as st

        def _raise(steps, make_step, **kwargs):
            raise ValueError("anti-vacuous guard: token unresolvable (test)")

        monkeypatch.setattr(st, "ensure_negative_verify_precondition", _raise)
        assert scenario_p58_boundary_value_submit(
            "FaultPage", [], params=_fault_params()
        ) == []


class TestP59IllegalFormatSubmit:
    """P59 Illegal Format Submit — submit a malformed value (email/date/number).

    Spec Phase P3 family 4: email label → 'not-an-email'; date census →
    '2026/13/45'; number census → digits-only overflow; none → SKIP.
    """

    def test_email_field_uses_malformed_email(self, _fault_env):
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=_fault_params(fields=["Email *"])
        )
        _assert_fault_skeleton(steps, "P59", "Illegal Format Submit")
        assert steps[3]["action"] == (
            "Fill 'not-an-email' into the input field with label or "
            "placeholder 'Email *'"
        )
        assert "malformed email" in steps[3]["expected"]

    def test_email_label_takes_priority_over_typed_census(self, _fault_env):
        _fault_env["FaultPage"] = {"Count": "number"}
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=_fault_params(fields=["Email *", "Count"])
        )
        assert "not-an-email" in steps[3]["action"]
        assert "'Email *'" in steps[3]["action"]

    def test_date_typed_field_uses_malformed_date(self, _fault_env):
        _fault_env["FaultPage"] = {"Deadline": "date"}
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=_fault_params(fields=["Deadline"])
        )
        _assert_fault_skeleton(steps, "P59", "Illegal Format Submit")
        assert steps[3]["action"] == (
            "Fill '2026/13/45' into the input field with label or "
            "placeholder 'Deadline'"
        )
        assert "malformed date" in steps[3]["expected"]

    def test_number_typed_field_uses_digits_only_overflow(self, _fault_env):
        """Letters into input[type=number] make Playwright fill THROW — the
        malformed number value is digits-only (typable) overflow."""
        _fault_env["FaultPage"] = {"Count": "number"}
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=_fault_params(fields=["Count"])
        )
        _assert_fault_skeleton(steps, "P59", "Illegal Format Submit")
        assert steps[3]["action"] == (
            "Fill '999999999999999999999' into the input field with label or "
            "placeholder 'Count'"
        )
        assert "malformed number" in steps[3]["expected"]

    def test_skips_page_without_format_semantics(self, _fault_env, caplog):
        """Required-marker affordance but NO email/date/number field → skip."""
        with caplog.at_level("INFO"):
            steps = scenario_p59_illegal_format_submit(
                "FaultPage", [], params=_fault_params()
            )
        assert steps == []
        assert "no field with detectable format semantics" in caplog.text

    def test_self_skips_without_params(self):
        assert scenario_p59_illegal_format_submit("FaultPage", []) == []

    def test_self_skips_with_incomplete_params(self):
        params = {"add_button": "Add", "submit_button": "Save", "form_fields": []}
        assert scenario_p59_illegal_format_submit("FaultPage", [], params=params) == []

    def test_resolvability_gate_skips_page_without_error_feedback(
        self, _fault_env, caplog
    ):
        with caplog.at_level("INFO"):
            steps = scenario_p59_illegal_format_submit(
                "FaultPage", [], params=_fault_params(fields=[_FAULT_PLAIN_FIELD])
            )
        assert steps == []
        assert "no detectable error-feedback affordance" in caplog.text

    def test_negative_verify_is_guarded_by_precondition(self, _fault_env):
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=_fault_params(fields=["Email *"])
        )
        assert validate_negative_verify_guard(steps) is None

    def test_guard_rejection_skips_case(self, _fault_env, monkeypatch):
        import semantic_harness._50_scenarios.scenario_templates as st

        def _raise(steps, make_step, **kwargs):
            raise ValueError("anti-vacuous guard: token unresolvable (test)")

        monkeypatch.setattr(st, "ensure_negative_verify_precondition", _raise)
        assert scenario_p59_illegal_format_submit(
            "FaultPage", [], params=_fault_params(fields=["Email *"])
        ) == []

    # ── P59-Landing-Rotate: form-anchored variant (table-less landing) ──

    def _form_anchored_params(self, fields=None):
        """Router-shaped params for a table-less direct-form landing."""
        params = _fault_params(fields=fields)
        params["table_columns"] = []
        return params

    def test_form_anchored_variant_compiles_form_checks(self, _fault_env):
        """table_columns=[] → precondition/negative verify are FORM-anchored
        (the table row-scan could never pass on a table-less page)."""
        _fault_env["FaultPage"] = {"Count": "number"}
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=self._form_anchored_params(fields=["Count"])
        )
        assert len(steps) == 7
        assert [s["step_no"] for s in steps] == list(range(1, 8))
        # Form-anchored precondition instead of the table row-scan
        assert steps[1]["action"] == (
            "Verify the 'Count' input field is displayed on the FaultPage "
            "create form"
        )
        # Fault fill + submit unchanged in shape
        assert steps[3]["action"] == (
            "Fill '999999999999999999999' into the input field with label or "
            "placeholder 'Count'"
        )
        assert steps[4]["action"] == "Click 'Save' button"
        assert steps[5]["action"] == (
            "Verify a validation error message is displayed for the 'Count' "
            "field"
        )
        # Form-anchored negative verify — no table reference anywhere
        assert steps[6]["action"] == (
            "Verify the create form is still displayed with no success "
            "confirmation (malformed value rejected)"
        )
        assert not any("table" in str(s["action"]).lower() for s in steps)

    def test_form_anchored_variant_skips_date_targets(self, _fault_env):
        """Malformed fills on input[type=date] are executor-fragile (Playwright
        rejects the string / handlers coerce it) — the form-anchored landing
        selects number targets only, so a date-only census page SKIPS."""
        _fault_env["FaultPage"] = {"Deadline": "date"}
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=self._form_anchored_params(
                fields=["Deadline"])
        )
        assert steps == []

    def test_form_anchored_negative_verify_is_not_data_absence(
            self, _fault_env):
        """The form-anchored negative verify deliberately avoids the
        data-absence patterns is_negative_verify_action matches — the guard
        must treat it as a plain UI-state check (no-op, case survives)."""
        _fault_env["FaultPage"] = {"Count": "number"}
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=self._form_anchored_params(fields=["Count"])
        )
        assert not is_negative_verify_action(steps[6]["action"])
        assert validate_negative_verify_guard(steps) is None

    def test_absent_table_columns_key_keeps_legacy_table_variant(
            self, _fault_env):
        """Hand-built params WITHOUT the key behave as table-anchored
        (legacy shape) — the router always sets the key explicitly."""
        _fault_env["FaultPage"] = {"Count": "number"}
        steps = scenario_p59_illegal_format_submit(
            "FaultPage", [], params=_fault_params(fields=["Count"])
        )
        assert steps[1]["action"] == _FAULT_PRECONDITION
        assert steps[-1]["action"].startswith(_FAULT_NEGATIVE_PREFIX)


class TestFaultInjectionWiring:
    """P56-P59 shared wiring: registry/names/MIN_STEPS + family independence."""

    FAULT_FNS = {
        "P56": scenario_p56_duplicate_name_create,
        "P57": scenario_p57_required_field_empty_submit,
        "P58": scenario_p58_boundary_value_submit,
        "P59": scenario_p59_illegal_format_submit,
    }
    FAULT_NAMES = {
        "P56": "Duplicate-Name Create",
        "P57": "Required Field Empty Submit",
        "P58": "Boundary Value Submit",
        "P59": "Illegal Format Submit",
    }

    def test_registry_names_and_min_steps_wiring(self):
        for sid, fn in self.FAULT_FNS.items():
            assert SCENARIO_REGISTRY.get(sid) is fn, (
                f"{sid} must be registered to its template function"
            )
            assert SCENARIO_NAMES.get(sid) == self.FAULT_NAMES[sid]
            assert isinstance(MIN_STEPS.get(sid), int) and MIN_STEPS[sid] >= 6

    def test_families_are_independent_pure_functions(self, _fault_env):
        """Each family is independent: repeated calls with identical inputs
        produce identical output, and generation never mutates the params."""
        params = _fault_params(fields=["Email *", "Age *"])
        frozen = dict(params)
        first_pass = {
            sid: fn("FaultPage", [], params=dict(params))
            for sid, fn in self.FAULT_FNS.items()
        }
        for sid, fn in self.FAULT_FNS.items():
            assert fn("FaultPage", [], params=dict(params)) == first_pass[sid], (
                f"{sid} must be a pure function of its inputs (no shared state)"
            )
        assert params == frozen, "generation must not mutate the params dict"
        # The families produce DIFFERENT flows for the same page
        assert len({tuple(s["action"] for s in steps) for steps in first_pass.values()}) == 4

    def test_shared_skeleton_precondition_and_negative_token(self, _fault_env):
        """All four share: navigate → row-existence precondition (SAME token as
        the trailing negative verify) → ... → negative verify (guarded)."""
        for sid, fn in self.FAULT_FNS.items():
            steps = fn("FaultPage", [], params=_fault_params(fields=["Email *"]))
            assert steps, f"{sid} must generate on an affordance-bearing page"
            assert steps[1]["action"] == _FAULT_PRECONDITION
            assert steps[-1]["action"].startswith(_FAULT_NEGATIVE_PREFIX)
            assert validate_negative_verify_guard(steps) is None, (
                f"{sid} negative verify must be anti-vacuously guarded"
            )


# ── Phase 4: Cross-Object scenarios (P50/P51/P52) ──────────────────────────

class TestP50CreateParentCreateChild:
    """P50 Cross-Object Create Parent+Child.

    Spec Phase 4 Task 11: min 7 steps. Requires explicit params
    (no fallback discovery).
    """

    def _make_params(self):
        return {
            "parent_page": "ProjectList",
            "child_page": "TaskList",
            "parent_add_button": "New Project",
            "child_add_button": "Add Task",
            "parent_form_fields": ["Project Name"],
            "child_form_fields": ["Task Name"],
            "parent_submit_button": "Save",
            "child_submit_button": "create",
            "parent_table_columns": ["Name"],
            "child_table_columns": ["Title"],
            "parent_navigate_label": "Projects",
            "child_navigate_label": "Tasks",
        }

    def test_produces_at_least_7_steps(self):
        steps = scenario_p50_create_parent_create_child(
            "ProjectList", _typical_intents(), [], params=self._make_params()
        )
        assert len(steps) >= MIN_STEPS["P50"], f"P50 must produce >=7 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P50"
            assert s["scenario_name"] == "Cross-Object Create Parent+Child"

    def test_self_skips_when_no_params(self):
        """P50 must return [] when params is None (no fallback discovery)."""
        steps = scenario_p50_create_parent_create_child("ProjectList", _typical_intents(), [], params=None)
        assert steps == [], f"P50 must self-skip when params is None, got {len(steps)} steps"

    def test_self_skips_when_incomplete_params(self):
        """P50 must return [] when parent_page or child_page is missing."""
        params = self._make_params()
        params["parent_page"] = ""
        steps = scenario_p50_create_parent_create_child("P", [], [], params=params)
        assert steps == [], f"P50 must self-skip when parent_page empty, got {len(steps)} steps"

        params = self._make_params()
        params["child_page"] = ""
        steps = scenario_p50_create_parent_create_child("P", [], [], params=params)
        assert steps == [], f"P50 must self-skip when child_page empty, got {len(steps)} steps"

    def test_step_1_navigates_to_parent_page(self):
        """Step 1 must navigate to parent page via header menu."""
        steps = scenario_p50_create_parent_create_child(
            "ProjectList", [], [], params=self._make_params()
        )
        nav_step = steps[0]
        assert "Projects" in nav_step["action"], (
            f"Step 1 must navigate to parent page 'Projects', got: {nav_step['action']}"
        )
        assert "ProjectList page loads" in nav_step["expected"]

    def test_step_5_navigates_to_child_page(self):
        """Step 5 must navigate to child page via header menu."""
        steps = scenario_p50_create_parent_create_child(
            "ProjectList", [], [], params=self._make_params()
        )
        # Step 5 is the navigation to child (index 4 in 0-based)
        nav_child_step = steps[4]
        assert "Tasks" in nav_child_step["action"], (
            f"Step 5 must navigate to child page 'Tasks', got: {nav_child_step['action']}"
        )
        assert "TaskList page loads" in nav_child_step["expected"]

    def test_step_9_verifies_child_in_parent_table(self):
        """Step 9 (last) must verify the child entity appears in the parent's table."""
        steps = scenario_p50_create_parent_create_child(
            "ProjectList", [], [], params=self._make_params()
        )
        verify_step = steps[-1]
        assert "Verify" in verify_step["action"], (
            f"Last step must be a Verify, got: {verify_step['action']}"
        )
        assert "ProjectList table" in verify_step["action"], (
            f"Last step must verify child in parent's table, got: {verify_step['action']}"
        )

    def test_uses_default_labels_when_params_missing_optional_fields(self):
        """P50 must default add_button/submit_button when missing in params."""
        params = {
            "parent_page": "P",
            "child_page": "C",
            # No add_button / submit_button / form_fields / etc.
        }
        steps = scenario_p50_create_parent_create_child("P", [], [], params=params)
        assert len(steps) >= MIN_STEPS["P50"], (
            f"P50 must use default labels, got {len(steps)} steps"
        )
        # Default add button is "Add"
        assert any("Add" in s["action"] for s in steps), "P50 must default add_button to 'Add'"
        # Default submit button is "Save"
        assert any("Save" in s["action"] for s in steps), "P50 must default submit_button to 'Save'"


class TestP51DeleteParentCascade:
    """P51 Cross-Object Delete Cascade.

    Spec Phase 4 Task 11: min 6 steps. Requires explicit params
    (no fallback discovery).
    """

    def _make_params(self):
        return {
            "parent_page": "ProjectList",
            "child_page": "TaskList",
            "parent_add_button": "New Project",
            "child_add_button": "Add Task",
            "parent_delete_button": "Delete",
            "parent_table_columns": ["Name"],
        }

    def test_produces_at_least_6_steps(self):
        steps = scenario_p51_delete_parent_cascade(
            "ProjectList", _typical_intents(), [], params=self._make_params()
        )
        assert len(steps) >= MIN_STEPS["P51"], f"P51 must produce >=6 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P51"
            assert s["scenario_name"] == "Cross-Object Delete Cascade"

    def test_self_skips_when_no_params(self):
        """P51 must return [] when params is None."""
        steps = scenario_p51_delete_parent_cascade("ProjectList", _typical_intents(), [], params=None)
        assert steps == [], f"P51 must self-skip when params is None, got {len(steps)} steps"

    def test_self_skips_when_incomplete_params(self):
        """P51 must return [] when parent_page or child_page is missing."""
        params = self._make_params()
        params["parent_page"] = ""
        steps = scenario_p51_delete_parent_cascade("P", [], [], params=params)
        assert steps == [], f"P51 must self-skip when parent_page empty, got {len(steps)} steps"

    def test_step_6_deletes_parent_after_guard_precondition(self):
        """P2 anti-vacuous guard (Phase P2): step 5 is the injected
        row-existence precondition (matched_count>0); step 6 clicks the
        parent delete button on the parent row."""
        steps = scenario_p51_delete_parent_cascade(
            "ProjectList", [], [], params=self._make_params()
        )
        # Step 5 is the guard-injected precondition (index 4 in 0-based)
        pre_step = steps[4]
        assert "at least 1 row containing" in pre_step["action"], (
            f"Step 5 must be the guard row-existence precondition, got: {pre_step['action']}"
        )
        # Step 6 is delete parent (index 5 in 0-based, shifted +1 by the guard)
        delete_step = steps[5]
        assert "Delete" in delete_step["action"], (
            f"Step 6 must click 'Delete' button, got: {delete_step['action']}"
        )
        assert "deleted" in delete_step["expected"].lower(), (
            f"Step 6 expected must say parent is deleted, got: {delete_step['expected']}"
        )

    def test_step_6_verifies_cascade(self):
        """Step 6 (last) must verify the child entity is removed via cascade."""
        steps = scenario_p51_delete_parent_cascade(
            "ProjectList", [], [], params=self._make_params()
        )
        verify_step = steps[-1]
        assert "Verify" in verify_step["action"]
        assert "cascade" in verify_step["action"].lower() or "no longer visible" in verify_step["action"].lower(), (
            f"Last step must verify cascade delete, got: {verify_step['action']}"
        )


class TestP52NavigateParentToChild:
    """P52 Cross-Object Navigate Parent to Child.

    Spec Phase 4 Task 11: min 5 steps. Requires explicit params
    (no fallback discovery).
    """

    def _make_params(self):
        return {
            "parent_page": "ProjectList",
            "child_page": "TaskList",
            "parent_add_button": "New Project",
            "parent_navigate_to_child_label": "View Tasks",
        }

    def test_produces_at_least_5_steps(self):
        steps = scenario_p52_navigate_parent_to_child(
            "ProjectList", _typical_intents(), [], params=self._make_params()
        )
        assert len(steps) >= MIN_STEPS["P52"], f"P52 must produce >=5 steps, got {len(steps)}"
        for s in steps:
            assert s["scenario_id"] == "P52"
            assert s["scenario_name"] == "Cross-Object Navigate Parent to Child"

    def test_self_skips_when_no_params(self):
        """P52 must return [] when params is None."""
        steps = scenario_p52_navigate_parent_to_child("ProjectList", _typical_intents(), [], params=None)
        assert steps == [], f"P52 must self-skip when params is None, got {len(steps)} steps"

    def test_self_skips_when_incomplete_params(self):
        """P52 must return [] when parent_page or child_page is missing."""
        params = self._make_params()
        params["parent_page"] = ""
        steps = scenario_p52_navigate_parent_to_child("P", [], [], params=params)
        assert steps == [], f"P52 must self-skip when parent_page empty, got {len(steps)} steps"

    def test_step_3_navigates_to_child_via_parent(self):
        """Step 3 must click the navigation link on the parent row."""
        steps = scenario_p52_navigate_parent_to_child(
            "ProjectList", [], [], params=self._make_params()
        )
        # Step 3 is navigate to child (index 2 in 0-based)
        nav_step = steps[2]
        assert "View Tasks" in nav_step["action"], (
            f"Step 3 must click 'View Tasks' link, got: {nav_step['action']}"
        )

    def test_step_5_verifies_parent_context_on_child(self):
        """Step 5 (last) must verify parent context is visible on child page."""
        steps = scenario_p52_navigate_parent_to_child(
            "ProjectList", [], [], params=self._make_params()
        )
        verify_step = steps[-1]
        assert "Verify" in verify_step["action"]
        assert "context" in verify_step["action"].lower() or "parent" in verify_step["action"].lower(), (
            f"Last step must verify parent context, got: {verify_step['action']}"
        )

    def test_uses_child_page_as_default_nav_label(self):
        """P52 must default parent_navigate_to_child_label to child_page when missing."""
        params = {
            "parent_page": "ProjectList",
            "child_page": "TaskList",
            "parent_add_button": "New Project",
            # No parent_navigate_to_child_label
        }
        steps = scenario_p52_navigate_parent_to_child("ProjectList", [], [], params=params)
        assert len(steps) >= MIN_STEPS["P52"], (
            f"P52 must use child_page as default nav label, got {len(steps)} steps"
        )
        # Step 3 must use 'TaskList' (the child_page) as the nav label
        nav_step = steps[2]
        assert "TaskList" in nav_step["action"], (
            f"Step 3 must default to child_page 'TaskList', got: {nav_step['action']}"
        )


# ── preselect_patterns tests ────────────────────────────────────────────────

class TestPreselectPatterns:
    def test_picks_p1_and_p9_for_table_and_add_page(self):
        """Table + Add button page → P1 (Create) + P9 (Table Interaction)."""
        semantic_layer = {
            "page": "UserList",
            "intents": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
            "snapshot": {},
            "rules": [],
        }
        candidates = preselect_patterns(semantic_layer)
        assert "P1" in candidates, f"P1 must be selected for table+Add page, got {candidates}"
        assert "P9" in candidates, f"P9 must be selected for table+Add page, got {candidates}"

    def test_picks_p4_and_p27_for_search_page(self):
        """Search input page → P4 (Search/Filter) + P27 (Per-Field Search)."""
        semantic_layer = {
            "page": "SearchPage",
            "intents": [
                {"action": "fill", "label": "Search", "label_type": "form_item"},
                {"action": "fill", "label": "Filter by Name", "label_type": "form_item"},
            ],
            "snapshot": {},
            "rules": [],
        }
        candidates = preselect_patterns(semantic_layer)
        assert "P4" in candidates, f"P4 must be selected for search page, got {candidates}"
        assert "P27" in candidates, f"P27 must be selected for search page, got {candidates}"

    def test_returns_at_most_15_candidates(self):
        """Spec §12.1.4: Stage 1 returns 3-15 candidates.

        Updated 2026-07-29: cap was raised from 7 → 15 in pattern_selector.py
        to accommodate the 9 new scenarios (P11-P14, P20-P22, P24-P25). Each
        candidate generates at most 1 case, so 15 candidates = max 15 cases
        per page — reasonable for thorough coverage across all 5 projects.
        """
        # Page with ALL signals fired
        semantic_layer = {
            "page": "WizardPage",
            "intents": _typical_intents(),
            "snapshot": {},
            "rules": [_make_rule(rtype="validation")],
        }
        candidates = preselect_patterns(semantic_layer)
        assert len(candidates) <= 15, f"Must return <=15 candidates, got {len(candidates)}: {candidates}"

    def test_empty_semantic_layer_returns_empty_or_minimal(self):
        """Empty semantic layer → no candidates (graceful)."""
        candidates = preselect_patterns({})
        assert candidates == [], f"Empty layer should return [], got {candidates}"


# ── dedup_overlapping_patterns tests ────────────────────────────────────────

class TestDedupOverlappingPatterns:
    def test_removes_p1_when_p7_selected_and_wizard(self):
        """P1 + P7 on wizard page → keep P7, remove P1."""
        result = dedup_overlapping_patterns(["P1", "P7"], {"has_wizard": True})
        assert "P7" in result, "P7 must be kept for wizard page"
        assert "P1" not in result, "P1 must be removed when P7 (wizard) is selected"

    def test_keeps_p1_when_p7_selected_but_not_wizard(self):
        """P1 + P7 on non-wizard page → keep P1, remove P7 (simple form wins)."""
        result = dedup_overlapping_patterns(["P1", "P7"], {"has_wizard": False})
        assert "P1" in result, "P1 must be kept for non-wizard page"
        assert "P7" not in result, "P7 must be removed when not a wizard"

    def test_p4_and_p27_both_kept(self):
        """P4 + P27 → both kept (complementary per spec §13.13: P4=dropdown filter, P27=per-field search)."""
        result = dedup_overlapping_patterns(["P4", "P27"], {})
        assert "P27" in result, "P27 must be kept"
        assert "P4" in result, "P4 must be kept (complementary to P27, not overlapping)"

    def test_p3_and_p23_both_kept(self):
        """P3 + P23 → both kept (complementary, not overlapping).

        P3 tests the full delete flow (Navigate → Delete → Confirm → Verify
        gone) and uses a fallback row value when no table_cell verify intent
        exists. P23 tests BOTH cancel+confirm paths of a confirmation dialog
        but REQUIRES a table_cell verify intent (self-skips otherwise).
        The former dedup rule removed P3 in favor of P23, but P23's stricter
        entry condition meant NEITHER produced a case on pages without
        table_cell intents. They are complementary, so both are kept.
        """
        result = dedup_overlapping_patterns(["P3", "P23"], {})
        assert "P23" in result, "P23 must be kept (cancel+confirm paths)"
        assert "P3" in result, "P3 must be kept (full delete flow with verify-gone)"

    def test_no_overlap_returns_unchanged(self):
        """No overlapping patterns → list unchanged."""
        result = dedup_overlapping_patterns(["P5", "P8", "P9"], {})
        assert result == ["P5", "P8", "P9"]


# ── generate_module_suite tests ─────────────────────────────────────────────

class TestGenerateModuleSuite:
    def test_crud_module_produces_15_to_20_cases(self):
        """Typical CRUD module → 15-20 cases (spec §13.13)."""
        module = {"name": "UserManagement", "pages": ["UserList"]}
        intents = {"UserList": _typical_intents()}
        snapshot = {
            "pages": [
                {
                    "name": "UserList",
                    "elements": [
                        {"id": "tbl", "type": "table", "label": "Users"},
                        {"id": "btn-add", "type": "button", "label": "Add User"},
                    ],
                }
            ]
        }
        rules = [_make_rule("R-001", rtype="validation")]
        cases = generate_module_suite(module, intents, snapshot, rules)
        assert 15 <= len(cases) <= 20, (
            f"CRUD module must produce 15-20 cases, got {len(cases)}"
        )
        # All cases have required fields
        for case in cases:
            assert "case_name" in case
            assert "scenario_id" in case
            assert "steps" in case
            assert "page" in case
            assert "covers_rules" in case
            assert len(case["steps"]) >= 4, f"Each case must have >=4 steps, got {len(case['steps'])}"

    def test_crud_module_cases_have_expected_scenario_ids(self):
        """CRUD module should include P1, P2, P3, P5, P9, P15, P16, P17, P23, P27."""
        module = {"name": "TestModule", "pages": ["TestPage"]}
        intents = {"TestPage": _typical_intents()}
        snapshot = {
            "pages": [{"name": "TestPage", "elements": [{"type": "table", "label": "T"}]}]
        }
        rules = [_make_rule(rtype="validation")]
        cases = generate_module_suite(module, intents, snapshot, rules)
        scenario_ids = {c["scenario_id"] for c in cases}
        # Must include at least these core CRUD scenarios
        assert "P1" in scenario_ids, "P1 (Create) must be in CRUD suite"
        assert "P3" in scenario_ids, "P3 (Delete) must be in CRUD suite"
        assert "P5" in scenario_ids, "P5 (Modal) must be in CRUD suite"
        assert "P9" in scenario_ids, "P9 (Table) must be in CRUD suite"

    def test_non_crud_module_produces_fewer_cases(self):
        """Search-only module (no table/Add) → fewer cases (subset)."""
        module = {"name": "SearchModule", "pages": ["SearchPage"]}
        intents = {
            "SearchPage": [
                {"action": "fill", "label": "Search", "label_type": "form_item"},
                {"action": "fill", "label": "Filter", "label_type": "form_item"},
            ]
        }
        cases = generate_module_suite(module, intents, {}, [])
        # Search module → only P4 + P27 cases (< 15)
        assert len(cases) < 15, f"Non-CRUD module should produce <15 cases, got {len(cases)}"


# ── Two-stage selector tests ────────────────────────────────────────────────

class TestSelectScenariosWithLlmFallback:
    def test_unambiguous_stage1_returns_without_llm(self):
        """Unambiguous Stage 1 → no LLM called, returns Stage 1 result.

        Note: P-Fix-ExpandPatterns added fallback candidates for table pages
        (P3/P12/P14/P17). To keep this test focused on "unambiguous = no LLM",
        we use a minimal page with only a form input (no table) so fallback
        patterns don't trigger.
        """
        semantic_layer = {
            "page": "SimpleFormPage",
            "intents": [
                {"action": "fill", "label": "Username", "label_type": "form_label"},
            ],
            "snapshot": {},
            "rules": [],
        }
        # LLM callable that would fail the test if called
        def _should_not_be_called(sl, candidates):
            pytest.fail("LLM should NOT be called for unambiguous Stage 1")
        result = select_scenarios_with_llm_fallback(semantic_layer, None, _should_not_be_called)
        assert isinstance(result, list)
        assert len(result) > 0

    def test_ambiguous_stage1_with_llm_narrows_down(self):
        """Ambiguous Stage 1 + LLM provided → LLM narrows down candidates."""
        # Build a page with many signals to trigger ambiguity (>=5 candidates)
        semantic_layer = {
            "page": "ComplexPage",
            "intents": _typical_intents(),
            "snapshot": {
                "pages": [{"name": "ComplexPage", "elements": [{"type": "table"}]}]
            },
            "rules": [_make_rule(rtype="validation")],
        }
        candidates = preselect_patterns(semantic_layer)
        # If not ambiguous, skip the LLM test (depends on signal count)
        if len(candidates) < 5:
            pytest.skip("Stage 1 did not produce ambiguous candidates")

        def _mock_llm(sl, cands):
            # LLM picks only the first 2 candidates
            return cands[:2]

        result = select_scenarios_with_llm_fallback(semantic_layer, candidates, _mock_llm)
        assert len(result) <= 2, f"LLM should narrow to <=2, got {len(result)}"

    def test_ambiguous_stage1_without_llm_returns_stage1(self):
        """Ambiguous Stage 1 + no LLM → returns Stage 1 result as-is (fallback)."""
        semantic_layer = {
            "page": "ComplexPage",
            "intents": _typical_intents(),
            "snapshot": {"pages": [{"name": "P", "elements": [{"type": "table"}]}]},
            "rules": [_make_rule(rtype="validation")],
        }
        candidates = preselect_patterns(semantic_layer)
        if len(candidates) < 5:
            pytest.skip("Stage 1 did not produce ambiguous candidates")
        # No LLM callable
        result = select_scenarios_with_llm_fallback(semantic_layer, candidates, None)
        assert result == candidates, "Without LLM, should return Stage 1 as-is"

    def test_llm_exception_falls_back_to_stage1(self):
        """LLM raises exception → fall back to Stage 1 (non-blocking)."""
        semantic_layer = {
            "page": "ComplexPage",
            "intents": _typical_intents(),
            "snapshot": {"pages": [{"name": "P", "elements": [{"type": "table"}]}]},
            "rules": [_make_rule(rtype="validation")],
        }
        candidates = preselect_patterns(semantic_layer)
        if len(candidates) < 5:
            pytest.skip("Stage 1 did not produce ambiguous candidates")

        def _failing_llm(sl, cands):
            raise RuntimeError("LLM unavailable")

        result = select_scenarios_with_llm_fallback(semantic_layer, candidates, _failing_llm)
        assert result == candidates, "LLM failure should fall back to Stage 1"


# ── Registry completeness test ──────────────────────────────────────────────

class TestScenarioRegistry:
    def test_registry_has_all_23_patterns(self):
        """SCENARIO_REGISTRY must contain all registered patterns.

        Updated 2026-07-29: registry was expanded from 14 → 23 patterns to
        cover P11 (Tab Switch), P12 (Pagination), P13 (Export/Download),
        P14 (Bulk Action), P20 (Notification), P21 (Settings/Preferences),
        P22 (Refresh/Reload), P24 (Copy/Clone), P25 (Status Filter). P10,
        P18, P19, P26 are intentionally reserved/not implemented.

        Updated 2026-08-02 (Phase 4 Task 11): registry expanded from 23 → 26
        patterns to cover P50 (Cross-Object Create Parent+Child), P51
        (Cross-Object Delete Cascade), P52 (Cross-Object Navigate Parent to
        Child). These are routed via _route_cross_object based on ontology
        cross_object_flows (not auto-routed from element_registry).

        Updated 2026-08-04 (Phase 1 Task 5): registry expanded from 26 → 32
        patterns to cover 6 NEW spec §2.3 templates — P10 (Form Submit +
        Verify), P18 (Empty State), P19 (Error State), P26 (Navigation
        Breadcrumb), P28 (Modal CRUD), P29 (Bulk Select + Action). The
        spec's IDs P8/P9/P11/P12/P13/P14/P15 were already taken by existing
        scenarios (Chained Navigation / Table Interaction / Tab Switch /
        Pagination / Export Download / Bulk Action / Progressive
        Validation), so the new templates were given unused IDs to avoid
        breaking the existing routing + tests. Spec coverage map:
          - spec "P8 Modal CRUD"        → P28 (P8 was taken by Chained Nav)
          - spec "P9 Tab Switch"        → P11 (existing — already matches)
          - spec "P11 Bulk Select"      → P29 (P11 was taken by Tab Switch)
          - spec "P12 Sort + Verify"    → P17 (existing — Bidirectional Sort)
          - spec "P13 Empty State"      → P18 (P13 was taken by Export)
          - spec "P14 Error State"      → P19 (P14 was taken by Bulk Action)
          - spec "P15 Nav Breadcrumb"   → P26 (P15 was taken by Prog. Validation)

        Updated 2026-09-06 (Phase 4 extension): registry expanded from 32 → 35
        patterns to cover P53 (Cross-Object Create in A Verify in B), P54
        (Cross-Object Update in B Verify in A), P55 (Cross-Object Delete in B
        Verify Gone in A). These cross-page data-consistency journeys are
        routed via _route_cross_object based on ontology cross_object_flows
        (capability-gated when an element_registry is available).

        Updated 2026-09-11 (Phase P3): registry expanded from 35 → 39 patterns
        to cover P56 (Duplicate-Name Create), P57 (Required Field Empty
        Submit), P58 (Boundary Value Submit), P59 (Illegal Format Submit).
        Spec said "P30 series" but P30-P47 are TAKEN by the Phase 3D
        element-level scenarios — the free contiguous slots are P56-P59.
        Routed alongside P1/P15 on create-form pages (scenario_router);
        each template self-skips via the resolvability gate when the page
        has no detectable error-feedback affordance.

        Updated 2026-09-11 (Phase P4): registry expanded from 39 → 40
        patterns to cover P70 (Full Lifecycle Journey: create → cross-page
        verify → update → cross-page re-verify → delete → cross-page verify
        gone). Routed via _route_cross_object behind the two-tier write gate
        (Tier1 default_writable/probed_writable, Tier2 dualized); the wall
        twin "P70-Wall" is generator-derived (case_generator_v2) and lives
        only in SCENARIO_NAMES, not in SCENARIO_REGISTRY.
        """
        expected = {
            "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9",
            "P10",  # Phase 1 Task 5: NEW (Form Submit + Verify)
            "P11", "P12", "P13", "P14",
            "P15", "P16", "P17",
            "P18", "P19",  # Phase 1 Task 5: NEW (Empty State, Error State)
            "P20", "P21", "P22", "P23", "P24", "P25",
            "P26",  # Phase 1 Task 5: NEW (Navigation Breadcrumb)
            "P27",
            "P28", "P29",  # Phase 1 Task 5: NEW (Modal CRUD, Bulk Select + Action)
            # Phase 4: Cross-object scenarios (span two entities)
            "P50", "P51", "P52",
            # Phase 4 extension: Cross-page journey scenarios (data consistency)
            "P53", "P54", "P55",
            # Phase P3: Fault-injection write scenarios (spec Phase P3)
            "P56", "P57", "P58", "P59",
            # Phase 5: Composite scenarios (capability chains, P60-P62)
            "P60", "P61", "P62",
            # Phase P4: Full-lifecycle journey (create/update/delete +
            # cross-page verification, wall-aware)
            "P70",
            # Permission-era additions (commit 47db71b): guard-screen assert
            # and its follow-up scenario — missed by this exact-set guard.
            "P71-Guard", "P72",
        }
        assert set(SCENARIO_REGISTRY.keys()) == expected, (
            f"Registry must have exactly {expected}, got {set(SCENARIO_REGISTRY.keys())}"
        )

    def test_names_match_registry(self):
        """SCENARIO_NAMES must have an entry for every registered pattern.

        Phase 3D: SCENARIO_NAMES is now a SUPERSET of SCENARIO_REGISTRY.
        It includes both page-level scenarios (P1-P27, in SCENARIO_REGISTRY)
        and element-level scenarios (P30-P47, dispatched via element_case_builder.py
        — NOT in SCENARIO_REGISTRY). This test verifies:
          1. Every SCENARIO_REGISTRY key has a name in SCENARIO_NAMES
          2. SCENARIO_NAMES has additional P30-P47 entries (element-level)
        """
        # Every registered page-level scenario must have a name
        registry_keys = set(SCENARIO_REGISTRY.keys())
        names_keys = set(SCENARIO_NAMES.keys())
        assert registry_keys.issubset(names_keys), (
            f"SCENARIO_REGISTRY keys not in SCENARIO_NAMES: "
            f"{registry_keys - names_keys}"
        )
        # Element-level scenarios P30-P47 must be in SCENARIO_NAMES but NOT
        # in SCENARIO_REGISTRY (they're dispatched via element_case_builder.py)
        element_level = {f"P{n}" for n in range(30, 48)}
        assert element_level.issubset(names_keys), (
            f"Element-level scenarios missing from SCENARIO_NAMES: "
            f"{element_level - names_keys}"
        )
        assert element_level.isdisjoint(registry_keys), (
            f"Element-level scenarios should NOT be in SCENARIO_REGISTRY: "
            f"{element_level & registry_keys}"
        )

class TestP2FrozenTimestampVerify:
    """P-Fix-FrozenTimestampVerify (2026-09-18).

    Fill values carrying a runtime {timestamp} token made the persisted
    verify EXPECTED freeze to ONE concrete value at standardize time
    (batch_standardizer._resolve_case_timestamps) while the executor
    resolved the token at USE time — a 7-24s skew that can never match
    (9 TaskBoard P2 failures, batch 9/17: expected updated_1789685311 vs
    actual updated_1789685323). Token-filled P2 flows now verify the
    'updated_' marker PREFIX (no timestamp frozen anywhere); concrete
    fill values (census options, typed values) keep the exact equals.
    """

    def _steps(self) -> list:
        return scenario_p2_update_entity("UserList", _typical_intents(), [])

    def test_token_fill_verify_uses_prefix_assert(self):
        steps = self._steps()
        fill = next(s for s in steps if s["action"].startswith("Fill "))
        assert "{timestamp}" in fill["action"], (
            f"precondition: fill value must carry the token, got: {fill['action']!r}"
        )
        verify = next(s for s in steps if s["action"].startswith("Verify the row"))
        assert "starts with 'updated_'" in verify["action"], verify["action"]
        assert "{timestamp}" not in verify["action"], (
            "verify action must not freeze a timestamp token"
        )

    def test_refresh_verify_uses_prefix_assert(self):
        steps = self._steps()
        persist = next(
            s for s in steps if "after refreshing the page" in s["action"])
        assert "still starts with 'updated_'" in persist["action"], persist["action"]
        assert "{timestamp}" not in persist["action"]

    def test_prefix_verify_hint_routes_to_table_cell(self):
        hint = _derive_intent_hint_from_action(
            "Verify the row's 'Task' field starts with 'updated_'")
        assert hint["action"] == "verify"
        assert hint["target"]["type"] == "table_cell"
        assert hint["target"]["label"] == "Task"
        assert hint["value"] == "updated_"

    def test_prefix_refresh_verify_hint_routes_to_table_cell(self):
        hint = _derive_intent_hint_from_action(
            "Verify after refreshing the page that the row's 'Task' "
            "still starts with 'updated_'")
        assert hint["target"]["type"] == "table_cell"
        assert hint["target"]["label"] == "Task"
        assert hint["value"] == "updated_"

    def test_equals_verify_hint_still_parsed(self):
        """Regression guard: concrete-value verify keeps the equals parse."""
        hint = _derive_intent_hint_from_action(
            "Verify the row's 'Status' field equals 'High'")
        assert hint["target"]["type"] == "table_cell"
        assert hint["value"] == "High"
