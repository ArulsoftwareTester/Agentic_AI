"""Unit tests for the 4 generator fixes from batch b5a1efdf triage (2026-09-19).

The 60-failure triage attributed 26 failures to the generation stage in 4
classes. These tests pin each fix:

- A1 (×14): TaskBoardPage missing from ``disabled_submit_pages`` → P19
  emitted a doomed "Click 'Save Task'" step (button DISABLED while the
  required field is intentionally empty). Fix: config += TaskBoardPage →
  P19 now emits the disabled-submit tail.
- A2 (×5): element-level field-behavior cases clicked the submit on
  disabled-submit pages with only ONE field filled → guaranteed L1
  zero-side-effect failure. Fix: submit-dependent actions reshaped
  (verify-disabled / verify-contains) for those pages.
- A3 (×2): P19 "Fill ''" on a date-type field (readonly picker input) is
  refused at runtime. Fix: P19 self-skips date-type fields.
- D (×5): P71-Guard step 3 said "shows no interactive form inputs" — the
  verify engine's ``_is_negative`` does not recognize "no <noun>", so the
  assert ran as a POSITIVE visibility check and failed on a correct guard
  screen. Fix: wording rewritten to "does not display" (recognized).
- Residual-9 ① (2026-09-19): select-type form fields (intent_hint
  field_type="select") emitted the fill-family wording — a combobox never
  commits an option on "Fill", so the contains-verify read actual=""
  (4 NewDealPage select cases failed Step3 Value mismatch). Fix: fill
  emits "Select 'X' from the 'Y' dropdown" (hint action=select,
  target.type=dropdown); boundary maxlength/specialchar are skipped;
  boundary_empty keeps only the disabled-submit verify.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._00_config import nav_menu_config as nmc
from semantic_harness._50_scenarios.scenario_templates import (
    scenario_p19_error_state,
    scenario_p71_guard_screen,
)
from semantic_harness._60_generator.element_case_builder import (
    _build_form_field_steps,
)


# ── Global-state isolation ───────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _dealforce_project():
    """Configure the dealforce project and restore nav globals after.

    The fixes read per-project live_ui_overrides (disabled_submit_pages,
    form_field_input_types) and ROUTE_TO_MENU via get_current_project().
    configure_for_project MUTATES module-level dicts — snapshot & restore
    (same guard as test_narrative_journey_builder.py).
    """
    snap = {
        "route_to_menu": dict(nmc.ROUTE_TO_MENU),
        "actual_menus": set(nmc.ACTUAL_MENUS),
        "menu_to_route": dict(nmc.MENU_TO_ROUTE),
        "route_to_url": dict(getattr(nmc, "ROUTE_TO_URL", {}) or {}),
        "start_url": nmc.DEFAULT_START_URL,
        "current_project": getattr(nmc, "CURRENT_PROJECT", None),
    }
    nmc.configure_for_project("dealforce")
    yield
    nmc.ROUTE_TO_MENU.clear()
    nmc.ROUTE_TO_MENU.update(snap["route_to_menu"])
    nmc.ACTUAL_MENUS.clear()
    nmc.ACTUAL_MENUS.update(snap["actual_menus"])
    nmc.MENU_TO_ROUTE.clear()
    nmc.MENU_TO_ROUTE.update(snap["menu_to_route"])
    if hasattr(nmc, "ROUTE_TO_URL"):
        nmc.ROUTE_TO_URL.clear()
        nmc.ROUTE_TO_URL.update(snap["route_to_url"])
    nmc.DEFAULT_START_URL = snap["start_url"]
    nmc.CURRENT_PROJECT = snap["current_project"]


# ── A1: P19 disabled-submit tail for TaskBoardPage ──────────────────────────

class TestP19DisabledSubmitTail:
    def test_taskboard_p19_never_clicks_disabled_save(self):
        steps = scenario_p19_error_state(
            page="✅TaskBoard",
            intents=[],
            params={
                "form_fields": ["Task title"],
                "test_point_labels": ["Task title"],
                "submit_button": "Save Task",
                "add_button": "Edit",
            },
        )
        assert steps, "P19 must not self-skip TaskBoard (it has a fill field + submit)"
        actions = [s.get("action", "") for s in steps]
        assert not any("Click 'Save Task'" in a for a in actions), (
            "P19 must not emit 'Click Save Task' on a disabled-submit page — "
            f"got actions: {actions}"
        )
        assert any("Verify 'Save Task' button is disabled" in a for a in actions), (
            f"disabled-submit tail expected, got actions: {actions}"
        )

    def test_taskboard_in_disabled_submit_pages_config(self):
        from semantic_harness._00_config.live_ui_overrides import (
            get_disabled_submit_pages,
        )
        assert "TaskBoardPage" in get_disabled_submit_pages("dealforce")


# ── A2: field-behavior shapes on disabled-submit pages ──────────────────────

_NEwDEAL_OP = {
    "page": "NewDealPage",
    "label": "Client Tier *",
    "submit_button_label": "Create Deal & Proceed to Scoring",
}


class TestFieldBehaviorDisabledSubmit:
    def test_verify_required_verifies_disabled_not_click(self):
        steps = _build_form_field_steps(
            dict(_NEwDEAL_OP), "verify_required", "P33", "Field Verify Required",
        )
        actions = [s.get("action", "") for s in steps]
        assert not any("Click 'Create Deal" in a for a in actions), (
            f"must not click the disabled submit, got: {actions}"
        )
        assert any("button is disabled" in a for a in actions)

    def test_boundary_empty_verifies_disabled_not_click(self):
        steps = _build_form_field_steps(
            dict(_NEwDEAL_OP), "boundary_empty", "P30", "Field Boundary Empty",
        )
        actions = [s.get("action", "") for s in steps]
        assert any(a.startswith("Fill ''") for a in actions), actions
        assert not any("Click 'Create Deal" in a for a in actions)
        assert any("button is disabled" in a for a in actions)

    def test_boundary_specialchar_verifies_value_not_click(self):
        steps = _build_form_field_steps(
            dict(_NEwDEAL_OP), "boundary_specialchar", "P32",
            "Field Boundary SpecialChar",
        )
        actions = [s.get("action", "") for s in steps]
        assert not any("Click 'Create Deal" in a for a in actions)
        assert any("field contains the value" in a for a in actions), actions

    def test_non_disabled_page_keeps_legacy_click_shape(self):
        op = {
            "page": "HistoricalPage",
            "label": "Account, project or client…",
            "submit_button_label": "Search",
        }
        steps = _build_form_field_steps(op, "verify_required", "P33", "Field Verify Required")
        actions = [s.get("action", "") for s in steps]
        assert any("Click 'Search' button" in a for a in actions), (
            f"pages without disabled submits keep the click shape, got: {actions}"
        )


# ── A3: P19 self-skips date-type (readonly picker) fields ───────────────────

class TestP19SkipsDateFields:
    def test_rfp_deadline_self_skips(self):
        steps = scenario_p19_error_state(
            page="New Deal",
            intents=[],
            params={
                "form_fields": ["RFP Deadline *"],
                "test_point_labels": ["RFP Deadline *"],
                "submit_button": "Create Deal & Proceed to Scoring",
                "add_button": "",
            },
        )
        assert steps == [], (
            "P19 must self-skip date-type fields (readonly picker cannot "
            f"receive an empty fill), got steps: {[s.get('action') for s in steps]}"
        )

    def test_text_field_on_same_page_still_generates(self):
        steps = scenario_p19_error_state(
            page="New Deal",
            intents=[],
            params={
                "form_fields": ["Opportunity Name *"],
                "test_point_labels": ["Opportunity Name *"],
                "submit_button": "Create Deal & Proceed to Scoring",
                "add_button": "",
            },
        )
        assert steps, "non-date fields on the same page must still generate P19 cases"


# ── A3 follow-up: date readonly skip on the two remaining generation paths ──

class TestFallbackP19SkipsDateFields:
    """case_generator_v2._build_fallback_steps P19 branch must refuse date fields."""

    def test_fallback_p19_rfp_deadline_returns_empty(self):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        steps = _build_fallback_steps(
            "P19", "New Deal", "RFP Deadline *", [],
        )
        assert steps == [], (
            "P19 fallback must skip date-type fields (readonly picker cannot "
            f"receive '!@#invalid'), got steps: {[s.get('action') for s in steps]}"
        )

    def test_fallback_p19_route_name_also_skips(self):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        route = nmc.MENU_TO_ROUTE.get("New Deal", "NewDealPage")
        steps = _build_fallback_steps(
            "P19", route, "RFP Deadline *", [],
        )
        assert steps == [], f"route-name page resolution must also skip, got: {steps}"

    def test_fallback_p19_text_field_still_generates(self):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        steps = _build_fallback_steps(
            "P19", "New Deal", "Opportunity Name *", [],
        )
        assert steps, "non-date fields keep the P19 fallback"
        assert any("!@#invalid" in s.get("action", "") for s in steps), steps


class TestFieldBehaviorSkipsDateFields:
    """_build_form_field_steps must return [] for every action on a date field."""

    def test_all_actions_skip_for_date_field(self):
        op = {
            "page": "NewDealPage",
            "label": "RFP Deadline *",
            "submit_button_label": "Create Deal & Proceed to Scoring",
        }
        for action in ("fill", "verify_value", "verify_required",
                       "boundary_empty", "boundary_maxlength", "boundary_specialchar"):
            steps = _build_form_field_steps(dict(op), action, "P1", "Field Behavior")
            assert steps == [], (
                f"date field action={action!r} must be skipped (readonly picker), "
                f"got steps: {[s.get('action') for s in steps]}"
            )

    def test_text_field_on_same_page_unaffected(self):
        op = {
            "page": "NewDealPage",
            "label": "Opportunity Name *",
            "submit_button_label": "Create Deal & Proceed to Scoring",
        }
        steps = _build_form_field_steps(dict(op), "fill", "P1", "Field Behavior")
        assert steps, "non-date fields keep the fill shape"
        assert any("Fill '" in s.get("action", "") for s in steps), steps


# ── Residual-9 ①: select-type fields emit dropdown wording ──────────────────

_SELECT_OP = {
    "page": "NewDealPage",
    "label": "Client Tier *",
    "submit_button_label": "Create Deal & Proceed to Scoring",
    "intent_hint": {"field_type": "select"},
}


class TestSelectFieldDropdownWording:
    def test_fill_uses_select_wording_and_select_hint(self):
        steps = _build_form_field_steps(
            dict(_SELECT_OP), "fill", "P1", "Field Behavior",
        )
        actions = [s.get("action", "") for s in steps]
        select_steps = [s for s in steps if s.get("action", "").startswith("Select '")]
        assert select_steps, f"select wording expected, got actions: {actions}"
        assert all(a.endswith(" from the 'Client Tier *' dropdown")
                   for a in (s["action"] for s in select_steps)), actions
        assert not any("into the input field" in a for a in actions), actions
        hint = select_steps[0]["intent_hint"]
        assert hint["action"] == "select", hint
        assert hint["target"]["type"] == "dropdown", hint
        assert hint["value"], f"select hint must carry the census fill value: {hint}"
        # action text and hint value must agree
        assert select_steps[0]["action"] == (
            f"Select '{hint['value']}' from the 'Client Tier *' dropdown"
        )

    def test_fill_keeps_contains_verify_step(self):
        steps = _build_form_field_steps(
            dict(_SELECT_OP), "fill", "P1", "Field Behavior",
        )
        value = next(
            s for s in steps if s.get("action", "").startswith("Select '")
        )["intent_hint"]["value"]
        actions = [s.get("action", "") for s in steps]
        assert (
            f"Verify the 'Client Tier *' field contains the value '{value}'"
        ) in actions, actions

    def test_text_field_fill_unchanged(self):
        op = {
            "page": "NewDealPage",
            "label": "Opportunity Name *",
            "submit_button_label": "Create Deal & Proceed to Scoring",
            "intent_hint": {"field_type": "text"},
        }
        steps = _build_form_field_steps(dict(op), "fill", "P1", "Field Behavior")
        actions = [s.get("action", "") for s in steps]
        assert any("Fill '" in a and "into the input field" in a for a in actions), (
            f"text fields keep the fill wording, got: {actions}"
        )

    def test_boundary_maxlength_specialchar_skipped_for_select(self):
        for action in ("boundary_maxlength", "boundary_specialchar"):
            steps = _build_form_field_steps(
                dict(_SELECT_OP), action, "P1", "Field Behavior",
            )
            assert steps == [], (
                f"select field {action} must be skipped (combobox has no text "
                f"input to overflow), got: {[s.get('action') for s in steps]}"
            )

    def test_boundary_empty_select_keeps_only_disabled_verify(self):
        steps = _build_form_field_steps(
            dict(_SELECT_OP), "boundary_empty", "P1", "Field Behavior",
        )
        actions = [s.get("action", "") for s in steps]
        assert not any(a.startswith("Fill") for a in actions), (
            f"select boundary_empty must not emit a Fill step, got: {actions}"
        )
        assert any("button is disabled" in a for a in actions), actions


class TestP71GuardNegationSafe:
    def test_step3_uses_does_not_display(self):
        steps = scenario_p71_guard_screen(
            page="🛡️ Roles & Permissions",
            intents=[],
            params={"guard_title": "No access to Roles"},
        )
        assert len(steps) == 3
        step3_action = steps[2].get("action", "")
        assert "does not display" in step3_action, step3_action
        assert "shows no" not in step3_action, (
            "'shows no <noun>' is NOT recognized by verify_intent._is_negative — "
            "the assert would run as a positive visibility check"
        )

    def test_step3_expected_result_also_negation_safe(self):
        steps = scenario_p71_guard_screen(
            page="⚙️Configuration", intents=[], params={"guard_title": "No access to Configuration"},
        )
        step3_expected = steps[2].get("expected", "")
        assert "not rendered" in step3_expected, step3_expected
