"""Unit tests for FlowPageExecutor capability-gap closure (Tier A).

Spec: assess-harness-strategic-goal-gap Task 1.2.1 (2026-09-22).

Background: runtime_executability_precheck resolves the project PAGE executor
and calls ExecutorBase.build() directly (bypassing the action_codegen
registered-builder alias layer). Form-context actions (select/upload/clear/
submit) raised KeyError on the page executor even though FlowFormExecutor
implements them; hover existed in the template dispatch chain but was never
registered (the old WAIT extraction spanned wait..else and swallowed the hover
block); toggle was only reachable via the action_codegen alias layer.

Fix under test:
  1. WAIT block extraction now spans wait..hover (hover no longer swallowed).
  2. hover registered in ACTION_BLOCKS; toggle routes through the click block
     (P-NormalizeToggle normalizes switch/checkbox targets in-template).
  3. select/upload/clear/submit delegate to FlowFormExecutor.build().

Tests are hermetic: get_semantic_snapshot is monkeypatched to avoid the
localhost:5001 backend dependency.
"""
import ast
from pathlib import Path

import pytest

from src.mcp_server.projects.flow.page_executor import FlowPageExecutor
from src.mcp_server.projects.flow.form_executor import FlowFormExecutor


# Minimal intent per action — codegen only needs action/target shape; the
# composed code is validated for syntax, not executed.
INTENTS = {
    "select": '{"action":"select","target":{"type":"dropdown","text":"Status"},"value":"Active","project":"flow"}',
    "upload": '{"action":"upload","target":{"type":"file_input","text":"Upload"},"value":"C:/tmp/f.pdf","project":"flow"}',
    "clear": '{"action":"clear","target":{"type":"input","text":"Name"},"project":"flow"}',
    "submit": '{"action":"submit","target":{"type":"form","text":"Save"},"project":"flow"}',
    "hover": '{"action":"hover","target":{"type":"button","text":"Export"},"project":"flow"}',
    "toggle": '{"action":"toggle","target":{"type":"switch","text":"Enable"},"project":"flow"}',
}


@pytest.fixture(autouse=True)
def _no_snapshot_backend(monkeypatch):
    """Hermetic tests: build() fetches the semantic snapshot from config_loader
    (local import at call time) — patch it to return an empty snapshot."""
    monkeypatch.setattr(
        "src.mcp_server.config_loader.get_semantic_snapshot", lambda project: {}
    )


class TestActionBlocksRegistration:
    """ACTION_BLOCKS surface: hover registered, toggle routed, wait clean."""

    def test_hover_registered(self):
        assert "hover" in FlowPageExecutor.ACTION_BLOCKS

    def test_toggle_registered(self):
        assert "toggle" in FlowPageExecutor.ACTION_BLOCKS

    def test_toggle_maps_to_click_block(self):
        """P-NormalizeToggle: toggle is handled by the click branch in-template,
        so the toggle key must map to the same block as click."""
        assert FlowPageExecutor.ACTION_BLOCKS["toggle"] is (
            FlowPageExecutor.ACTION_BLOCKS["click"]
        )

    def test_extracted_blocks_keep_normalized_dispatch_lines(self):
        """Block extraction normalizes elif→if on the first line (precheck
        composes these blocks; a bare elif would be a syntax error)."""
        assert FlowPageExecutor.ACTION_BLOCKS["hover"].startswith(
            'if _action == "hover":'
        )
        assert FlowPageExecutor.ACTION_BLOCKS["click"].startswith(
            'if _action == "click":'
        )

    def test_hover_block_calls_hover_method(self):
        hover_block = FlowPageExecutor.ACTION_BLOCKS["hover"]
        assert ".hover(" in hover_block
        assert "Unsupported action" not in hover_block

    def test_wait_block_does_not_contain_hover_code(self):
        """Regression guard for the old bug: the WAIT extraction spanned
        wait..else and silently swallowed the hover branch."""
        wait_block = FlowPageExecutor.ACTION_BLOCKS["wait"]
        assert ".hover(" not in wait_block
        assert 'elif _action == "hover"' not in wait_block
        # Wait block still holds its own branch body (status "waited" return).
        assert '"waited"' in wait_block

    def test_page_executor_has_no_form_action_keys(self):
        """Delegation precondition: form actions must NOT be page ACTION_BLOCKS
        keys (otherwise build() would not delegate to FlowFormExecutor)."""
        for action in ("select", "upload", "clear", "submit"):
            assert action not in FlowPageExecutor.ACTION_BLOCKS, action


class TestFormDelegation:
    """select/upload/clear/submit must produce exactly the form executor's code."""

    @pytest.mark.parametrize("action", ["select", "upload", "clear", "submit"])
    def test_delegated_output_equals_form_executor(self, action):
        page_code = FlowPageExecutor.build(action, INTENTS[action])
        form_code = FlowFormExecutor.build(action, INTENTS[action])
        assert page_code == form_code

    @pytest.mark.parametrize("action", ["select", "upload", "clear", "submit"])
    def test_delegated_output_parses(self, action):
        code = FlowPageExecutor.build(action, INTENTS[action])
        ast.parse(code)
        assert len(code) > 0


class TestPageActionsBuild:
    """hover/toggle build through the page executor's own blocks."""

    @pytest.mark.parametrize("action", ["hover", "toggle"])
    def test_build_parses(self, action):
        code = FlowPageExecutor.build(action, INTENTS[action])
        ast.parse(code)
        assert len(code) > 0

    def test_hover_composed_code_contains_hover_logic(self):
        """Composed code is AST-sliced by target.type (P3-PhaseC2), so the full
        dispatch line is absent — assert the slice keeps the hover call."""
        code = FlowPageExecutor.build("hover", INTENTS["hover"])
        assert ".hover(" in code

    def test_toggle_composed_code_hits_switch_branch(self):
        """toggle + target.type=switch composes the click block sliced to the
        switch/checkbox handler (P-Fix-SwitchClick branch)."""
        code = FlowPageExecutor.build("toggle", INTENTS["toggle"])
        assert '_target_type in ("switch", "checkbox")' in code


class TestUnknownAction:
    """Unregistered actions must still raise KeyError (precheck visibility)."""

    def test_unknown_action_raises_keyerror(self):
        with pytest.raises(KeyError, match="nonexistent_action"):
            FlowPageExecutor.build(
                "nonexistent_action", '{"action":"nonexistent_action"}'
            )

    def test_helpers_registered_for_new_actions(self):
        """ACTION_HELPERS seeds for hover/toggle must exist (used by the inline
        helper path and skip-list closure in ExecutorBase.build)."""
        helpers = FlowPageExecutor.ACTION_HELPERS
        assert "_locate_page_button" in helpers["hover"]
        assert "_click_with_spa_wait" in helpers["toggle"]


class TestNavMenuInlineExpand:
    """_navigate_menu must expand AntD inline submenus and alias-translate
    leaf names (P-NavExpand / P-NavAlias, 2026-09-23).

    Probe evidence (flow-qa sidebar): 'Assets' children (Term Bases,
    Translation Memories, ...) are visible=false until the submenu title is
    CLICKED — hover does not expand inline menus, so every leaf search saw
    zero visible items and navigate failed with "Menu item 'Term Base' not
    found" even though the element existed in the DOM.
    """

    NAV_INTENT = (
        '{"action":"navigate","target":{"type":"menu","menu_path":"Term Base"},'
        '"project":"flow"}'
    )

    def _tpl_source(self) -> str:
        from src.mcp_server.projects.flow.page_executor import _TEMPLATE_PATH
        return _TEMPLATE_PATH.read_text(encoding="utf-8")

    def test_click_expand_precedes_leaf_search(self):
        """The click-expand loop must exist inside the Smart fallback and use
        CLICK (not hover) on submenu titles."""
        src = self._tpl_source()
        assert "P-NavExpand" in src
        expand_idx = src.index("P-NavExpand")
        assert 'await _sm.click(timeout={FAST_TIMEOUT})' in src
        # expansion runs before the alias-candidate leaf search
        assert expand_idx < src.index("P-NavAlias")

    def test_build_navigate_parses_with_new_fallbacks(self):
        """A navigate intent composes code that parses and keeps the
        _navigate_menu helper call; the expand/alias mechanisms live inside
        that helper (externalized via P2-HelperBundle)."""
        code = FlowPageExecutor.build("navigate", self.NAV_INTENT)
        ast.parse(code)
        assert "_navigate_menu" in code

    def test_alias_map_same_source_with_precheck(self):
        """Executor alias map must cover every precheck _NAV_NAME_ALIASES
        entry (SameSource: the gate must never pass a translation the
        executor cannot resolve)."""
        import re
        import sys

        root = Path(__file__).resolve().parents[1]
        for p in (str(root / "scripts"),):
            if p not in sys.path:
                sys.path.insert(0, p)
        from semantic_harness._80_precheck.runtime_executability_precheck import (
            _NAV_NAME_ALIASES,
        )

        src = self._tpl_source()
        m = re.search(r"_nav_alias_map = (\{.*?\n    \})", src, re.S)
        assert m, "executor alias map not found in template"
        executor_map = ast.literal_eval(m.group(1))
        for key, value in _NAV_NAME_ALIASES.items():
            assert executor_map.get(key) == value, (
                f"executor alias map missing/mismatches precheck alias "
                f"{key!r} -> {value!r}"
            )
