"""Unit tests for intent_extractor.py (Layer 1) — nested StructuredIntent format.

Per spec section A "IntentHint Layer Refactor":
  - Every form_field element   -> fill intent (or upload for file type)
  - Every button element       -> click intent (or submit for submit-like labels)
  - Every table_column element -> verify intent
  - Every route_inventory entry -> navigate intent
  - Every checkbox element     -> toggle intent
  - Every dropdown element     -> select intent
  - Page-level generic intents -> scroll, wait, keyboard, drag

Test coverage:
  1. Extraction rules (element -> action mapping)
  2. Stable ID generation (same inputs -> same ID)
  3. Nested output format (target.* + semantic_locator.*)
  4. Both flat and nested ({frontend, backend}) probe result shapes
  5. Helper functions (container index, BE route index)
"""
from __future__ import annotations

import json

import pytest

from semantic_harness._10_source_probe.intent_extractor import (
    ACTION_VOCABULARY,
    _stable_id,
    _build_container_index,
    _page_container_hint,
    _build_be_route_index,
    _infer_container_anchor,
    _resolve_container_anchor,
    _is_submit_button,
    extract_intents,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_probe_results_flat():
    """Flat probe results (no frontend/backend nesting)."""
    return {
        "label_registry": [
            {"page_name": "Home", "label": "Search", "label_type": "form_item",
             "element_type": "form_field", "field_type": "text",
             "container": "SearchForm", "container_anchor": "",
             "source_file": "Home.tsx"},
            {"page_name": "Home", "label": "Submit", "label_type": "button",
             "element_type": "button", "container": "SearchForm",
             "container_anchor": "", "source_file": "Home.tsx"},
            {"page_name": "Home", "label": "Cancel", "label_type": "button",
             "element_type": "button", "container": "SearchForm",
             "container_anchor": "", "source_file": "Home.tsx"},
            {"page_name": "Home", "label": "Name", "label_type": "table_header",
             "element_type": "table_column", "container": "DataTable",
             "container_anchor": "", "source_file": "Home.tsx"},
        ],
        "route_inventory": [
            {"page_name": "Home", "menu_path": "Home", "url": "/home",
             "layout": "default"},
            {"page_name": "Login", "menu_path": "", "url": "/login",
             "layout": "nomenu"},
        ],
        "component_tree": [
            {"page_name": "Home", "component_name": "HomeTable",
             "container_anchor_hint": "main section"},
        ],
        "data_flow_map": [
            {"fe_page": "Home", "be_route": "GET Home/GetData",
             "confidence": "direct", "fe_action": "load"},
        ],
    }


@pytest.fixture
def sample_probe_results_nested():
    """Nested probe results ({frontend, backend} structure)."""
    return {
        "frontend": {
            "label_registry": [
                {"page_name": "Home", "label": "Search", "label_type": "form_item",
                 "element_type": "form_field", "field_type": "text",
                 "container": "SearchForm", "container_anchor": "",
                 "source_file": "Home.tsx"},
            ],
            "route_inventory": [
                {"page_name": "Home", "menu_path": "Home", "url": "/home",
                 "layout": "default"},
            ],
            "component_tree": [],
        },
        "backend": {
            "data_flow_map": [
                {"fe_page": "Home", "be_route": "GET Home/GetData",
                 "confidence": "direct", "fe_action": "load"},
            ],
        },
    }


# ── _stable_id ──────────────────────────────────────────────────────────────

class TestStableId:
    def test_same_inputs_produce_same_id(self):
        id1 = _stable_id("Home", "fill", "Search")
        id2 = _stable_id("Home", "fill", "Search")
        assert id1 == id2

    def test_different_inputs_produce_different_id(self):
        id1 = _stable_id("Home", "fill", "Search")
        id2 = _stable_id("Home", "fill", "Submit")
        assert id1 != id2

    def test_id_is_16_chars_hex(self):
        id1 = _stable_id("Home", "fill", "Search")
        assert len(id1) == 16
        int(id1, 16)  # should not raise


# ── _build_container_index ───────────────────────────────────────────────────

class TestBuildContainerIndex:
    def test_empty_input(self):
        assert _build_container_index([]) == {}

    def test_indexing(self):
        tree = [
            {"page_name": "Home", "component_name": "Table",
             "container_anchor_hint": "main"},
            {"page_name": "Home", "component_name": "Form",
             "container_anchor_hint": "side"},
            {"page_name": "Login", "component_name": "LoginForm",
             "container_anchor_hint": None},
        ]
        idx = _build_container_index(tree)
        assert "Home" in idx
        assert "Table" in idx["Home"]
        assert "Form" in idx["Home"]
        assert "Login" in idx
        assert "LoginForm" in idx["Login"]

    def test_skips_empty_page_or_name(self):
        tree = [
            {"page_name": "", "component_name": "X"},
            {"page_name": "Home", "component_name": ""},
        ]
        idx = _build_container_index(tree)
        assert idx == {}


# ── _page_container_hint ─────────────────────────────────────────────────────

class TestPageContainerHint:
    def test_returns_first_non_empty_hint(self):
        idx = {
            "A": {"container_anchor_hint": "main section"},
            "B": {"container_anchor_hint": ""},
        }
        hint = _page_container_hint(idx)
        assert hint == {"section": "main section"}

    def test_returns_none_when_no_hints(self):
        idx = {"A": {"container_anchor_hint": None},
               "B": {"container_anchor_hint": ""}}
        assert _page_container_hint(idx) is None

    def test_returns_none_for_empty(self):
        assert _page_container_hint({}) is None


# ── _build_be_route_index ────────────────────────────────────────────────────

class TestBuildBeRouteIndex:
    def test_empty_input(self):
        assert _build_be_route_index([]) == {}

    def test_indexing(self):
        flows = [
            {"fe_page": "Home", "be_route": "GET X", "confidence": "direct",
             "fe_action": "load"},
            {"fe_page": "Home", "be_route": "POST Y", "confidence": "inferred",
             "fe_action": "save"},
        ]
        idx = _build_be_route_index(flows)
        assert "Home" in idx
        assert len(idx["Home"]) == 2
        assert idx["Home"][0]["be_route"] == "GET X"
        assert idx["Home"][0]["be_confidence"] == "direct"

    def test_skips_empty_page(self):
        flows = [{"fe_page": "", "be_route": "GET X"}]
        assert _build_be_route_index(flows) == {}


# ── _infer_container_anchor ──────────────────────────────────────────────────

class TestInferContainerAnchor:
    def test_empty_returns_none(self):
        assert _infer_container_anchor("") is None
        assert _infer_container_anchor("   ") is None

    def test_modal_suffix(self):
        result = _infer_container_anchor("UserModal")
        assert result == {"container": "UserModal", "container_type": "modal"}

    def test_form_suffix(self):
        result = _infer_container_anchor("SearchForm")
        assert result == {"container": "SearchForm", "container_type": "form"}

    def test_table_suffix(self):
        result = _infer_container_anchor("DataTable")
        assert result == {"container": "DataTable", "container_type": "table"}

    def test_card_suffix(self):
        result = _infer_container_anchor("UserInfoCard")
        assert result == {"card": "UserInfoCard"}

    def test_generic_fallback(self):
        result = _infer_container_anchor("SomeComponent")
        assert result == {"container": "SomeComponent"}


# ── _is_submit_button ────────────────────────────────────────────────────────

class TestIsSubmitButton:
    def test_submit_labels(self):
        assert _is_submit_button("Submit") is True
        assert _is_submit_button("Save") is True
        assert _is_submit_button("Create") is True
        assert _is_submit_button("save") is True  # case insensitive

    def test_non_submit_labels(self):
        assert _is_submit_button("Cancel") is False
        assert _is_submit_button("Close") is False
        assert _is_submit_button("Edit") is False


# ── extract_intents ──────────────────────────────────────────────────────────

class TestExtractIntents:
    def test_flat_shape(self, sample_probe_results_flat):
        """Flat probe results should extract nested intents."""
        result = extract_intents(sample_probe_results_flat)
        assert "Home" in result
        home_intents = result["Home"]
        actions = {i["action"] for i in home_intents}
        # Should have fill (from form_field), click (from button),
        # verify (from table_column), navigate (from route)
        assert "fill" in actions
        assert "click" in actions
        assert "verify" in actions
        assert "navigate" in actions

    def test_nested_shape(self, sample_probe_results_nested):
        """Nested probe results ({frontend, backend}) should be parsed correctly."""
        result = extract_intents(sample_probe_results_nested)
        assert "Home" in result
        actions = {i["action"] for i in result["Home"]}
        # Should have fill (from form_field) and navigate (from route)
        assert "fill" in actions
        assert "navigate" in actions

    def test_empty_input(self):
        result = extract_intents({})
        assert result == {}

    def test_nested_output_format(self, sample_probe_results_flat):
        """Verify output is nested StructuredIntent format (target.* + semantic_locator.*)."""
        result = extract_intents(sample_probe_results_flat)
        home_intents = result["Home"]
        for intent in home_intents:
            assert "action" in intent
            assert "target" in intent
            target = intent["target"]
            assert "type" in target
            assert "text" in target
            assert "label" in target
            assert "semantic_locator" in target
            sem = target["semantic_locator"]
            assert "context" in sem
            assert "label" in sem

    def test_element_type_to_action_mapping(self, sample_probe_results_flat):
        """Verify element_type -> action mapping is correct (nested format)."""
        result = extract_intents(sample_probe_results_flat)
        home_intents = result["Home"]
        # form_field -> fill
        fills = [i for i in home_intents if i["action"] == "fill"]
        assert len(fills) >= 1
        assert fills[0]["target"]["type"] == "form_field"
        assert fills[0]["target"]["label"] == "Search"
        # button -> click (Submit is submit-like -> "submit")
        submits = [i for i in home_intents if i["action"] == "submit"]
        assert len(submits) == 1
        assert submits[0]["target"]["label"] == "Submit"
        # table_column -> verify
        verifies = [i for i in home_intents if i["action"] == "verify"]
        assert len(verifies) == 1
        assert verifies[0]["target"]["type"] == "table_column"
        assert verifies[0]["target"]["label"] == "Name"

    def test_container_anchor_is_structured_dict(self, sample_probe_results_flat):
        """container_anchor should be a structured dict, not a flat string."""
        result = extract_intents(sample_probe_results_flat)
        home_intents = result["Home"]
        # form_field "Search" has container="SearchForm" -> should have container_anchor
        fills = [i for i in home_intents if i["action"] == "fill"]
        assert len(fills) >= 1
        sem = fills[0]["target"]["semantic_locator"]
        if "container_anchor" in sem:
            anchor = sem["container_anchor"]
            assert isinstance(anchor, dict)
            # SearchForm ends with "Form" -> {"container": "SearchForm", "container_type": "form"}
            assert anchor.get("container_type") == "form"

    def test_page_level_intents_present(self, sample_probe_results_flat):
        """Page-level generic intents (scroll, wait, keyboard, drag) should be present."""
        result = extract_intents(sample_probe_results_flat)
        home_intents = result["Home"]
        actions = {i["action"] for i in home_intents}
        assert "scroll" in actions
        assert "wait" in actions
        assert "keyboard" in actions
        assert "drag" in actions

    def test_deduplication(self, sample_probe_results_flat):
        """Duplicate intents (same id+page) should be deduplicated."""
        result = extract_intents(sample_probe_results_flat)
        for page, intents in result.items():
            ids = [(i["id"], i["page"]) for i in intents]
            assert len(ids) == len(set(ids)), f"Duplicates found on page {page}"


# ── extract_intents + live_ui_overrides ─────────────────────────────────────

_LIVE_OVERRIDES = {
    "updated_at": "2026-09-04T00:00:00Z",
    "nav_menu": {
        "TaskBoardPage": "✅TaskBoard",
        "Home": "🏠 Home Live",
    },
    "route_url": {
        "TaskBoardPage": "?view=tasklist",
    },
    "element_remap": {
        "Home": {"Search": "Query"},
    },
    "element_remove": {
        "Home": ["Cancel"],
    },
    "element_add": [
        {"page": "TaskBoardPage", "element_type": "button", "label": "Add Task"},
        {"page": "TaskBoardPage", "element_type": "form_field", "label": "Task title"},
        {"page": "TaskBoardPage", "element_type": "table_column", "label": "Status"},
    ],
}


@pytest.fixture
def patch_live_overrides(monkeypatch):
    """Patch live_ui_overrides.load_overrides to return _LIVE_OVERRIDES."""
    import semantic_harness._00_config.live_ui_overrides as luo

    monkeypatch.setattr(luo, "load_overrides", lambda project: dict(_LIVE_OVERRIDES))
    return luo


class TestExtractIntentsLiveOverrides:
    """project_name wires live_ui_overrides into intent extraction.

    Root cause fixed (dealforce 2026-09-04): element_add pages got ZERO
    intents and semantic_finalize completeness validation blocked the
    pipeline (SemanticLayerIncompleteError).
    """

    def test_no_project_name_is_pure_source(self, sample_probe_results_flat, patch_live_overrides):
        """Without project_name, overrides are NOT applied (backward compat)."""
        result = extract_intents(sample_probe_results_flat)
        assert "TaskBoardPage" not in result
        home_labels = {i["target"]["label"] for i in result["Home"]}
        assert "Search" in home_labels  # stale label kept

    def test_unknown_project_no_op(self, sample_probe_results_flat, monkeypatch):
        """A project without an override data file extracts source-only intents."""
        result = extract_intents(sample_probe_results_flat, project_name="no_such_project")
        assert "TaskBoardPage" not in result
        assert "Home" in result

    def test_element_add_page_gets_intents(self, sample_probe_results_flat, patch_live_overrides):
        """element_add pages get element intents via the normal extraction path."""
        result = extract_intents(sample_probe_results_flat, project_name="dealforce")
        assert "TaskBoardPage" in result
        intents = result["TaskBoardPage"]
        actions = {i["action"] for i in intents}
        # button -> click, form_field -> fill, table_column -> verify
        assert "click" in actions
        assert "fill" in actions
        assert "verify" in actions
        labels = {i["target"]["label"] for i in intents}
        assert "Add Task" in labels
        assert "Task title" in labels
        assert "Status" in labels

    def test_new_page_gets_navigate_with_live_label(self, sample_probe_results_flat, patch_live_overrides):
        """New pages get a navigate intent labeled with the LIVE nav label."""
        result = extract_intents(sample_probe_results_flat, project_name="dealforce")
        navigates = [i for i in result["TaskBoardPage"] if i["action"] == "navigate"]
        assert len(navigates) == 1
        assert navigates[0]["target"]["label"] == "✅TaskBoard"
        assert navigates[0]["menu_path"] == "✅TaskBoard"

    def test_new_page_gets_page_level_intents(self, sample_probe_results_flat, patch_live_overrides):
        """New pages get scroll/wait/keyboard/drag (finalize needs non-empty intents)."""
        result = extract_intents(sample_probe_results_flat, project_name="dealforce")
        actions = {i["action"] for i in result["TaskBoardPage"]}
        assert {"scroll", "wait", "keyboard", "drag"} <= actions

    def test_existing_page_no_duplicate_navigate(self, sample_probe_results_flat, patch_live_overrides):
        """Existing pages (already in route_inventory) keep exactly one navigate intent."""
        result = extract_intents(sample_probe_results_flat, project_name="dealforce")
        home_nav = [i for i in result["Home"] if i["action"] == "navigate"]
        assert len(home_nav) == 1

    def test_remap_relabels_intents(self, sample_probe_results_flat, patch_live_overrides):
        """element_remap live labels flow into intent targets."""
        result = extract_intents(sample_probe_results_flat, project_name="dealforce")
        home_labels = {i["target"]["label"] for i in result["Home"]}
        assert "Query" in home_labels
        assert "Search" not in home_labels

    def test_remove_drops_intents(self, sample_probe_results_flat, patch_live_overrides):
        """element_remove dead elements produce no intents."""
        result = extract_intents(sample_probe_results_flat, project_name="dealforce")
        home_labels = {i["target"]["label"] for i in result["Home"]}
        assert "Cancel" not in home_labels

    def test_override_failure_non_blocking(self, sample_probe_results_flat, monkeypatch):
        """Override machinery failure must not break source-derived extraction."""
        import semantic_harness._00_config.live_ui_overrides as luo

        def _boom(project):
            raise RuntimeError("boom")

        monkeypatch.setattr(luo, "load_overrides", _boom)
        monkeypatch.setattr(luo, "apply_element_overrides", _boom)
        result = extract_intents(sample_probe_results_flat, project_name="dealforce")
        assert "Home" in result  # source-derived intents still extracted
