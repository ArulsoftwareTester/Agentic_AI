"""Unit tests for startup_permission_check — AI tool vs Web UI permission gate.

Covers the four policy branches from the spec:

1. ai_tool + --allow-executor-fix          → ALLOWED (executor_fix_permitted=True)
2. ai_tool without --allow-executor-fix     → WARN (read-only, not blocked)
3. web_ui + --allow-executor-fix           → BLOCKED (raises PermissionCheckError)
4. web_ui without --allow-executor-fix     → DEFAULT (read-only, not blocked)

Plus stamp-writing tests (write_permission_stamp).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure scripts/ is on sys.path so `semantic_harness` is importable in tests.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._45_rules.rule_base import RunContext
from semantic_harness._45_rules.startup_permission_check import (
    PermissionCheckError,
    PermissionDecision,
    check_startup_permissions,
    write_permission_stamp,
)


# ── Rule 1: ai_tool + --allow-executor-fix → ALLOWED ──────────────────────


class TestAiToolWithFixFlag:
    def test_allows_executor_modification(self):
        decision = check_startup_permissions(
            allow_executor_fix_requested=True,
            env_var_value="ai_tool",
        )
        assert decision.run_context == RunContext.AI_TOOL
        assert decision.allow_executor_fix_requested is True
        assert decision.executor_fix_permitted is True
        assert decision.blocked is False

    def test_reason_mentions_check_in_out(self):
        decision = check_startup_permissions(
            allow_executor_fix_requested=True,
            env_var_value="ai_tool",
        )
        assert "check in" in decision.reason.lower()
        assert "review" in decision.reason.lower()


# ── Rule 2: ai_tool without --allow-executor-fix → WARN ───────────────────


class TestAiToolWithoutFixFlag:
    def test_runs_read_only(self):
        decision = check_startup_permissions(
            allow_executor_fix_requested=False,
            env_var_value="ai_tool",
        )
        assert decision.run_context == RunContext.AI_TOOL
        assert decision.executor_fix_permitted is False
        assert decision.blocked is False

    def test_fix_hint_suggests_flag(self):
        decision = check_startup_permissions(
            allow_executor_fix_requested=False,
            env_var_value="ai_tool",
        )
        assert "--allow-executor-fix" in decision.fix_hint


# ── Rule 3: web_ui + --allow-executor-fix → BLOCKED ────────────────────────


class TestWebUiWithFixFlag:
    def test_raises_permission_check_error(self):
        with pytest.raises(PermissionCheckError) as exc_info:
            check_startup_permissions(
                allow_executor_fix_requested=True,
                env_var_value="web_ui",
            )
        assert "--allow-executor-fix" in str(exc_info.value)
        assert "web_ui" in str(exc_info.value).lower()

    def test_blocked_decision_attached_to_exception(self):
        # The blocked PermissionDecision must be accessible on the exception
        # so run_pipeline can write it to .pipeline_stamp.json on the failure
        # path — otherwise the audit trail has a hole.
        with pytest.raises(PermissionCheckError) as exc_info:
            check_startup_permissions(
                allow_executor_fix_requested=True,
                env_var_value="web_ui",
            )
        decision = exc_info.value.decision
        assert decision.blocked is True
        assert decision.run_context == RunContext.WEB_UI
        assert decision.executor_fix_permitted is False

    def test_blocks_on_unset_env_with_fix_flag(self):
        # Unset env var defaults to web_ui — so the flag must still block.
        with pytest.raises(PermissionCheckError):
            check_startup_permissions(
                allow_executor_fix_requested=True,
                env_var_value=None,
            )

    def test_blocks_on_empty_env_with_fix_flag(self):
        with pytest.raises(PermissionCheckError):
            check_startup_permissions(
                allow_executor_fix_requested=True,
                env_var_value="",
            )

    def test_blocks_on_unknown_env_value_with_fix_flag(self):
        # Any value that isn't exactly "ai_tool" falls back to web_ui.
        with pytest.raises(PermissionCheckError):
            check_startup_permissions(
                allow_executor_fix_requested=True,
                env_var_value="cli",
            )


# ── Rule 4: web_ui without --allow-executor-fix → DEFAULT ─────────────────


class TestWebUiWithoutFixFlag:
    def test_runs_read_only(self):
        decision = check_startup_permissions(
            allow_executor_fix_requested=False,
            env_var_value="web_ui",
        )
        assert decision.run_context == RunContext.WEB_UI
        assert decision.executor_fix_permitted is False
        assert decision.blocked is False

    def test_reason_mentions_read_only(self):
        decision = check_startup_permissions(
            allow_executor_fix_requested=False,
            env_var_value="web_ui",
        )
        assert "read-only" in decision.reason.lower()

    def test_unset_env_defaults_to_web_ui_read_only(self):
        decision = check_startup_permissions(
            allow_executor_fix_requested=False,
            env_var_value=None,
        )
        assert decision.run_context == RunContext.WEB_UI
        assert decision.blocked is False


# ── Env var case sensitivity ──────────────────────────────────────────────


class TestEnvVarCaseSensitivity:
    def test_uppercase_AI_TOOL_not_recognized(self):
        # Spec: env value must be exactly "ai_tool" (case-sensitive).
        with pytest.raises(PermissionCheckError):
            check_startup_permissions(
                allow_executor_fix_requested=True,
                env_var_value="AI_TOOL",
            )

    def test_mixed_case_not_recognized(self):
        with pytest.raises(PermissionCheckError):
            check_startup_permissions(
                allow_executor_fix_requested=True,
                env_var_value="Ai_Tool",
            )


# ── write_permission_stamp ────────────────────────────────────────────────


class TestWritePermissionStamp:
    def test_writes_decision_to_pipeline_stamp(self, tmp_path):
        decision = PermissionDecision(
            run_context=RunContext.AI_TOOL,
            allow_executor_fix_requested=True,
            executor_fix_permitted=True,
            blocked=False,
            reason="test reason",
            fix_hint="test hint",
        )
        write_permission_stamp(tmp_path, decision)

        stamp_path = tmp_path / ".pipeline_stamp.json"
        assert stamp_path.exists()
        data = json.loads(stamp_path.read_text(encoding="utf-8"))
        assert "startup_permission_check" in data
        payload = data["startup_permission_check"]
        assert payload["run_context"] == "ai_tool"
        assert payload["executor_fix_permitted"] is True
        assert payload["blocked"] is False
        assert payload["reason"] == "test reason"

    def test_preserves_existing_stamp_fields(self, tmp_path):
        stamp_path = tmp_path / ".pipeline_stamp.json"
        stamp_path.write_text(
            json.dumps({"other_stage": {"status": "ok"}}),
            encoding="utf-8",
        )

        decision = PermissionDecision(
            run_context=RunContext.WEB_UI,
            allow_executor_fix_requested=False,
            executor_fix_permitted=False,
            blocked=False,
            reason="web ui read-only",
        )
        write_permission_stamp(tmp_path, decision)

        data = json.loads(stamp_path.read_text(encoding="utf-8"))
        assert "other_stage" in data
        assert data["other_stage"]["status"] == "ok"
        assert "startup_permission_check" in data

    def test_handles_missing_stamp_file(self, tmp_path):
        decision = PermissionDecision(
            run_context=RunContext.WEB_UI,
            allow_executor_fix_requested=False,
            executor_fix_permitted=False,
            blocked=False,
            reason="test",
        )
        # Should create the file fresh.
        write_permission_stamp(tmp_path, decision)
        stamp_path = tmp_path / ".pipeline_stamp.json"
        assert stamp_path.exists()

    def test_handles_corrupt_existing_stamp(self, tmp_path):
        stamp_path = tmp_path / ".pipeline_stamp.json"
        stamp_path.write_text("not valid json {{{", encoding="utf-8")

        decision = PermissionDecision(
            run_context=RunContext.WEB_UI,
            allow_executor_fix_requested=False,
            executor_fix_permitted=False,
            blocked=False,
            reason="test",
        )
        # Should not crash — overwrites with clean stamp.
        write_permission_stamp(tmp_path, decision)
        data = json.loads(stamp_path.read_text(encoding="utf-8"))
        assert "startup_permission_check" in data


# ── Integration: detect_run_context reads actual env var ──────────────────


class TestDetectRunContextIntegration:
    def test_reads_real_env_var_ai_tool(self):
        with patch.dict(os.environ, {"HARNESS_RUN_CONTEXT": "ai_tool"}):
            decision = check_startup_permissions(
                allow_executor_fix_requested=False,
                env_var_value=None,  # force detect_run_context() to read env
            )
            assert decision.run_context == RunContext.AI_TOOL

    def test_reads_real_env_var_web_ui(self):
        with patch.dict(os.environ, {"HARNESS_RUN_CONTEXT": "web_ui"}):
            decision = check_startup_permissions(
                allow_executor_fix_requested=False,
                env_var_value=None,
            )
            assert decision.run_context == RunContext.WEB_UI

    def test_unset_env_defaults_to_web_ui(self):
        with patch.dict(os.environ, {}, clear=True):
            decision = check_startup_permissions(
                allow_executor_fix_requested=False,
                env_var_value=None,
            )
            assert decision.run_context == RunContext.WEB_UI
