"""S5f unit tests — F1/F3/F5a/F6 fixes from the 2026-09-04 precheck S5e triage.

Spec: MCPPlaywright-Harness-Button-Chain-And-Drift-Spec S5f.

F1: precheck verify steps route through the universal VerifyEngine
    (``_build_verify_step_code`` + ``_track_step_variable`` in
    runtime_executability_precheck) so precheck verdicts match runtime
    dispatch_verify behavior.
F3: ``element_type_override`` in ``apply_element_overrides`` — misclassified
    search boxes (source probe recorded form_field) become search_input so
    P10/P19 form-fill cases never target them.
F5a: typed fill values — ``get_form_field_input_types`` +
    ``_typed_fill_value`` generate number/date-appropriate fill values
    instead of the generic 'AutoTest-{timestamp}' text.
F6: ``disabled_submit_pages`` — pages whose submit DISABLES on empty
    required fields (no toast, no field errors) get the P19
    disabled-verify tail instead of the error-message tail.

Tests use the REAL dealforce override data (data/dealforce.json — the
project that motivated every fix) so the fixtures double as regression
guards on the data shape itself.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List

import pytest

from semantic_harness._00_config.live_ui_overrides import (
    apply_element_overrides,
    get_disabled_submit_pages,
    get_form_field_input_types,
    recompute_element_id,
)
from semantic_harness._80_precheck.runtime_executability_precheck import (
    _build_verify_step_code,
    _track_step_variable,
)

_PROJECT = "dealforce"


def _patch_current_project(monkeypatch, project: str = _PROJECT) -> None:
    """Point scenario_templates' get_current_project at the test project."""
    import semantic_harness._00_config.nav_menu_config as nmc

    monkeypatch.setattr(nmc, "get_current_project", lambda: project)


# ── F1: precheck verify steps route through VerifyEngine ────────────────────


class TestF1VerifyEngineRouting:
    """_build_verify_step_code builds verify code via the VerifyEngine."""

    def test_toast_assertion_builds_engine_code(self):
        """A toast verify intent produces VerifyEngine executor code (the
        ``_assert_type`` runtime marker), not the page-executor block."""
        ih = {
            "action": "verify",
            "assertion": {
                "type": "toast",
                "operator": "contains",
                "expected": "created successfully",
            },
            "target": {
                "type": "toast",
                "semantic_locator": {
                    "label": "toast notification",
                    "context": "page",
                },
            },
        }
        code = _build_verify_step_code(ih, {"expected": "toast appears"}, _PROJECT)
        assert code is not None, "supported toast assertion must build"
        assert "_assert_type" in code, "code must come from the VerifyEngine executor"
        assert len(code) > 1000, "engine code is a full Playwright script"

    def test_disabled_assertion_builds_engine_code(self):
        """The P19 disabled-verify tail (F6) must be buildable by the
        VerifyEngine — this is the F1×F6 integration path."""
        ih = {
            "action": "verify",
            "assertion": {"type": "disabled"},
            "target": {
                "type": "button",
                "semantic_locator": {
                    "label": "Create Deal & Proceed to Scoring",
                    "context": "form",
                },
            },
        }
        code = _build_verify_step_code(
            ih, {"expected": "button is disabled"}, _PROJECT,
        )
        assert code is not None
        assert "_assert_type" in code

    def test_context_defaulting_for_error_message_target(self, monkeypatch):
        """Verify steps with error-message-like targets and NO context get
        context=form — mirroring runtime nl_tools_registry defaulting. A
        field_error assertion without context must still build."""
        ih = {
            "action": "verify",
            "assertion": {"type": "field_error"},
            "target": {
                "type": "error_message",
                "semantic_locator": {"label": "Opportunity Name"},
            },
        }
        captured: Dict[str, Any] = {}

        import src.mcp_server.verify_engine.verify_dispatch as vd

        def _capture(intent_str: str, expectation: str = "", **kwargs):
            captured["intent"] = __import__("json").loads(intent_str)
            return "print('stub')"

        monkeypatch.setattr(vd, "build_verify_sample_code", _capture)
        code = _build_verify_step_code(
            ih, {"expected": "error shows"}, _PROJECT,
        )
        assert code is not None
        sem = captured["intent"]["target"]["semantic_locator"]
        assert sem.get("context") == "form", (
            "error-message targets must default context=form (runtime mirror)"
        )

    def test_build_failure_falls_back_to_none(self, monkeypatch):
        """Any VerifyEngine build error → None (caller falls back to the
        page-executor verify block — never a precheck crash)."""
        import src.mcp_server.verify_engine.verify_dispatch as vd

        def _boom(*args, **kwargs):
            raise RuntimeError("engine down")

        monkeypatch.setattr(vd, "build_verify_sample_code", _boom)
        ih = {
            "action": "verify",
            "assertion": {"type": "toast"},
            "target": {
                "type": "toast",
                "semantic_locator": {"label": "t", "context": "page"},
            },
        }
        assert _build_verify_step_code(ih, {}, _PROJECT) is None


class TestF1TrackStepVariable:
    """_track_step_variable mirrors the runtime StepVariables capture."""

    def _fill_step(self, label: str, value: Any, action: str = "fill") -> Dict[str, Any]:
        return {
            "step_no": 2,
            "action": action,
            "intent_hint": {
                "action": action,
                "target": {
                    "type": "input",
                    "value": value,
                    "semantic_locator": {"label": label, "context": "form"},
                },
            },
        }

    def test_fill_step_records_label_value(self):
        sv: Dict[str, Any] = {}
        _track_step_variable(self._fill_step("Opportunity Name *", "Acme Corp"), sv)
        assert sv == {"opportunity_name_*": "Acme Corp"}, (
            "key = label lowercased, spaces→underscores (runtime mirror)"
        )

    def test_select_step_also_recorded(self):
        sv: Dict[str, Any] = {}
        _track_step_variable(
            self._fill_step("Client", "Acme", action="select"), sv,
        )
        assert sv == {"client": "Acme"}

    def test_click_step_ignored(self):
        sv: Dict[str, Any] = {}
        _track_step_variable(self._fill_step("Client", "Acme", action="click"), sv)
        assert sv == {}

    def test_empty_value_ignored(self):
        sv: Dict[str, Any] = {}
        _track_step_variable(self._fill_step("Client", "  "), sv)
        _track_step_variable(self._fill_step("Client", ""), sv)
        assert sv == {}

    def test_missing_label_ignored(self):
        sv: Dict[str, Any] = {}
        _track_step_variable(self._fill_step("", "v"), sv)
        assert sv == {}

    def test_degenerate_expected_resolution_end_to_end(self):
        """The captured StepVariables must be consumable by the VerifyEngine's
        degenerate-expected resolver (runtime contract)."""
        sv: Dict[str, Any] = {}
        _track_step_variable(self._fill_step("Search action", "month 13"), sv)
        from src.mcp_server.verify_engine.verify_dispatch import (
            _resolve_label_degenerate_expected,
        )

        normalized = {
            "assertion": {"type": "value", "expected": "Search action"},
            "target": {
                "semantic_locator": {"label": "Search action", "context": "form"},
            },
        }
        _resolve_label_degenerate_expected(normalized, sv)
        assert normalized["assertion"]["expected"] == "month 13"


# ── F3: element_type_override ────────────────────────────────────────────────


def _registry_entry(
    page: str, label: str, element_type: str, container: str = "",
) -> Dict[str, Any]:
    container = container or page
    return {
        "element_id": recompute_element_id(page, label, element_type, container),
        "page": page,
        "element_type": element_type,
        "label": label,
        "container": container,
        "dom_source": "static_probe",
    }


class TestF3ElementTypeOverride:
    """Misclassified search boxes are reclassified to search_input."""

    LABEL = "Filter by Opp ID, Opp Name, Deal ID, Deal Name"
    PAGE = "PipelinePage"

    def test_search_box_reclassified(self):
        """A PipelinePage search box recorded as form_field becomes
        search_input with a recomputed element_id (census keys match).

        apply_element_overrides also appends element_add entries for OTHER
        pages (dealforce data) — locate the target by (page, label)."""
        entry = _registry_entry(self.PAGE, self.LABEL, "form_field")
        out = apply_element_overrides([entry], _PROJECT)
        target = [e for e in out if e["page"] == self.PAGE and e["label"] == self.LABEL]
        assert len(target) == 1
        assert target[0]["element_type"] == "search_input"
        assert target[0]["element_id"] == recompute_element_id(
            self.PAGE, self.LABEL, "search_input", self.PAGE,
        )

    def test_idempotent(self):
        """Applying twice yields the same registry (no oscillation).

        The ADD stage must not duplicate entries already present from the
        first pass (idempotency contract for pipeline reruns)."""
        entry = _registry_entry(self.PAGE, self.LABEL, "form_field")
        once = apply_element_overrides([entry], _PROJECT)
        twice = apply_element_overrides(once, _PROJECT)
        keys_once = [(e["page"], e["label"], e["element_type"]) for e in once]
        keys_twice = [(e["page"], e["label"], e["element_type"]) for e in twice]
        assert keys_twice == keys_once
        assert len(twice) == len(once), "second pass must not add duplicates"

    def test_input_not_mutated(self):
        """The caller's entries are never mutated (pipeline stage locals)."""
        entry = _registry_entry(self.PAGE, self.LABEL, "form_field")
        original = copy.deepcopy(entry)
        apply_element_overrides([entry], _PROJECT)
        assert entry == original, "input entries must not be mutated"

    def test_unrelated_entry_unchanged(self):
        """Entries not in the override map keep their element_type."""
        other = _registry_entry(self.PAGE, "＋ New Deal", "button")
        out = apply_element_overrides([copy.deepcopy(other)], _PROJECT)
        by_label = {e["label"]: e for e in out}
        assert by_label["＋ New Deal"]["element_type"] == "button"

    def test_override_data_shape(self):
        """Regression guard on the real dealforce data: every overridden
        label on every page must match an element_add spec type when both
        declare the same (page, label)."""
        from semantic_harness._00_config.live_ui_overrides import load_overrides

        ov = load_overrides(_PROJECT)
        type_map = ov.get("element_type_override") or {}
        add_map = {
            (s.get("page"), s.get("label")): s.get("element_type")
            for s in ov.get("element_add") or []
            if isinstance(s, dict)
        }
        for page, fields in type_map.items():
            for label, new_type in fields.items():
                add_type = add_map.get((page, label))
                if add_type is not None:
                    assert add_type == new_type, (
                        f"element_add/element_type_override conflict on "
                        f"({page}, {label}): {add_type} vs {new_type} — "
                        f"idempotency would oscillate"
                    )


# ── F5a: typed fill values ──────────────────────────────────────────────────


class TestF5aTypedFillValues:
    """_typed_fill_value generates input-type-appropriate fill values."""

    @pytest.fixture(autouse=True)
    def _project(self, monkeypatch):
        _patch_current_project(monkeypatch)

    def _typed(self, page: str, label: str):
        from semantic_harness._50_scenarios.scenario_templates import (
            _typed_fill_value,
        )

        return _typed_fill_value(page, label)

    def test_number_field(self):
        assert self._typed("NewDealPage", "Estimated Headcount *") == "42"

    def test_number_field_without_marker(self):
        assert self._typed("NewDealPage", "Estimated ACV ($)") == "42"

    def test_date_field(self):
        assert self._typed("NewDealPage", "RFP Deadline *") == "2026/12/31"

    def test_text_field_gets_default(self):
        assert self._typed("NewDealPage", "Opportunity Name *") == "AutoTest-{timestamp}"

    def test_unknown_page_gets_default(self):
        assert self._typed("ReferencePage", "Estimated Headcount") == "AutoTest-{timestamp}"

    def test_custom_default_preserved(self):
        from semantic_harness._50_scenarios.scenario_templates import (
            _typed_fill_value,
        )

        assert _typed_fill_value(
            "NewDealPage", "Estimated Headcount *", default="X-{ts}",
        ) == "42"

    def test_accessor_shape(self):
        """get_form_field_input_types returns the live-probed map keyed by
        BASE label (required-marker '*' stripped)."""
        types = get_form_field_input_types(_PROJECT)
        assert types.get("NewDealPage", {}).get("Estimated Headcount") == "number"
        assert types.get("NewDealPage", {}).get("RFP Deadline") == "date"

    def test_accessor_empty_for_unknown_project(self):
        assert get_form_field_input_types("no_such_project") == {}

    def test_p1_steps_use_typed_values(self, monkeypatch):
        """P1 create-entity steps fill '42' for number fields (end-to-end
        wiring, not just the helper)."""
        import semantic_harness._00_config.nav_menu_config as nmc
        import semantic_harness._00_config.live_ui_overrides as luo
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p1_create_entity,
        )

        monkeypatch.setattr(nmc, "ROUTE_TO_MENU", {"NewDealPage": "New Deal"})
        monkeypatch.setattr(
            luo, "get_form_field_input_types",
            lambda project: {"NewDealPage": {"Estimated Headcount": "number"}},
        )
        params = {
            "add_button": "＋ New Deal",
            "form_fields": ["Opportunity Name *", "Estimated Headcount *"],
            "submit_button": "Create Deal & Proceed to Scoring",
        }
        steps = scenario_p1_create_entity("NewDealPage", [], params=params)
        fill_actions = [s["action"] for s in steps if s["action"].startswith("Fill")]
        assert any("'42'" in a for a in fill_actions), (
            f"P1 must fill the typed number value; got: {fill_actions}"
        )
        assert not any("AutoTest-{timestamp}' into" in a and "Headcount" in a
                       for a in fill_actions), (
            "P1 must NOT fill the generic text value into number fields"
        )


# ── F6: disabled_submit_pages ────────────────────────────────────────────────


class TestF6DisabledSubmitPages:
    """disabled_submit_pages swaps the P19 error tail for disabled-verify."""

    def test_config_accessor(self):
        assert "NewDealPage" in get_disabled_submit_pages(_PROJECT)

    def test_accessor_empty_for_unknown_project(self):
        assert get_disabled_submit_pages("no_such_project") == []

    def _run_p19(self, monkeypatch, page: str, disabled_pages: List[str]):
        import semantic_harness._00_config.nav_menu_config as nmc
        import semantic_harness._00_config.live_ui_overrides as luo
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p19_error_state,
        )

        _patch_current_project(monkeypatch)
        monkeypatch.setattr(nmc, "ROUTE_TO_MENU", {"NewDealPage": "New Deal"})
        monkeypatch.setattr(luo, "get_inline_create_form_pages", lambda p: [])
        monkeypatch.setattr(
            luo, "get_disabled_submit_pages", lambda p: disabled_pages,
        )
        params = {
            "form_fields": ["Opportunity Name *"],
            "test_point_labels": ["Opportunity Name *"],
            "submit_button": "Create Deal & Proceed to Scoring",
        }
        return scenario_p19_error_state(page, [], params=params)

    def test_disabled_submit_page_gets_disabled_tail(self, monkeypatch):
        """NewDealPage (disabled submit, NO toast/field errors on empty
        submit) must verify the disabled state — never click the submit."""
        steps = self._run_p19(monkeypatch, "NewDealPage", ["NewDealPage"])
        actions = [s["action"] for s in steps]
        assert any("button is disabled" in a for a in actions), (
            "disabled-submit P19 must verify the disabled submit"
        )
        assert not any(
            a.startswith("Click 'Create Deal & Proceed to Scoring'") for a in actions
        ), "must NOT click the disabled submit"
        assert not any("validation error message" in a for a in actions), (
            "no error message ever renders on this page"
        )
        assert len(steps) >= 5, "adapted P19 must keep the >=5-step minimum"

    def test_menu_label_page_maps_to_component_name(self, monkeypatch):
        """``page`` arrives as the nav menu LABEL from case_generator_v2 —
        the template maps it back via ROUTE_TO_MENU inverse before the
        membership test."""
        steps = self._run_p19(monkeypatch, "New Deal", ["NewDealPage"])
        actions = [s["action"] for s in steps]
        assert any("button is disabled" in a for a in actions)

    def test_non_disabled_page_keeps_generic_tail(self, monkeypatch):
        """Pages WITHOUT the override keep the generic tail (click submit →
        verify error message)."""
        steps = self._run_p19(monkeypatch, "NewDealPage", [])
        actions = [s["action"] for s in steps]
        assert any(
            a.startswith("Click 'Create Deal & Proceed to Scoring'") for a in actions
        ), "non-disabled P19 keeps the submit click"
        assert any("validation error message" in a for a in actions)

    def test_disabled_verify_builds_via_verify_engine(self):
        """The F6 disabled-verify tail step must be executable by the
        VerifyEngine in precheck (F1×F6 wiring)."""
        ih = {
            "action": "verify",
            "assertion": {"type": "disabled"},
            "target": {
                "type": "button",
                "semantic_locator": {
                    "label": "Create Deal & Proceed to Scoring",
                    "context": "form",
                },
            },
        }
        code = _build_verify_step_code(
            ih,
            {"expected": "The 'Create Deal & Proceed to Scoring' button is disabled"},
            _PROJECT,
        )
        assert code is not None and "_assert_type" in code
