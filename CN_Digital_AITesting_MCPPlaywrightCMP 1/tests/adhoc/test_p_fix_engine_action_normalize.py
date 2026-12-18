"""P-Fix-EngineActionNormalize unit tests (2026-09-24).

Evidence: platform run runId=1022393037923295233 (suite Test For Spring19)
carried step 1 action as the compound canonical string
``navigate '导航栏' menu_item`` (harness standardize v2 format). Every
dispatch site compares the action with exact equality, so the compound
string missed all branches; the C# LLM fallback re-routed the step as
action=click + target_type=menu_item and the click chain raised
"Unsupported target type for page click: menu_item".

Fix under test: ``_normalize_action_token`` reduces a compound action string
to its first whitespace token (lowercased) before schema validation and
context inference in structured_intent_executor.
"""
from pathlib import Path

import pytest

from src.mcp_server.nl_tools_registry import _normalize_action_token

REGISTRY_PATH = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "nl_tools_registry.py"
)


class TestCompoundActionNormalization:
    """Compound canonical-step action strings reduce to their first token."""

    def test_navigate_with_label_and_type(self):
        parsed = {"action": "navigate '导航栏' menu_item"}
        assert _normalize_action_token(parsed)["action"] == "navigate"

    def test_click_with_label_and_type(self):
        parsed = {"action": "click 'Save' button"}
        assert _normalize_action_token(parsed)["action"] == "click"

    def test_first_token_lowercased(self):
        parsed = {"action": "Navigate '导航栏' menu_item"}
        assert _normalize_action_token(parsed)["action"] == "navigate"

    def test_leading_whitespace_compound(self):
        parsed = {"action": "  fill '用户名' input"}
        assert _normalize_action_token(parsed)["action"] == "fill"


class TestPlainActionPassthrough:
    """Plain single-token actions pass through unchanged."""

    def test_plain_navigate_unchanged(self):
        parsed = {"action": "navigate"}
        assert _normalize_action_token(parsed)["action"] == "navigate"

    def test_plain_click_unchanged(self):
        parsed = {"action": "click"}
        assert _normalize_action_token(parsed)["action"] == "click"

    def test_missing_action_unchanged(self):
        parsed = {"target": {"type": "button"}}
        assert "action" not in _normalize_action_token(parsed)

    def test_empty_action_unchanged(self):
        parsed = {"action": ""}
        assert _normalize_action_token(parsed)["action"] == ""

    def test_non_string_action_unchanged(self):
        parsed = {"action": None}
        assert _normalize_action_token(parsed)["action"] is None

    def test_non_dict_input_unchanged(self):
        assert _normalize_action_token("not-a-dict") == "not-a-dict"


class TestUnknownHeadTokenGuard:
    """Unknown head tokens keep the original string (fail loudly, not misroute)."""

    def test_unknown_head_token_untouched(self):
        original = "frobnicate 'X' widget"
        parsed = {"action": original}
        assert _normalize_action_token(parsed)["action"] == original


class TestExecutorWiring:
    """The normalization is applied at the structured_intent_executor entry,
    BEFORE schema validation (so compound actions validate cleanly)."""

    def test_call_site_after_parse_before_schema_validation(self):
        src = REGISTRY_PATH.read_text(encoding="utf-8")
        norm_pos = src.find("parsed = _normalize_action_token(parsed)")
        parse_pos = src.find("parsed = _stdjson.loads(intent)")
        schema_pos = src.find("validate_schema_or_get_failure")
        assert parse_pos != -1, "intent JSON parse missing"
        assert norm_pos != -1, "normalization call missing in executor"
        assert schema_pos != -1, "schema validation call missing in executor"
        assert parse_pos < norm_pos, "normalization must run AFTER the JSON parse"
        assert norm_pos < schema_pos, (
            "normalization must run BEFORE schema validation"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
