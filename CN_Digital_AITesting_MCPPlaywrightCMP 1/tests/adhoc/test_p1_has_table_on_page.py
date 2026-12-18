"""P1-Task6 (2026-08-07): Unit tests for _has_table_on_page / _get_tables_on_page.

Verifies that DomainGenerator can detect whether a page has at least one
table in element_registry.json. This is the foundation for Task 8's
_build_select_row_step() gate — generating a "select row" step for a
table-less page (e.g. Intent/Prd/RunPass) causes "No row found" failures
at execution time.

Tested methods (on DomainGenerator base class):
  - _load_element_registry() — cached loader with graceful degradation
  - _get_tables_on_page(page_name) — returns tables grouped by table_id
  - _has_table_on_page(page_name) — True if >=1 table exists for the page

Required scenarios (per Task 6 spec):
  - 0 table_column entries for a page -> False
  - 1 table_column entry -> True
  - 2 table_column entries (same table_id) -> True
  - 2 table_column entries (different table_ids) -> True, _get_tables_on_page
    returns 2 tables

Additional coverage:
  - Graceful degradation: missing/empty registry -> False + warning logged
  - Non-table element_types (button/input) are ignored
  - table_id grouping preserves column order
  - Page name matching is exact (not substring)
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


# ── Fixtures ────────────────────────────────────────────────────────────────


def _make_column_entry(
    page: str,
    label: str,
    table_id: str,
    field_name: str = "",
) -> Dict[str, Any]:
    """Build a minimal element_registry table_column entry for testing."""
    return {
        "element_id": f"id_{label}_{table_id}",
        "page": page,
        "element_type": "table_column",
        "label": label,
        "field_type": "",
        "field_name": field_name,
        "validators": [],
        "container": "TableModal",
        "container_anchor": "TableModal",
        "preconditions": {"requires_project": True},
        "source_file": "",
        "source_line_range": "",
        "table_id": table_id,
        "display_only": True,
        "requires_interaction": False,
        "runtime_visible": False,
        "runtime_enabled": False,
        "runtime_in_modal": False,
        "runtime_modal_trigger": "",
        "loading_timeout": False,
        "context_missing": False,
        "dna_mismatch": False,
        "mismatch_detail": "",
        "runtime_columns_missing": False,
        "missing_columns": [],
    }


def _make_button_entry(page: str, label: str) -> Dict[str, Any]:
    """Build a non-table entry to verify filtering by element_type."""
    return {
        "element_id": f"btn_{label}_{page}",
        "page": page,
        "element_type": "button",
        "label": label,
        "table_id": "",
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
    """Fresh DomainGenerator instance with a clean element-registry cache.

    The cache is a class-level attribute shared across all subclasses, so it
    MUST be reset between tests to avoid cross-test contamination.
    """
    DomainGenerator._element_registry_cache = None
    yield _DummyDomain()
    DomainGenerator._element_registry_cache = None


def _seed_registry(gen: _DummyDomain, entries: List[Dict[str, Any]]) -> None:
    """Pre-populate the element-registry cache with controlled entries.

    This bypasses file I/O so tests don't depend on the real
    element_registry.json contents.
    """
    DomainGenerator._element_registry_cache = entries


# ── _has_table_on_page: required scenarios ──────────────────────────────────


class TestHasTableOnPage:
    """Required Task 6 scenarios for _has_table_on_page()."""

    def test_zero_table_columns_returns_false(self, gen: _DummyDomain):
        """Page with 0 table_column entries -> False."""
        _seed_registry(gen, [
            _make_button_entry("Library", "New Library"),
            _make_button_entry("Library", "Save"),
        ])
        assert gen._has_table_on_page("Library") is False

    def test_one_table_column_returns_true(self, gen: _DummyDomain):
        """Page with 1 table_column entry -> True."""
        _seed_registry(gen, [
            _make_button_entry("Library", "New Library"),
            _make_column_entry("Library", "Test Case ID", "table_TestCase"),
        ])
        assert gen._has_table_on_page("Library") is True

    def test_two_columns_same_table_id_returns_true(self, gen: _DummyDomain):
        """Page with 2 table_column entries (same table_id) -> True.

        Both columns belong to one table, so the page has 1 table.
        """
        _seed_registry(gen, [
            _make_column_entry("Library", "Test Case ID", "table_TestCase"),
            _make_column_entry("Library", "Test Case Name", "table_TestCase"),
        ])
        assert gen._has_table_on_page("Library") is True

    def test_two_columns_different_table_ids_returns_true(self, gen: _DummyDomain):
        """Page with 2 table_column entries (different table_ids) -> True.

        Two distinct tables on the page.
        """
        _seed_registry(gen, [
            _make_column_entry("Home", "Test ID", "table_TestID"),
            _make_column_entry("Home", "Account Name", "table_Account"),
        ])
        assert gen._has_table_on_page("Home") is True


# ── _get_tables_on_page: grouping behavior ──────────────────────────────────


class TestGetTablesOnPage:
    """Required Task 6 scenarios for _get_tables_on_page() grouping."""

    def test_zero_columns_returns_empty_list(self, gen: _DummyDomain):
        """No table_column entries -> empty list."""
        _seed_registry(gen, [_make_button_entry("Library", "Save")])
        assert gen._get_tables_on_page("Library") == []

    def test_one_column_returns_one_table(self, gen: _DummyDomain):
        """1 table_column -> 1 table dict with that column."""
        col = _make_column_entry("Library", "Test Case ID", "table_TestCase")
        _seed_registry(gen, [col])
        tables = gen._get_tables_on_page("Library")
        assert len(tables) == 1
        assert tables[0]["table_id"] == "table_TestCase"
        assert tables[0]["columns"] == [col]

    def test_two_columns_same_table_id_grouped_into_one_table(self, gen: _DummyDomain):
        """2 columns with same table_id -> 1 table with 2 columns."""
        col1 = _make_column_entry("Library", "Test Case ID", "table_TestCase")
        col2 = _make_column_entry("Library", "Test Case Name", "table_TestCase")
        _seed_registry(gen, [col1, col2])
        tables = gen._get_tables_on_page("Library")
        assert len(tables) == 1
        assert tables[0]["table_id"] == "table_TestCase"
        assert tables[0]["columns"] == [col1, col2]

    def test_two_columns_different_table_ids_return_two_tables(self, gen: _DummyDomain):
        """2 columns with different table_ids -> 2 tables, each with 1 column.

        This is the required Task 6 scenario: _get_tables_on_page returns 2
        tables when there are 2 distinct table_ids.
        """
        col1 = _make_column_entry("Home", "Test ID", "table_TestID")
        col2 = _make_column_entry("Home", "Account Name", "table_Account")
        _seed_registry(gen, [col1, col2])
        tables = gen._get_tables_on_page("Home")
        assert len(tables) == 2
        # First-seen order preserved
        assert tables[0]["table_id"] == "table_TestID"
        assert tables[0]["columns"] == [col1]
        assert tables[1]["table_id"] == "table_Account"
        assert tables[1]["columns"] == [col2]

    def test_column_order_preserved_within_table(self, gen: _DummyDomain):
        """Columns within a table preserve their first-seen order."""
        col1 = _make_column_entry("Library", "Col A", "table_X")
        col2 = _make_column_entry("Library", "Col B", "table_X")
        col3 = _make_column_entry("Library", "Col C", "table_X")
        _seed_registry(gen, [col1, col2, col3])
        tables = gen._get_tables_on_page("Library")
        assert len(tables) == 1
        assert [c["label"] for c in tables[0]["columns"]] == ["Col A", "Col B", "Col C"]

    def test_interleaved_table_ids_keep_first_seen_order(self, gen: _DummyDomain):
        """When table_ids are interleaved, the table order follows first
        appearance of each table_id."""
        col_a1 = _make_column_entry("Home", "A1", "table_A")
        col_b1 = _make_column_entry("Home", "B1", "table_B")
        col_a2 = _make_column_entry("Home", "A2", "table_A")
        _seed_registry(gen, [col_a1, col_b1, col_a2])
        tables = gen._get_tables_on_page("Home")
        assert len(tables) == 2
        assert tables[0]["table_id"] == "table_A"
        assert [c["label"] for c in tables[0]["columns"]] == ["A1", "A2"]
        assert tables[1]["table_id"] == "table_B"
        assert [c["label"] for c in tables[1]["columns"]] == ["B1"]


# ── Filtering: element_type and page ────────────────────────────────────────


class TestFiltering:
    """Verify _get_tables_on_page filters by element_type and page correctly."""

    def test_button_entries_are_ignored(self, gen: _DummyDomain):
        """Non-table_column entries (button/input/...) must not count as tables."""
        _seed_registry(gen, [
            _make_button_entry("Library", "New Library"),
            _make_button_entry("Library", "Delete"),
        ])
        assert gen._get_tables_on_page("Library") == []
        assert gen._has_table_on_page("Library") is False

    def test_mixed_entry_types_only_tables_counted(self, gen: _DummyDomain):
        """A page with buttons + 1 table_column has exactly 1 table."""
        _seed_registry(gen, [
            _make_button_entry("Library", "New Library"),
            _make_column_entry("Library", "Test Case ID", "table_TestCase"),
            _make_button_entry("Library", "Save"),
        ])
        tables = gen._get_tables_on_page("Library")
        assert len(tables) == 1
        assert tables[0]["table_id"] == "table_TestCase"

    def test_page_matching_is_exact_not_substring(self, gen: _DummyDomain):
        """Page name matching must be exact — 'Lib' must not match 'Library'."""
        _seed_registry(gen, [
            _make_column_entry("Library", "Test Case ID", "table_TestCase"),
        ])
        assert gen._has_table_on_page("Library") is True
        assert gen._has_table_on_page("Lib") is False
        assert gen._has_table_on_page("Library ") is False
        assert gen._has_table_on_page("library") is False  # case-sensitive

    def test_other_pages_columns_are_ignored(self, gen: _DummyDomain):
        """table_column entries for OTHER pages must not count."""
        _seed_registry(gen, [
            _make_column_entry("Home", "Test ID", "table_TestID"),
            _make_column_entry("Account", "Account Name", "table_Account"),
        ])
        # Library has no tables even though Home and Account do
        assert gen._has_table_on_page("Library") is False
        assert gen._has_table_on_page("Home") is True
        assert gen._has_table_on_page("Account") is True


# ── Graceful degradation: missing / empty / corrupt registry ────────────────


class TestGracefulDegradation:
    """Verify _has_table_on_page handles missing/empty registry gracefully."""

    def test_empty_registry_returns_false(self, gen: _DummyDomain):
        """Empty element_registry (no entries) -> False, no exception."""
        _seed_registry(gen, [])
        assert gen._has_table_on_page("Library") is False
        assert gen._get_tables_on_page("Library") == []

    def test_missing_file_returns_false_and_logs_warning(self, gen: _DummyDomain, caplog):
        """When element_registry.json is missing, _load_element_registry
        returns [] and logs a warning."""
        # Cache is None -> _load_element_registry will try to read the file.
        # Point _HARNESS_DIR at a path where element_registry.json does not
        # exist by monkeypatching the module-level constant.
        import semantic_harness._60_generator.case_matrix_generators as mod

        original_harness_dir = mod._HARNESS_DIR
        mod._HARNESS_DIR = Path("__nonexistent_dir_for_p1_task6_test__")
        try:
            DomainGenerator._element_registry_cache = None
            with caplog.at_level(logging.WARNING, logger=mod.logger.name):
                result = gen._has_table_on_page("Library")
            assert result is False
            # A warning must be logged (graceful degradation contract)
            assert any(
                "element_registry.json" in rec.message
                and ("not found" in rec.message or "Could not load" in rec.message)
                for rec in caplog.records
            ), f"Expected missing-registry warning, got: {[r.message for r in caplog.records]}"
        finally:
            mod._HARNESS_DIR = original_harness_dir
            DomainGenerator._element_registry_cache = None

    def test_corrupt_json_returns_empty_and_logs_warning(self, gen: _DummyDomain, caplog, tmp_path):
        """Corrupt element_registry.json -> empty list + warning, no exception."""
        import semantic_harness._60_generator.case_matrix_generators as mod

        corrupt_file = tmp_path / "element_registry.json"
        corrupt_file.write_text("{ this is not valid json", encoding="utf-8")

        original_harness_dir = mod._HARNESS_DIR
        mod._HARNESS_DIR = tmp_path
        try:
            DomainGenerator._element_registry_cache = None
            with caplog.at_level(logging.WARNING, logger=mod.logger.name):
                registry = gen._load_element_registry()
            assert registry == []
            assert any(
                "Could not load element_registry.json" in rec.message
                for rec in caplog.records
            ), f"Expected corrupt-registry warning, got: {[r.message for r in caplog.records]}"
        finally:
            mod._HARNESS_DIR = original_harness_dir
            DomainGenerator._element_registry_cache = None

    def test_non_list_json_returns_empty_and_logs_warning(self, gen: _DummyDomain, caplog, tmp_path):
        """element_registry.json that is a dict (not a list) -> empty + warning."""
        import semantic_harness._60_generator.case_matrix_generators as mod

        non_list_file = tmp_path / "element_registry.json"
        non_list_file.write_text('{"not": "a list"}', encoding="utf-8")

        original_harness_dir = mod._HARNESS_DIR
        mod._HARNESS_DIR = tmp_path
        try:
            DomainGenerator._element_registry_cache = None
            with caplog.at_level(logging.WARNING, logger=mod.logger.name):
                registry = gen._load_element_registry()
            assert registry == []
            assert any(
                "is not a list" in rec.message for rec in caplog.records
            ), f"Expected not-a-list warning, got: {[r.message for r in caplog.records]}"
        finally:
            mod._HARNESS_DIR = original_harness_dir
            DomainGenerator._element_registry_cache = None


# ── Caching behavior ────────────────────────────────────────────────────────


class TestCaching:
    """Verify the element-registry cache is populated and reused."""

    def test_cache_populated_after_first_load(self, gen: _DummyDomain, tmp_path):
        """After _load_element_registry, the cache attribute is set."""
        import semantic_harness._60_generator.case_matrix_generators as mod

        registry_file = tmp_path / "element_registry.json"
        registry_file.write_text("[]", encoding="utf-8")

        original_harness_dir = mod._HARNESS_DIR
        mod._HARNESS_DIR = tmp_path
        try:
            DomainGenerator._element_registry_cache = None
            assert DomainGenerator._element_registry_cache is None
            gen._load_element_registry()
            assert DomainGenerator._element_registry_cache == []
        finally:
            mod._HARNESS_DIR = original_harness_dir
            DomainGenerator._element_registry_cache = None

    def test_cache_reused_on_second_call(self, gen: _DummyDomain):
        """Second call returns the cached list without re-reading the file."""
        seeded = [_make_column_entry("Library", "Col", "table_X")]
        _seed_registry(gen, seeded)
        # First call
        first = gen._load_element_registry()
        # Mutate the cache to prove the second call returns the SAME object
        # (not a fresh copy from disk).
        first.append({"element_type": "button", "page": "Library", "label": "X"})
        second = gen._load_element_registry()
        assert second is first  # same object reference — cache hit
        assert len(second) == 2  # includes the mutation

    def test_cache_shared_across_instances(self, gen: _DummyDomain):
        """Cache is a class-level attribute — shared across instances."""
        _seed_registry(gen, [_make_column_entry("Library", "Col", "table_X")])
        # A new instance sees the same cache
        gen2 = _DummyDomain()
        assert gen2._has_table_on_page("Library") is True
