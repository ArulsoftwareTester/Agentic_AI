"""P1-Task8 (2026-08-07): Unit tests for _build_select_row_step container_anchor.

Verifies that ``_build_select_row_step`` populates
``target.semantic_locator.container_anchor`` (with the table's first-column
label) when ``page_name`` is provided, and returns ``None`` when the page
has no table. Also covers the backward-compat path (no ``page_name`` →
legacy step without ``container_anchor``).

Required scenarios (per Task 8 spec):
  - page_name="" (backward compat) -> step generated without container_anchor
  - page_name of a page WITH tables -> step generated with
    container_anchor.first_column
  - page_name of a page WITHOUT tables -> returns None
  - intent_hint has semantic_locator.context="table" when page_name provided
  - container_anchor uses first_column (NOT container/table_id)

Additional coverage:
  - Custom expectation is preserved when page_name is provided
  - Custom row_label flows into target.label
  - Default expectation text when none provided (backward compat preserved)
  - _build_case filters out None steps so the rest of the case survives
"""
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Ensure scripts/ is on sys.path for semantic_harness imports
_CMP_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _CMP_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator.case_matrix_generators import DomainGenerator

_LOGGER_NAME = "semantic_harness._60_generator.case_matrix_generators"


# ── Fixtures ────────────────────────────────────────────────────────────────


class _DummyDomain(DomainGenerator):
    """Concrete subclass so we can instantiate DomainGenerator methods."""

    domain_id = "X"
    domain_name = "Test Domain"
    sub_domains: List[str] = []

    def generate(self) -> List[Dict[str, Any]]:
        return []


@pytest.fixture
def gen() -> _DummyDomain:
    """Fresh DomainGenerator instance with a clean element-registry cache.

    The cache is a class-level attribute shared across all subclasses, so it
    MUST be reset between tests to avoid cross-test contamination.
    """
    DomainGenerator._element_registry_cache = None
    yield _DummyDomain()
    DomainGenerator._element_registry_cache = None


# ── Required Task 8 scenarios ────────────────────────────────────────────────


class TestBackwardCompat:
    """page_name="" (or omitted) -> legacy step without container_anchor."""

    def test_empty_page_name_has_semantic_locator_with_row_spec(self, gen):
        """No page_name -> target has semantic_locator with row_spec
        (P-Fix-ExecutabilityContractGate Task 7): the backward-compat path
        now also extracts row_spec from positional phrases and clears
        target.label. Pre-Task-7 this path emitted label='first row' and
        no semantic_locator; Task 7 unifies both paths."""
        step = gen._build_select_row_step(2)
        assert step is not None
        target = step["intent_hint"]["target"]
        assert target["type"] == "row"
        # Task 7: positional phrase 'first row' -> label cleared, row_spec set.
        assert target["label"] is None
        # Task 7: backward-compat path now also gets semantic_locator.
        assert "semantic_locator" in target
        locator = target["semantic_locator"]
        assert locator["context"] == "table"
        assert locator["row_spec"] == "first"

    def test_empty_page_name_has_no_container_anchor(self, gen):
        """No page_name -> no container_anchor anywhere in the step."""
        step = gen._build_select_row_step(2)
        assert step is not None
        target = step["intent_hint"]["target"]
        assert "container_anchor" not in target

    def test_empty_page_name_returns_step_not_none(self, gen):
        """Backward-compat path always returns a step dict, never None."""
        step = gen._build_select_row_step(1)
        assert step is not None
        assert isinstance(step, dict)
        assert step["step_no"] == 1

    def test_empty_page_name_default_expectation_preserved(self, gen):
        """Default expectation text is preserved in backward-compat path."""
        step = gen._build_select_row_step(2)
        assert "selected" in step["expectation"].lower()
        assert "Edit/Delete" in step["expectation"]


class TestPageWithTables:
    """page_name of a page WITH tables -> step with container_anchor."""

    def test_step_has_container_anchor_first_column(self, gen, monkeypatch):
        """When the page has a table, target.semantic_locator.container_anchor
        is populated with first_column."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen,
            "_resolve_table_container_anchor",
            lambda _page, _entity=None: {"first_column": "Test Case ID"},
        )
        step = gen._build_select_row_step(2, page_name="Library")
        assert step is not None
        target = step["intent_hint"]["target"]
        locator = target["semantic_locator"]
        assert locator["container_anchor"] == {"first_column": "Test Case ID"}

    def test_step_has_semantic_locator_context_table(self, gen, monkeypatch):
        """When page_name is provided, semantic_locator.context == 'table'."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen,
            "_resolve_table_container_anchor",
            lambda _page, _entity=None: {"first_column": "Test Case ID"},
        )
        step = gen._build_select_row_step(2, page_name="Library")
        assert step is not None
        locator = step["intent_hint"]["target"]["semantic_locator"]
        assert locator["context"] == "table"

    def test_container_anchor_uses_first_column_not_table_id(
        self, gen, monkeypatch
    ):
        """container_anchor must use the first_column key with a label value,
        never technical ids like 'container' or 'table_id'."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen,
            "_resolve_table_container_anchor",
            lambda _page, _entity=None: {"first_column": "Test Case ID"},
        )
        step = gen._build_select_row_step(2, page_name="Library")
        assert step is not None
        anchor = step["intent_hint"]["target"]["semantic_locator"]["container_anchor"]
        # Only the first_column key is allowed — no container/table_id.
        assert set(anchor.keys()) == {"first_column"}
        assert anchor["first_column"] == "Test Case ID"
        assert "table" not in anchor["first_column"].lower() or " " in anchor["first_column"]
        # The value is a human label, not a technical id like 'MainTable'.
        assert anchor["first_column"] != "MainTable"
        assert "table_id" not in anchor

    def test_row_label_flows_into_target_label(self, gen, monkeypatch):
        """Custom row_label is reflected in target.label."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen,
            "_resolve_table_container_anchor",
            lambda _page, _entity=None: {"first_column": "Test Case ID"},
        )
        step = gen._build_select_row_step(
            3, row_label="TestCaseName-{timestamp}", page_name="Library"
        )
        assert step is not None
        target = step["intent_hint"]["target"]
        assert target["label"] == "TestCaseName-{timestamp}"
        # container_anchor still present alongside custom label
        assert "container_anchor" in target["semantic_locator"]

    def test_custom_expectation_preserved_with_page_name(self, gen, monkeypatch):
        """Custom expectation text is preserved when page_name is provided."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen,
            "_resolve_table_container_anchor",
            lambda _page, _entity=None: {"first_column": "Test Case ID"},
        )
        custom = "The first row is selected and toolbar Batch Run button is enabled"
        step = gen._build_select_row_step(
            5, "first row", custom, page_name="Site"
        )
        assert step is not None
        assert step["expectation"] == custom
        assert step["step_no"] == 5

    def test_action_text_unchanged_with_page_name(self, gen, monkeypatch):
        """The action text format is unchanged regardless of page_name."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen,
            "_resolve_table_container_anchor",
            lambda _page, _entity=None: {"first_column": "Test Case ID"},
        )
        step = gen._build_select_row_step(2, page_name="Library")
        assert step is not None
        assert step["action"] == "Click 'first row' in the table to select it"


class TestPageWithoutTables:
    """page_name of a page WITHOUT tables -> returns None."""

    def test_returns_none_when_page_has_no_table(self, gen, monkeypatch):
        """When _has_table_on_page is False, the step is skipped (None)."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: False)
        step = gen._build_select_row_step(2, page_name="Intent")
        assert step is None

    def test_returns_none_logs_info(self, gen, monkeypatch, caplog):
        """Returning None logs an INFO message for traceability."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: False)
        with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
            step = gen._build_select_row_step(2, page_name="Intent")
        assert step is None
        assert any(
            "[ContainerAnchor]" in rec.message
            and "Intent" in rec.message
            and "no table" in rec.message
            for rec in caplog.records
        ), f"Expected skip log, got: {[r.message for r in caplog.records]}"

    def test_resolve_anchor_not_called_when_no_table(self, gen, monkeypatch):
        """When the page has no table, _resolve_table_container_anchor must
        NOT be called (short-circuit on _get_tables_on_page returning [])."""
        call_count = {"n": 0}

        def _fail_if_called(_page, _entity=None):
            call_count["n"] += 1
            return {"first_column": "should not be called"}

        # _build_select_row_step calls _get_tables_on_page (not
        # _has_table_on_page) to gate on table presence, so mock that.
        monkeypatch.setattr(gen, "_get_tables_on_page", lambda _page: [])
        monkeypatch.setattr(gen, "_resolve_table_container_anchor", _fail_if_called)
        step = gen._build_select_row_step(2, page_name="Prd")
        assert step is None
        assert call_count["n"] == 0


class TestAnchorMissingGracefully:
    """When _has_table_on_page is True but anchor resolution returns None,
    the step is still generated with context='table' but no container_anchor."""

    def test_anchor_none_still_sets_context(self, gen, monkeypatch):
        """If _resolve_table_container_anchor returns None (e.g. empty columns),
        the step is generated with context='table' but no container_anchor."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen, "_resolve_table_container_anchor", lambda _page, _entity=None: None
        )
        step = gen._build_select_row_step(2, page_name="Library")
        assert step is not None
        locator = step["intent_hint"]["target"]["semantic_locator"]
        assert locator["context"] == "table"
        assert "container_anchor" not in locator


# ── Integration: _build_case filters None steps ──────────────────────────────


class TestBuildCaseFiltersNone:
    """Verify _build_case filters out None steps (returned by
    _build_select_row_step on table-less pages) so the rest of the case
    survives."""

    def test_none_step_filtered_from_case(self, gen, monkeypatch):
        """A None step (table-less page) is filtered out; remaining steps
        are preserved in the case."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: False)
        case = gen._build_case(
            "T1", "Intent", "form", "Edit Intent (no table)",
            steps=[
                gen._build_navigate_step(1, "Intent"),
                gen._build_select_row_step(2, page_name="Intent"),  # None
                gen._build_click_step(3, "Edit"),
            ],
        )
        assert case is not None
        # None step filtered out — 2 real steps remain.
        assert len(case["steps"]) == 2
        assert all(s is not None for s in case["steps"])
        assert case["steps"][0]["step_no"] == 1
        assert case["steps"][1]["step_no"] == 3

    def test_case_with_all_real_steps_unchanged(self, gen, monkeypatch):
        """When all steps are real (page has a table), _build_case preserves
        every step including the select_row step."""
        monkeypatch.setattr(gen, "_has_table_on_page", lambda _page: True)
        monkeypatch.setattr(
            gen,
            "_resolve_table_container_anchor",
            lambda _page, _entity=None: {"first_column": "Test Case ID"},
        )
        case = gen._build_case(
            "T2", "Library", "form", "Delete TestCase",
            steps=[
                gen._build_navigate_step(1, "Library"),
                gen._build_select_row_step(2, page_name="Library"),
                gen._build_click_step(3, "Delete"),
            ],
        )
        assert case is not None
        assert len(case["steps"]) == 3
        # The select_row step kept its container_anchor.
        select_step = case["steps"][1]
        assert select_step["intent_hint"]["target"]["semantic_locator"]["container_anchor"] == (
            {"first_column": "Test Case ID"}
        )


# ── Contract: skip-marker behavior still works ─────────────────────────────


class TestSkipMarkerStillWorks:
    """Regression guard: _build_case still returns None for skip-markers
    (P-Fix-ClickHallucination), and the new None-filtering does not
    interfere with that pre-existing behavior."""

    def test_skip_marker_still_skips_whole_case(self, gen):
        """A skip-marker step still causes _build_case to return None
        (whole case skipped), even when combined with None steps."""
        skip_marker = {
            "_skip_step": True,
            "step_no": 3,
            "label": "Bogus",
            "page": "Library",
            "reason": "Label 'Bogus' not found on page 'Library'",
        }
        case = gen._build_case(
            "T3", "Library", "form", "Click Bogus",
            steps=[
                gen._build_navigate_step(1, "Library"),
                None,  # None step (would be filtered)
                skip_marker,  # skip-marker -> whole case skipped
            ],
        )
        # Skip-marker short-circuits BEFORE the None filter runs.
        assert case is None
