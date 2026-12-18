"""Unit tests for the Action Handler Registry (Phase 3).

Verifies:
  - get_handler returns correct default handler for all 18 actions
  - register_override + get_handler with project returns override
  - get_handler falls back to default when no project override exists
  - Unknown action name raises KeyError
  - register_override rejects unknown action names
  - list_actions returns all registered actions
  - list_overrides filters by project
"""
from __future__ import annotations

import pytest

from semantic_harness._48_action_handlers.handlers.fill_field import build_fill_step
from semantic_harness._48_action_handlers.handlers.navigate import build_navigate_step
from semantic_harness._48_action_handlers.registry import (
    clear_overrides,
    get_handler,
    list_actions,
    list_overrides,
    register_override,
)


class TestRegistryDefaults:
    """Verify default handler retrieval for all registered actions."""

    def test_get_navigate_handler(self) -> None:
        handler = get_handler("navigate")
        assert handler is build_navigate_step

    def test_get_fill_field_handler(self) -> None:
        handler = get_handler("fill_field")
        assert handler is build_fill_step

    def test_unknown_action_raises_keyerror(self) -> None:
        with pytest.raises(KeyError, match="Unknown action handler"):
            get_handler("nonexistent_action")

    def test_list_actions_returns_sorted_list(self) -> None:
        actions = list_actions()
        assert "navigate" in actions
        assert "fill_field" in actions
        assert "open_form" in actions
        assert actions == sorted(actions)

    def test_all_18_actions_registered(self) -> None:
        actions = list_actions()
        assert len(actions) == 18


class TestProjectOverrides:
    """Verify project-specific override mechanism."""

    def setup_method(self) -> None:
        clear_overrides()

    def teardown_method(self) -> None:
        clear_overrides()

    def test_override_takes_precedence(self) -> None:
        def custom_navigate(**kwargs):
            return {"custom": True}

        register_override("ups", "navigate", custom_navigate)
        handler = get_handler("navigate", project="ups")
        assert handler is custom_navigate

    def test_fallback_to_default_when_no_override(self) -> None:
        handler = get_handler("navigate", project="ups")
        assert handler is build_navigate_step

    def test_override_only_affects_specific_project(self) -> None:
        def custom_navigate(**kwargs):
            return {"custom": True}

        register_override("ups", "navigate", custom_navigate)
        # UPS gets the override
        assert get_handler("navigate", project="ups") is custom_navigate
        # OneForma gets the default
        assert get_handler("navigate", project="oneforma") is build_navigate_step
        # No project gets the default
        assert get_handler("navigate") is build_navigate_step

    def test_register_override_unknown_action_raises(self) -> None:
        with pytest.raises(KeyError, match="Cannot override unknown action"):
            register_override("ups", "nonexistent", lambda **kw: None)

    def test_list_overrides_empty_by_default(self) -> None:
        assert list_overrides() == {}

    def test_list_overrides_filtered_by_project(self) -> None:
        register_override("ups", "navigate", lambda **kw: None)
        register_override("oneforma", "fill_field", lambda **kw: None)

        ups_overrides = list_overrides(project="ups")
        assert "navigate" in ups_overrides
        assert "fill_field" not in ups_overrides

    def test_list_overrides_all_projects(self) -> None:
        register_override("ups", "navigate", lambda **kw: None)
        register_override("oneforma", "fill_field", lambda **kw: None)

        all_overrides = list_overrides()
        assert "ups:navigate" in all_overrides
        assert "oneforma:fill_field" in all_overrides

    def test_clear_overrides_resets_all(self) -> None:
        register_override("ups", "navigate", lambda **kw: None)
        clear_overrides()
        assert list_overrides() == {}
        assert get_handler("navigate", project="ups") is build_navigate_step
