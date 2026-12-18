"""Unit tests for FlowTableExecutor capability-gap closure (Tier B).

Spec: assess-harness-strategic-goal-gap Task 1.2.1 (2026-09-23).

Background: runtime_executability_precheck resolves the project TABLE executor
via FlowTableExecutor.ACTION_BLOCKS. The old block split spanned verify..else,
which silently swallowed the toggle and select branches that already existed in
table_template.py.tpl (same bug class as the page executor's WAIT extraction
swallowing hover), and navigate/hover had no block at all — a table-context
navigate/hover step fell to the fallback "Unsupported action for table
context".

Fix under test:
  1. Block split extended: verify stops at toggle; toggle/select/navigate/
     hover are separate ACTION_BLOCKS.
  2. navigate block added to the template (URL goto / menu-text link click
     with SPA wait); hover block added (row/cell/button hover reusing the
     click locator chain).
  3. ACTION_HELPERS seeded for the four actions.

Tests are hermetic: get_semantic_snapshot is monkeypatched to avoid the
localhost:5001 backend dependency.
"""
import ast

import pytest

from src.mcp_server.projects.flow.table_executor import FlowTableExecutor


# Minimal intent per action — codegen only needs action/target shape; the
# composed code is validated for syntax, not executed.
INTENTS = {
    "toggle": (
        '{"action":"toggle","target":{"type":"checkbox",'
        '"semantic_locator":{"context":"table","row":"first"}},"project":"flow"}'
    ),
    "select": (
        '{"action":"select","target":{"type":"dropdown",'
        '"semantic_locator":{"context":"table","row":"first","column":"Status"}},'
        '"value":"Active","project":"flow"}'
    ),
    "navigate_url": (
        '{"action":"navigate","target":{"type":"page",'
        '"value":"https://flow-qa.centific.com/tms/projects"},"project":"flow"}'
    ),
    "navigate_menu": (
        '{"action":"navigate","target":{"type":"menu_item","text":"Term Bases",'
        '"semantic_locator":{"menu_path":"Term Bases"}},"project":"flow"}'
    ),
    "hover": (
        '{"action":"hover","target":{"type":"cell",'
        '"semantic_locator":{"context":"table","row":"first",'
        '"column":"Project Name"}},"project":"flow"}'
    ),
    "click": (
        '{"action":"click","target":{"type":"button","text":"Export",'
        '"semantic_locator":{"context":"table","row":"first"}},"project":"flow"}'
    ),
}


@pytest.fixture(autouse=True)
def _no_snapshot_backend(monkeypatch):
    """Hermetic tests: build() fetches the semantic snapshot from config_loader
    (local import at call time) — patch it to return an empty snapshot."""
    monkeypatch.setattr(
        "src.mcp_server.config_loader.get_semantic_snapshot", lambda project: {}
    )


class TestActionBlocksRegistration:
    """ACTION_BLOCKS surface: four new actions, clean block boundaries."""

    def test_four_new_actions_registered(self):
        for action in ("toggle", "select", "navigate", "hover"):
            assert action in FlowTableExecutor.ACTION_BLOCKS, action

    @pytest.mark.parametrize(
        "action", ["click", "fill", "verify", "toggle", "select", "navigate", "hover"]
    )
    def test_block_first_line_normalized(self, action):
        assert FlowTableExecutor.ACTION_BLOCKS[action].startswith(
            f'if _action == "{action}":'
        )

    def test_verify_block_no_longer_swallows_toggle_select(self):
        """Regression guard for the old verify..else split: the verify block
        must not contain the toggle/select dispatch lines or bodies."""
        verify_block = FlowTableExecutor.ACTION_BLOCKS["verify"]
        assert 'elif _action == "toggle"' not in verify_block
        assert 'elif _action == "select"' not in verify_block
        assert '"toggled": _toggled_rows,' not in verify_block
        assert "table_inline:" not in verify_block

    def test_block_boundaries_disjoint(self):
        """Each dispatch line appears in exactly one block (no cross-swallow)."""
        blocks = FlowTableExecutor.ACTION_BLOCKS
        for marker in ('if _action == "toggle"',):
            owners = [k for k, b in blocks.items() if marker in b]
            assert owners == ["toggle"]
        # toggle body signature (multi-row checkbox toggle) only in toggle.
        # (The real return is multi-line JSON — match the single-line
        # "toggled" key; the select block uses "selected"/"_toggled_rows_s".)
        assert sum(
            1 for b in blocks.values() if '"toggled": _toggled_rows,' in b
        ) == 1
        # select inline-dropdown signature only in select.
        assert sum(
            1 for b in blocks.values() if "table_inline:" in b
        ) == 1
        # navigate URL branch only in navigate.
        assert sum(
            1 for b in blocks.values() if '"navigated": {"url"' in b
        ) == 1
        # hover call only in hover.
        assert sum(1 for b in blocks.values() if ".hover(" in b) == 1

    def test_navigate_block_semantics(self):
        nav = FlowTableExecutor.ACTION_BLOCKS["navigate"]
        assert "page.goto(" in nav
        assert "_click_with_spa_wait(" in nav
        assert "Unsupported action" not in nav.replace(
            "# ", ""
        ) or "previously fell" in nav  # only the comment may reference it

    def test_hover_block_semantics(self):
        hover = FlowTableExecutor.ACTION_BLOCKS["hover"]
        assert ".hover(" in hover
        assert "_locate_row(" in hover
        assert "_locate_cell(" in hover

    def test_fallback_shape_matches_page_executor(self):
        """FALLBACK_BLOCK is the bare else: fragment (precheck composes it
        under an if-chain) — same shape as the page executor's."""
        assert FlowTableExecutor.FALLBACK_BLOCK.lstrip().startswith("else:")


class TestTableActionsBuild:
    """All seven actions build through the table executor's own blocks."""

    @pytest.mark.parametrize(
        "action", ["click", "fill", "verify", "toggle", "select", "navigate", "hover"]
    )
    def test_build_parses(self, action):
        intent = INTENTS.get(action) or INTENTS["click"]
        code = FlowTableExecutor.build(action, intent)
        ast.parse(code)
        assert len(code) > 0

    def test_navigate_url_composes_goto(self):
        code = FlowTableExecutor.build("navigate", INTENTS["navigate_url"])
        assert "page.goto(" in code

    def test_navigate_menu_composes_spa_click(self):
        code = FlowTableExecutor.build("navigate", INTENTS["navigate_menu"])
        assert "_click_with_spa_wait(" in code

    def test_hover_composes_hover_call(self):
        code = FlowTableExecutor.build("hover", INTENTS["hover"])
        assert ".hover(" in code

    def test_toggle_composes_checkbox_branch(self):
        code = FlowTableExecutor.build("toggle", INTENTS["toggle"])
        assert '"checkbox"' in code or "checkbox" in code

    def test_unknown_action_raises_keyerror(self):
        with pytest.raises(KeyError, match="nonexistent_action"):
            FlowTableExecutor.build(
                "nonexistent_action", '{"action":"nonexistent_action"}'
            )

    def test_helpers_registered_for_new_actions(self):
        """ACTION_HELPERS seeds for the four actions must exist (used by the
        inline helper path and skip-list closure in ExecutorBase.build)."""
        helpers = FlowTableExecutor.ACTION_HELPERS
        assert "_locate_table" in helpers["toggle"]
        assert "_locate_cell" in helpers["select"]
        assert "_click_with_spa_wait" in helpers["navigate"]
        assert "_find_cell_click_target" in helpers["hover"]
