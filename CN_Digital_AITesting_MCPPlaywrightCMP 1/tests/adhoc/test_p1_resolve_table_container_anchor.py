"""P1-Task7 (2026-08-07): Unit tests for _resolve_table_container_anchor.

Verifies that DomainGenerator resolves a user-visible container_anchor
(``{first_column: "<label>"}``) for table-context steps. This anchor is
consumed by Task 10's ``_locate_table_with_anchor()`` to disambiguate
multi-table pages by matching each candidate table's first ``<th>``
header text against the anchor.

Tested method (on DomainGenerator base class):
  - _resolve_table_container_anchor(page_name, scenario_entity=None)

Required scenarios (per Task 7 spec):
  - 0 tables on page -> None
  - 1 table -> {first_column: <first column label>}
  - 2 tables, no entity -> first table's first_column + warning logged
  - 2 tables, entity matches second table -> second table's first_column
  - Anchor value NEVER contains "MainTable" or table_id (technical ids)

Additional coverage:
  - 2 tables, entity matches first table -> first table (no warning)
  - 2 tables, entity matches NO table -> first table + warning
  - scenario_entity case/space-insensitive matching
  - Empty/None entity on multi-table page -> first table + warning
  - Table with empty columns list -> empty first_column string (no crash)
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


def _make_table(table_id: str, labels: List[str]) -> Dict[str, Any]:
    """Build a minimal table dict matching _get_tables_on_page() shape.

    Each label becomes a column entry with that ``label`` field. Other
    fields are omitted — _resolve_table_container_anchor only reads
    ``columns[0].label``.
    """
    return {
        "table_id": table_id,
        "columns": [{"label": lbl} for lbl in labels],
    }


class _DummyDomain(DomainGenerator):
    """Concrete subclass so we can instantiate DomainGenerator methods."""

    domain_id = "X"
    domain_name = "Test Domain"
    sub_domains: List[str] = []

    def generate(self) -> List[Dict[str, Any]]:
        return []


@pytest.fixture
def gen() -> _DummyDomain:
    """Fresh DomainGenerator instance."""
    return _DummyDomain()


def _stub_tables(
    gen: _DummyDomain,
    tables: List[Dict[str, Any]],
    monkeypatch,
) -> None:
    """Replace _get_tables_on_page with a stub returning ``tables``.

    The stub ignores the page_name argument — each test controls the
    table set explicitly so assertions don't depend on real registry
    contents.
    """
    monkeypatch.setattr(
        gen, "_get_tables_on_page", lambda _page: list(tables)
    )


# ── Required Task 7 scenarios ───────────────────────────────────────────────


class TestRequiredScenarios:
    """Required Task 7 scenarios for _resolve_table_container_anchor()."""

    def test_zero_tables_returns_none(self, gen, monkeypatch):
        """Page with 0 tables -> None."""
        _stub_tables(gen, [], monkeypatch)
        assert gen._resolve_table_container_anchor("Library") is None

    def test_one_table_returns_first_column_label(self, gen, monkeypatch):
        """1 table with columns [{label:'Test Case ID'},{label:'Name'}]
        -> {first_column: 'Test Case ID'}."""
        _stub_tables(gen, [
            _make_table("table_TestCase", ["Test Case ID", "Name"]),
        ], monkeypatch)
        anchor = gen._resolve_table_container_anchor("Library")
        assert anchor == {"first_column": "Test Case ID"}

    def test_two_tables_no_entity_returns_first_and_warns(
        self, gen, monkeypatch, caplog
    ):
        """2 tables, no scenario_entity -> first table's first_column +
        warning logged."""
        _stub_tables(gen, [
            _make_table("table_A", ["Test Case ID", "Name"]),
            _make_table("table_B", ["Account Name", "Balance"]),
        ], monkeypatch)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor("Home")
        assert anchor == {"first_column": "Test Case ID"}
        assert any(
            "[ContainerAnchor]" in rec.message
            and "Home" in rec.message
            and "2 tables" in rec.message
            for rec in caplog.records
        ), (
            "Expected multi-table warning, got: "
            f"{[r.message for r in caplog.records]}"
        )

    def test_two_tables_entity_matches_second_table(self, gen, monkeypatch, caplog):
        """2 tables, scenario_entity matches second table's first_column
        -> second table's first_column returned (no warning)."""
        _stub_tables(gen, [
            _make_table("table_A", ["Test Case ID", "Name"]),
            _make_table("table_B", ["Account Name", "Balance"]),
        ], monkeypatch)
        # "Account" matches "Account Name" (normalized substring)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor(
                "Home", scenario_entity="Account"
            )
        assert anchor == {"first_column": "Account Name"}
        # Entity disambiguation succeeded -> no fallback warning.
        assert not any(
            "[ContainerAnchor]" in rec.message for rec in caplog.records
        ), (
            "Unexpected warning when entity matched: "
            f"{[r.message for r in caplog.records]}"
        )


# ── Anchor value contract: no technical ids ────────────────────────────────


class TestNoTechnicalIds:
    """The anchor value must NEVER use container: 'MainTable' or table_id."""

    def test_anchor_has_only_first_column_key(self, gen, monkeypatch):
        """Anchor dict must contain only the 'first_column' key — no
        'container', 'table_id', or other technical-id keys."""
        _stub_tables(gen, [
            _make_table("MainTable", ["Test Case ID", "Name"]),
        ], monkeypatch)
        anchor = gen._resolve_table_container_anchor("Library")
        assert anchor is not None
        assert set(anchor.keys()) == {"first_column"}
        # Even when table_id happens to be "MainTable", the anchor value
        # must be the column label, not the table_id.
        assert anchor["first_column"] == "Test Case ID"
        assert "MainTable" not in anchor["first_column"]

    def test_anchor_value_is_label_not_table_id(self, gen, monkeypatch):
        """anchor['first_column'] is the column label, never the table_id."""
        _stub_tables(gen, [
            _make_table("table_TestCase", ["Test Case ID"]),
        ], monkeypatch)
        anchor = gen._resolve_table_container_anchor("Library")
        assert anchor is not None
        assert anchor["first_column"] == "Test Case ID"
        assert anchor["first_column"] != "table_TestCase"

    def test_two_tables_anchor_uses_label_not_table_id(self, gen, monkeypatch, caplog):
        """Multi-table scenario: anchor is still a label, not a table_id."""
        _stub_tables(gen, [
            _make_table("table_first", ["First Col"]),
            _make_table("table_second", ["Second Col"]),
        ], monkeypatch)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor("Home")
        assert anchor is not None
        assert anchor["first_column"] in ("First Col", "Second Col")
        assert "table_" not in anchor["first_column"]
        assert anchor["first_column"] not in ("table_first", "table_second")


# ── Entity disambiguation edge cases ────────────────────────────────────────


class TestEntityDisambiguation:
    """Edge cases for scenario_entity matching on multi-table pages."""

    def test_entity_matches_first_table_no_warning(
        self, gen, monkeypatch, caplog
    ):
        """When entity matches the FIRST table, no warning is logged."""
        _stub_tables(gen, [
            _make_table("table_A", ["Test Case ID"]),
            _make_table("table_B", ["Account Name"]),
        ], monkeypatch)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor(
                "Home", scenario_entity="TestCase"
            )
        assert anchor == {"first_column": "Test Case ID"}
        assert not any(
            "[ContainerAnchor]" in rec.message for rec in caplog.records
        )

    def test_entity_matches_no_table_falls_back_to_first_with_warning(
        self, gen, monkeypatch, caplog
    ):
        """When entity matches NO table, fall back to first table +
        warning."""
        _stub_tables(gen, [
            _make_table("table_A", ["Test Case ID"]),
            _make_table("table_B", ["Account Name"]),
        ], monkeypatch)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor(
                "Home", scenario_entity="Nonexistent"
            )
        assert anchor == {"first_column": "Test Case ID"}
        assert any(
            "[ContainerAnchor]" in rec.message for rec in caplog.records
        )

    def test_entity_matching_is_case_insensitive(self, gen, monkeypatch):
        """Entity matching normalizes case — 'testcase' matches
        'Test Case ID'."""
        _stub_tables(gen, [
            _make_table("table_A", ["Account Name"]),
            _make_table("table_B", ["Test Case ID"]),
        ], monkeypatch)
        anchor = gen._resolve_table_container_anchor(
            "Home", scenario_entity="testcase"
        )
        assert anchor == {"first_column": "Test Case ID"}

    def test_entity_matching_ignores_spaces(self, gen, monkeypatch):
        """Entity matching ignores spaces — 'Test Case' matches
        'Test Case ID'."""
        _stub_tables(gen, [
            _make_table("table_A", ["Account Name"]),
            _make_table("table_B", ["Test Case ID"]),
        ], monkeypatch)
        anchor = gen._resolve_table_container_anchor(
            "Home", scenario_entity="Test Case"
        )
        assert anchor == {"first_column": "Test Case ID"}

    def test_empty_entity_string_treated_as_no_entity(
        self, gen, monkeypatch, caplog
    ):
        """Empty scenario_entity string is treated as no entity ->
        first table + warning."""
        _stub_tables(gen, [
            _make_table("table_A", ["Test Case ID"]),
            _make_table("table_B", ["Account Name"]),
        ], monkeypatch)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor(
                "Home", scenario_entity=""
            )
        assert anchor == {"first_column": "Test Case ID"}
        assert any(
            "[ContainerAnchor]" in rec.message for rec in caplog.records
        )

    def test_none_entity_uses_first_table_with_warning(
        self, gen, monkeypatch, caplog
    ):
        """scenario_entity=None on multi-table page -> first table +
        warning."""
        _stub_tables(gen, [
            _make_table("table_A", ["Test Case ID"]),
            _make_table("table_B", ["Account Name"]),
        ], monkeypatch)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor(
                "Home", scenario_entity=None
            )
        assert anchor == {"first_column": "Test Case ID"}
        assert any(
            "[ContainerAnchor]" in rec.message for rec in caplog.records
        )


# ── Edge cases: empty columns ───────────────────────────────────────────────


class TestEmptyColumns:
    """Verify behavior when a table has an empty columns list."""

    def test_single_table_empty_columns_returns_empty_first_column(
        self, gen, monkeypatch
    ):
        """1 table with empty columns -> {first_column: ''} (graceful,
        not crash)."""
        _stub_tables(
            gen, [{"table_id": "table_X", "columns": []}], monkeypatch
        )
        anchor = gen._resolve_table_container_anchor("Library")
        assert anchor == {"first_column": ""}

    def test_multi_table_first_has_empty_columns(
        self, gen, monkeypatch, caplog
    ):
        """2 tables, first has empty columns -> first_column='' +
        warning."""
        _stub_tables(gen, [
            {"table_id": "table_A", "columns": []},
            _make_table("table_B", ["Account Name"]),
        ], monkeypatch)
        with caplog.at_level(logging.WARNING, logger=_LOGGER_NAME):
            anchor = gen._resolve_table_container_anchor("Home")
        assert anchor == {"first_column": ""}


# ── Integration: real _get_tables_on_page (no stub) ────────────────────────


class TestIntegrationWithRealGetTablesOnPage:
    """End-to-end: seed the element_registry cache and let the real
    _get_tables_on_page run, verifying the two methods compose correctly.
    """

    def test_seeded_registry_one_table(self, gen, monkeypatch):
        """Seeding the cache + real _get_tables_on_page -> anchor from
        the first column label."""
        # Reuse the same entry shape as test_p1_has_table_on_page.py.
        col = {
            "element_id": "id_tc",
            "page": "Library",
            "element_type": "table_column",
            "label": "Test Case ID",
            "table_id": "table_TestCase",
        }
        DomainGenerator._element_registry_cache = [col]
        try:
            anchor = gen._resolve_table_container_anchor("Library")
        finally:
            DomainGenerator._element_registry_cache = None
        assert anchor == {"first_column": "Test Case ID"}

    def test_seeded_registry_zero_tables(self, gen, monkeypatch):
        """Seeding the cache with no table_column entries -> None."""
        DomainGenerator._element_registry_cache = [
            {"element_type": "button", "page": "Library", "label": "Save"},
        ]
        try:
            anchor = gen._resolve_table_container_anchor("Library")
        finally:
            DomainGenerator._element_registry_cache = None
        assert anchor is None
