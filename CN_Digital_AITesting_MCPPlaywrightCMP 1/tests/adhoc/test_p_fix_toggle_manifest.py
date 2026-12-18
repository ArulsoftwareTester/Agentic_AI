"""P-Fix-ToggleManifest (2026-07-23): Unit tests for centrifuge_form toggle action.

Root cause: form_executor.py had a _register_action_builder override that aliased
"toggle"→"click", which bypassed form_template.py.tpl's dedicated toggle branch
(L915-1009) → "Unsupported form action 'toggle'" at runtime.

Fix:
  1. Added 'toggle' to ACTION_BLOCKS (slices the toggle block from form_template)
  2. Added 'toggle' to ACTION_HELPERS (includes _locate_form + _is_choice_checked)
  3. Removed the _register_action_builder override that aliased toggle→click

Evidence: runGuid=da93a8b5 Step5 — action=toggle, target_type=switch, context=form
→ LLM Router produced correct intent, but executor returned
"Unsupported form action 'toggle' for centrifuge_pricing".
"""
import json
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.mcp_server.projects.centrifuge_pricing.form_executor import (
    CentrifugeFormExecutor,
    _FORM_ACTION_TOGGLE,
    _ACTION_HELPER_NAMES,
)


class TestCentrifugeFormToggleManifest:
    """Verify toggle action is correctly registered in centrifuge_form manifest."""

    def test_toggle_in_action_blocks(self):
        # Without this, build_sample_code falls back to full template render,
        # which includes ALL blocks (works but bloats sample_code).
        # With it, only the toggle block + helpers are rendered (minimal code).
        assert "toggle" in CentrifugeFormExecutor.ACTION_BLOCKS, (
            "toggle must be in ACTION_BLOCKS so ExecutorBase.build('toggle', intent) "
            "slices the toggle block from form_template.py.tpl"
        )

    def test_toggle_action_helpers_include_is_choice_checked(self):
        # toggle block uses _is_choice_checked (shared helper for shadcn/ui
        # Switch/Checkbox aria-checked/data-state judgment). Without this helper
        # in ACTION_HELPERS, the toggle block would reference an undefined function.
        assert "toggle" in _ACTION_HELPER_NAMES, (
            "toggle must be in _ACTION_HELPER_NAMES so its required helpers are emitted"
        )
        helpers = _ACTION_HELPER_NAMES["toggle"]
        assert "_is_choice_checked" in helpers, (
            "_is_choice_checked is required by toggle block to judge Switch/Checkbox state"
        )
        assert "_locate_form" in helpers, (
            "_locate_form is required by toggle block to find the form container"
        )

    def test_toggle_block_is_non_empty(self):
        # The sliced toggle block must not be empty — if it is, the form_template
        # toggle branch (L915-1009) was not found during line scanning.
        assert _FORM_ACTION_TOGGLE.strip(), (
            "Toggle action block is empty — check that form_template.py.tpl has "
            "'elif _action == \"toggle\":' line for find_template_line to locate"
        )

    def test_toggle_block_contains_is_choice_checked_call(self):
        # The toggle block should reference _is_choice_checked (the shared helper
        # for shadcn/ui Switch/Checkbox state judgment).
        assert "_is_choice_checked" in _FORM_ACTION_TOGGLE, (
            "Toggle block must call _is_choice_checked for state judgment. "
            "If it doesn't, the block may have been sliced incorrectly."
        )

    def test_toggle_block_contains_role_switch_locator(self):
        # The toggle block should locate role='switch' or role='checkbox' elements.
        assert "switch" in _FORM_ACTION_TOGGLE or "checkbox" in _FORM_ACTION_TOGGLE, (
            "Toggle block must locate switch/checkbox elements"
        )


class TestCentrifugeFormToggleBuild:
    """Verify CentrifugeFormExecutor.build('toggle', intent) produces valid code."""

    def test_build_toggle_returns_string(self):
        intent = {
            "action": "toggle",
            "target": {
                "type": "switch",
                "semantic_locator": {
                    "context": "form",
                    "label": "Active Status",
                },
            },
            "post_action": {"wait_navigation": False},
        }
        intent_json = json.dumps(intent)
        code = CentrifugeFormExecutor.build("toggle", intent_json)
        assert isinstance(code, str)
        assert code, "build('toggle', intent) must return non-empty code"

    def test_build_toggle_includes_toggle_block(self):
        # The rendered code must contain the toggle action block (not the click block).
        intent = {
            "action": "toggle",
            "target": {
                "type": "switch",
                "semantic_locator": {"context": "form", "label": "Active Status"},
            },
        }
        code = CentrifugeFormExecutor.build("toggle", json.dumps(intent))
        # The toggle block should be present (it uses _is_choice_checked)
        assert "_is_choice_checked" in code, (
            "build('toggle', intent) must include the toggle block which uses _is_choice_checked"
        )
        # Intent must be injected
        assert "Active Status" in code, "Intent label must be injected into sample_code"

    def test_build_toggle_includes_locate_form_helper(self):
        # _locate_form is in toggle's ACTION_HELPERS — it should be emitted.
        intent = {
            "action": "toggle",
            "target": {
                "type": "switch",
                "semantic_locator": {"context": "form", "label": "Active Status"},
            },
        }
        code = CentrifugeFormExecutor.build("toggle", json.dumps(intent))
        assert "async def _locate_form" in code or "def _locate_form" in code, (
            "_locate_form helper must be emitted (it's in toggle's ACTION_HELPERS)"
        )

    def test_build_toggle_includes_is_choice_checked_helper(self):
        # _is_choice_checked is in toggle's ACTION_HELPERS — it should be emitted.
        intent = {
            "action": "toggle",
            "target": {
                "type": "switch",
                "semantic_locator": {"context": "form", "label": "Active Status"},
            },
        }
        code = CentrifugeFormExecutor.build("toggle", json.dumps(intent))
        assert "async def _is_choice_checked" in code or "def _is_choice_checked" in code, (
            "_is_choice_checked helper must be emitted (it's in toggle's ACTION_HELPERS)"
        )


class TestNoToggleToClickAlias:
    """Verify the old _register_action_builder toggle→click alias is removed."""

    def test_no_toggle_alias_in_action_builders(self):
        # The old override registered centrifuge_form:toggle → build("click", intent),
        # which bypassed the toggle block. After P-Fix-ToggleManifest, toggle should
        # NOT be in _ACTION_BUILDERS (it's handled by ACTION_BLOCKS directly).
        from src.mcp_server.action_codegen import _ACTION_BUILDERS
        # toggle should NOT be aliased to click builder
        key = "centrifuge_form:toggle"
        if key in _ACTION_BUILDERS:
            # If present, it must NOT be the old click-aliasing lambda.
            # We can't easily inspect the lambda body, but we can check that
            # building via the registry produces toggle code (with _is_choice_checked),
            # not click code (with _locate_button as primary).
            builder = _ACTION_BUILDERS[key]
            intent = json.dumps({
                "action": "toggle",
                "target": {"type": "switch", "semantic_locator": {"label": "Test"}},
            })
            code = builder(intent)
            assert "_is_choice_checked" in code, (
                "If centrifuge_form:toggle is registered, it must produce toggle block code "
                "(with _is_choice_checked), not click block code. The old alias to "
                "build('click', intent) must be removed."
            )
