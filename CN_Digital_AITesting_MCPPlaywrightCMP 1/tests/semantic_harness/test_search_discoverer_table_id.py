"""Unit tests for search_discoverer element_registry table_id integration.

Spec: pipeline-execution-bugs-from-log-analysis, Task 4 (§A2).

These tests verify that search_discoverer reads ``table_id`` from
``element_registry.json`` and matches each search box to its target table,
eliminating the 50+ "Could not determine target table" warnings described in
the spec.

Coverage:
    1. _load_element_registry reads table_id from table_column entries.
    2. _load_element_registry falls back to ``container`` when ``table_id``
       is missing (legacy registry).
    3. _load_element_registry returns {} for None / missing file / bad JSON.
    4. _match_table_via_registry: single table -> match.
    5. _match_table_via_registry: multi-table label similarity -> correct.
    6. _match_table_via_registry: no tables -> None.
    7. _match_table_via_registry: empty label -> largest table (best guess).
    8. discover_search_inventory uses registry table_id (no WARNING).
    9. discover_search_inventory does NOT log "Could not determine" when the
       registry provides a table_id.
    10. discover_search_inventory falls back to AST Pattern 5 when the
        registry is unavailable (backward compat).
    11. discover_search_inventory multi-table page: search box matches the
        correct table (not a generic locator).
    12. discover_search_inventory flat layout (no src/pages/): falls back to
        scanning src/ root and produces pages entries keyed by file stem.
    13. discover_search_inventory flat layout fallback logs INFO (no WARNING).
    14. discover_search_inventory nested layout (src/pages/ exists): scan
        root stays src/pages/ — original behavior unchanged.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

# Ensure scripts/ is on sys.path so semantic_harness.* imports resolve.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._25_search_discovery.search_discoverer import (
    _derive_page_name,
    _load_element_registry,
    _match_table_via_registry,
    _normalize_label,
    discover_search_inventory,
)


# ═══════════════════════════════════════════════════════════════════════════
# AST mock helpers — minimal Babel AST fragments for discover_search_inventory
# tests. We mock _run_extractor so no Node.js subprocess is invoked.
# ═══════════════════════════════════════════════════════════════════════════

def _ident(name: str) -> dict:
    return {"type": "JSXIdentifier", "name": name}


def _jsx_member(obj: str, prop: str) -> dict:
    return {
        "type": "JSXMemberExpression",
        "object": {"type": "JSXIdentifier", "name": obj},
        "property": {"type": "JSXIdentifier", "name": prop},
    }


def _str_lit(value: str) -> dict:
    return {"type": "StringLiteral", "value": value}


def _jsx_attr_str(name: str, value: str) -> dict:
    return {
        "type": "JSXAttribute",
        "name": {"type": "JSXIdentifier", "name": name},
        "value": _str_lit(value),
    }


def _jsx_element(tag_name_node: dict, attributes=None, children=None) -> dict:
    return {
        "type": "JSXElement",
        "openingElement": {
            "type": "JSXOpeningElement",
            "name": tag_name_node,
            "attributes": attributes or [],
            "selfClosing": not children,
        },
        "children": children or [],
    }


def _jsx_simple(tag: str, attributes=None, children=None) -> dict:
    return _jsx_element(_ident(tag), attributes, children)


def _make_ast(*body_nodes: dict) -> dict:
    return {"type": "Program", "body": list(body_nodes)}


def _form_item_search_box(
    label: str, form_name: str, placeholder: str = ""
) -> dict:
    """Build a Form.Item + Input search box AST (Pattern 1)."""
    input_attrs = [_jsx_attr_str("placeholder", placeholder)] if placeholder else []
    input_el = _jsx_simple("Input", input_attrs)
    return _jsx_element(
        _jsx_member("Form", "Item"),
        [_jsx_attr_str("label", label), _jsx_attr_str("name", form_name)],
        [input_el],
    )


def _write_registry(tmp_path: Path, entries: list) -> Path:
    """Write a list of element_registry entries to a temp JSON file."""
    registry_path = tmp_path / "element_registry.json"
    registry_path.write_text(
        json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return registry_path


def _make_table_column_entry(
    page: str, label: str, table_id: str, field_name: str = ""
) -> dict:
    """Build a single table_column element_registry entry."""
    return {
        "element_id": "abc123def456",
        "page": page,
        "element_type": "table_column",
        "label": label,
        "field_type": "",
        "field_name": field_name,
        "validators": [],
        "container": table_id,
        "container_anchor": table_id,
        "preconditions": {},
        "source_file": "",
        "source_line_range": "",
        "table_id": table_id,
        "display_only": False,
        "requires_interaction": False,
    }


def _make_fake_frontend(tmp_path: Path) -> Path:
    """Create a minimal fake frontend root with src/pages/ dir.

    discover_search_inventory resolves frontend_root and checks that
    src/pages/ exists. The actual .tsx files are not read (AST comes from
    the _run_extractor mock), but the directory must exist.
    """
    pages_dir = tmp_path / "frontend" / "src" / "pages" / "MyPage"
    pages_dir.mkdir(parents=True)
    (pages_dir / "index.tsx").write_text("// stub", encoding="utf-8")
    return tmp_path / "frontend"


# ═══════════════════════════════════════════════════════════════════════════
# Tests for _load_element_registry
# ═══════════════════════════════════════════════════════════════════════════

class TestLoadElementRegistry:
    """Verify _load_element_registry parses table_id correctly."""

    def test_reads_table_id_from_table_column_entries(self, tmp_path):
        """table_column entries with table_id -> grouped by page/table_id."""
        entries = [
            _make_table_column_entry("Site", "Test Case ID", "site_main_table"),
            _make_table_column_entry("Site", "Test Case Name", "site_main_table"),
            _make_table_column_entry("Site", "Locale", "site_locale_table"),
        ]
        path = _write_registry(tmp_path, entries)

        result = _load_element_registry(path)

        assert "Site" in result
        assert set(result["Site"].keys()) == {"site_main_table", "site_locale_table"}
        assert "Test Case ID" in result["Site"]["site_main_table"]
        assert "Test Case Name" in result["Site"]["site_main_table"]
        assert "Locale" in result["Site"]["site_locale_table"]

    def test_falls_back_to_container_when_table_id_missing(self, tmp_path):
        """Legacy registry without table_id -> use container as table identifier."""
        entry = _make_table_column_entry("Library", "Module", "MainTable")
        entry.pop("table_id")  # simulate legacy registry
        path = _write_registry(tmp_path, [entry])

        result = _load_element_registry(path)

        assert "Library" in result
        assert "MainTable" in result["Library"]
        assert "Module" in result["Library"]["MainTable"]

    def test_returns_empty_for_none_path(self):
        """None path -> empty dict."""
        assert _load_element_registry(None) == {}

    def test_returns_empty_for_missing_file(self, tmp_path):
        """Non-existent file -> empty dict."""
        assert _load_element_registry(tmp_path / "nonexistent.json") == {}

    def test_returns_empty_for_invalid_json(self, tmp_path):
        """Malformed JSON -> empty dict (with warning)."""
        path = tmp_path / "bad.json"
        path.write_text("{not valid json", encoding="utf-8")
        assert _load_element_registry(path) == {}

    def test_returns_empty_for_non_list_json(self, tmp_path):
        """JSON dict (not list) -> empty dict."""
        path = _write_registry(tmp_path, {"not": "a list"})
        assert _load_element_registry(path) == {}

    def test_skips_non_table_column_entries(self, tmp_path):
        """button/form_field entries are ignored."""
        entries = [
            _make_table_column_entry("Site", "Test Case ID", "tbl_1"),
            {
                "element_id": "x",
                "page": "Site",
                "element_type": "button",
                "label": "Search",
                "container": "tbl_1",
                "table_id": "tbl_1",
            },
            {
                "element_id": "y",
                "page": "Site",
                "element_type": "form_field",
                "label": "Keyword",
                "container": "SearchForm",
                "table_id": "SearchForm",
            },
        ]
        path = _write_registry(tmp_path, entries)

        result = _load_element_registry(path)

        assert "Site" in result
        assert list(result["Site"].keys()) == ["tbl_1"]
        assert result["Site"]["tbl_1"] == ["Test Case ID"]

    def test_skips_entries_without_table_id_or_container(self, tmp_path):
        """Entries with neither table_id nor container are dropped."""
        entry = _make_table_column_entry("Site", "Col", "should_be_dropped")
        entry.pop("table_id")
        entry.pop("container")
        path = _write_registry(tmp_path, [entry])

        result = _load_element_registry(path)

        assert result == {}


# ═══════════════════════════════════════════════════════════════════════════
# Tests for _match_table_via_registry
# ═══════════════════════════════════════════════════════════════════════════

class TestMatchTableViaRegistry:
    """Verify _match_table_via_registry selection logic."""

    def test_single_table_returns_it(self):
        """One table on the page -> return its table_id."""
        page_tables = {"only_table": ["Col A", "Col B"]}
        result = _match_table_via_registry("anything", "", page_tables)
        assert result == "only_table"

    def test_multi_table_exact_label_match(self):
        """Multiple tables, search box label matches a column -> correct table."""
        page_tables = {
            "users_table": ["User Name", "Email", "Role"],
            "cases_table": ["Test Case ID", "Test Case Name", "Module"],
        }
        # "Test Case ID" is a column in cases_table
        result = _match_table_via_registry("Test Case ID", "", page_tables)
        assert result == "cases_table"

    def test_multi_table_placeholder_match(self):
        """Match via placeholder when label is empty."""
        page_tables = {
            "users_table": ["User Name", "Email"],
            "cases_table": ["Test Case ID", "Module"],
        }
        result = _match_table_via_registry("", "Test Case ID", page_tables)
        assert result == "cases_table"

    def test_multi_table_substring_match(self):
        """Substring match (box term contains column label) -> correct table."""
        page_tables = {
            "users_table": ["Name", "Email"],
            "cases_table": ["Test Case ID", "Module"],
        }
        # "test case id search" contains "test case id"
        result = _match_table_via_registry("test case id search", "", page_tables)
        assert result == "cases_table"

    def test_multi_table_no_match_returns_largest_table(self):
        """No label overlap -> return the largest table (best guess)."""
        page_tables = {
            "small_table": ["A"],
            "big_table": ["X", "Y", "Z", "W"],
        }
        result = _match_table_via_registry("nonexistent", "", page_tables)
        # big_table has 4 columns vs small_table's 1 -> tie-breaker picks big
        assert result == "big_table"

    def test_no_tables_returns_none(self):
        """Empty page_tables -> None."""
        assert _match_table_via_registry("anything", "", {}) is None

    def test_empty_label_multi_table_returns_largest(self):
        """Empty label + empty placeholder -> largest table (best guess)."""
        page_tables = {
            "t1": ["A"],
            "t2": ["B", "C", "D"],
        }
        result = _match_table_via_registry("", "", page_tables)
        assert result == "t2"

    def test_exact_match_beats_substring_match(self):
        """Exact column match scores higher than substring match."""
        page_tables = {
            # substring match: "id" in "Test Case ID"
            "substring_table": ["Test Case ID", "Name"],
            # exact match: "Module" == "Module"
            "exact_table": ["Module", "Priority"],
        }
        result = _match_table_via_registry("Module", "", page_tables)
        assert result == "exact_table"


# ═══════════════════════════════════════════════════════════════════════════
# Tests for _normalize_label
# ═══════════════════════════════════════════════════════════════════════════

class TestNormalizeLabel:
    """Verify _normalize_label collapses whitespace and lowercases."""

    def test_lowercases_and_strips(self):
        assert _normalize_label("  Hello World  ") == "hello world"

    def test_collapses_internal_whitespace(self):
        assert _normalize_label("Test   Case\tID") == "test case id"

    def test_empty_string(self):
        assert _normalize_label("") == ""


# ═══════════════════════════════════════════════════════════════════════════
# Tests for discover_search_inventory integration with element_registry
# ═══════════════════════════════════════════════════════════════════════════

class TestDiscoverSearchInventoryRegistryIntegration:
    """Verify discover_search_inventory uses element_registry table_id."""

    @staticmethod
    def _mock_extractor_output(label: str, form_name: str, placeholder: str = ""):
        """Build the dict returned by _run_extractor for one file."""
        ast = _make_ast(_form_item_search_box(label, form_name, placeholder))
        return {
            "files": [
                {
                    "path": "MyPage/index.tsx",
                    "has_search_keywords": True,
                    "ast": ast,
                }
            ]
        }

    def test_uses_registry_table_id_no_warning(
        self, tmp_path, caplog
    ):
        """Registry has table_id -> search box gets it, no WARNING logged."""
        import logging

        frontend_root = _make_fake_frontend(tmp_path)
        registry_entries = [
            _make_table_column_entry("MyPage", "Test Case ID", "mypage_main_table"),
            _make_table_column_entry("MyPage", "Test Case Name", "mypage_main_table"),
        ]
        registry_path = _write_registry(tmp_path, registry_entries)
        mock_output = self._mock_extractor_output(
            "Test Case ID", "testCaseId", "Test Case ID"
        )

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ):
            with caplog.at_level(logging.WARNING, logger="semantic_harness._25_search_discovery.search_discoverer"):
                inventory = discover_search_inventory(
                    frontend_root, "testing_coworker",
                    element_registry_path=registry_path,
                )

        page = inventory["pages"]["MyPage"]
        assert page["has_search"] is True
        assert len(page["search_boxes"]) == 1
        box = page["search_boxes"][0]
        assert box["target_table_id"] == "mypage_main_table"
        # No "Could not determine target table" warning should be logged
        warnings = [
            r for r in caplog.records
            if "Could not determine target table" in r.getMessage()
        ]
        assert warnings == [], (
            f"Expected no 'Could not determine' warning, got: "
            f"{[r.getMessage() for r in warnings]}"
        )

    def test_multi_table_matches_correct_table(self, tmp_path):
        """Multi-table page: search box matches the correct table, not generic."""
        frontend_root = _make_fake_frontend(tmp_path)
        registry_entries = [
            _make_table_column_entry("MyPage", "User Name", "users_table"),
            _make_table_column_entry("MyPage", "Email", "users_table"),
            _make_table_column_entry("MyPage", "Test Case ID", "cases_table"),
            _make_table_column_entry("MyPage", "Module", "cases_table"),
        ]
        registry_path = _write_registry(tmp_path, registry_entries)
        mock_output = self._mock_extractor_output(
            "Test Case ID", "testCaseId", "Test Case ID"
        )

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ):
            inventory = discover_search_inventory(
                frontend_root, "testing_coworker",
                element_registry_path=registry_path,
            )

        box = inventory["pages"]["MyPage"]["search_boxes"][0]
        assert box["target_table_id"] == "cases_table"
        assert box["target_table_id"] != "users_table"

    def test_falls_back_to_ast_pattern5_when_no_registry(self, tmp_path):
        """No element_registry_path -> fall back to AST Pattern 5."""
        frontend_root = _make_fake_frontend(tmp_path)
        # AST with a single Table with id -> Pattern 5 should find it
        table = _jsx_simple("Table", [_jsx_attr_str("id", "ast_table_id")])
        ast = _make_ast(_form_item_search_box("X", "x", "X"), table)
        mock_output = {
            "files": [
                {
                    "path": "MyPage/index.tsx",
                    "has_search_keywords": True,
                    "ast": ast,
                }
            ]
        }

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ):
            inventory = discover_search_inventory(
                frontend_root, "testing_coworker",
                element_registry_path=None,  # no registry
            )

        box = inventory["pages"]["MyPage"]["search_boxes"][0]
        assert box["target_table_id"] == "ast_table_id"

    def test_falls_back_to_ast_when_registry_has_no_page_data(self, tmp_path):
        """Registry exists but has no data for the page -> AST fallback."""
        frontend_root = _make_fake_frontend(tmp_path)
        # Registry has data for a different page
        registry_entries = [
            _make_table_column_entry("OtherPage", "Col", "other_table"),
        ]
        registry_path = _write_registry(tmp_path, registry_entries)

        table = _jsx_simple("Table", [_jsx_attr_str("id", "ast_fallback")])
        ast = _make_ast(_form_item_search_box("X", "x", "X"), table)
        mock_output = {
            "files": [
                {
                    "path": "MyPage/index.tsx",
                    "has_search_keywords": True,
                    "ast": ast,
                }
            ]
        }

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ):
            inventory = discover_search_inventory(
                frontend_root, "testing_coworker",
                element_registry_path=registry_path,
            )

        box = inventory["pages"]["MyPage"]["search_boxes"][0]
        assert box["target_table_id"] == "ast_fallback"

    def test_warning_logged_when_both_registry_and_ast_fail(self, tmp_path, caplog):
        """Both registry and AST Pattern 5 fail -> WARNING is logged."""
        import logging

        frontend_root = _make_fake_frontend(tmp_path)
        # Registry has data but for a different page; AST has no Table
        registry_entries = [
            _make_table_column_entry("OtherPage", "Col", "other_table"),
        ]
        registry_path = _write_registry(tmp_path, registry_entries)
        # AST with no Table element -> Pattern 5 returns None
        ast = _make_ast(_form_item_search_box("X", "x", "X"))
        mock_output = {
            "files": [
                {
                    "path": "MyPage/index.tsx",
                    "has_search_keywords": True,
                    "ast": ast,
                }
            ]
        }

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ):
            with caplog.at_level(logging.WARNING, logger="semantic_harness._25_search_discovery.search_discoverer"):
                inventory = discover_search_inventory(
                    frontend_root, "testing_coworker",
                    element_registry_path=registry_path,
                )

        box = inventory["pages"]["MyPage"]["search_boxes"][0]
        assert box["target_table_id"] is None
        warnings = [
            r for r in caplog.records
            if "Could not determine target table" in r.getMessage()
        ]
        assert len(warnings) == 1
        assert "X" in warnings[0].getMessage()

    def test_registry_priority_over_ast_pattern5(self, tmp_path):
        """When both registry and AST could match, registry wins."""
        frontend_root = _make_fake_frontend(tmp_path)
        registry_entries = [
            _make_table_column_entry("MyPage", "Test Case ID", "registry_table"),
        ]
        registry_path = _write_registry(tmp_path, registry_entries)
        # AST has a Table with a DIFFERENT id -> should NOT be used
        table = _jsx_simple("Table", [_jsx_attr_str("id", "ast_table")])
        ast = _make_ast(_form_item_search_box("Test Case ID", "testCaseId"), table)
        mock_output = {
            "files": [
                {
                    "path": "MyPage/index.tsx",
                    "has_search_keywords": True,
                    "ast": ast,
                }
            ]
        }

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ):
            inventory = discover_search_inventory(
                frontend_root, "testing_coworker",
                element_registry_path=registry_path,
            )

        box = inventory["pages"]["MyPage"]["search_boxes"][0]
        # Registry table_id wins over AST Pattern 5
        assert box["target_table_id"] == "registry_table"


# ═══════════════════════════════════════════════════════════════════════════
# Tests for _derive_page_name (nested vs flat layouts)
# ═══════════════════════════════════════════════════════════════════════════

class TestDerivePageName:
    """Verify page name derivation for both source layouts."""

    def test_nested_layout_uses_first_directory_segment(self):
        """Nested layout (scan root = src/pages/): page name is the first dir."""
        assert _derive_page_name("TestSuite/index.tsx") == "TestSuite"
        assert _derive_page_name("TestSuite/List.tsx") == "TestSuite"
        assert (
            _derive_page_name("TestSuite/components/SearchPanel/SearchPanel.tsx")
            == "TestSuite"
        )
        assert _derive_page_name("Home/index.tsx") == "Home"

    def test_nested_layout_default_flag(self):
        """flat_layout defaults to False (backward compatible signature)."""
        assert _derive_page_name("MyPage/index.tsx") == "MyPage"

    def test_flat_layout_uses_file_stem(self):
        """Flat layout (scan root = src/): page name is the file name stem."""
        assert _derive_page_name("Dashboard.tsx", flat_layout=True) == "Dashboard"
        assert _derive_page_name("Historical.tsx", flat_layout=True) == "Historical"
        assert _derive_page_name("Pipeline.tsx", flat_layout=True) == "Pipeline"


# ═══════════════════════════════════════════════════════════════════════════
# Tests for flat-layout fallback (no src/pages/ subdirectory)
# ═══════════════════════════════════════════════════════════════════════════

class TestDiscoverSearchInventoryFlatLayout:
    """Verify discover_search_inventory handles flat source layouts.

    Projects like DealForce keep page components directly under src/
    (App.tsx, Dashboard.tsx, ...) with no pages/ subdirectory. The
    discoverer must fall back to scanning src/ (INFO log, no WARNING) and
    key pages by the file name stem.
    """

    @staticmethod
    def _make_flat_frontend(tmp_path: Path) -> Path:
        """Create a flat frontend root: page .tsx files directly in src/."""
        src_dir = tmp_path / "frontend" / "src"
        src_dir.mkdir(parents=True)
        (src_dir / "Dashboard.tsx").write_text(
            "import { Input } from 'antd';\n"
            "export default function Dashboard() {\n"
            "  return <Input placeholder='Search deals' />;\n"
            "}\n",
            encoding="utf-8",
        )
        return tmp_path / "frontend"

    @staticmethod
    def _flat_extractor_output() -> dict:
        """Extractor output for a flat src/ scan (rel paths under src/)."""
        ast = _make_ast(
            _form_item_search_box("Keyword", "keyword", "Search deals"),
            _jsx_simple("Table", [_jsx_attr_str("id", "deals_table")]),
        )
        return {
            "files": [
                {"path": "Dashboard.tsx", "has_search_keywords": True, "ast": ast},
            ]
        }

    def test_flat_layout_produces_pages_entries(self, tmp_path):
        """No src/pages/ -> flat scan of src/ yields a 'Dashboard' page."""
        frontend_root = self._make_flat_frontend(tmp_path)

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=self._flat_extractor_output(),
        ) as mock_extractor:
            inventory = discover_search_inventory(frontend_root, "dealforce")

        # Fallback scanned src/, not the missing src/pages/
        scan_root = Path(mock_extractor.call_args[0][1])
        assert scan_root == frontend_root.resolve() / "src"

        # Non-empty pages keyed by the file name stem
        assert inventory["pages"], "flat layout must produce pages entries"
        assert "Dashboard" in inventory["pages"]
        page = inventory["pages"]["Dashboard"]
        assert page["has_search"] is True
        assert len(page["search_boxes"]) == 1
        box = page["search_boxes"][0]
        assert box["placeholder"] == "Search deals"
        assert box["target_table_id"] == "deals_table"

    def test_flat_layout_fallback_logs_info_not_warning(self, tmp_path, caplog):
        """Fallback logs INFO 'falling back to flat scan', never WARNING."""
        import logging

        frontend_root = self._make_flat_frontend(tmp_path)

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=self._flat_extractor_output(),
        ):
            with caplog.at_level(
                logging.INFO,
                logger="semantic_harness._25_search_discovery.search_discoverer",
            ):
                discover_search_inventory(frontend_root, "dealforce")

        infos = [
            r.getMessage() for r in caplog.records
            if r.levelno == logging.INFO
        ]
        assert any(
            "falling back to flat scan of" in m for m in infos
        ), f"Expected flat-scan INFO log, got: {infos}"
        warnings_ = [
            r for r in caplog.records
            if r.levelno >= logging.WARNING
        ]
        assert warnings_ == [], (
            f"Flat fallback must not log WARNING, got: "
            f"{[r.getMessage() for r in warnings_]}"
        )

    def test_flat_layout_skips_subdirectory_files(self, tmp_path):
        """Flat layout: files in subdirectories are not page components."""
        frontend_root = self._make_flat_frontend(tmp_path)
        mock_output = {
            "files": [
                {"path": "Dashboard.tsx", "has_search_keywords": False},
                {"path": "components/SearchBar.tsx", "has_search_keywords": False},
                {"path": "hooks/useSearch.ts", "has_search_keywords": False},
            ]
        }

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ):
            inventory = discover_search_inventory(frontend_root, "dealforce")

        assert set(inventory["pages"].keys()) == {"Dashboard"}
        assert inventory["pages"]["Dashboard"]["has_search"] is False

    def test_flat_layout_when_frontend_root_is_src_dir(self, tmp_path):
        """frontend_root IS the source dir (no src/ subdir) -> scanned directly."""
        src_dir = tmp_path / "web" / "src"
        src_dir.mkdir(parents=True)
        (src_dir / "Dashboard.tsx").write_text("// stub", encoding="utf-8")

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=self._flat_extractor_output(),
        ) as mock_extractor:
            inventory = discover_search_inventory(src_dir, "dealforce")

        scan_root = Path(mock_extractor.call_args[0][1])
        assert scan_root == src_dir.resolve()
        assert "Dashboard" in inventory["pages"]

    def test_nested_layout_unchanged_when_pages_dir_exists(self, tmp_path):
        """src/pages/ exists -> scan root stays src/pages/ (no fallback)."""
        frontend_root = _make_fake_frontend(tmp_path)  # src/pages/MyPage/index.tsx
        ast = _make_ast(
            _form_item_search_box("Keyword", "keyword", "Search"),
            _jsx_simple("Table", [_jsx_attr_str("id", "t1")]),
        )
        mock_output = {
            "files": [
                {
                    "path": "MyPage/index.tsx",
                    "has_search_keywords": True,
                    "ast": ast,
                }
            ]
        }

        with patch(
            "semantic_harness._25_search_discovery.search_discoverer._run_extractor",
            return_value=mock_output,
        ) as mock_extractor:
            inventory = discover_search_inventory(frontend_root, "testing_coworker")

        # Extractor still receives src/pages/ as the scan root
        scan_root = Path(mock_extractor.call_args[0][1])
        assert scan_root == frontend_root.resolve() / "src" / "pages"
        # Page name still derived from the first directory segment
        assert "MyPage" in inventory["pages"]
        assert inventory["pages"]["MyPage"]["has_search"] is True
