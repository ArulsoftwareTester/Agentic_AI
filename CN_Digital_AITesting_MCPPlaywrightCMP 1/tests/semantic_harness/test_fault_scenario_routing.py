"""P56-P59 fault-injection routing tests.

Regression guard for the missing ``_extract_params`` branch: the router
enqueues fault scenarios alongside P1/P15 on every form+submit page
(scenario_router._auto_route), but before this branch existed
``_extract_params("P56".."P59")`` fell through to the unknown-scenario
``return {}`` — so NO fault assignment was ever emitted and the four
templates were unreachable in production generation (unit tests only ever
passed hand-built params).

P59-Landing-Rotate (2026-09-11): P56-P58 stay table-gated; P59 rotates onto
typed-form pages — it needs a CENSUS-BACKED typed fault target
(form_field_input_types, number/date) instead of a table surface, and
direct-form pages (only button classifies as add, e.g. NewDealPage
'Create Deal & Proceed to Scoring') fall back to opener==submit. An
email-label affordance (TeamsView 'Member email') is NOT routing evidence.
"""
from __future__ import annotations

import pytest

from semantic_harness._50_scenarios.scenario_router import (
    _auto_route,
    _extract_params,
    drain_fault_skip_records,
    record_fault_skip,
    route_fault_injection_scenarios,
)

_FAULT_SIDS = ("P56", "P57", "P58", "P59")


@pytest.fixture
def _typed_census(monkeypatch):
    """Deterministic typed-input census for router-level P59 gating.

    The router's ``_page_has_typed_fault_target`` consults
    live_ui_overrides.get_form_field_input_types scoped by
    nav_menu_config.get_current_project. Patch both to controlled values;
    the returned dict is the census map — tests mutate it per page.
    """
    import semantic_harness._00_config.live_ui_overrides as luo
    import semantic_harness._00_config.nav_menu_config as nmc

    field_types: dict = {}
    monkeypatch.setattr(
        luo, "get_form_field_input_types", lambda project: field_types
    )
    monkeypatch.setattr(nmc, "get_current_project", lambda: "test_router_proj")
    return field_types


def _elements():
    """Create-form page (opener + submit + fields + table surface).

    Button labels follow the classifier's keyword sets (_SUBMIT_KEYWORDS =
    save/submit, _ADD_KEYWORDS = new/add/create): 'Add Case' classifies as
    add_button, 'Save' as submit_button.
    """
    return {
        "form_fields": ["Title *", "Account", "Service type"],
        "form_fields_meta": [
            {"label": "Title *", "source_file": "C:\\app\\Reference.tsx",
             "container": "ReferenceForm"},
            {"label": "Account", "source_file": "C:\\app\\Reference.tsx",
             "container": "ReferenceForm"},
            {"label": "Service type", "source_file": "C:\\app\\Reference.tsx",
             "container": "ReferenceForm"},
        ],
        "buttons": ["Add Case", "Save", "Cancel"],
        "buttons_meta": [
            {"label": "Add Case", "source_file": "C:\\app\\Reference.tsx",
             "container": "ReferenceTable"},
            {"label": "Save", "source_file": "C:\\app\\Reference.tsx",
             "container": "ReferenceForm"},
            {"label": "Cancel", "source_file": "C:\\app\\Reference.tsx",
             "container": "ReferenceForm"},
        ],
        "table_columns": ["Title", "Account"],
        "search_inputs": [],
        "tabs": [],
    }


def _direct_form_elements():
    """Direct-form page (NewDealPage shape): no opener, no table.

    Field labels follow the live probe (_tmp_probe_newdeal_form.json:
    'Opportunity Name *' text, 'Estimated Headcount *' number, 'Estimated
    ACV ($)' number). The only action button contains 'create' → classifies
    as add_button; there is NO dedicated submit (the form IS the page).
    """
    elements = _elements()
    elements["form_fields"] = [
        "Opportunity Name *", "Estimated Headcount *", "Estimated ACV ($)",
    ]
    elements["form_fields_meta"] = [
        {"label": "Opportunity Name *", "source_file": "C:\\app\\NewDeal.tsx",
         "container": "NewDealForm"},
        {"label": "Estimated Headcount *",
         "source_file": "C:\\app\\NewDeal.tsx", "container": "NewDealForm"},
        {"label": "Estimated ACV ($)", "source_file": "C:\\app\\NewDeal.tsx",
         "container": "NewDealForm"},
    ]
    elements["buttons"] = ["Create Deal & Proceed to Scoring"]
    elements["buttons_meta"] = [
        {"label": "Create Deal & Proceed to Scoring",
         "source_file": "C:\\app\\NewDeal.tsx", "container": "NewDealForm"},
    ]
    elements["table_columns"] = []
    return elements


class TestExtractFaultParams:
    def test_returns_opener_submit_fields_for_table_gated_sids(self):
        for sid in ("P56", "P57", "P58"):
            params = _extract_params(sid, _elements())
            assert params, f"{sid} must extract params"
            assert params["add_button"] == "Add Case"
            assert params["submit_button"] == "Save"
            assert "Title *" in params["form_fields"]

    def test_p59_needs_page_and_census(self, _typed_census):
        """P59 is census-gated: no page → no lookup; page without census
        entries → self-skip (a bare email-label affordance is NOT enough)."""
        assert _extract_params("P59", _elements()) == {}
        assert _extract_params("P59", _elements(), "FaultPage") == {}
        # The census gate requires the typed field to be VISIBLE on the page
        # (present in form_fields) — a census entry for an absent field is a
        # stale/registry mismatch and would emit a self-skipping assignment.
        _typed_census["FaultPage"] = {"Title": "number"}
        params = _extract_params("P59", _elements(), "FaultPage")
        assert params, "census-backed typed field must route P59"
        assert params["submit_button"] == "Save"
        # Landing-variant switch: router always sets the key explicitly.
        assert params["table_columns"] == ["Title", "Account"]

    def test_p59_email_label_without_census_does_not_route(self, _typed_census):
        """TeamsView semantics: 'Member email' label + Add-as-submit + no
        table. Unprobed email-label affordance must NOT route P59."""
        elements = _elements()
        elements["form_fields"] = ["Member email"]
        elements["form_fields_meta"] = [
            {"label": "Member email", "source_file": "C:\\app\\Teams.tsx",
             "container": "TeamsView"},
        ]
        elements["buttons"] = ["Add"]
        elements["buttons_meta"] = [
            {"label": "Add", "source_file": "C:\\app\\Teams.tsx",
             "container": "TeamsView"},
        ]
        elements["table_columns"] = []
        assert _extract_params("P59", elements, "TeamsPage") == {}

    def test_p59_direct_form_falls_back_to_opener_as_submit(
            self, _typed_census):
        """NewDealPage semantics: the only button ('Create Deal & …')
        classifies as add; the opener doubles as the submit."""
        _typed_census["NewDealPage"] = {
            "Estimated Headcount": "number", "RFP Deadline": "date",
        }
        params = _extract_params("P59", _direct_form_elements(),
                                 "NewDealPage")
        assert params, "census-backed direct form must route P59"
        assert params["add_button"] == "Create Deal & Proceed to Scoring"
        assert params["submit_button"] == "Create Deal & Proceed to Scoring"
        assert params["table_columns"] == []

    def test_p59_census_label_matching_strips_required_marker(
            self, _typed_census):
        """Census keys are stored unmarked; form-field labels carry the
        trailing required marker '*' — matching must strip it."""
        _typed_census["FaultPage"] = {"Count": "number"}
        elements = _elements()
        elements["form_fields"] = ["Count *"]
        elements["form_fields_meta"] = [
            {"label": "Count *", "source_file": "C:\\app\\Reference.tsx",
             "container": "ReferenceForm"},
        ]
        assert _extract_params("P59", elements, "FaultPage")

    def test_empty_when_add_button_missing(self):
        elements = _elements()
        elements["buttons"] = ["Create Case"]
        elements["buttons_meta"] = elements["buttons_meta"][1:]
        for sid in _FAULT_SIDS:
            assert _extract_params(sid, elements) == {}

    def test_empty_when_submit_missing_for_table_gated_sids(self):
        elements = _elements()
        elements["buttons"] = ["＋ New Case"]
        elements["buttons_meta"] = elements["buttons_meta"][:1]
        for sid in ("P56", "P57", "P58"):
            assert _extract_params(sid, elements) == {}

    def test_empty_when_no_form_fields(self):
        elements = _elements()
        elements["form_fields"] = []
        elements["form_fields_meta"] = []
        for sid in _FAULT_SIDS:
            assert _extract_params(sid, elements) == {}

    def test_cross_form_filter_applies(self, _typed_census):
        elements = _elements()
        # Inject an unrelated-component field; it must be filtered out.
        elements["form_fields"].append("Environment Name")
        elements["form_fields_meta"].append(
            {"label": "Environment Name",
             "source_file": "C:\\app\\EnvPanel.tsx", "container": "EnvPanel"},
        )
        _typed_census["FaultPage"] = {"Title": "number"}
        for sid in _FAULT_SIDS:
            params = _extract_params(sid, elements, "FaultPage")
            assert "Environment Name" not in params["form_fields"]


class TestAutoRouteFaultAssignments:
    def test_census_table_page_routes_all_four_fault_sids(
            self, _typed_census):
        _typed_census["ReferencePage"] = {"Title": "number"}
        assignments = _auto_route("ReferencePage", _elements())
        routed = {a.scenario_id: a.params for a in assignments}
        for sid in _FAULT_SIDS:
            assert sid in routed, (
                f"{sid} missing from auto-route (got {sorted(routed)})"
            )
            assert routed[sid]["submit_button"] == "Save"

    def test_table_page_without_census_routes_three_fault_sids(
            self, _typed_census):
        """DictionaryPage semantics: table surface + inline create, but no
        typed census field → P56/P57/P58 route, P59 does not."""
        assignments = _auto_route("DictionaryPage", _elements())
        routed = {a.scenario_id for a in assignments}
        assert {"P56", "P57", "P58"} <= routed
        assert "P59" not in routed

    def test_direct_form_page_routes_only_p59_with_submit_fallback(
            self, _typed_census):
        """NewDealPage semantics: no table, no classified submit → only P59
        routes, with the opener doubling as the submit."""
        _typed_census["NewDealPage"] = {"Estimated Headcount": "number"}
        assignments = _auto_route("NewDealPage", _direct_form_elements())
        routed = {a.scenario_id: a.params for a in assignments}
        assert "P59" in routed
        assert not (set(routed) & {"P56", "P57", "P58"})
        assert routed["P59"]["submit_button"] == (
            "Create Deal & Proceed to Scoring"
        )
        assert routed["P59"]["table_columns"] == []

    def test_email_label_inline_form_routes_no_faults(self, _typed_census):
        """TeamsView semantics (P59-Landing-Gate evidence): 'Member email'
        inline form with Add-as-submit and NO semantic table. Census-only
        gating keeps every fault scenario off the page."""
        elements = _elements()
        elements["form_fields"] = ["Member email"]
        elements["form_fields_meta"] = [
            {"label": "Member email", "source_file": "C:\\app\\Teams.tsx",
             "container": "TeamsView"},
        ]
        elements["buttons"] = ["Add", "Remove"]
        elements["buttons_meta"] = [
            {"label": "Add", "source_file": "C:\\app\\Teams.tsx",
             "container": "TeamsView"},
            {"label": "Remove", "source_file": "C:\\app\\Teams.tsx",
             "container": "TeamsView"},
        ]
        elements["table_columns"] = []
        routed = {a.scenario_id for a in _auto_route("TeamsPage", elements)}
        assert not routed & set(_FAULT_SIDS)

    def test_no_fault_assignment_without_form(self):
        elements = _elements()
        elements["form_fields"] = []
        elements["form_fields_meta"] = []
        routed = {a.scenario_id for a in _auto_route("X", elements)}
        assert not routed & set(_FAULT_SIDS)

    def test_no_fault_assignment_without_submit_or_add(self):
        elements = _elements()
        elements["buttons"] = ["Cancel"]
        elements["buttons_meta"] = elements["buttons_meta"][2:]
        routed = {a.scenario_id for a in _auto_route("X", elements)}
        assert not routed & set(_FAULT_SIDS)


# ── Fault skip records (spec unify-min-steps §4.3, de-silence) ──────────────


@pytest.fixture
def _clean_fault_skips():
    """Isolate the module-level fault-skip ledger around each test."""
    drain_fault_skip_records()
    yield
    drain_fault_skip_records()


class TestFaultSkipRecords:
    """Every fault-injection rejection must leave an explicit trace.

    2026-09-12 dealforce batch: P56-P59 produced 0 cases with ZERO trace —
    the registry load missed the project config, the registry resolved empty,
    and every rejection branch returned silently. These tests pin the ledger
    semantics (record → drain clears) and each rejection reason.
    """

    def test_record_appends_and_drain_clears(self, _clean_fault_skips):
        record_fault_skip("P59", "PageA", "no_typed_fault_target", "d1")
        record_fault_skip("P56", "PageB", "no_form_fields", "d2")
        records = drain_fault_skip_records()
        assert [
            (r["scenario_id"], r["page"], r["reason"], r["detail"])
            for r in records
        ] == [
            ("P59", "PageA", "no_typed_fault_target", "d1"),
            ("P56", "PageB", "no_form_fields", "d2"),
        ]
        # Drain CLEARS: a second drain returns nothing.
        assert drain_fault_skip_records() == []

    def test_route_rejection_without_form_records_skip(
            self, _clean_fault_skips):
        elements = _elements()
        elements["form_fields"] = []
        elements["form_fields_meta"] = []
        assert route_fault_injection_scenarios("NoFormPage", elements) == []
        records = drain_fault_skip_records()
        assert any(
            r["page"] == "NoFormPage"
            and r["reason"] == "no_form_fields"
            and r["detail"]
            for r in records
        ), f"expected a no_form_fields record, got {records}"

    def test_route_rejection_without_action_button_records_skip(
            self, _clean_fault_skips):
        elements = _elements()
        elements["buttons"] = ["Cancel"]
        elements["buttons_meta"] = elements["buttons_meta"][2:]
        assert route_fault_injection_scenarios("NoButtonPage", elements) == []
        records = drain_fault_skip_records()
        assert any(
            r["page"] == "NoButtonPage"
            and r["reason"] == "no_action_button"
            for r in records
        ), f"expected a no_action_button record, got {records}"

    def test_p59_without_typed_census_records_skip(
            self, _clean_fault_skips, _typed_census):
        """Direct-form page (NewDeal shape) with NO census-backed typed
        field: P59 must not route AND the rejection must be recorded."""
        assert route_fault_injection_scenarios(
            "NewDealPage", _direct_form_elements(),
        ) == []
        records = drain_fault_skip_records()
        assert any(
            r["scenario_id"] == "P59"
            and r["page"] == "NewDealPage"
            and r["reason"] == "no_typed_fault_target"
            for r in records
        ), f"expected a no_typed_fault_target record, got {records}"

    def test_table_page_without_census_records_p59_skip(
            self, _clean_fault_skips, _typed_census):
        routed = route_fault_injection_scenarios("FaultPage", _elements())
        assert {a.scenario_id for a in routed} == {"P56", "P57", "P58"}
        records = drain_fault_skip_records()
        p59 = [
            r for r in records
            if r["scenario_id"] == "P59" and r["page"] == "FaultPage"
        ]
        assert p59 and p59[0]["reason"] == "no_typed_fault_target"

    def test_newdeal_like_page_routes_p59_and_builds_case(
            self, _clean_fault_skips, _typed_census):
        """P56-P59 zero-yield regression (2026-09-12 dealforce batch): a
        NewDeal-like registry page (form + create button + typed field)
        must route ≥1 P59 assignment AND the template must build a real
        multi-step case from it (no self-skip)."""
        from semantic_harness._50_scenarios.scenario_templates import (
            scenario_p59_illegal_format_submit,
        )
        _typed_census["NewDealPage"] = {
            "Estimated Headcount": "number", "RFP Deadline": "date",
        }
        assignments = route_fault_injection_scenarios(
            "NewDealPage", _direct_form_elements(),
        )
        p59 = [a for a in assignments if a.scenario_id == "P59"]
        assert p59, "NewDeal-like page must route ≥1 P59 assignment"
        steps = scenario_p59_illegal_format_submit(
            "NewDealPage", [], params=dict(p59[0].params),
        )
        assert steps, "routed P59 must build a case (no template self-skip)"
        assert len(steps) >= 6
        # A successful build must NOT emit any skip record.
        assert drain_fault_skip_records() == []


class TestEvidenceRegistryConfigWiring:
    """Regression guard for §4.2 (the 0-fault-case root cause).

    The evidence-registry load inside ``_generate_cases_from_test_points``
    MUST pass the project config — the bare ``_load_element_registry(project)``
    call fell back to a CWD-relative path, resolved to an empty registry, and
    silently starved fault routing. Source-literal guard (a full generation
    call needs heavy fixtures; the wiring itself is one call site).
    """

    def test_evidence_registry_load_passes_config(self):
        from pathlib import Path

        import semantic_harness._60_generator.case_generator_v2 as cg

        source = Path(cg.__file__).read_text(encoding="utf-8")
        assert (
            "_evidence_registry = _load_element_registry(project, config)"
            in source
        ), "evidence-registry load must pass the project config"
        assert (
            "_evidence_registry = _load_element_registry(project)" not in source
        ), "bare project-only call must not come back"
        # The canonical fallback-path load keeps its explicit config arg.
        assert "_load_element_registry(project, project_config)" in source
