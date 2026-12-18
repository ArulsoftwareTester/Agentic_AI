"""Unit tests for the read-only write-scenario gate (S5h-Fix-ReadOnlyPages).

Root cause (batch rerun 2026-09-09, spec activate-fixes-regen-stale-cases-
bf9481e4): the scenario_router gate existed since 2026-09-05, but the
generator's test_points-driven pairing path and the fallback builder BYPASSED
it — 59 suite write cases on read-only pages (DictionaryPage P2×13/P3×13/
P10×16/P19×14 + TeamsView P1×2/P19×1) were doomed: the test account's writes
403 (probe _probe_dict_write_20260905.py) so every post-write verify fails
(e.g. 'Cell text mismatch', expected 'updated_*', actual 'Amazon').

Covers:
  - WRITE_SCENARIO_SIDS contains P10 (Form Submit ends in a success verify
    that needs the write to land)
  - filter_write_scenarios_for_read_only drops write sids on read-only pages
    (component name AND nav menu label forms)
  - read sids survive on read-only pages
  - no-op on writable pages
  - _build_fallback_steps refuses a write fallback on a read-only page
  - the generator's test_points pairing path applies the gate
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._00_config import nav_menu_config
from semantic_harness._50_scenarios import scenario_router
from semantic_harness._50_scenarios.scenario_router import (
    WRITE_SCENARIO_SIDS,
    filter_write_scenarios_for_read_only,
    is_read_only_page,
)


@pytest.fixture()
def dealforce_project(monkeypatch):
    """Point the generator's project state at dealforce (real overrides).

    v2 post-backfill guards: the real dealforce seed has a forensics-backed
    Admin×DictionaryPage writable cell (Task 4), so DictionaryPage takes the
    dualized branch. The role domain is fixed (no DB) and the
    needs_role_evidence seam is neutralized so tests never write the real
    seed file.
    """
    monkeypatch.setattr(nav_menu_config, "CURRENT_PROJECT", "dealforce")
    monkeypatch.setattr(scenario_router, "_gate_allowed_roles",
                        lambda slug: ["SuperAdmin", "Admin"])
    monkeypatch.setattr(scenario_router, "_record_needs_role_evidence",
                        lambda page, decision: None)
    return "dealforce"


class TestWriteScenarioSids:
    def test_p10_is_a_write_scenario(self):
        # P10 Form Submit + Verify: success toast/row verify requires the
        # POST to land — 403 ⇒ the verify fails (Dictionary P10×16 doomed).
        assert "P10" in WRITE_SCENARIO_SIDS

    def test_core_write_sids_present(self):
        assert {"P1", "P2", "P3", "P19", "P23", "P28", "P29"} <= WRITE_SCENARIO_SIDS

    def test_p24_clone_is_a_write_scenario(self):
        # P24-Clone-Then-Edit: Copy (POST) + edit save (PATCH) are writes.
        # AUTO-ROUTE assigns P24 to every table page — without it here the
        # gate leaked new doomed clone cases onto read-only pages (dry check
        # 2026-09-09: DictionaryPage routed P3/P12/P24, only P3 dropped).
        assert "P24" in WRITE_SCENARIO_SIDS

    def test_read_sids_not_in_set(self):
        assert "P4" not in WRITE_SCENARIO_SIDS   # Search/Filter
        assert "P9" not in WRITE_SCENARIO_SIDS   # Table Interaction
        assert "P12" not in WRITE_SCENARIO_SIDS  # Pagination
        assert "P17" not in WRITE_SCENARIO_SIDS  # Bidirectional Sort
        assert "P27" not in WRITE_SCENARIO_SIDS  # Per-Field Search


class TestFilterWriteScenarios:
    def test_p2_cut_on_dictionary_page(self, dealforce_project):
        # T2 (2026-09-13, 47-real-gaps plan): the 13 'Update Entity (P2) -
        # Edit[#N]' wall cases were 13 duplicates of one row-inline flow
        # that element_registry cannot model (G2 x26 dry-run+classification
        # gaps) and every role 403s the row-inline Save (matrix v2.2) —
        # dealforce.json cut_write_scenarios cuts P2 BEFORE the matrix
        # branches run.
        sids = ["P2", "P9", "P17"]
        assert filter_write_scenarios_for_read_only("DictionaryPage", sids) \
            == ["P9", "P17"]

    def test_unlisted_write_sids_still_wall_kept_on_dictionary_page(
        self, dealforce_project,
    ):
        # The cut list is (page, sid)-scoped: P3/P10/P19 on DictionaryPage
        # keep the matrix wall-only semantics (403 rejection is a valid
        # negative test) — only the listed P2 is cut.
        sids = ["P3", "P10", "P19", "P9"]
        assert filter_write_scenarios_for_read_only("DictionaryPage", sids) \
            == sids
        decision = scenario_router.resolve_write_gate_for_project(
            "DictionaryPage", ["P3"],
        )
        assert decision.branch == "wall-only"
        assert decision.privileged == ()
        assert decision.needs_role_evidence is True

    def test_matches_nav_menu_label_form(self, dealforce_project, monkeypatch):
        # route_page_to_scenarios call sites pass either form; the cut list
        # must match the menu-label form too ('⚙️Configuration' →
        # DictionaryPage → P2 cut), while unlisted sids pass through.
        monkeypatch.setattr(
            nav_menu_config, "ROUTE_TO_MENU", {"DictionaryPage": "⚙️Configuration"},
        )
        assert is_read_only_page("⚙️Configuration") is True
        assert filter_write_scenarios_for_read_only("⚙️Configuration", ["P2"]) \
            == []
        assert filter_write_scenarios_for_read_only("⚙️Configuration", ["P3"]) \
            == ["P3"]

    def test_cut_list_is_page_scoped(self, dealforce_project):
        # TeamsView is not in cut_write_scenarios — its wall-kept sids pass
        # through untouched (matrix-wall-only branch, needs_role_evidence).
        sids = ["P1", "P2"]
        assert filter_write_scenarios_for_read_only("TeamsView", sids) == sids

    def test_keeps_all_sids_on_writable_page(self, dealforce_project):
        sids = ["P1", "P2", "P9", "P10", "P19"]
        assert filter_write_scenarios_for_read_only("NewDealPage", sids) == sids

    def test_unknown_page_is_not_read_only(self, dealforce_project):
        assert is_read_only_page("NoSuchPageXyz") is False

    def test_empty_sids_noop(self, dealforce_project):
        assert filter_write_scenarios_for_read_only("DictionaryPage", []) == []


class TestFallbackGate:
    def _fallback(self, sid, page, tp_label, tp_type):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_fallback_steps,
        )
        return _build_fallback_steps(
            scenario_id=sid, page=page, tp_label=tp_label,
            intents=[], nav_override_action="", tp_type=tp_type,
        )

    def test_write_fallback_refused_on_read_only_page(self, dealforce_project):
        # P2 fallback on DictionaryPage must NOT resurrect the doomed write.
        assert self._fallback("P2", "DictionaryPage", "Edit", "button") == []

    def test_write_fallback_refused_via_nav_label(self, dealforce_project, monkeypatch):
        monkeypatch.setattr(
            nav_menu_config, "ROUTE_TO_MENU", {"DictionaryPage": "⚙️Configuration"},
        )
        assert self._fallback("P3", "⚙️Configuration", "Edit", "button") == []

    def test_read_fallback_still_generated(self, dealforce_project):
        steps = self._fallback("P9", "DictionaryPage", "Value", "table_column")
        assert steps, "read-scenario fallback on a read-only page must survive"


class TestTestPointsPathGate:
    def test_gate_wired_into_generator_import(self):
        # The generator must use the SHARED gate (single source of truth) —
        # a local reimplementation would drift apart again.
        import inspect

        from semantic_harness._60_generator import case_generator_v2
        src = inspect.getsource(case_generator_v2)
        assert "filter_write_scenarios_for_read_only(page, scenario_ids)" in src
        assert case_generator_v2.WRITE_SCENARIO_SIDS is WRITE_SCENARIO_SIDS


class TestDetectorR6:
    """R6: the stale detector flags EXISTING write cases on read-only pages
    so the regen driver picks their pages as target_pages."""

    _DETAIL = (
        "1.Click header menu '⚙️Configuration'\n"
        "2.Click 'Edit' button on the first row\n"
        "3.Fill 'updated_{timestamp}' into the input field with label or "
        "placeholder 'New client option'\n"
        "4.Click 'Save' button\n"
        "5.Verify the row's 'Value' field equals 'updated_{timestamp}'\n"
    )

    def _censuses(self):
        from semantic_harness._72_diagnosis.stale_content_detector import (
            ProjectCensuses,
        )
        return ProjectCensuses("dealforce")

    def test_write_scenario_flagged(self, dealforce_project):
        from semantic_harness._72_diagnosis.stale_content_detector import check_case
        page, reasons = check_case(
            self._DETAIL, self._censuses(), scenario_id="P2",
        )
        assert page == "DictionaryPage"
        rules = {r["rule"] for r in reasons}
        assert "write_scenario_on_read_only_page" in rules

    def test_read_scenario_not_flagged(self, dealforce_project):
        from semantic_harness._72_diagnosis.stale_content_detector import check_case
        _, reasons = check_case(
            self._DETAIL, self._censuses(), scenario_id="P9",
        )
        assert "write_scenario_on_read_only_page" not in {
            r["rule"] for r in reasons
        }

    def test_scenario_id_parsed_from_name(self, dealforce_project):
        from semantic_harness._72_diagnosis.stale_content_detector import (
            _RE_SCENARIO_ID,
        )
        m = _RE_SCENARIO_ID.search(
            "⚙️Configuration - Update Entity (P2) - Edit #2"
        )
        assert m and m.group(1) == "P2"


class TestDualizedCaseFields:
    """role-aware-case-execution-matrix-v2 Task 6: generator → importer
    dualization fields (role / role_handle / name suffix)."""

    def _build(self, page, sid, params=None):
        from semantic_harness._60_generator.case_generator_v2 import (
            _build_case_dict,
        )
        steps = [
            {"step_no": 1, "action": f"Click header menu '{page}'",
             "expected": "page is displayed", "covers_rules": []},
            {"step_no": 2, "action": "Verify 'Value' is visible",
             "expected": "'Value' is visible", "covers_rules": []},
            {"step_no": 3, "action": "Verify 'Value' is present",
             "expected": "'Value' is present", "covers_rules": []},
            {"step_no": 4, "action": "Verify 'Value' is displayed",
             "expected": "'Value' is displayed", "covers_rules": []},
        ]
        return _build_case_dict(page, sid, steps, params)

    def test_privileged_params_get_suffix_role_and_marker(
        self, dealforce_project,
    ):
        case = self._build("DictionaryPage", "P2", {"privileged_role": "Admin"})
        assert case["case_name"].endswith(" (Privileged)")
        assert case["role"] == "Admin"
        assert case["role_handle"] == "role_privileged"

    def test_privileged_suffix_not_duplicated(self, dealforce_project):
        from semantic_harness._50_scenarios.scenario_router import (
            privileged_case_name,
        )
        assert privileged_case_name(
            "X - Update Entity (P2) (Privileged)",
        ) == "X - Update Entity (P2) (Privileged)"

    def test_write_case_on_read_only_page_is_wall(self, dealforce_project):
        case = self._build("DictionaryPage", "P2")
        assert case["role"] == ""  # default account — the 403 IS the test
        assert case["role_handle"] == "role_wall"

    def test_read_case_has_no_marker(self, dealforce_project):
        case = self._build("DictionaryPage", "P9")
        assert case["role"] == ""
        assert case["role_handle"] == ""

    def test_write_case_on_writable_page_has_no_marker(
        self, dealforce_project,
    ):
        case = self._build("NewDealPage", "P1")
        assert case["role_handle"] == ""

    def test_attach_case_roles_skips_wall_cases(self, dealforce_project):
        # The write-verb heuristic would hand the wall case SuperAdmin and
        # break the wall — role_wall cases must keep the default account.
        from semantic_harness._60_generator.case_generator_v2 import (
            _attach_case_roles,
        )
        wall = self._build("DictionaryPage", "P2")
        read = self._build("DictionaryPage", "P9")
        _attach_case_roles([wall, read], "dealforce")
        assert wall.get("role") == ""
        assert read.get("role") in ("Admin", "PM")  # read verb → Admin min

    def test_with_privileged_variants_wired_into_both_generation_paths(self):
        import inspect

        from semantic_harness._60_generator import case_generator_v2
        src = inspect.getsource(case_generator_v2)
        # test_points path (primary input) + element_registry fallback loop
        assert src.count("with_privileged_variants(") >= 2
        assert "assignments = with_privileged_variants(page_name, assignments)" in src
        assert "assignments = with_privileged_variants(menu_label, assignments)" in src
