"""Unit tests for locator_strategies.py (Phase L — spec §12.1.2, §13.14).

Covers all 11 Phase 1 strategies (L1, L2, L3, L4, L5-simple, L6, L8, L10, L11,
L12, L13) plus the `assign_locator_strategies` snapshot-integration function.

L5-simple is the most critical test target — it MUST use a literal search
value, not a runtime variable placeholder (DeepSeek blocker 2026-07-28).
"""
from __future__ import annotations

import pytest

from semantic_harness._50_scenarios.locator_strategies import (
    LOCATOR_STRATEGIES,
    PHASE1_STRATEGY_IDS,
    assign_locator_strategies,
    locate_L10_url_direct,
    locate_L11_spatial_location,
    locate_L12_sort_icon_by_column,
    locate_L13_toggle_in_container,
    locate_L1_container_anchor,
    locate_L2_modal_chained,
    locate_L3_dropdown_chained,
    locate_L4_toast_chained,
    locate_L5_simple_table_row_by_value,
    locate_L6_menu_chained,
    locate_L8_direct_selector,
    to_locator_assignments_json,
)


# ── Strategy function tests ─────────────────────────────────────────────────

class TestL1ContainerAnchor:
    """L1: `in {container}, click {target}`."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L1_container_anchor(
            target="Add User", container="User Management section",
        )
        assert result["strategy_id"] == "L1"
        assert result["strategy_name"] == "Container Anchor"
        assert result["nl_pattern"] == "in {container}, click {target}"
        assert result["phase"] == 1
        assert result["params"]["target"] == "Add User"
        assert result["params"]["container"] == "User Management section"
        # Playwright locator references both target and container
        assert "Add User" in result["playwright_locator"]
        assert "User Management section" in result["playwright_locator"]

    def test_example_in_dict(self):
        result = locate_L1_container_anchor(target="X", container="Y")
        assert "example" in result
        # Example reflects the literal params passed in (target + container + role)
        assert "X" in result["example"]
        assert "Y" in result["example"]
        assert result["example"].startswith("in Y, click X")


class TestL2ModalChained:
    """L2: `in modal, click {target}`."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L2_modal_chained(target="Save")
        assert result["strategy_id"] == "L2"
        assert result["strategy_name"] == "Modal Chained"
        assert result["nl_pattern"] == "in modal, click {target}"
        assert result["phase"] == 1
        assert result["params"]["target"] == "Save"
        # Locator must use the dialog role
        assert "[role=\"dialog\"]" in result["playwright_locator"]
        assert "Save" in result["playwright_locator"]


class TestL3DropdownChained:
    """L3: `in dropdown, select {option}`."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L3_dropdown_chained(option="Active")
        assert result["strategy_id"] == "L3"
        assert result["strategy_name"] == "Dropdown Chained"
        assert result["nl_pattern"] == "in dropdown, select {option}"
        assert result["phase"] == 1
        assert result["params"]["option"] == "Active"
        assert "select_option" in result["playwright_locator"]

    def test_with_label_uses_combobox_role(self):
        result = locate_L3_dropdown_chained(option="Yes", label="Is Active?")
        assert result["strategy_id"] == "L3"
        # When label is provided, locator should target the labeled combobox
        assert "Is Active?" in result["playwright_locator"]
        assert "combobox" in result["playwright_locator"]


class TestL4ToastChained:
    """L4: `verify toast {message}`."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L4_toast_chained(message="Saved successfully")
        assert result["strategy_id"] == "L4"
        assert result["strategy_name"] == "Toast Chained"
        assert result["nl_pattern"] == "verify toast {message}"
        assert result["phase"] == 1
        assert result["params"]["message"] == "Saved successfully"
        assert "[role=\"alert\"]" in result["playwright_locator"]
        assert "Saved successfully" in result["playwright_locator"]


# ── L5-simple (CRITICAL — DeepSeek blocker) ────────────────────────────────

class TestL5SimpleTableRowBySearchValue:
    """L5-simple: `in table, click row containing {value}` (LITERAL value).

    This is the DeepSeek blocker (2026-07-28): Phase 1 must support table-row
    location by a literal search value, NOT a runtime variable placeholder.
    L5-full (which uses runtime variables) is Phase 2.
    """

    def test_returns_correct_strategy_dict(self):
        result = locate_L5_simple_table_row_by_value(value="Data Collection")
        assert result["strategy_id"] == "L5-simple"
        assert result["strategy_name"] == "Table Row by Search Value"
        assert result["nl_pattern"] == "in table, click row containing {value}"
        assert result["phase"] == 1
        assert result["params"]["value"] == "Data Collection"

    def test_playwright_uses_get_by_role_row_with_substring_match(self):
        """Per spec §12.1.2: `page.get_by_role("row", name=f"*{value}*")`."""
        result = locate_L5_simple_table_row_by_value(value="Data Collection")
        locator = result["playwright_locator"]
        # Must use get_by_role("row", ...) — NOT a CSS selector
        assert 'get_by_role("row"' in locator
        # Must use the *{value}* substring pattern
        assert "*Data Collection*" in locator

    def test_value_is_literal_not_runtime_variable(self):
        """CRITICAL: `params.value` MUST be a literal string, not `{var}`.

        L5-simple is the Phase 1 fallback precisely because it doesn't need
        the variable system. If a `{var}` placeholder slips in, the case
        won't be executable in Phase 1.
        """
        result = locate_L5_simple_table_row_by_value(value="Data Collection")
        value = result["params"]["value"]
        assert value == "Data Collection"
        # Reject runtime-variable placeholders
        assert not (value.startswith("{") and value.endswith("}")), (
            f"L5-simple value must be a literal, got placeholder {value!r}"
        )

    def test_literal_value_round_trips_through_locator(self):
        """The literal value must appear verbatim in the playwright locator."""
        result = locate_L5_simple_table_row_by_value(value="Alice")
        assert "Alice" in result["playwright_locator"]
        # No variable substitution markers in the locator
        assert "{Alice}" not in result["playwright_locator"]


# ── L6, L8, L10, L11, L12, L13 ─────────────────────────────────────────────

class TestL6MenuChained:
    """L6: `menu {A} > {B} > {C}`."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L6_menu_chained(items=["Settings", "Security", "Permissions"])
        assert result["strategy_id"] == "L6"
        assert result["strategy_name"] == "Menu Chained"
        assert result["phase"] == 1
        assert result["params"]["items"] == ["Settings", "Security", "Permissions"]

    def test_nl_pattern_uses_chained_placeholders(self):
        result = locate_L6_menu_chained(items=["A", "B", "C"])
        # Pattern should chain {A} > {B} > {C}
        assert "{A}" in result["nl_pattern"]
        assert "{B}" in result["nl_pattern"]
        assert "{C}" in result["nl_pattern"]
        assert " > " in result["nl_pattern"]

    def test_empty_items_raises(self):
        with pytest.raises(ValueError, match="at least one menu item"):
            locate_L6_menu_chained(items=[])


class TestL8DirectSelector:
    """L8: `click {target}`."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L8_direct_selector(target="Submit")
        assert result["strategy_id"] == "L8"
        assert result["strategy_name"] == "Direct Selector"
        assert result["nl_pattern"] == "click {target}"
        assert result["phase"] == 1
        assert result["params"]["target"] == "Submit"
        assert "get_by_role" in result["playwright_locator"]
        assert "Submit" in result["playwright_locator"]


class TestL10URLDirect:
    """L10: `Access page url {url}`."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L10_url_direct(url="/admin/users")
        assert result["strategy_id"] == "L10"
        assert result["strategy_name"] == "URL Direct"
        assert result["nl_pattern"] == "Access page url {url}"
        assert result["phase"] == 1
        assert result["params"]["url"] == "/admin/users"
        assert "page.goto" in result["playwright_locator"]
        assert "/admin/users" in result["playwright_locator"]


class TestL11SpatialLocation:
    """L11: `click {target} next to {anchor}` (new in §13.14)."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L11_spatial_location(
            target="Delete", anchor="Alice",
        )
        assert result["strategy_id"] == "L11"
        assert result["strategy_name"] == "Spatial Location"
        assert "click {target}" in result["nl_pattern"]
        assert "next to {anchor}" in result["nl_pattern"]
        assert result["phase"] == 1
        assert result["params"]["target"] == "Delete"
        assert result["params"]["anchor"] == "Alice"
        # Locator must reference both target and anchor
        assert "Delete" in result["playwright_locator"]
        assert "Alice" in result["playwright_locator"]


class TestL12SortIconByColumn:
    """L12: `click sort icon in {column} column` (new in §13.14)."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L12_sort_icon_by_column(column="Name")
        assert result["strategy_id"] == "L12"
        assert result["strategy_name"] == "Sort Icon by Column"
        assert result["nl_pattern"] == "click sort icon in {column} column"
        assert result["phase"] == 1
        assert result["params"]["column"] == "Name"
        # Locator must reference the column header + the sort button
        assert "Name" in result["playwright_locator"]
        assert "aria-sort" in result["playwright_locator"]


class TestL13ToggleInContainer:
    """L13: `toggle {switch} in {container}` (new in §13.14)."""

    def test_returns_correct_strategy_dict(self):
        result = locate_L13_toggle_in_container(
            switch="Notifications", container="Settings panel",
        )
        assert result["strategy_id"] == "L13"
        assert result["strategy_name"] == "Toggle in Container"
        assert result["nl_pattern"] == "toggle {switch} in {container}"
        assert result["phase"] == 1
        assert result["params"]["switch"] == "Notifications"
        assert result["params"]["container"] == "Settings panel"
        # Locator must reference both switch and container
        assert "Notifications" in result["playwright_locator"]
        assert "Settings panel" in result["playwright_locator"]


# ── Registry completeness ──────────────────────────────────────────────────

class TestRegistryCompleteness:
    """Verify all 11 Phase 1 strategies are registered."""

    def test_registry_contains_all_phase1_strategies(self):
        for sid in PHASE1_STRATEGY_IDS:
            assert sid in LOCATOR_STRATEGIES, f"Missing strategy {sid} in registry"

    def test_registry_has_exactly_phase1_count(self):
        # 11 Phase 1 strategies; no Phase 2 (L5-full, L7, L9) registered
        assert len(LOCATOR_STRATEGIES) == 11
        assert set(LOCATOR_STRATEGIES.keys()) == set(PHASE1_STRATEGY_IDS)

    def test_phase1_strategies_all_marked_phase_1(self):
        for sid in PHASE1_STRATEGY_IDS:
            fn = LOCATOR_STRATEGIES[sid]
            # Each function should produce a phase=1 dict; call with sample args
            kwargs = _SAMPLE_ARGS[sid]
            result = fn(**kwargs)
            assert result["phase"] == 1, (
                f"Strategy {sid} returned phase={result['phase']}, expected 1"
            )


# Sample args for each strategy — used by TestRegistryCompleteness above
_SAMPLE_ARGS = {
    "L1": {"target": "X", "container": "Y"},
    "L2": {"target": "X"},
    "L3": {"option": "X"},
    "L4": {"message": "X"},
    "L5-simple": {"value": "X"},
    "L6": {"items": ["A", "B"]},
    "L8": {"target": "X"},
    "L10": {"url": "/x"},
    "L11": {"target": "X", "anchor": "Y"},
    "L12": {"column": "X"},
    "L13": {"switch": "X", "container": "Y"},
}


# ── assign_locator_strategies tests ─────────────────────────────────────────

class TestAssignLocatorStrategies:
    """Test the snapshot-driven strategy assignment (spec §12.1.2 task L2)."""

    @staticmethod
    def _sample_snapshot() -> dict:
        """Build a snapshot exercising every strategy at least once."""
        return {
            "pages": [
                {
                    "name": "IntentPage",
                    "elements": [
                        # L1: button inside a named container
                        {"id": "btn-add", "label": "Add Intent",
                         "type": "button", "container": "header"},
                        # L8: button without container (fallback)
                        {"id": "btn-submit", "label": "Submit",
                         "type": "button", "container": ""},
                        # L2: modal-scoped button
                        {"id": "btn-save-modal", "label": "Save",
                         "type": "button", "modal": True},
                        # L3: dropdown
                        {"id": "sel-status", "label": "Status",
                         "type": "select", "option": "Active"},
                        # L4: toast
                        {"id": "toast-success", "type": "toast",
                         "message": "Saved successfully"},
                        # L5-simple: table row by literal value
                        {"id": "row-data-collection", "type": "tablerow",
                         "value": "Data Collection"},
                        # L6: menu
                        {"id": "menu-settings", "type": "menu",
                         "path": ["Settings", "Security", "Permissions"]},
                        # L10: URL direct (link with url)
                        {"id": "link-admin", "label": "Admin",
                         "type": "link", "url": "/admin/users"},
                        # L11: spatial (anchor attribute)
                        {"id": "btn-delete-alice", "label": "Delete",
                         "type": "button", "anchor": "Alice"},
                        # L12: sort icon
                        {"id": "sort-name", "type": "sorticon",
                         "column": "Name"},
                        # L13: toggle in container
                        {"id": "toggle-notifications", "label": "Notifications",
                         "type": "toggle", "container": "Settings"},
                    ],
                }
            ]
        }

    def test_returns_valid_assignments_for_sample_snapshot(self):
        snapshot = self._sample_snapshot()
        result = assign_locator_strategies(snapshot)
        # Page is present in the result
        assert "IntentPage" in result
        page = result["IntentPage"]
        # At least one assignment per element with a label/value
        assert len(page) >= 10

        # Each assignment has the required keys
        for a in page:
            assert "element_id" in a
            assert "element" in a
            assert "strategy" in a
            assert "container" in a
            assert "strategy_dict" in a
            assert a["strategy_dict"]["phase"] == 1

    def test_assigns_L1_to_button_in_container(self):
        snapshot = self._sample_snapshot()
        result = assign_locator_strategies(snapshot)
        page = result["IntentPage"]
        # Find the Add Intent button (L1)
        l1 = next(a for a in page if a["element_id"] == "btn-add")
        assert l1["strategy"] == "L1"
        assert l1["container"] == "header"
        assert l1["strategy_dict"]["strategy_id"] == "L1"

    def test_assigns_L8_to_button_without_container(self):
        snapshot = self._sample_snapshot()
        result = assign_locator_strategies(snapshot)
        page = result["IntentPage"]
        l8 = next(a for a in page if a["element_id"] == "btn-submit")
        assert l8["strategy"] == "L8"

    def test_assigns_L2_to_modal_button(self):
        snapshot = self._sample_snapshot()
        result = assign_locator_strategies(snapshot)
        page = result["IntentPage"]
        l2 = next(a for a in page if a["element_id"] == "btn-save-modal")
        assert l2["strategy"] == "L2"

    def test_assigns_L5_simple_to_table_row_with_literal_value(self):
        snapshot = self._sample_snapshot()
        result = assign_locator_strategies(snapshot)
        page = result["IntentPage"]
        l5 = next(a for a in page if a["element_id"] == "row-data-collection")
        assert l5["strategy"] == "L5-simple"
        # CRITICAL: the value must be the literal "Data Collection", not a placeholder
        value = l5["strategy_dict"]["params"]["value"]
        assert value == "Data Collection"
        assert not (value.startswith("{") and value.endswith("}"))

    def test_assigns_L12_to_sort_icon(self):
        snapshot = self._sample_snapshot()
        result = assign_locator_strategies(snapshot)
        page = result["IntentPage"]
        l12 = next(a for a in page if a["element_id"] == "sort-name")
        assert l12["strategy"] == "L12"

    def test_handles_empty_snapshot_gracefully(self):
        # Empty dict
        assert assign_locator_strategies({}) == {}
        # None (treated as empty)
        assert assign_locator_strategies(None) == {}  # type: ignore[arg-type]
        # Snapshot with empty pages list
        assert assign_locator_strategies({"pages": []}) == {}
        # Snapshot with a page but no elements
        assert assign_locator_strategies(
            {"pages": [{"name": "EmptyPage", "elements": []}]}
        ) == {"EmptyPage": []}

    def test_skips_element_with_no_label(self):
        # Element with no id, no label, no text — nothing to locate by
        snapshot = {
            "pages": [{
                "name": "P",
                "elements": [{"type": "button"}],  # no id, no label, no text
            }]
        }
        result = assign_locator_strategies(snapshot)
        # Element with no identifying info cannot be located; skipped (empty list)
        assert result == {"P": []}

    def test_to_locator_assignments_json_strips_strategy_dict(self):
        snapshot = self._sample_snapshot()
        full = assign_locator_strategies(snapshot)
        compact = to_locator_assignments_json(full)
        # Compact form has only {element, strategy, container}
        for page_name, page_assignments in compact.items():
            for a in page_assignments:
                assert set(a.keys()) == {"element", "strategy", "container"}
                assert "strategy_dict" not in a
