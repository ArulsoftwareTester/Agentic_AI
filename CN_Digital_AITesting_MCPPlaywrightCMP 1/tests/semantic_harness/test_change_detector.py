"""Unit tests for _90_pipeline/change_detector.py (Task 11.5).

Validates the ``change_impact_report`` contract emitted by ``detect_changes``
against the SubTask 11.2 acceptance criteria (a)-(i): no-op diff, route
inventory add/remove, label text change, API endpoint add/remove, API
validation rule change, and the report schema.

Tests are hermetic -- no DB or filesystem access. The ``conftest.py`` in
this directory prepends ``scripts/`` to ``sys.path`` so the
``semantic_harness`` package imports resolve.
"""
from __future__ import annotations

import pytest

from semantic_harness._90_pipeline.change_detector import (
    detect_changes,
    _compute_md5,
    _diff_route_inventory,
    _diff_label_registry,
    _diff_route_handlers,
)


# -- Test data builders (static_probe_results-shaped dicts) ---------------


def _make_route(page_name, path="/test"):
    return {
        "page_name": page_name,
        "path": path,
        "component_import": "",
        "in_menu": False,
        "menu_path": "",
    }


def _make_label(page_name, label, element_type="button", container=""):
    return {
        "page_name": page_name,
        "label": label,
        "label_type": "button",
        "element_type": element_type,
        "container": container,
    }


def _make_handler(path, method="GET"):
    return {
        "path": path,
        "http_method": method,
        "controller": "TestCtrl",
        "action": "TestAction",
    }


def _make_api_contract(path, method="POST", validation_rules=None, controller="TestCtrl"):
    # api_contracts use the ``method`` field (not ``http_method``).
    return {
        "path": path,
        "method": method,
        "validation_rules": validation_rules or [],
        "controller": controller,
    }


def _make_registry(routes=None, labels=None, menus=None, handlers=None, contracts=None):
    return {
        "route_inventory": routes or [],
        "label_registry": labels or [],
        "menu_items": menus or [],
        "route_handlers": handlers or [],
        "api_contracts": contracts or [],
    }


# -- Acceptance criterion (a): no-op when registries are identical --------


class TestDetectChangesNoOp:
    def test_identical_registries_produce_empty_report(self):
        # (a) Identical old/new registries yield an empty report.
        base = _make_registry(
            routes=[_make_route("Home", "/home")],
            labels=[_make_label("Home", "Submit", element_type="button")],
            handlers=[_make_handler("/api/users", "GET")],
        )
        report = detect_changes(base, base)
        assert report["added_pages"] == []
        assert report["removed_pages"] == []
        assert report["modified_elements"] == []
        assert report["affected_case_ids"] == []

    def test_identical_registries_have_matching_hashes(self):
        # When old == new the two fingerprints must be equal and non-empty.
        base = _make_registry(routes=[_make_route("Home", "/home")])
        report = detect_changes(base, base)
        assert report["last_run_hash"] == report["current_run_hash"]
        assert report["last_run_hash"]
        assert len(report["last_run_hash"]) == 32  # md5 hex digest length


# -- Acceptance criteria (b)/(c): route_inventory diff ------------------


class TestRouteInventoryDiff:
    def test_new_route_added(self):
        # (b) New route -> added_pages contains the new page name.
        old = [_make_route("OldPage", "/old")]
        new = [_make_route("OldPage", "/old"), _make_route("NewPage", "/new")]
        added, removed = _diff_route_inventory(old, new)
        assert "NewPage" in added
        assert removed == []

    def test_route_removed(self):
        # (c) Removed route -> removed_pages contains the removed page name.
        old = [_make_route("PageA", "/a"), _make_route("PageB", "/b")]
        new = [_make_route("PageA", "/a")]
        added, removed = _diff_route_inventory(old, new)
        assert "PageB" in removed
        assert added == []

    def test_route_path_changed_same_page(self):
        # Same page_name with a different path must not surface as an
        # add/remove: _diff_route_inventory keys only on page_name, so a
        # path-only change is a no-op for this dimension.
        old = [_make_route("TestPage", "/old")]
        new = [_make_route("TestPage", "/new")]
        added, removed = _diff_route_inventory(old, new)
        assert added == []
        assert removed == []


# -- Acceptance criterion (d): label_registry diff -----------------------


class TestLabelRegistryDiff:
    def test_label_text_changed(self):
        # (d) "Name" -> "Suite Name" with the same (page, element_type,
        # container) signature becomes a label_changed entry carrying
        # old_value/new_value.
        old = [_make_label("Suite", "Name", element_type="table")]
        new = [_make_label("Suite", "Suite Name", element_type="table")]
        modified = _diff_label_registry(old, new)
        changed = [m for m in modified if m["change_type"] == "label_changed"]
        assert len(changed) == 1
        entry = changed[0]
        assert entry["page"] == "Suite"
        assert entry["element"] == "table"
        assert entry["old_value"] == "Name"
        assert entry["new_value"] == "Suite Name"

    def test_new_label_added(self):
        old = []
        new = [_make_label("Page", "Submit", element_type="button")]
        modified = _diff_label_registry(old, new)
        added = [m for m in modified if m["change_type"] == "added"]
        assert len(added) == 1
        entry = added[0]
        assert entry["page"] == "Page"
        assert entry["label"] == "Submit"

    def test_label_removed(self):
        old = [_make_label("Page", "Cancel", element_type="button")]
        new = []
        modified = _diff_label_registry(old, new)
        removed = [m for m in modified if m["change_type"] == "removed"]
        assert len(removed) == 1
        entry = removed[0]
        assert entry["page"] == "Page"
        assert entry["label"] == "Cancel"


# -- Acceptance criterion (e): route_handlers diff ----------------------


class TestRouteHandlersDiff:
    def test_api_endpoint_removed(self):
        # (e) Removed endpoint -> api_removed entry carrying the endpoint
        # path (encoded in ``label`` as "<METHOD> <path>").
        old = [_make_handler("/api/project/create", "POST")]
        new = []
        modified = _diff_route_handlers(old, new)
        removed = [m for m in modified if m["change_type"] == "api_removed"]
        assert len(removed) == 1
        entry = removed[0]
        assert entry["element"] == "api"
        assert "/api/project/create" in entry["label"]
        assert "POST" in entry["label"]

    def test_api_endpoint_added(self):
        old = []
        new = [_make_handler("/api/users", "GET")]
        modified = _diff_route_handlers(old, new)
        added = [m for m in modified if m["change_type"] == "api_added"]
        assert len(added) == 1
        entry = added[0]
        assert entry["element"] == "api"
        assert "/api/users" in entry["label"]
        assert "GET" in entry["label"]


# -- Acceptance criterion (f): api_contracts diff -----------------------


class TestApiContractsDiff:
    def test_validation_rule_changed(self):
        # (f) Validation rule change (maxlength 50 -> 100) surfaces as
        # validation_changed. _diff_api_contracts is exercised indirectly
        # through detect_changes (not imported here per task spec).
        old = _make_registry(
            contracts=[
                _make_api_contract(
                    "/api/project",
                    method="POST",
                    validation_rules=[{"field": "name", "maxlength": 50}],
                    controller="ProjectCtrl",
                )
            ]
        )
        new = _make_registry(
            contracts=[
                _make_api_contract(
                    "/api/project",
                    method="POST",
                    validation_rules=[{"field": "name", "maxlength": 100}],
                    controller="ProjectCtrl",
                )
            ]
        )
        report = detect_changes(old, new)
        changed = [
            m
            for m in report["modified_elements"]
            if m["change_type"] == "validation_changed"
        ]
        assert len(changed) == 1
        entry = changed[0]
        assert entry["element"] == "api_contract"
        assert "/api/project" in entry["label"]
        assert "50" in entry["old_value"]
        assert "100" in entry["new_value"]


# -- Acceptance criterion (i): report schema ----------------------------


class TestReportSchema:
    def test_output_schema_has_all_required_fields(self):
        base = _make_registry(routes=[_make_route("Home", "/home")])
        report = detect_changes(base, base)
        required = {
            "last_run_hash",
            "current_run_hash",
            "added_pages",
            "removed_pages",
            "modified_elements",
            "affected_case_ids",
            "summary",
        }
        assert required.issubset(report.keys())

    def test_summary_counts_correct(self):
        # (i) summary counts match observed diffs: 1 added page (PageB),
        # 1 removed page (PageC), 1 modified element (label_changed
        # "Name" -> "Suite Name").
        old = _make_registry(
            routes=[_make_route("PageA", "/a"), _make_route("PageC", "/c")],
            labels=[_make_label("Suite", "Name", element_type="table")],
        )
        new = _make_registry(
            routes=[_make_route("PageA", "/a"), _make_route("PageB", "/b")],
            labels=[_make_label("Suite", "Suite Name", element_type="table")],
        )
        report = detect_changes(old, new)
        summary = report["summary"]
        assert summary["total_added_pages"] == 1
        assert summary["total_removed_pages"] == 1
        assert summary["total_modified_elements"] == len(report["modified_elements"])
        assert summary["total_modified_elements"] == 1

    def test_affected_case_ids_empty_by_default(self):
        # affected_case_ids is intentionally [] here -- case_importer maps
        # modified_elements to real case IDs at import time (spec section 10).
        base = _make_registry(routes=[_make_route("Home", "/home")])
        report = detect_changes(base, base)
        assert report["affected_case_ids"] == []

    def test_no_extra_fields_in_output(self):
        # (i) No extra fields, no missing required fields (top-level + summary).
        base = _make_registry(routes=[_make_route("Home", "/home")])
        report = detect_changes(base, base)
        expected_top = {
            "last_run_hash",
            "current_run_hash",
            "added_pages",
            "removed_pages",
            "modified_elements",
            "affected_case_ids",
            "summary",
        }
        assert set(report.keys()) == expected_top
        expected_summary = {
            "total_affected",
            "total_preserved",
            "total_added_pages",
            "total_removed_pages",
            "total_modified_elements",
        }
        assert set(report["summary"].keys()) == expected_summary


# -- _compute_md5 determinism -------------------------------------------


class TestComputeMd5:
    def test_md5_deterministic(self):
        data = {"a": 1, "b": [2, 3]}
        h1 = _compute_md5(data)
        h2 = _compute_md5(data)
        assert h1 == h2
        # Hash is order-independent: a dict with the same content but a
        # different insertion order must hash identically (sort_keys=True).
        h3 = _compute_md5({"b": [2, 3], "a": 1})
        assert h1 == h3
        assert len(h1) == 32

    def test_md5_different_input(self):
        h1 = _compute_md5({"a": 1})
        h2 = _compute_md5({"a": 2})
        assert h1 != h2
