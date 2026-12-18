"""Unit tests for runtime_dom_inventory integration (Task 9 — spec §8).

Verifies that the three downstream consumers correctly consume
``runtime_dom_inventory.json`` (produced by Stage 1.7 — Runtime Census Probe):

  1. ``element_registry_builder.py`` — merges runtime fields into ElementEntry
     (SubTask 9.1).
  2. ``case_generator_v2.py`` — filters / annotates cases by runtime truth
     (SubTask 9.2).
  3. ``dna_handshake.py`` — filters runtime-invisible intents + retries DNA
     label mismatches with the runtime label correction (SubTask 9.3).

Backward compatibility is the cross-cutting guarantee: when
``runtime_dom_inventory.json`` is missing or ``skipped=True``, every helper
must behave exactly as before (no-op, static-only path).

Per spec ``pipeline-execution-bugs-from-log-analysis`` §8 "Runtime DOM
Inventory Integration" + tasks.md Task 9 SubTask 9.4.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from semantic_harness._15_semantic_model.element_registry_builder import (
    ElementEntry,
    _apply_runtime_state,
    build_element_registry,
    load_runtime_dom_inventory,
)
from semantic_harness._60_generator.case_generator_v2 import (
    _annotate_cases_with_runtime_state,
    _filter_element_registry_by_runtime,
    _load_runtime_dom_inventory,
)
from semantic_harness._65_dryrun.dna_handshake import (
    _build_runtime_label_lookup,
    _compile_case_intent_hints,
    _extract_runtime_label_from_mismatch,
    handshake,
    handshake_case,
)


# ── Helpers ────────────────────────────────────────────────────────────────

def _make_runtime_inventory(
    pages: Optional[Dict[str, Any]] = None,
    *,
    skipped: bool = False,
    skip_reason: str = "",
) -> Dict[str, Any]:
    """Build a minimal runtime_dom_inventory dict matching census_probe output."""
    return {
        "project": "test_project",
        "probe_time": "2026-08-03T12:00:00+08:00",
        "login_succeeded": not skipped,
        "pages": pages or {},
        "skipped": skipped,
        "skip_reason": skip_reason,
    }


def _make_runtime_element(
    *,
    element_id: str = "elem_001",
    label: str = "UserName",
    visible: bool = True,
    enabled: bool = True,
    in_modal: bool = False,
    visible_after_interaction: bool = False,
    modal_trigger_label: str = "",
    dna_mismatch: bool = False,
    mismatch_detail: str = "",
    runtime_columns_missing: Optional[List[str]] = None,
    missing_columns: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build a single runtime element record matching census_probe output."""
    return {
        "element_id": element_id,
        "label": label,
        "visible": visible,
        "enabled": enabled,
        "count": 1 if visible else 0,
        "in_modal": in_modal,
        "visible_after_interaction": visible_after_interaction,
        "modal_trigger_label": modal_trigger_label,
        "dna_mismatch": dna_mismatch,
        "mismatch_detail": mismatch_detail,
        "runtime_columns_missing": runtime_columns_missing or [],
        "missing_columns": missing_columns or [],
    }


def _make_registry_entry(
    *,
    element_id: str = "elem_001",
    page: str = "AccountPage",
    label: str = "UserName",
    element_type: str = "form_field",
    requires_interaction: bool = False,
) -> Dict[str, Any]:
    """Build a minimal element_registry entry (dict form, post-serialization)."""
    return {
        "element_id": element_id,
        "page": page,
        "label": label,
        "element_type": element_type,
        "field_type": "text",
        "requires_interaction": requires_interaction,
    }


def _write_inventory(tmp_path: Path, inventory: Dict[str, Any]) -> Path:
    """Write a runtime_dom_inventory.json file and return its path."""
    path = tmp_path / "runtime_dom_inventory.json"
    path.write_text(json.dumps(inventory), encoding="utf-8")
    return path


# ── 1. element_registry_builder.load_runtime_dom_inventory ────────────────

class TestLoadRuntimeDomInventory:
    """SubTask 9.1: load_runtime_dom_inventory returns None when missing/skipped."""

    def test_returns_none_when_file_missing(self, tmp_path: Path) -> None:
        # Sanity: no file in tmp_path.
        assert not (tmp_path / "runtime_dom_inventory.json").exists()
        assert load_runtime_dom_inventory(tmp_path) is None

    def test_returns_dict_when_file_valid(self, tmp_path: Path) -> None:
        inventory = _make_runtime_inventory(
            pages={"AccountPage": {"elements": {"e1": _make_runtime_element()}}}
        )
        _write_inventory(tmp_path, inventory)
        result = load_runtime_dom_inventory(tmp_path)
        assert result is not None
        assert result["project"] == "test_project"
        assert "AccountPage" in result["pages"]

    def test_returns_none_when_skipped_true(self, tmp_path: Path) -> None:
        inventory = _make_runtime_inventory(skipped=True, skip_reason="no playwright")
        _write_inventory(tmp_path, inventory)
        # Skipped probe → treated as missing (backward-compatible static path).
        assert load_runtime_dom_inventory(tmp_path) is None

    def test_returns_none_when_invalid_json(self, tmp_path: Path) -> None:
        path = tmp_path / "runtime_dom_inventory.json"
        path.write_text("{not valid json", encoding="utf-8")
        assert load_runtime_dom_inventory(tmp_path) is None

    def test_returns_none_when_not_a_dict(self, tmp_path: Path) -> None:
        path = tmp_path / "runtime_dom_inventory.json"
        path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
        assert load_runtime_dom_inventory(tmp_path) is None

    def test_returns_none_when_output_dir_none(self) -> None:
        assert load_runtime_dom_inventory(None) is None


# ── 2. element_registry_builder._apply_runtime_state ──────────────────────

class TestApplyRuntimeState:
    """SubTask 9.1: _apply_runtime_state merges runtime fields into ElementEntry."""

    def test_noop_when_runtime_inventory_none(self) -> None:
        entry = ElementEntry(
            element_id="e1", page="AccountPage", element_type="form_field",
            label="UserName",
        )
        _apply_runtime_state(entry, None)
        # All runtime fields retain defaults.
        assert entry.runtime_visible is False
        assert entry.runtime_enabled is False
        assert entry.runtime_in_modal is False
        assert entry.runtime_modal_trigger == ""
        assert entry.dna_mismatch is False
        assert entry.loading_timeout is False
        assert entry.context_missing is False

    def test_merges_runtime_fields_by_element_id(self) -> None:
        entry = ElementEntry(
            element_id="e1", page="AccountPage", element_type="form_field",
            label="UserName",
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="UserName",
                        visible=True, enabled=True, in_modal=False,
                    ),
                },
            },
        })
        _apply_runtime_state(entry, inventory)
        assert entry.runtime_visible is True
        assert entry.runtime_enabled is True
        assert entry.runtime_in_modal is False

    def test_falls_back_to_label_match_when_element_id_missing(self) -> None:
        # Registry was rebuilt since probe ran → element_id differs but label matches.
        entry = ElementEntry(
            element_id="new_id", page="AccountPage", element_type="form_field",
            label="UserName",
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "old_id": _make_runtime_element(
                        element_id="old_id", label="UserName",
                        visible=True, enabled=True,
                    ),
                },
            },
        })
        _apply_runtime_state(entry, inventory)
        assert entry.runtime_visible is True
        assert entry.runtime_enabled is True

    def test_propagates_loading_timeout_to_all_elements_on_page(self) -> None:
        entry1 = ElementEntry(
            element_id="e1", page="AccountPage", element_type="form_field",
            label="UserName",
        )
        entry2 = ElementEntry(
            element_id="e2", page="AccountPage", element_type="button",
            label="Save",
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {"loading_state": "loading_timeout", "elements": {}},
        })
        _apply_runtime_state(entry1, inventory)
        _apply_runtime_state(entry2, inventory)
        # Page-level loading_state propagates to every element on the page.
        assert entry1.loading_timeout is True
        assert entry2.loading_timeout is True
        # context_missing stays False (loading_timeout takes precedence).
        assert entry1.context_missing is False

    def test_propagates_context_missing_to_all_elements_on_page(self) -> None:
        entry = ElementEntry(
            element_id="e1", page="AccountPage", element_type="form_field",
            label="UserName",
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {"loading_state": "context_missing", "elements": {}},
        })
        _apply_runtime_state(entry, inventory)
        assert entry.context_missing is True
        assert entry.loading_timeout is False

    def test_propagates_dna_mismatch_and_mismatch_detail(self) -> None:
        entry = ElementEntry(
            element_id="e1", page="AccountPage", element_type="form_field",
            label="UserName",
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="UserName",
                        dna_mismatch=True,
                        mismatch_detail="label_match: registry='User Name' runtime='UserName'",
                    ),
                },
            },
        })
        _apply_runtime_state(entry, inventory)
        assert entry.dna_mismatch is True
        assert "label_match" in entry.mismatch_detail

    def test_propagates_runtime_columns_missing_for_table_column(self) -> None:
        entry = ElementEntry(
            element_id="e1", page="AccountPage", element_type="table_column",
            label="Name",
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="Name",
                        runtime_columns_missing=["Name"],
                        missing_columns=["Name"],
                    ),
                },
            },
        })
        _apply_runtime_state(entry, inventory)
        assert entry.runtime_columns_missing is True
        assert entry.missing_columns == ["Name"]

    def test_page_not_probed_keeps_defaults(self) -> None:
        entry = ElementEntry(
            element_id="e1", page="UnknownPage", element_type="form_field",
            label="UserName",
        )
        inventory = _make_runtime_inventory({"AccountPage": {"elements": {}}})
        _apply_runtime_state(entry, inventory)
        # Page not in inventory → element keeps static defaults.
        assert entry.runtime_visible is False
        assert entry.loading_timeout is False

    def test_modal_trigger_label_propagated(self) -> None:
        entry = ElementEntry(
            element_id="e1", page="AccountPage", element_type="form_field",
            label="Environment Name",
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="Environment Name",
                        visible=False, in_modal=True,
                        visible_after_interaction=True,
                        modal_trigger_label="Add Environment",
                    ),
                },
            },
        })
        _apply_runtime_state(entry, inventory)
        assert entry.runtime_in_modal is True
        assert entry.runtime_modal_trigger == "Add Environment"
        assert entry.runtime_visible is False  # not visible until modal opens


# ── 3. element_registry_builder.build_element_registry end-to-end ─────────

class TestBuildElementRegistryWithRuntime:
    """SubTask 9.1: build_element_registry enriches entries when runtime data given."""

    def test_backward_compat_when_runtime_inventory_none(self) -> None:
        label_registry = [{
            "page_name": "AccountPage", "label": "UserName",
            "element_type": "form_field", "field_type": "text",
            "element_id": "e1", "validators": [],
        }]
        registry = build_element_registry(
            label_registry=label_registry,
            api_contracts=[], handler_logic=[],
            runtime_dom_inventory=None,
        )
        assert len(registry) == 1
        # All runtime fields retain defaults (backward compatible).
        assert registry[0].runtime_visible is False
        assert registry[0].runtime_enabled is False
        assert registry[0].dna_mismatch is False

    def test_enriches_entries_with_runtime_state(self) -> None:
        label_registry = [{
            "page_name": "AccountPage", "label": "UserName",
            "element_type": "form_field", "field_type": "text",
            "element_id": "e1", "validators": [],
        }]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="UserName",
                        visible=True, enabled=True,
                    ),
                },
            },
        })
        registry = build_element_registry(
            label_registry=label_registry,
            api_contracts=[], handler_logic=[],
            runtime_dom_inventory=inventory,
        )
        assert len(registry) == 1
        assert registry[0].runtime_visible is True
        assert registry[0].runtime_enabled is True

    def test_to_dict_serializes_runtime_fields(self) -> None:
        # Verify to_dict() exposes runtime fields (consumed downstream as JSON).
        entry = ElementEntry(
            element_id="e1", page="AccountPage", element_type="form_field",
            label="UserName", runtime_visible=True, runtime_enabled=True,
            runtime_in_modal=True, runtime_modal_trigger="Add",
        )
        d = entry.to_dict()
        assert d["runtime_visible"] is True
        assert d["runtime_enabled"] is True
        assert d["runtime_in_modal"] is True
        assert d["runtime_modal_trigger"] == "Add"
        assert d["loading_timeout"] is False
        assert d["dna_mismatch"] is False
        assert d["mismatch_detail"] == ""
        assert d["runtime_columns_missing"] is False
        assert d["missing_columns"] == []


# ── 4. case_generator_v2._load_runtime_dom_inventory ──────────────────────

class TestCaseGeneratorLoadRuntimeInventory:
    """SubTask 9.2: _load_runtime_dom_inventory returns None when missing/skipped."""

    def test_returns_none_when_config_none(self) -> None:
        assert _load_runtime_dom_inventory(None) is None

    def test_returns_none_when_file_missing(self, tmp_path: Path) -> None:
        class FakeConfig:
            output_dir = tmp_path
        assert _load_runtime_dom_inventory(FakeConfig()) is None

    def test_returns_dict_when_file_valid(self, tmp_path: Path) -> None:
        inventory = _make_runtime_inventory(
            pages={"AccountPage": {"elements": {"e1": _make_runtime_element()}}}
        )
        _write_inventory(tmp_path, inventory)
        class FakeConfig:
            output_dir = tmp_path
        result = _load_runtime_dom_inventory(FakeConfig())
        assert result is not None
        assert "AccountPage" in result["pages"]

    def test_returns_none_when_skipped_true(self, tmp_path: Path) -> None:
        inventory = _make_runtime_inventory(skipped=True, skip_reason="login failed")
        _write_inventory(tmp_path, inventory)
        class FakeConfig:
            output_dir = tmp_path
        assert _load_runtime_dom_inventory(FakeConfig()) is None

    def test_returns_none_when_invalid_json(self, tmp_path: Path) -> None:
        path = tmp_path / "runtime_dom_inventory.json"
        path.write_text("not json", encoding="utf-8")
        class FakeConfig:
            output_dir = tmp_path
        assert _load_runtime_dom_inventory(FakeConfig()) is None


# ── 5. case_generator_v2._filter_element_registry_by_runtime ──────────────

class TestFilterElementRegistryByRuntime:
    """SubTask 9.2: filter logic per spec §8 'Case generator uses runtime visibility'."""

    def test_noop_when_runtime_inventory_none(self) -> None:
        entries = [_make_registry_entry(label="A"), _make_registry_entry(label="B")]
        result = _filter_element_registry_by_runtime(entries, None)
        # Backward compat: input returned unchanged (same list, no filtering).
        assert result == entries

    def test_skip_invisible_non_modal_element(self) -> None:
        entries = [_make_registry_entry(element_id="e1", label="Hidden")]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="Hidden",
                        visible=False, enabled=False, in_modal=False,
                    ),
                },
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        # visible=false AND in_modal=false → SKIP.
        assert result == []

    def test_keep_visible_enabled_element(self) -> None:
        entries = [_make_registry_entry(element_id="e1", label="UserName")]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="UserName",
                        visible=True, enabled=True,
                    ),
                },
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        assert len(result) == 1
        assert result[0]["label"] == "UserName"

    def test_skip_visible_disabled_element(self) -> None:
        entries = [_make_registry_entry(element_id="e1", label="Disabled")]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="Disabled",
                        visible=True, enabled=False,
                    ),
                },
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        # visible=true AND enabled=false → SKIP (case would fail at runtime).
        assert result == []

    def test_skip_table_column_missing_from_runtime_dom(self) -> None:
        entries = [_make_registry_entry(
            element_id="e1", label="Name", element_type="table_column",
        )]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="Name",
                        visible=True, enabled=True,
                        runtime_columns_missing=["Name"],
                        missing_columns=["Name"],
                    ),
                },
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        # table_column whose label in missing_columns → SKIP.
        assert result == []

    def test_keep_table_column_not_in_missing_columns(self) -> None:
        entries = [_make_registry_entry(
            element_id="e1", label="Email", element_type="table_column",
        )]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="Email",
                        visible=True, enabled=True,
                        runtime_columns_missing=["Name"],  # different col missing
                    ),
                },
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        assert len(result) == 1
        assert result[0]["label"] == "Email"

    def test_promote_modal_only_element_to_requires_interaction(self) -> None:
        # visible=false + in_modal=true + visible_after_interaction=true →
        # KEEP + promote requires_interaction (precondition step injection).
        entries = [_make_registry_entry(
            element_id="e1", label="EnvName",
            requires_interaction=False,
        )]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="EnvName",
                        visible=False, in_modal=True,
                        visible_after_interaction=True,
                        modal_trigger_label="Add Environment",
                    ),
                },
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        assert len(result) == 1
        # Promoted entry has requires_interaction=True + runtime_modal_trigger set.
        assert result[0]["requires_interaction"] is True
        assert result[0]["runtime_modal_trigger"] == "Add Environment"

    def test_keep_dna_mismatch_element_with_warning(
        self, caplog: pytest.LogCaptureFixture,
    ) -> None:
        entries = [_make_registry_entry(element_id="e1", label="UserName")]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="UserName",
                        visible=True, enabled=True,
                        dna_mismatch=True,
                        mismatch_detail="label_match: registry='User Name' runtime='UserName'",
                    ),
                },
            },
        })
        with caplog.at_level(logging.WARNING):
            result = _filter_element_registry_by_runtime(entries, inventory)
        # DNA mismatch is logged but element is KEPT (not skipped).
        assert len(result) == 1
        assert any("DNA mismatch" in rec.message for rec in caplog.records)

    def test_keep_element_when_page_not_probed(self) -> None:
        entries = [_make_registry_entry(element_id="e1", label="UserName", page="Unknown")]
        inventory = _make_runtime_inventory({"AccountPage": {"elements": {}}})
        result = _filter_element_registry_by_runtime(entries, inventory)
        # Page not probed → no runtime evidence to skip → KEEP.
        assert len(result) == 1

    def test_keep_element_when_not_in_runtime_records(self) -> None:
        entries = [_make_registry_entry(element_id="e1", label="UserName")]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {"other_id": _make_runtime_element(label="Other")},
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        # Page probed but this element didn't get a runtime record → KEEP.
        assert len(result) == 1

    def test_label_fallback_match_when_element_id_differs(self) -> None:
        # Registry rebuilt since probe → element_id differs but label matches.
        entries = [_make_registry_entry(element_id="new_id", label="UserName")]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "old_id": _make_runtime_element(
                        element_id="old_id", label="UserName",
                        visible=False, enabled=False, in_modal=False,
                    ),
                },
            },
        })
        result = _filter_element_registry_by_runtime(entries, inventory)
        # Label fallback finds the runtime record → SKIP (invisible non-modal).
        assert result == []


# ── 6. case_generator_v2._annotate_cases_with_runtime_state ──────────────

class TestAnnotateCasesWithRuntimeState:
    """SubTask 9.2: annotate cases from runtime-flagged pages."""

    def test_noop_when_runtime_inventory_none(self) -> None:
        cases = [{"page_name": "AccountPage", "case_name": "C1"}]
        _annotate_cases_with_runtime_state(cases, None)
        # Backward compat: no runtime_annotations field added.
        assert "runtime_annotations" not in cases[0]

    def test_noop_when_cases_empty(self) -> None:
        inventory = _make_runtime_inventory({"AccountPage": {"loading_state": "ready"}})
        cases: List[Dict[str, Any]] = []
        _annotate_cases_with_runtime_state(cases, inventory)
        # No cases to annotate — no error.

    def test_annotate_loading_timeout(self) -> None:
        cases = [{"page_name": "AccountPage", "case_name": "C1"}]
        inventory = _make_runtime_inventory({
            "AccountPage": {"loading_state": "loading_timeout", "elements": {}},
        })
        _annotate_cases_with_runtime_state(cases, inventory)
        assert "runtime_annotations" in cases[0]
        assert any("loading_timeout" in a for a in cases[0]["runtime_annotations"])

    def test_annotate_context_missing(self) -> None:
        cases = [{"page_name": "AccountPage", "case_name": "C1"}]
        inventory = _make_runtime_inventory({
            "AccountPage": {"loading_state": "context_missing", "elements": {}},
        })
        _annotate_cases_with_runtime_state(cases, inventory)
        assert "runtime_annotations" in cases[0]
        assert any("parent context" in a for a in cases[0]["runtime_annotations"])

    def test_annotate_dna_mismatch_at_page_level(self) -> None:
        cases = [{"page_name": "AccountPage", "case_name": "C1"}]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="UserName",
                        dna_mismatch=True,
                        mismatch_detail="label_match: registry='User Name' runtime='UserName'",
                    ),
                },
            },
        })
        _annotate_cases_with_runtime_state(cases, inventory)
        assert "runtime_annotations" in cases[0]
        assert any("DNA mismatch" in a for a in cases[0]["runtime_annotations"])

    def test_no_annotation_for_ready_page(self) -> None:
        cases = [{"page": "AccountPage", "case_name": "C1"}]
        inventory = _make_runtime_inventory({
            "AccountPage": {"loading_state": "ready", "elements": {}},
        })
        _annotate_cases_with_runtime_state(cases, inventory)
        # Page is clean → no annotation added.
        assert "runtime_annotations" not in cases[0]

    def test_skip_cases_on_unprobed_page(self) -> None:
        cases = [{"page": "UnknownPage", "case_name": "C1"}]
        inventory = _make_runtime_inventory({"AccountPage": {"loading_state": "ready"}})
        _annotate_cases_with_runtime_state(cases, inventory)
        # Page not in inventory → no annotation.
        assert "runtime_annotations" not in cases[0]


# ── 7. dna_handshake._build_runtime_label_lookup ──────────────────────────

class TestBuildRuntimeLabelLookup:
    """SubTask 9.3: build (page_lower, label_lower) → runtime_record lookup."""

    def test_empty_when_runtime_inventory_none(self) -> None:
        assert _build_runtime_label_lookup(None) == {}

    def test_empty_when_no_pages(self) -> None:
        inventory = _make_runtime_inventory({})
        assert _build_runtime_label_lookup(inventory) == {}

    def test_builds_lookup_keyed_by_normalized_page_label(self) -> None:
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(element_id="e1", label="UserName"),
                },
            },
        })
        lookup = _build_runtime_label_lookup(inventory)
        # Key is (page_lower, label_lower).
        assert ("accountpage", "username") in lookup
        assert lookup[("accountpage", "username")]["label"] == "UserName"

    def test_case_insensitive_label_match(self) -> None:
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(element_id="e1", label="UserName"),
                },
            },
        })
        lookup = _build_runtime_label_lookup(inventory)
        # Lookup is normalized to lowercase so case drift in case steps still matches.
        assert ("accountpage", "username") in lookup
        assert ("accountpage", "USERNAME") not in lookup  # caller must lowercase


# ── 8. dna_handshake._extract_runtime_label_from_mismatch ─────────────────

class TestExtractRuntimeLabelFromMismatch:
    """SubTask 9.3: parse runtime label from DNA mismatch_detail string."""

    def test_parses_single_quoted_labels(self) -> None:
        detail = "label_match: registry='User Name' runtime='UserName'"
        assert _extract_runtime_label_from_mismatch(detail) == "UserName"

    def test_parses_double_quoted_labels(self) -> None:
        detail = 'label_match: registry="User Name" runtime="UserName"'
        assert _extract_runtime_label_from_mismatch(detail) == "UserName"

    def test_returns_empty_when_no_match(self) -> None:
        detail = "element_type_match: registry=form_field runtime_tag=div"
        assert _extract_runtime_label_from_mismatch(detail) == ""

    def test_returns_empty_when_empty_input(self) -> None:
        assert _extract_runtime_label_from_mismatch("") == ""

    def test_returns_empty_when_none_input(self) -> None:
        assert _extract_runtime_label_from_mismatch(None) == ""  # type: ignore[arg-type]

    def test_extracts_from_combined_mismatch_detail(self) -> None:
        # census_probe joins multiple mismatches with "; " — extractor must
        # still find the label_match segment.
        detail = (
            "label_match: registry='User Name' runtime='UserName'; "
            "element_type_match: registry=form_field runtime_tag=div"
        )
        assert _extract_runtime_label_from_mismatch(detail) == "UserName"


# ── 9. dna_handshake._compile_case_intent_hints with runtime ──────────────

def _make_intent_hints_by_page() -> Dict[str, List[Dict[str, Any]]]:
    """Build nested StructuredIntent format intent_hints for tests."""
    return {
        "AccountPage": [
            {"action": "fill", "target": {"label": "UserName", "type": "input"}},
            {"action": "click", "target": {"label": "Save", "type": "button"}},
        ],
    }


def _make_case_with_steps(*steps: Dict[str, Any]) -> Dict[str, Any]:
    return {"page": "AccountPage", "case_name": "C1", "steps": list(steps)}


def _make_step(step_no: int, action: str) -> Dict[str, Any]:
    return {"step_no": step_no, "action": action}


class TestCompileCaseIntentHintsRuntime:
    """SubTask 9.3: runtime visibility filter + DNA label correction."""

    def test_backward_compat_when_runtime_inventory_none(self) -> None:
        # When runtime_inventory is None, behavior is identical to pre-Task-9.
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'UserName' field"),
            _make_step(2, "Click 'Save' button"),
        )
        intents, unmatched = _compile_case_intent_hints(
            case, _make_intent_hints_by_page(), element_registry=[],
            runtime_inventory=None,
        )
        # Both steps match intents (no runtime filtering applied).
        assert 1 in intents
        assert 2 in intents
        assert unmatched == []

    def test_filter_runtime_invisible_element(self) -> None:
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'Hidden' field"),
            _make_step(2, "Click 'Save' button"),
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e_hidden": _make_runtime_element(
                        element_id="e_hidden", label="Hidden",
                        visible=False, in_modal=False,
                    ),
                },
            },
        })
        intents, unmatched = _compile_case_intent_hints(
            case, _make_intent_hints_by_page(), element_registry=[],
            runtime_inventory=inventory,
        )
        # Step 1 (Hidden) filtered out — recorded as unmatched with runtime reason.
        assert 1 not in intents
        assert any(
            u["step_no"] == 1 and "not visible at runtime" in u["reason"]
            for u in unmatched
        )
        # Step 2 (Save) — not in runtime records → no filter, matches intent normally.
        assert 2 in intents

    def test_keep_runtime_in_modal_element(self) -> None:
        # in_modal=True → not filtered (element exists, just inside a modal).
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'EnvName' field"),
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e_modal": _make_runtime_element(
                        element_id="e_modal", label="EnvName",
                        visible=False, in_modal=True,
                    ),
                },
            },
        })
        intents, unmatched = _compile_case_intent_hints(
            case, _make_intent_hints_by_page(), element_registry=[],
            runtime_inventory=inventory,
        )
        # in_modal=True → not filtered (element exists at runtime, inside modal).
        # Intent lookup proceeds normally — may or may not match intent_hints.
        # (EnvName is not in intent_hints_by_page, so it ends up unmatched
        # with the standard "No intent_hint matched" reason, NOT the runtime
        # filter reason.)
        assert 1 not in intents
        assert any(
            u["step_no"] == 1 and "not visible at runtime" not in u["reason"]
            for u in unmatched
        )

    def test_dna_label_correction_retries_with_runtime_label(self) -> None:
        # Registry label "User Name" (stale) → runtime label "UserName" (current).
        # intent_hints has "UserName" (the runtime label). Without runtime
        # correction, the step would NOT match. With correction, it matches.
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'User Name' field"),
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="User Name",
                        visible=True, enabled=True,
                        dna_mismatch=True,
                        mismatch_detail="label_match: registry='User Name' runtime='UserName'",
                    ),
                },
            },
        })
        intents, unmatched = _compile_case_intent_hints(
            case, _make_intent_hints_by_page(), element_registry=[],
            runtime_inventory=inventory,
        )
        # Step 1 matches via runtime label correction ("User Name" → "UserName").
        assert 1 in intents
        assert intents[1]["target"]["label"] == "UserName"
        # No unmatched steps.
        assert not any(u["step_no"] == 1 for u in unmatched)

    def test_dna_correction_skipped_when_no_runtime_label_in_detail(self) -> None:
        # mismatch_detail doesn't contain a label_match segment → no correction.
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'User Name' field"),
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e1": _make_runtime_element(
                        element_id="e1", label="User Name",
                        visible=True, enabled=True,
                        dna_mismatch=True,
                        mismatch_detail="element_type_match: registry=form_field runtime_tag=div",
                    ),
                },
            },
        })
        intents, unmatched = _compile_case_intent_hints(
            case, _make_intent_hints_by_page(), element_registry=[],
            runtime_inventory=inventory,
        )
        # No runtime label to retry with → standard unmatched flow.
        assert 1 not in intents
        assert any(u["step_no"] == 1 for u in unmatched)

    def test_runtime_filter_skipped_when_lookup_empty(self) -> None:
        # runtime_inventory provided but has no pages → lookup is empty →
        # no filtering applied (graceful degradation).
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'UserName' field"),
        )
        inventory = _make_runtime_inventory({})
        intents, unmatched = _compile_case_intent_hints(
            case, _make_intent_hints_by_page(), element_registry=[],
            runtime_inventory=inventory,
        )
        # No runtime filter applied → standard intent lookup.
        assert 1 in intents


# ── 10. dna_handshake.handshake_case + handshake forwarding ───────────────

class TestHandshakeForwardsRuntimeInventory:
    """SubTask 9.3: handshake_case + handshake forward runtime_inventory."""

    def test_handshake_case_accepts_runtime_inventory_none(self) -> None:
        # Backward compat: runtime_inventory defaults to None.
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'UserName' field"),
        )
        result = handshake_case(
            case=case,
            intent_hints_by_page=_make_intent_hints_by_page(),
            element_registry=[],
            semantic_snapshot={},
            handler_logic_entries=[],
            context="form",
            project="testing_coworker",
            # No runtime_inventory → defaults to None.
        )
        # Step matched normally (no runtime filter applied).
        assert 1 in result.intent_hints

    def test_handshake_case_filters_with_runtime_inventory(self) -> None:
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'Hidden' field"),
            _make_step(2, "Click 'Save' button"),
        )
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e_hidden": _make_runtime_element(
                        element_id="e_hidden", label="Hidden",
                        visible=False, in_modal=False,
                    ),
                },
            },
        })
        result = handshake_case(
            case=case,
            intent_hints_by_page=_make_intent_hints_by_page(),
            element_registry=[],
            semantic_snapshot={},
            handler_logic_entries=[],
            context="form",
            project="testing_coworker",
            runtime_inventory=inventory,
        )
        # Step 1 filtered out (Hidden runtime-invisible).
        assert 1 not in result.intent_hints
        assert any(
            u["step_no"] == 1 and "not visible at runtime" in u["reason"]
            for u in result.unmatched_steps
        )

    def test_handshake_forwards_runtime_inventory_to_each_case(self) -> None:
        cases = [
            _make_case_with_steps(_make_step(1, "Fill 'John' into 'Hidden' field")),
            _make_case_with_steps(_make_step(1, "Click 'Save' button")),
        ]
        inventory = _make_runtime_inventory({
            "AccountPage": {
                "loading_state": "ready",
                "elements": {
                    "e_hidden": _make_runtime_element(
                        element_id="e_hidden", label="Hidden",
                        visible=False, in_modal=False,
                    ),
                },
            },
        })
        report = handshake(
            cases=cases,
            intent_hints=_make_intent_hints_by_page(),
            templates="form_template.py.tpl",
            snapshot={},
            element_registry=[],
            handler_logic_entries=[],
            context="form",
            project="testing_coworker",
            runtime_inventory=inventory,
        )
        # First case: step filtered out → no intents → rejected_by_intent_compile.
        first = report.case_results[0]
        assert first["failed_stage"] == "intent_compile"
        # Second case: Save not in runtime records → not filtered → matches intent.
        second = report.case_results[1]
        assert 1 in second["intent_hints"]

    def test_handshake_backward_compat_no_runtime_inventory(self) -> None:
        cases = [
            _make_case_with_steps(_make_step(1, "Fill 'John' into 'UserName' field")),
        ]
        report = handshake(
            cases=cases,
            intent_hints=_make_intent_hints_by_page(),
            templates="form_template.py.tpl",
            snapshot={},
            element_registry=[],
            handler_logic_entries=[],
            context="form",
            project="testing_coworker",
            # No runtime_inventory → backward compatible.
        )
        # No runtime filter → intent matches normally.
        assert report.case_results[0]["intent_hints"]


# ── 11. Cross-module backward compatibility ──────────────────────────────

class TestBackwardCompatAllModules:
    """All three modules must work unchanged when runtime_inventory is None.

    This is the cross-cutting guarantee per spec §8 'Fallback when runtime
    probe unavailable': pipeline continues using static element_registry only.
    """

    def test_element_registry_builder_no_runtime(self) -> None:
        label_registry = [{
            "page_name": "AccountPage", "label": "UserName",
            "element_type": "form_field", "field_type": "text",
            "element_id": "e1", "validators": [],
        }]
        registry = build_element_registry(
            label_registry=label_registry,
            api_contracts=[], handler_logic=[],
            runtime_dom_inventory=None,
        )
        assert len(registry) == 1
        # All runtime fields are False/empty (defaults preserved).
        entry = registry[0]
        assert entry.runtime_visible is False
        assert entry.runtime_enabled is False
        assert entry.runtime_in_modal is False
        assert entry.runtime_modal_trigger == ""
        assert entry.dna_mismatch is False
        assert entry.loading_timeout is False
        assert entry.context_missing is False

    def test_case_generator_filter_no_runtime(self) -> None:
        entries = [
            _make_registry_entry(element_id="e1", label="A"),
            _make_registry_entry(element_id="e2", label="B"),
        ]
        result = _filter_element_registry_by_runtime(entries, None)
        assert result == entries  # unchanged

    def test_case_generator_annotate_no_runtime(self) -> None:
        cases = [{"page": "AccountPage", "case_name": "C1"}]
        _annotate_cases_with_runtime_state(cases, None)
        assert "runtime_annotations" not in cases[0]

    def test_dna_handshake_compile_no_runtime(self) -> None:
        case = _make_case_with_steps(
            _make_step(1, "Fill 'John' into 'UserName' field"),
        )
        intents, unmatched = _compile_case_intent_hints(
            case, _make_intent_hints_by_page(), element_registry=[],
            runtime_inventory=None,
        )
        assert 1 in intents
        assert unmatched == []

    def test_dna_handshake_lookup_no_runtime(self) -> None:
        assert _build_runtime_label_lookup(None) == {}

    def test_loaders_return_none_when_file_missing(self, tmp_path: Path) -> None:
        # element_registry_builder.load_runtime_dom_inventory
        assert load_runtime_dom_inventory(tmp_path) is None
        # case_generator_v2._load_runtime_dom_inventory
        class FakeConfig:
            output_dir = tmp_path
        assert _load_runtime_dom_inventory(FakeConfig()) is None
