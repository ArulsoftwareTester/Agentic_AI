"""Unit tests for ontology_validator.py — Phase 2 Task 8 (SubTask 8.5).

Covers the six required scenarios from the spec:
  1. test_valid_ontology_passes                          — happy path
  2. test_entity_without_page_fails                      — SubTask 8.1
  3. test_core_flow_without_ui_element_fails             — SubTask 8.2
  4. test_cross_object_without_navigable_path_fails      — SubTask 8.3
  5. test_empty_census_reports_all_as_gaps               — SubTask 8.4 empty handling
  6. test_gap_report_json_written                        — SubTask 8.4 file output

Plus helper-function coverage for _extract_label_from_ui_selector,
_ui_selector_matches, _build_entity_to_pages_mapping, and _census_pages.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import pytest

from semantic_harness._05_ontology.ontology_schema import (
    CoreFlow,
    CrossObjectFlow,
    EntityDef,
    EntityHierarchy,
    EntityPage,
    Ontology,
    TestDataNaming,
)
from semantic_harness._05_ontology.ontology_validator import (
    EMPTY_CENSUS_NOTE,
    GAP_CORE_FLOW_NO_UI,
    GAP_CROSS_OBJECT_NO_PATH,
    GAP_ENTITY_NO_PAGE,
    OntologyValidationResult,
    _build_entity_to_pages_mapping,
    _census_pages,
    _extract_label_from_ui_selector,
    _flow_page_matches,
    _is_census_empty,
    _ui_selector_matches,
    _validate,
    validate_ontology,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────


def _make_ontology(
    *,
    entities=None,
    core_flows=None,
    cross_object_flows=None,
) -> Ontology:
    """Build a minimal Ontology for tests, with sensible defaults."""
    return Ontology(
        project="test_project",
        entity_hierarchy=EntityHierarchy(entities=entities or []),
        test_data_naming=TestDataNaming(),
        core_flows=core_flows or [],
        cross_object_flows=cross_object_flows or [],
    )


@pytest.fixture
def valid_ontology() -> Ontology:
    """An ontology where every entry has matching census evidence."""
    return _make_ontology(
        entities=[
            EntityDef(name="TestCase", parent="TestSuite"),
            EntityDef(name="TestSuite", parent=None),
        ],
        core_flows=[
            CoreFlow(
                name="Create TestCase",
                pages=["TestCaseList"],
                priority="P1",
                entity="TestCase",
                action="create",
                ui_selector="Create",
            ),
        ],
        cross_object_flows=[
            CrossObjectFlow(
                id="suite_to_testcase",
                parent_entity="TestSuite",
                child_entity="TestCase",
                relationship_type="one_to_many",
                detection_source="route_param",
                parent_page="SuiteList",
                child_page="TestCaseList",
            ),
        ],
    )


@pytest.fixture
def matching_census() -> dict:
    """Census data that satisfies every entry in `valid_ontology`."""
    return {
        "project": "test_project",
        "login_succeeded": True,
        "total_test_points": 2,
        "test_points": [
            {"page": "TestCaseList", "label": "Create", "type": "button"},
            {"page": "SuiteList", "label": "Open Suite", "type": "button"},
        ],
    }


@pytest.fixture
def empty_census() -> dict:
    """Empty census (runtime probe did not run)."""
    return {
        "project": "test_project",
        "login_succeeded": False,
        "total_test_points": 0,
        "test_points": [],
        "skipped": True,
        "skip_reason": "credentials_missing",
    }


# ── Test 1: valid ontology passes ────────────────────────────────────────────


class TestValidOntologyPasses:
    """SubTask 8.5 case 1: a fully consistent ontology + census yields no gaps."""

    def test_valid_ontology_passes(self, valid_ontology, matching_census):
        result = _validate(valid_ontology, matching_census)

        assert isinstance(result, OntologyValidationResult)
        assert result.valid is True
        assert result.gaps == []
        assert result.summary["total_gaps"] == 0
        assert result.summary["census_empty"] is False
        assert result.summary["ontology_entity_count"] == 2
        assert result.summary["ontology_core_flow_count"] == 1
        assert result.summary["ontology_cross_object_flow_count"] == 1

    def test_summary_counts_are_per_type_zero_on_pass(self, valid_ontology, matching_census):
        result = _validate(valid_ontology, matching_census)

        assert result.summary[GAP_ENTITY_NO_PAGE] == 0
        assert result.summary[GAP_CORE_FLOW_NO_UI] == 0
        assert result.summary[GAP_CROSS_OBJECT_NO_PATH] == 0


# ── Test 2: entity without page fails (SubTask 8.1) ──────────────────────────


class TestEntityWithoutPageFails:
    """SubTask 8.5 case 2: entity whose mapped pages are absent from census."""

    def test_entity_without_page_mapping_is_skipped(self, valid_ontology, matching_census):
        # P-Fix-ValSyncedEntity (2026-09-13): an entity with NO page mapping
        # in flows and NO declared pages is an auto-synced business/DTO
        # entity (Step 1.5i) — it declares no UI expectation, so flagging it
        # as entity_no_page was a false positive (79 such gaps in the
        # dealforce 2026-09-13 run). The validator now skips it.
        valid_ontology.entity_hierarchy.entities.append(
            EntityDef(name="OrphanEntity", parent=None)
        )

        result = _validate(valid_ontology, matching_census)

        entity_gaps = [
            g for g in result.gaps if g["type"] == GAP_ENTITY_NO_PAGE
            and g["ontology_entry"].get("entity") == "OrphanEntity"
        ]
        assert entity_gaps == []

    def test_entity_with_declared_pages_absent_from_census_fails(
        self, matching_census
    ):
        # P-Fix-ValSyncedEntity keeps SubTask 8.1 meaningful: an entity that
        # DECLARES pages (entity.pages) still fails when those pages are
        # missing from the census.
        ontology = _make_ontology(
            entities=[
                EntityDef(
                    name="Ghost",
                    parent=None,
                    pages=[EntityPage(page_name="GhostPage")],
                ),
            ],
        )

        result = _validate(ontology, matching_census)

        entity_gaps = [g for g in result.gaps if g["type"] == GAP_ENTITY_NO_PAGE]
        assert len(entity_gaps) == 1
        assert entity_gaps[0]["ontology_entry"]["entity"] == "Ghost"

    def test_entity_with_mapped_page_absent_from_census_fails(self, matching_census):
        # Entity maps to a page via cross_object_flow, but that page is not
        # in the census.
        ontology = _make_ontology(
            entities=[EntityDef(name="TestCase", parent=None)],
            cross_object_flows=[
                CrossObjectFlow(
                    id="suite_to_testcase",
                    parent_entity="Suite",
                    child_entity="TestCase",
                    parent_page="SuiteList",
                    child_page="MissingPage",
                ),
            ],
        )

        result = _validate(ontology, matching_census)

        assert result.valid is False
        entity_gaps = [g for g in result.gaps if g["type"] == GAP_ENTITY_NO_PAGE]
        # TestCase maps to MissingPage which is not in census → gap.
        orphan_gaps = [g for g in entity_gaps if g["ontology_entry"]["entity"] == "TestCase"]
        assert len(orphan_gaps) == 1
        assert "MissingPage" in orphan_gaps[0]["ontology_entry"]["mapped_pages"]


# ── Test 3: core_flow without UI element fails (SubTask 8.2) ─────────────────


class TestCoreFlowWithoutUiElementFails:
    """SubTask 8.5 case 3: core_flow ui_selector not detectable in census."""

    def test_core_flow_without_ui_element_fails(self, matching_census):
        # Flow's ui_selector is "Create" but census only has a "Submit"
        # button on the flow's page.
        ontology = _make_ontology(
            core_flows=[
                CoreFlow(
                    name="Create Thing",
                    pages=["ThingList"],
                    priority="P1",
                    entity="Thing",
                    action="create",
                    ui_selector="Create",
                ),
            ],
        )
        census = {
            "project": "test_project",
            "total_test_points": 1,
            "test_points": [
                {"page": "ThingList", "label": "Submit", "type": "button"},
            ],
        }

        result = _validate(ontology, census)

        assert result.valid is False
        flow_gaps = [g for g in result.gaps if g["type"] == GAP_CORE_FLOW_NO_UI]
        assert len(flow_gaps) == 1
        gap = flow_gaps[0]
        assert "Create Thing" in gap["detail"]
        assert gap["ontology_entry"]["name"] == "Create Thing"
        assert gap["ontology_entry"]["ui_selector"] == "Create"

    def test_core_flow_with_empty_pages_fails(self, matching_census):
        # Flow has pages=[] — cannot detect UI element.
        ontology = _make_ontology(
            core_flows=[
                CoreFlow(
                    name="Login",
                    pages=[],
                    priority="P1",
                ),
            ],
        )

        result = _validate(ontology, matching_census)

        assert result.valid is False
        flow_gaps = [g for g in result.gaps if g["type"] == GAP_CORE_FLOW_NO_UI]
        assert len(flow_gaps) == 1
        assert "no pages" in flow_gaps[0]["detail"].lower()

    def test_legacy_flow_without_ui_selector_passes_when_page_has_test_points(self):
        # Legacy flow (no ui_selector) with at least one census test_point
        # on its pages should pass.
        ontology = _make_ontology(
            core_flows=[
                CoreFlow(
                    name="Manage Library",
                    pages=["Library"],
                    priority="P1",
                ),
            ],
        )
        census = {
            "project": "test_project",
            "total_test_points": 1,
            "test_points": [
                {"page": "Library", "label": "Open", "type": "button"},
            ],
        }

        result = _validate(ontology, census)

        flow_gaps = [g for g in result.gaps if g["type"] == GAP_CORE_FLOW_NO_UI]
        assert flow_gaps == []

    def test_legacy_flow_without_ui_selector_fails_when_page_has_no_test_points(self):
        # Legacy flow whose pages are absent from census should fail.
        ontology = _make_ontology(
            core_flows=[
                CoreFlow(
                    name="Manage Library",
                    pages=["Library"],
                    priority="P1",
                ),
            ],
        )
        census = {
            "project": "test_project",
            "total_test_points": 1,
            "test_points": [
                {"page": "OtherPage", "label": "Open", "type": "button"},
            ],
        }

        result = _validate(ontology, census)

        assert result.valid is False
        flow_gaps = [g for g in result.gaps if g["type"] == GAP_CORE_FLOW_NO_UI]
        assert len(flow_gaps) == 1

    def test_core_flow_suffix_mismatch_now_matches(self):
        # P-Fix-ValFlowPageNorm (2026-09-13): dealforce "Create RfpAnalyzer"
        # declares page "RfpAnalyzer" with ui_selector "+ New Analysis"; the
        # census page is "RfpAnalyzerPage". Exact ``in`` matching flagged
        # this as core_flow_no_ui even though the button IS in the census.
        ontology = _make_ontology(
            core_flows=[
                CoreFlow(
                    name="Create RfpAnalyzer",
                    pages=["RfpAnalyzer"],
                    priority="P3",
                    entity="RfpAnalyzer",
                    action="create",
                    ui_selector="+ New Analysis",
                ),
            ],
        )
        census = {
            "project": "dealforce",
            "total_test_points": 1,
            "test_points": [
                {"page": "RfpAnalyzerPage", "label": "+ New Analysis", "type": "button"},
            ],
        }

        result = _validate(ontology, census)

        flow_gaps = [g for g in result.gaps if g["type"] == GAP_CORE_FLOW_NO_UI]
        assert flow_gaps == []

    def test_core_flow_containment_page_match(self):
        # P-Fix-ValFlowPageNorm: flow page "Dashboard" is contained in
        # census page "PipelineDashboardPage"; ui_selector "+ New Deal"
        # substring-matches the census label "New Deal".
        ontology = _make_ontology(
            core_flows=[
                CoreFlow(
                    name="Create Dashboard",
                    pages=["Dashboard"],
                    priority="P3",
                    entity="Dashboard",
                    action="create",
                    ui_selector="+ New Deal",
                ),
            ],
        )
        census = {
            "project": "dealforce",
            "total_test_points": 1,
            "test_points": [
                {"page": "PipelineDashboardPage", "label": "New Deal", "type": "button"},
            ],
        }

        result = _validate(ontology, census)

        flow_gaps = [g for g in result.gaps if g["type"] == GAP_CORE_FLOW_NO_UI]
        assert flow_gaps == []


class TestFlowPageMatches:
    """Unit coverage for the _flow_page_matches helper (P-Fix-ValFlowPageNorm)."""

    def test_exact_match(self):
        assert _flow_page_matches("PipelinePage", ["PipelinePage"]) is True

    def test_suffix_normalized_match(self):
        assert _flow_page_matches("RfpAnalyzerPage", ["RfpAnalyzer"]) is True

    def test_containment_match(self):
        assert _flow_page_matches("PipelineDashboardPage", ["Dashboard"]) is True

    def test_no_match(self):
        assert _flow_page_matches("UsersView", ["App"]) is False

    def test_empty_inputs(self):
        assert _flow_page_matches("", ["App"]) is False
        assert _flow_page_matches("AppPage", []) is False


# ── Test 4: cross_object_flow without navigable path fails (SubTask 8.3) ─────


class TestCrossObjectWithoutNavigablePathFails:
    """SubTask 8.5 case 4: cross_object_flow whose pages are not navigable."""

    def test_cross_object_without_navigable_path_fails(self, valid_ontology, matching_census):
        # Add a cross_object_flow whose child_page is not in census.
        valid_ontology.cross_object_flows.append(
            CrossObjectFlow(
                id="case_to_log",
                parent_entity="TestCase",
                child_entity="Log",
                parent_page="TestCaseList",
                child_page="MissingLogPage",
            ),
        )

        result = _validate(valid_ontology, matching_census)

        assert result.valid is False
        co_gaps = [g for g in result.gaps if g["type"] == GAP_CROSS_OBJECT_NO_PATH]
        assert len(co_gaps) == 1
        gap = co_gaps[0]
        assert "case_to_log" in gap["detail"]
        assert gap["ontology_entry"]["id"] == "case_to_log"
        assert "MissingLogPage" in gap["detail"]

    def test_fk_flow_without_pages_is_skipped(self, matching_census):
        # P-Fix-ValFkNoPath (2026-09-13): FK-derived flows carry NO page
        # info by construction (_detect_foreign_key_relationships sets
        # parent_page=child_page="") — flagging them produced 25 perpetual
        # cross_object_no_path gaps in dealforce that no census refresh can
        # clear. The validator now skips FK flows with empty pages.
        ontology = _make_ontology(
            cross_object_flows=[
                CrossObjectFlow(
                    id="env_to_log",
                    parent_entity="Environment",
                    child_entity="Log",
                    parent_page="",
                    child_page="",
                    detection_source="foreign_key",
                ),
            ],
        )

        result = _validate(ontology, matching_census)

        co_gaps = [g for g in result.gaps if g["type"] == GAP_CROSS_OBJECT_NO_PATH]
        assert co_gaps == []

    def test_non_fk_flow_without_pages_still_fails(self, matching_census):
        # P-Fix-ValFkNoPath keeps SubTask 8.3 meaningful: non-FK flows
        # (route_param / navigation_chain) that lack pages are still gaps —
        # those detection sources DO have page info available.
        ontology = _make_ontology(
            cross_object_flows=[
                CrossObjectFlow(
                    id="env_to_log",
                    parent_entity="Environment",
                    child_entity="Log",
                    parent_page="",
                    child_page="",
                    detection_source="route_param",
                ),
            ],
        )

        result = _validate(ontology, matching_census)

        assert result.valid is False
        co_gaps = [g for g in result.gaps if g["type"] == GAP_CROSS_OBJECT_NO_PATH]
        assert len(co_gaps) == 1
        assert "no parent_page/child_page" in co_gaps[0]["detail"]
        assert co_gaps[0]["ontology_entry"]["detection_source"] == "route_param"


# ── Test 5: empty census reports all as gaps (SubTask 8.4) ───────────────────


class TestEmptyCensusReportsAllAsGaps:
    """SubTask 8.5 case 5: empty census flags every ontology entry."""

    def test_empty_census_reports_all_as_gaps(self, valid_ontology, empty_census):
        result = _validate(valid_ontology, empty_census)

        assert result.valid is False
        assert result.summary["census_empty"] is True
        # 2 entities + 1 core_flow + 1 cross_object_flow = 4 gaps.
        assert result.summary["total_gaps"] == 4
        assert result.summary[GAP_ENTITY_NO_PAGE] == 2
        assert result.summary[GAP_CORE_FLOW_NO_UI] == 1
        assert result.summary[GAP_CROSS_OBJECT_NO_PATH] == 1

    def test_every_empty_census_gap_has_census_empty_note(self, valid_ontology, empty_census):
        result = _validate(valid_ontology, empty_census)

        assert len(result.gaps) > 0
        for gap in result.gaps:
            assert EMPTY_CENSUS_NOTE in gap["detail"], (
                f"Gap of type {gap['type']} missing '{EMPTY_CENSUS_NOTE}' note: "
                f"{gap['detail']}"
            )

    def test_empty_census_with_no_ontology_entries_is_valid(self, empty_census):
        # Empty ontology + empty census → no gaps (vacuously true).
        ontology = _make_ontology()

        result = _validate(ontology, empty_census)

        assert result.valid is True
        assert result.gaps == []
        assert result.summary["census_empty"] is True


# ── Test 6: gap report JSON written (SubTask 8.4) ────────────────────────────


class TestGapReportJsonWritten:
    """SubTask 8.5 case 6: validate_ontology writes ontology_gap_report.json."""

    def test_gap_report_json_written_on_failure(self, tmp_path, valid_ontology, empty_census):
        # Patch the loaders so validate_ontology works without real project
        # config or files on disk.
        fake_config = SimpleNamespace(output_dir=tmp_path)

        with patch(
            "semantic_harness._05_ontology.ontology_validator.ProjectConfig.load",
            return_value=fake_config,
        ), patch(
            "semantic_harness._05_ontology.ontology_validator.load_ontology",
            return_value=valid_ontology,
        ), patch(
            "semantic_harness._05_ontology.ontology_validator._load_census",
            return_value=empty_census,
        ):
            result = validate_ontology("test_project")

        assert result.valid is False
        report_path = tmp_path / "ontology_gap_report.json"
        assert report_path.exists(), "Gap report JSON was not written"

        payload = json.loads(report_path.read_text(encoding="utf-8"))
        assert payload["valid"] is False
        assert payload["summary"]["total_gaps"] == len(result.gaps)
        assert len(payload["gaps"]) == len(result.gaps)
        # Each gap has the required shape.
        for gap in payload["gaps"]:
            assert "type" in gap
            assert "detail" in gap
            assert "ontology_entry" in gap

    def test_no_gap_report_written_on_success(self, tmp_path, valid_ontology, matching_census):
        # When ontology is valid, no gap report should be written.
        fake_config = SimpleNamespace(output_dir=tmp_path)

        with patch(
            "semantic_harness._05_ontology.ontology_validator.ProjectConfig.load",
            return_value=fake_config,
        ), patch(
            "semantic_harness._05_ontology.ontology_validator.load_ontology",
            return_value=valid_ontology,
        ), patch(
            "semantic_harness._05_ontology.ontology_validator._load_census",
            return_value=matching_census,
        ):
            result = validate_ontology("test_project")

        assert result.valid is True
        report_path = tmp_path / "ontology_gap_report.json"
        assert not report_path.exists(), (
            "Gap report should NOT be written when ontology is valid"
        )

    def test_gap_report_written_on_ontology_load_failure(self, tmp_path):
        # When ontology fails to load, a fatal gap report is still written.
        fake_config = SimpleNamespace(output_dir=tmp_path)

        with patch(
            "semantic_harness._05_ontology.ontology_validator.ProjectConfig.load",
            return_value=fake_config,
        ), patch(
            "semantic_harness._05_ontology.ontology_validator.load_ontology",
            return_value=None,
        ):
            result = validate_ontology("test_project")

        assert result.valid is False
        assert len(result.gaps) == 1
        assert result.gaps[0]["type"] == "ontology_load_failure"
        report_path = tmp_path / "ontology_gap_report.json"
        assert report_path.exists()


# ── Helper function coverage ─────────────────────────────────────────────────


class TestExtractLabelFromUiSelector:
    """Tests for _extract_label_from_ui_selector (JSX + simple label forms)."""

    def test_simple_label_returned_as_is(self):
        assert _extract_label_from_ui_selector("Add Account") == "Add Account"

    def test_simple_label_with_plus_prefix_preserved(self):
        # The full text is returned (the caller does the matching).
        assert _extract_label_from_ui_selector("+ Add Page") == "+ Add Page"

    def test_jsx_snippet_extracts_text_after_last_gt(self):
        selector = "} onClick={() => handleAdd()}>Add Account"
        assert _extract_label_from_ui_selector(selector) == "Add Account"

    def test_jsx_with_newlines_extracts_trailing_text(self):
        selector = "}\n            onClick={handleAdd}>\n            Add Account"
        assert _extract_label_from_ui_selector(selector) == "Add Account"

    def test_empty_selector_returns_empty(self):
        assert _extract_label_from_ui_selector("") == ""
        assert _extract_label_from_ui_selector(None) == ""  # type: ignore[arg-type]


class TestUiSelectorMatches:
    """Tests for _ui_selector_matches (bidirectional substring containment)."""

    def test_exact_label_match(self):
        assert _ui_selector_matches("Add Account", "Add Account") is True

    def test_label_is_substring_of_selector(self):
        # ui_selector has extra prefix; label is contained.
        assert _ui_selector_matches("+ Add Page", "Add Page") is True

    def test_selector_text_is_substring_of_label(self):
        # ui_selector is "Edit"; census label is "Edit Multiplier".
        assert _ui_selector_matches("Edit", "Edit Multiplier") is True

    def test_jsx_selector_matches_label(self):
        selector = "} onClick={handleClick}>Search"
        assert _ui_selector_matches(selector, "Search") is True

    def test_no_match_returns_false(self):
        assert _ui_selector_matches("Create", "Submit") is False

    def test_empty_inputs_return_false(self):
        assert _ui_selector_matches("", "Create") is False
        assert _ui_selector_matches("Create", "") is False
        assert _ui_selector_matches(None, "Create") is False  # type: ignore[arg-type]

    def test_case_insensitive_match(self):
        assert _ui_selector_matches("add account", "Add Account") is True
        assert _ui_selector_matches("ADD ACCOUNT", "add account") is True


class TestCensusPages:
    """Tests for _census_pages and _is_census_empty helpers."""

    def test_census_pages_returns_distinct_pages(self):
        census = {
            "test_points": [
                {"page": "A", "label": "x"},
                {"page": "B", "label": "y"},
                {"page": "A", "label": "z"},
            ],
        }
        assert _census_pages(census) == {"A", "B"}

    def test_census_pages_ignores_empty_page_strings(self):
        census = {
            "test_points": [
                {"page": "", "label": "x"},
                {"page": None, "label": "y"},
                {"page": "A", "label": "z"},
            ],
        }
        assert _census_pages(census) == {"A"}

    def test_census_pages_empty_when_no_test_points(self):
        assert _census_pages({"test_points": []}) == set()
        assert _census_pages({}) == set()

    def test_is_census_empty_true_for_zero_test_points(self):
        assert _is_census_empty({"test_points": []}) is True
        assert _is_census_empty({}) is True

    def test_is_census_empty_false_when_test_points_present(self):
        assert _is_census_empty({"test_points": [{"page": "A"}]}) is False


class TestBuildEntityToPagesMapping:
    """Tests for _build_entity_to_pages_mapping."""

    def test_mapping_from_cross_object_flows(self):
        ontology = _make_ontology(
            cross_object_flows=[
                CrossObjectFlow(
                    id="a_to_b",
                    parent_entity="A",
                    child_entity="B",
                    parent_page="AList",
                    child_page="BList",
                ),
            ],
        )
        mapping = _build_entity_to_pages_mapping(ontology)
        assert mapping["A"] == {"AList"}
        assert mapping["B"] == {"BList"}

    def test_mapping_from_core_flows(self):
        ontology = _make_ontology(
            core_flows=[
                CoreFlow(
                    name="Create A",
                    pages=["AList", "AEdit"],
                    entity="A",
                ),
            ],
        )
        mapping = _build_entity_to_pages_mapping(ontology)
        assert mapping["A"] == {"AList", "AEdit"}

    def test_empty_pages_are_skipped(self):
        # Foreign-key detections often have empty parent_page/child_page.
        ontology = _make_ontology(
            cross_object_flows=[
                CrossObjectFlow(
                    id="a_to_b",
                    parent_entity="A",
                    child_entity="B",
                    parent_page="",
                    child_page="",
                ),
            ],
        )
        mapping = _build_entity_to_pages_mapping(ontology)
        assert mapping["A"] == set()
        assert mapping["B"] == set()

    def test_entity_with_no_mapping_is_absent(self):
        # Entity that appears in neither cross_object_flows nor core_flows
        # is absent from the mapping (caller uses .get(name, set())).
        ontology = _make_ontology(
            entities=[EntityDef(name="Orphan", parent=None)],
        )
        mapping = _build_entity_to_pages_mapping(ontology)
        assert "Orphan" not in mapping
