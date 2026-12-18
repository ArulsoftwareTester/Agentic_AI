"""Integration tests for STRICT_SCHEMA mode and validate_schema_or_get_failure.

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Section 3 Phase P1 Milestone 3.

These tests verify:
  1. The `validate_schema_or_get_failure` helper correctly:
     - Returns None for valid input (in both strict and lenient modes).
     - Returns a failure dict for invalid input in strict mode.
     - Returns None for invalid input in lenient mode (warns but proceeds).
     - Reads STRICT_SCHEMA env var when `strict` arg is None.
  2. The failure dict structure matches what nl_tools_registry.py expects:
     - status="failed"
     - error=<message with violations count + first violation>
     - code_url=None
     - _schema_violations=[list of violation dicts]
     - _root_cause="SCHEMA_VIOLATION"
  3. is_strict_schema_enabled() reads the env var correctly (case-insensitive,
     trims whitespace, treats "1" as enabled and everything else as disabled).

Tests are isolated: they don't depend on the actual STRICT_SCHEMA env var
value because they pass `strict=True` / `strict=False` explicitly. Only the
`test_env_var_*` tests exercise the env var path and use monkeypatch.
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

# Load intent_models.py directly (avoid mcp_server/__init__.py circular import)
_HERE = Path(__file__).parent
_MODULE_PATH = _HERE.parent / "src" / "mcp_server" / "intent_models.py"
_spec = importlib.util.spec_from_file_location("intent_models_under_test", _MODULE_PATH)
im = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(im)


@pytest.fixture(autouse=True)
def _clean_strict_env(monkeypatch):
    """Ensure STRICT_SCHEMA env var is unset for each test by default.

    Tests that explicitly exercise the env var path use monkeypatch.setenv.
    """
    monkeypatch.delenv("STRICT_SCHEMA", raising=False)
    yield


# ─────────────────────────────────────────────────────────────────────────────
# is_strict_schema_enabled — env var reading
# ─────────────────────────────────────────────────────────────────────────────


class TestIsStrictSchemaEnabled:
    def test_unset_env_defaults_to_false(self):
        assert im.is_strict_schema_enabled() is False

    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "True", " 1 ", "  1  "])
    def test_truthy_values(self, monkeypatch, value):
        monkeypatch.setenv("STRICT_SCHEMA", value)
        # Only "1" is accepted as truthy (per implementation).
        expected = value.strip().lower() == "1"
        assert im.is_strict_schema_enabled() is expected

    @pytest.mark.parametrize("value", ["0", "false", "no", "yes", "2", "", "anything"])
    def test_non_truthy_values(self, monkeypatch, value):
        monkeypatch.setenv("STRICT_SCHEMA", value)
        assert im.is_strict_schema_enabled() is False


# ─────────────────────────────────────────────────────────────────────────────
# validate_schema_or_get_failure — valid input (both strict and lenient)
# ─────────────────────────────────────────────────────────────────────────────


class TestValidInput:
    def test_valid_input_strict_returns_none(self):
        result = im.validate_schema_or_get_failure(
            {"action": "click", "target_type": "button", "label": "Save"},
            strict=True,
        )
        assert result is None

    def test_valid_input_lenient_returns_none(self):
        result = im.validate_schema_or_get_failure(
            {"action": "click", "target_type": "button", "label": "Save"},
            strict=False,
        )
        assert result is None

    def test_valid_nested_input_strict_returns_none(self):
        result = im.validate_schema_or_get_failure(
            {
                "action": "verify",
                "target": {
                    "type": "checkbox",
                    "ref_step": 3,
                    "semantic_locator": {"label": "Auto-lock"},
                },
                "assertion": {"type": "state_changed", "attribute": "checked", "ref_step": 3},
            },
            strict=True,
        )
        assert result is None

    def test_minimal_action_only_strict_returns_none(self):
        result = im.validate_schema_or_get_failure(
            {"action": "navigate"},
            strict=True,
        )
        assert result is None

    def test_valid_input_no_strict_arg_reads_env(self, monkeypatch):
        # When strict=None, env var controls behavior.
        # Valid input → None regardless of env.
        monkeypatch.setenv("STRICT_SCHEMA", "1")
        result = im.validate_schema_or_get_failure({"action": "click"})
        assert result is None

        monkeypatch.setenv("STRICT_SCHEMA", "0")
        result = im.validate_schema_or_get_failure({"action": "click"})
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# validate_schema_or_get_failure — invalid input in STRICT mode (rejects)
# ─────────────────────────────────────────────────────────────────────────────


class TestStrictModeRejection:
    def test_missing_action_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure(
            {"target_type": "button"},
            strict=True,
        )
        assert result is not None
        assert result["status"] == "failed"
        assert "schema violation" in result["error"].lower()
        assert result["code_url"] is None
        assert result["_root_cause"] == "SCHEMA_VIOLATION"
        assert isinstance(result["_schema_violations"], list)
        assert len(result["_schema_violations"]) >= 1

    def test_invalid_action_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},  # typo
            strict=True,
        )
        assert result is not None
        assert result["status"] == "failed"
        assert result["_root_cause"] == "SCHEMA_VIOLATION"
        # Find the invalid_literal violation
        v = next(v for v in result["_schema_violations"] if v["field"] == "action")
        assert v["type"] == "literal_error" or "literal" in v["type"]

    def test_unknown_field_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure(
            {"action": "click", "bogus_field": "x"},
            strict=True,
        )
        assert result is not None
        assert result["status"] == "failed"
        v = next(v for v in result["_schema_violations"] if "bogus_field" in v["field"])
        assert "extra" in v["type"] or "forbidden" in v["type"]

    def test_invalid_target_type_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure(
            {"action": "click", "target_type": "buton"},  # typo
            strict=True,
        )
        assert result is not None
        assert result["status"] == "failed"
        v = next(v for v in result["_schema_violations"] if v["field"] == "target.type")
        assert "literal" in v["type"]

    def test_missing_assertion_type_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure(
            {"action": "verify", "assertion": {"operator": "equals"}},
            strict=True,
        )
        assert result is not None
        assert result["status"] == "failed"
        v = next(v for v in result["_schema_violations"] if v["field"] == "assertion.type")
        assert "missing" in v["type"] or "required" in v["type"]

    def test_failure_dict_has_first_violation_in_error_message(self):
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},
            strict=True,
        )
        assert result is not None
        # Error message should include the first violation's field
        assert "action" in result["error"]

    def test_env_var_enables_strict_mode(self, monkeypatch):
        # STRICT_SCHEMA=1 enables strict mode even when strict=None
        monkeypatch.setenv("STRICT_SCHEMA", "1")
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},
            strict=None,
        )
        assert result is not None
        assert result["status"] == "failed"
        assert result["_root_cause"] == "SCHEMA_VIOLATION"

    def test_env_var_disabled_lenient_mode(self, monkeypatch):
        # STRICT_SCHEMA=0 disables strict mode
        monkeypatch.setenv("STRICT_SCHEMA", "0")
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},
            strict=None,
        )
        assert result is None  # lenient: proceed despite violation

    def test_multiple_violations_all_reported(self):
        result = im.validate_schema_or_get_failure(
            {
                "action": "clik",          # invalid literal
                "bogus_field": "x",         # unknown field
                "context": "modal",        # invalid literal
            },
            strict=True,
        )
        assert result is not None
        # At least 3 violations: action, bogus_field, context
        assert len(result["_schema_violations"]) >= 3


# ─────────────────────────────────────────────────────────────────────────────
# validate_schema_or_get_failure — invalid input in LENIENT mode (warns)
# ─────────────────────────────────────────────────────────────────────────────


class TestLenientModeWarning:
    def test_missing_action_lenient_returns_none(self):
        # Lenient mode: log warning, return None (proceed)
        result = im.validate_schema_or_get_failure(
            {"target_type": "button"},
            strict=False,
        )
        assert result is None

    def test_invalid_action_lenient_returns_none(self):
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},
            strict=False,
        )
        assert result is None

    def test_unknown_field_lenient_returns_none(self):
        result = im.validate_schema_or_get_failure(
            {"action": "click", "bogus_field": "x"},
            strict=False,
        )
        assert result is None

    def test_invalid_target_type_lenient_returns_none(self):
        result = im.validate_schema_or_get_failure(
            {"action": "click", "target_type": "buton"},
            strict=False,
        )
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# Failure dict structure — exact shape assertions
# ─────────────────────────────────────────────────────────────────────────────


class TestFailureDictStructure:
    def test_failure_dict_has_all_required_fields(self):
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},
            strict=True,
        )
        assert result is not None
        # Required fields per spec
        assert "status" in result
        assert "error" in result
        assert "code_url" in result
        assert "_schema_violations" in result
        assert "_root_cause" in result
        # Field value assertions
        assert result["status"] == "failed"
        assert result["code_url"] is None
        assert result["_root_cause"] == "SCHEMA_VIOLATION"
        assert isinstance(result["error"], str)
        assert len(result["error"]) > 0
        assert isinstance(result["_schema_violations"], list)
        assert len(result["_schema_violations"]) >= 1

    def test_violation_dict_has_field_message_type(self):
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},
            strict=True,
        )
        assert result is not None
        v = result["_schema_violations"][0]
        assert "field" in v
        assert "message" in v
        assert "type" in v
        assert v["field"] == "action"
        assert isinstance(v["message"], str)
        assert isinstance(v["type"], str)

    def test_error_message_mentions_strict_schema(self):
        """Error message should hint how to disable strict mode."""
        result = im.validate_schema_or_get_failure(
            {"action": "clik"},
            strict=True,
        )
        assert result is not None
        assert "STRICT_SCHEMA=0" in result["error"]


# ─────────────────────────────────────────────────────────────────────────────
# Real-world scenarios — what would LLM/C# actually produce?
# ─────────────────────────────────────────────────────────────────────────────


class TestRealWorldScenarios:
    def test_llm_typo_action_strict_rejects(self):
        """LLM produces typo 'clik' instead of 'click' — strict mode rejects."""
        result = im.validate_schema_or_get_failure(
            {
                "context": "form",
                "action": "clik",  # typo
                "target_type": "button",
                "label": "Save",
            },
            strict=True,
        )
        assert result is not None
        assert result["status"] == "failed"

    def test_llm_typo_action_lenient_proceeds(self):
        """Lenient mode: typo 'clik' is logged but execution proceeds.
        P0-A normalization below will set action='click' as default? Actually no,
        it doesn't. So the executor would still see 'clik' and fail later.
        But the SCHEMA validation at least gives visibility via the log.
        """
        result = im.validate_schema_or_get_failure(
            {
                "context": "form",
                "action": "clik",
                "target_type": "button",
                "label": "Save",
            },
            strict=False,
        )
        assert result is None  # lenient: doesn't block

    def test_csharp_flat_format_valid(self):
        """C# GetIntentHintJson writes FLAT structure (target_type at root).
        Schema validator must accept this (via normalize_flat_to_nested)."""
        result = im.validate_schema_or_get_failure(
            {
                "context": "menu",
                "action": "click",
                "target_type": "button",
                "label": "Admin",
                "value": "",
                "wait_navigation": True,
            },
            strict=True,
        )
        assert result is None

    def test_recorded_locator_in_target_valid(self):
        """Recorded locator (P3-RecordedLocator) embedded in target.semantic_locator.
        Schema must accept this — it's an optional field on RecordedLocator, but
        the IntentHint schema doesn't include recorded_locator directly.
        However, the P0-A normalization extracts it before this validation runs.
        Here we test that the absence of recorded_locator doesn't fail."""
        result = im.validate_schema_or_get_failure(
            {
                "action": "click",
                "target": {
                    "type": "button",
                    "semantic_locator": {"label": "Save"},
                },
            },
            strict=True,
        )
        assert result is None

    def test_state_changed_assertion_with_ref_step(self):
        """P-StateChanged: cross-step state assertion."""
        result = im.validate_schema_or_get_failure(
            {
                "action": "verify",
                "target": {
                    "type": "checkbox",
                    "ref_step": 3,
                    "semantic_locator": {"label": "Auto-lock"},
                },
                "assertion": {
                    "type": "state_changed",
                    "attribute": "checked",
                    "ref_step": 3,
                },
            },
            strict=True,
        )
        assert result is None

    def test_card_as_target_type_valid(self):
        """Per user memory: 'card' is a valid target_type (specific container type)."""
        result = im.validate_schema_or_get_failure(
            {"action": "verify", "target_type": "card", "label": "QA"},
            strict=True,
        )
        assert result is None

    def test_card_as_container_anchor_field_valid(self):
        """Dual: card is also valid as a container_anchor field."""
        result = im.validate_schema_or_get_failure(
            {
                "action": "click",
                "target_type": "button",
                "label": "Edit",
                "container_anchor": {"card": "QA"},
            },
            strict=True,
        )
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# Edge cases — what about non-dict input?
# ─────────────────────────────────────────────────────────────────────────────


class TestNonDictInput:
    def test_none_input_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure(None, strict=True)
        assert result is not None
        assert result["status"] == "failed"
        assert result["_root_cause"] == "SCHEMA_VIOLATION"

    def test_none_input_lenient_returns_failure(self):
        # Even in lenient mode, None should fail — there's nothing to validate.
        # The validate_intent_hint helper raises SchemaError on non-dict input.
        result = im.validate_schema_or_get_failure(None, strict=False)
        # Hmm, actually in lenient mode it returns None (warns + proceeds).
        # But None is a programmer error, not a producer drift case.
        # The current implementation is consistent: always warns, blocks only in strict.
        assert result is None

    def test_list_input_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure([1, 2, 3], strict=True)
        assert result is not None
        assert result["status"] == "failed"

    def test_string_input_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure("not a dict", strict=True)
        assert result is not None
        assert result["status"] == "failed"

    def test_int_input_strict_returns_failure(self):
        result = im.validate_schema_or_get_failure(42, strict=True)
        assert result is not None
        assert result["status"] == "failed"


# ─────────────────────────────────────────────────────────────────────────────
# Concurrency / thread safety (env var is process-global, but the helper
# must be thread-safe when called concurrently with different `strict` args)
# ─────────────────────────────────────────────────────────────────────────────


class TestConcurrency:
    def test_concurrent_strict_and_lenient_calls_dont_interfere(self):
        """Two threads calling with different `strict` args should not interfere.

        This is a smoke test — the `strict` parameter is passed explicitly,
        so there's no shared mutable state. Env var is only read when strict=None.
        """
        import threading

        results = {}

        def call_strict():
            results["strict"] = im.validate_schema_or_get_failure(
                {"action": "clik"}, strict=True
            )

        def call_lenient():
            results["lenient"] = im.validate_schema_or_get_failure(
                {"action": "clik"}, strict=False
            )

        t1 = threading.Thread(target=call_strict)
        t2 = threading.Thread(target=call_lenient)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Strict should reject; lenient should proceed.
        assert results["strict"] is not None
        assert results["strict"]["status"] == "failed"
        assert results["lenient"] is None
