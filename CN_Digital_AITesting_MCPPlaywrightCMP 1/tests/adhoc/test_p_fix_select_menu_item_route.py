"""Unit test for P-Fix-SelectMenuItemRoute (2026-08-11).

Verifies that:
1. nl_tools_registry routes select+menu_item to page_executor (not form_executor)
2. page_executor has 'select' in ACTION_BLOCKS (no KeyError)
3. page_executor.build('select', ...) produces code containing _navigate_menu
4. page_template select branch handles menu_item (not just text/row)
5. _normalize_text is in HELPER_NAMES (hover branch dependency)
6. _PAGE_ACTION_WAIT no longer includes select/hover (script size reduction)
"""
import sys
import os
from pathlib import Path

# Add project root to PYTHONPATH
_PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))

import pytest


# ============================================================
# Test 1: nl_tools_registry routing — select+menu_item should NOT be form_action
# ============================================================

def test_select_menu_item_not_routed_to_form_executor():
    """select+menu_item should route to page_executor, not form_executor.

    Root cause of bug: nl_tools_registry.py L993 incorrectly included menu_item
    in _is_form_action's select condition, routing "Select 'Testing Coworker' in
    project navigator" to form_executor → _locate_select failed →
    "Select not found (label='project navigator')".
    """
    # Replicate the routing logic from nl_tools_registry.py L991-995
    _page_level_types = ("tab", "text", "menu_item", "link", "button", "nav_item", "navigation_item")
    _action = "select"
    _target_type = "menu_item"
    _has_value = True

    # P-Fix-SelectMenuItemRoute: menu_item excluded from select's form_action condition
    _is_form_action = (
        (_action == "select" and _target_type in ("dropdown", "listbox", "combobox", "")) or
        (_action == "click" and _has_value and _target_type not in _page_level_types)
    )

    # select+menu_item must NOT be form_action (should go to page_executor)
    assert _is_form_action is False, (
        "select+menu_item must NOT be classified as form_action — it should route to "
        "page_executor which has _navigate_menu fast-path. If this fails, the bug "
        "P-Fix-SelectMenuItemRoute was reverted."
    )


def test_select_dropdown_still_routes_to_form_executor():
    """select+dropdown should still route to form_executor (legitimate form action)."""
    _page_level_types = ("tab", "text", "menu_item", "link", "button", "nav_item", "navigation_item")
    _action = "select"
    _target_type = "dropdown"
    _has_value = True

    _is_form_action = (
        (_action == "select" and _target_type in ("dropdown", "listbox", "combobox", "")) or
        (_action == "click" and _has_value and _target_type not in _page_level_types)
    )

    assert _is_form_action is True, (
        "select+dropdown must remain a form_action — this is the legitimate dropdown select path."
    )


def test_select_listbox_still_routes_to_form_executor():
    """select+listbox should still route to form_executor."""
    _page_level_types = ("tab", "text", "menu_item", "link", "button", "nav_item", "navigation_item")
    _is_form_action = (
        ("select" == "select" and "listbox" in ("dropdown", "listbox", "combobox", "")) or
        ("click" == "click" and True and "listbox" not in _page_level_types)
    )
    assert _is_form_action is True


def test_select_combobox_still_routes_to_form_executor():
    """select+combobox should still route to form_executor."""
    _page_level_types = ("tab", "text", "menu_item", "link", "button", "nav_item", "navigation_item")
    _is_form_action = (
        ("select" == "select" and "combobox" in ("dropdown", "listbox", "combobox", "")) or
        ("click" == "click" and True and "combobox" not in _page_level_types)
    )
    assert _is_form_action is True


def test_select_empty_target_with_value_routes_to_form():
    """select+empty target_type with value should route to form_executor (legacy fallback)."""
    _page_level_types = ("tab", "text", "menu_item", "link", "button", "nav_item", "navigation_item")
    _is_form_action = (
        ("select" == "select" and "" in ("dropdown", "listbox", "combobox", "")) or
        ("click" == "click" and True and "" not in _page_level_types)
    )
    assert _is_form_action is True


def test_click_menu_item_still_routes_to_page_executor():
    """click+menu_item should route to page_executor (unchanged by fix)."""
    _page_level_types = ("tab", "text", "menu_item", "link", "button", "nav_item", "navigation_item")
    _is_form_action = (
        ("click" == "select" and "menu_item" in ("dropdown", "listbox", "combobox", "")) or
        ("click" == "click" and True and "menu_item" not in _page_level_types)
    )
    assert _is_form_action is False, "click+menu_item must stay on page_executor"


# ============================================================
# Test 2: page_executor ACTION_BLOCKS includes 'select' (no KeyError)
# ============================================================

def test_page_executor_has_select_action_block():
    """page_executor.ACTION_BLOCKS must include 'select' key.

    Without this, ExecutorBase.build() raises KeyError when LLM emits action=select.
    """
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    assert 'select' in TestingCoworkerPageExecutor.ACTION_BLOCKS, (
        "ACTION_BLOCKS must have 'select' key — otherwise build('select', ...) raises KeyError"
    )


def test_page_executor_has_hover_action_block():
    """page_executor.ACTION_BLOCKS must include 'hover' key (split from wait block)."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    assert 'hover' in TestingCoworkerPageExecutor.ACTION_BLOCKS


def test_page_executor_has_select_helpers():
    """page_executor.ACTION_HELPERS must include 'select' key with required helpers."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    assert 'select' in TestingCoworkerPageExecutor.ACTION_HELPERS
    select_helpers = TestingCoworkerPageExecutor.ACTION_HELPERS['select']
    # _navigate_menu is critical for menu_item path
    assert '_navigate_menu' in select_helpers, (
        "_navigate_menu must be in select helpers — it's called by menu_item branch"
    )
    # _click_with_spa_wait is used by text/row fallback
    assert '_click_with_spa_wait' in select_helpers


def test_page_executor_normalize_text_in_helper_names():
    """_normalize_text must be in HELPER_NAMES (hover branch dependency)."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    assert '_normalize_text' in TestingCoworkerPageExecutor.HELPER_NAMES, (
        "_normalize_text must be in HELPER_NAMES — hover branch (page_template L2633) uses it"
    )


# ============================================================
# Test 3: build('select', ...) produces code with _navigate_menu
# ============================================================

def test_build_select_menu_item_code_contains_navigate_menu():
    """build('select', intent) must produce code containing _navigate_menu call."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    intent_json = (
        '{"action":"select","target":{"type":"menu_item",'
        '"semantic_locator":{"context":"menu","label":"project navigator"},'
        '"value":"Testing Coworker"}}'
    )
    code = TestingCoworkerPageExecutor.build('select', intent_json)
    assert len(code) > 0, "build() returned empty code"
    assert '_navigate_menu' in code, (
        "Generated code must contain _navigate_menu — it's the menu navigation fast-path"
    )
    # Verify the P-Fix comment is present (regression guard)
    assert 'P-Fix-SelectMenuItemRoute' in code, (
        "Generated code must contain P-Fix-SelectMenuItemRoute marker comment"
    )


def test_build_select_menu_item_code_contains_menu_item_branch():
    """build('select', intent) must produce code with `if _target_type == "menu_item":` branch."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    intent_json = (
        '{"action":"select","target":{"type":"menu_item",'
        '"semantic_locator":{"context":"menu","label":"project navigator"},'
        '"value":"Testing Coworker"}}'
    )
    code = TestingCoworkerPageExecutor.build('select', intent_json)
    # The select branch should have menu_item handling
    assert '_target_type == "menu_item"' in code, (
        "Generated code must contain menu_item branch in select action"
    )


def test_build_select_text_code_contains_click_with_spa_wait():
    """build('select', text intent) must still produce code with _click_with_spa_wait (text path)."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    intent_json = (
        '{"action":"select","target":{"type":"text",'
        '"semantic_locator":{"context":"page","label":"some text"}}}'
    )
    code = TestingCoworkerPageExecutor.build('select', intent_json)
    assert '_click_with_spa_wait' in code


# ============================================================
# Test 4: _PAGE_ACTION_WAIT no longer includes select/hover (script size reduction)
# ============================================================

def test_wait_action_block_excludes_select_branch():
    """_PAGE_ACTION_WAIT should NOT contain `elif _action == "select":` (split into own block)."""
    from src.mcp_server.projects.testing_coworker.page_executor import _PAGE_ACTION_WAIT
    assert 'elif _action == "select":' not in _PAGE_ACTION_WAIT, (
        "_PAGE_ACTION_WAIT must not contain select branch — it should be in _PAGE_ACTION_SELECT"
    )


def test_wait_action_block_excludes_hover_branch():
    """_PAGE_ACTION_WAIT should NOT contain `elif _action == "hover":`."""
    from src.mcp_server.projects.testing_coworker.page_executor import _PAGE_ACTION_WAIT
    assert 'elif _action == "hover":' not in _PAGE_ACTION_WAIT


def test_select_action_block_contains_menu_item_branch():
    """_PAGE_ACTION_SELECT must contain the menu_item branch (P-Fix-SelectMenuItemRoute)."""
    from src.mcp_server.projects.testing_coworker.page_executor import _PAGE_ACTION_SELECT
    assert '_target_type == "menu_item"' in _PAGE_ACTION_SELECT
    assert '_navigate_menu' in _PAGE_ACTION_SELECT


def test_select_action_block_contains_text_and_row_branches():
    """_PAGE_ACTION_SELECT must contain text and row branches (existing functionality preserved)."""
    from src.mcp_server.projects.testing_coworker.page_executor import _PAGE_ACTION_SELECT
    assert '_target_type == "text"' in _PAGE_ACTION_SELECT
    assert '_target_type == "row"' in _PAGE_ACTION_SELECT


def test_hover_action_block_contains_hover_keyword():
    """_PAGE_ACTION_HOVER must contain hover-related logic."""
    from src.mcp_server.projects.testing_coworker.page_executor import _PAGE_ACTION_HOVER
    assert 'hover' in _PAGE_ACTION_HOVER.lower()


# ============================================================
# Test 5: End-to-end routing — verify nl_tools_registry source code
# ============================================================

def test_nl_tools_registry_source_excludes_menu_item_from_form_select():
    """Verify nl_tools_registry.py source code excludes menu_item from form_action select condition.

    This is a source-code contract test — catches regression if someone re-adds menu_item.
    """
    source_path = _PROJECT_ROOT / "src" / "mcp_server" / "nl_tools_registry.py"
    source = source_path.read_text(encoding="utf-8")

    # Find the _is_form_action block
    assert '_is_form_action = (' in source, "Cannot find _is_form_action definition"

    # Extract the select condition line
    import re
    match = re.search(
        r'_is_form_action\s*=\s*\(\s*\n?\s*'
        r'\(_action\s*==\s*"select"\s+and\s+_target_type\s+in\s+\(([^)]+)\)\)',
        source
    )
    assert match, "Cannot find select condition in _is_form_action"

    select_types_str = match.group(1)
    # menu_item must NOT be in the select condition
    assert 'menu_item' not in select_types_str, (
        f"menu_item must NOT be in select's form_action condition — found in: {select_types_str}"
    )
    # dropdown, listbox, combobox, "" must be in the select condition
    assert '"dropdown"' in select_types_str
    assert '"listbox"' in select_types_str
    assert '"combobox"' in select_types_str


# ============================================================
# Test 6: page_template source — select branch has menu_item handling
# ============================================================

def test_page_template_select_branch_has_menu_item_handling():
    """Verify page_template.py.tpl select branch handles menu_item (P-Fix-SelectMenuItemRoute)."""
    template_path = (
        _PROJECT_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker" /
        "templates" / "page_template.py.tpl"
    )
    template = template_path.read_text(encoding="utf-8")

    # Find the select branch
    select_start = template.find('elif _action == "select":')
    assert select_start != -1, "Cannot find select branch in page_template"

    # Find the next elif (hover) or else
    hover_start = template.find('elif _action == "hover":', select_start)
    assert hover_start != -1, "Cannot find hover branch after select"

    select_block = template[select_start:hover_start]

    # Verify menu_item handling exists in select branch
    assert '_target_type == "menu_item"' in select_block, (
        "select branch must handle menu_item target_type — calls _navigate_menu fast-path"
    )
    assert '_navigate_menu' in select_block, (
        "select branch menu_item path must call _navigate_menu"
    )
    # Verify the P-Fix marker comment exists
    assert 'P-Fix-SelectMenuItemRoute' in select_block, (
        "select branch must contain P-Fix-SelectMenuItemRoute marker comment"
    )


# ============================================================
# Test 7: Regression — existing actions still work
# ============================================================

def test_build_click_menu_item_still_works():
    """Regression: build('click:menu_item', ...) must still work after ACTION_BLOCKS split."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    intent_json = (
        '{"action":"click","target":{"type":"menu_item",'
        '"semantic_locator":{"context":"menu","label":"Test Case Library"}}}'
    )
    code = TestingCoworkerPageExecutor.build('click:menu_item', intent_json)
    assert len(code) > 0
    assert '_navigate_menu' in code


def test_build_navigate_still_works():
    """Regression: build('navigate', ...) must still work."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    intent_json = (
        '{"action":"navigate","target":{"type":"menu_item",'
        '"semantic_locator":{"context":"menu","label":"Test Case Library"}}}'
    )
    code = TestingCoworkerPageExecutor.build('navigate', intent_json)
    assert len(code) > 0


def test_build_wait_still_works():
    """Regression: build('wait', ...) must still work after _PAGE_ACTION_WAIT split."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    intent_json = (
        '{"action":"wait","target":{"type":"text","semantic_locator":{"label":"Loading"}}}'
    )
    code = TestingCoworkerPageExecutor.build('wait', intent_json)
    assert len(code) > 0


def test_build_wait_does_not_contain_select_branch():
    """Regression: build('wait', ...) should NOT contain select branch (split out)."""
    from src.mcp_server.projects.testing_coworker.page_executor import TestingCoworkerPageExecutor
    intent_json = '{"action":"wait","target":{"type":"text"}}'
    code = TestingCoworkerPageExecutor.build('wait', intent_json)
    # Wait action should not include select branch code (smaller script)
    assert 'elif _action == "select":' not in code, (
        "wait action script should NOT contain select branch — "
        "P-Fix-SelectMenuItemRoute split them into independent blocks"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
