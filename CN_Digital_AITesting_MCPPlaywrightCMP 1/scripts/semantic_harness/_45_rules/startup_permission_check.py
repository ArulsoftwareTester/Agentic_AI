"""Startup permission check — enforces AI tool vs Web UI context separation.

This module is the single source of truth for "who can modify executor
templates" at pipeline startup. It runs BEFORE any stage executes, so
misconfigured permissions fail fast instead of silently allowing
forbidden modifications.

Policy (from spec `harness-rule-system-for-executor-governance`):

- AI tool context (``HARNESS_RUN_CONTEXT=ai_tool`` + ``--allow-executor-fix``):
  executor template modification is ALLOWED, gated by the check in/out +
  review flow in `rule_fix_audit.json`.

- Web UI context (``HARNESS_RUN_CONTEXT=web_ui`` or unset):
  executor template modification is FORBIDDEN. If ``--allow-executor-fix``
  is passed in this context, the pipeline ABORTS at startup to prevent
  accidental executor edits triggered from the web platform.

The check writes a stamp to ``.pipeline_stamp.json`` under the
``startup_permission_check`` key, so operators can audit the decision.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from semantic_harness._45_rules.rule_base import RunContext
from semantic_harness._45_rules.rule_registry import detect_run_context

logger = logging.getLogger(__name__)


@dataclass
class PermissionDecision:
    """Outcome of the startup permission check.

    Attributes:
        run_context: detected RunContext (AI_TOOL or WEB_UI).
        allow_executor_fix_requested: True if --allow-executor-fix was passed.
        executor_fix_permitted: True if executor modification is allowed
            (only when run_context=AI_TOOL AND allow_executor_fix_requested).
        blocked: True if the pipeline must abort.
        reason: human-readable explanation of the decision.
        fix_hint: how to resolve a blocked state.
    """

    run_context: RunContext
    allow_executor_fix_requested: bool
    executor_fix_permitted: bool
    blocked: bool
    reason: str
    fix_hint: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


class PermissionCheckError(Exception):
    """Raised when the startup permission check blocks the pipeline.

    Carries the ``decision`` attribute so the caller can write the blocked
    PermissionDecision to the audit stamp even on the failure path — otherwise
    the error message's "See .pipeline_stamp.json for details" would point to
    a stamp that was never written.
    """

    def __init__(self, message: str, decision: "PermissionDecision") -> None:
        super().__init__(message)
        self.decision = decision


def check_startup_permissions(
    allow_executor_fix_requested: bool,
    env_var_value: Optional[str] = None,
) -> PermissionDecision:
    """Validate executor-modification permissions at pipeline startup.

    Args:
        allow_executor_fix_requested: True if --allow-executor-fix was passed
            on the CLI.
        env_var_value: override for the HARNESS_RUN_CONTEXT env var (used by
            tests). When None, reads from os.environ via detect_run_context().

    Returns:
        A PermissionDecision describing whether the pipeline may proceed and
        whether executor modification is permitted.

    Raises:
        PermissionCheckError: if the configuration is invalid and the pipeline
            must abort. Specifically:
            - --allow-executor-fix passed in web_ui context (mismatch).
    """
    if env_var_value is None:
        run_context = detect_run_context()
    else:
        # Case-SENSITIVE match — must be exactly "ai_tool" (lowercase) to be
        # recognized as AI_TOOL, matching detect_run_context() in
        # rule_registry.py. Any other value (unset, "AI_TOOL", "web_ui",
        # "cli", …) falls back to WEB_UI so the web platform can never
        # accidentally gain executor-modification rights.
        normalized = (env_var_value or "").strip()
        run_context = (
            RunContext.AI_TOOL if normalized == RunContext.AI_TOOL.value
            else RunContext.WEB_UI
        )

    executor_fix_permitted = (
        run_context == RunContext.AI_TOOL and allow_executor_fix_requested
    )

    # ── Rule 1: --allow-executor-fix in web_ui context → BLOCK ──────────
    # The web UI must NEVER modify executor templates. Passing the flag
    # here is either a mistake or an attempt to bypass the policy — abort
    # so the operator notices immediately.
    if allow_executor_fix_requested and run_context == RunContext.WEB_UI:
        decision = PermissionDecision(
            run_context=run_context,
            allow_executor_fix_requested=True,
            executor_fix_permitted=False,
            blocked=True,
            reason=(
                "--allow-executor-fix was passed but HARNESS_RUN_CONTEXT is "
                "'web_ui' (or unset). Executor modification is forbidden in "
                "the Web UI context — the web platform has no check in/out + "
                "review flow to safely land template changes."
            ),
            fix_hint=(
                "Either (a) set HARNESS_RUN_CONTEXT=ai_tool and re-run from "
                "the AI tool, or (b) drop --allow-executor-fix to run in "
                "read-only mode (rule BLOCKING will stop the pipeline but "
                "will not modify templates)."
            ),
        )
        logger.error("[StartupPermission] BLOCKED: %s", decision.reason)
        raise PermissionCheckError(decision.reason, decision)

    # ── Rule 2: ai_tool context without --allow-executor-fix → WARN ─────
    # Running in the AI tool without the flag is valid — the pipeline runs
    # in read-only mode (rule BLOCKING stops but does not modify templates).
    if run_context == RunContext.AI_TOOL and not allow_executor_fix_requested:
        decision = PermissionDecision(
            run_context=run_context,
            allow_executor_fix_requested=False,
            executor_fix_permitted=False,
            blocked=False,
            reason=(
                "AI tool context detected, but --allow-executor-fix was not "
                "set. Executor templates will NOT be modified — rule BLOCKING "
                "failures will stop the pipeline without applying fixes."
            ),
            fix_hint=(
                "Pass --allow-executor-fix to enable automatic template "
                "modification (with check in/out + review)."
            ),
        )
        logger.warning("[StartupPermission] %s", decision.reason)
        return decision

    # ── Rule 3: ai_tool + --allow-executor-fix → ALLOW ─────────────────
    if executor_fix_permitted:
        decision = PermissionDecision(
            run_context=run_context,
            allow_executor_fix_requested=True,
            executor_fix_permitted=True,
            blocked=False,
            reason=(
                "AI tool context with --allow-executor-fix — executor template "
                "modification is permitted. All modifications will go through "
                "check in (sha256 + intent) → modify → review (rule re-check) "
                "→ check out (audit log), with rollback on failure."
            ),
        )
        logger.info("[StartupPermission] ALLOWED: %s", decision.reason)
        return decision

    # ── Rule 4: web_ui without --allow-executor-fix → DEFAULT ──────────
    # This is the normal web UI path: read-only, no modifications.
    decision = PermissionDecision(
        run_context=run_context,
        allow_executor_fix_requested=False,
        executor_fix_permitted=False,
        blocked=False,
        reason=(
            "Web UI context (read-only). Executor templates will NOT be "
            "modified. Rule BLOCKING failures will stop the pipeline and "
            "report to quality_report.json — re-run in AI tool context to "
            "apply fixes."
        ),
    )
    logger.info("[StartupPermission] %s", decision.reason)
    return decision


def write_permission_stamp(
    output_dir: Path,
    decision: PermissionDecision,
) -> None:
    """Append the permission decision to ``.pipeline_stamp.json``.

    Writes under the ``startup_permission_check`` key so it is visible in
    the pipeline's audit trail without clobbering other stamp fields.

    Args:
        output_dir: the harness output directory (notes/{project}/harness).
        decision: the PermissionDecision to record.
    """
    stamp_path = output_dir / ".pipeline_stamp.json"
    existing: Dict[str, Any] = {}
    if stamp_path.exists():
        try:
            existing = json.loads(stamp_path.read_text(encoding="utf-8"))
            if not isinstance(existing, dict):
                existing = {}
        except Exception:  # noqa: BLE001
            # P-Fix-StampMockCompat (2026-09-03): broadened from
            # (JSONDecodeError, OSError). json.loads() on a non-string (e.g.
            # a MagicMock from unit tests that mock ProjectConfig.load, where
            # output_dir/.pipeline_stamp.json exists()/read_text() return
            # Mock objects) raises TypeError, which previously escaped this
            # handler and aborted run_pipeline() BEFORE any stage routing —
            # breaking 12 incremental-harness routing tests. The stamp is an
            # audit-trail convenience; ANY read failure must degrade to a
            # fresh stamp write, never block the pipeline.
            existing = {}

    payload = {
        "run_context": decision.run_context.value,
        "allow_executor_fix_requested": decision.allow_executor_fix_requested,
        "executor_fix_permitted": decision.executor_fix_permitted,
        "blocked": decision.blocked,
        "reason": decision.reason,
        "fix_hint": decision.fix_hint,
        "timestamp": decision.timestamp,
    }
    existing["startup_permission_check"] = payload

    try:
        stamp_path.write_text(
            json.dumps(existing, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning(
            "[StartupPermission] could not write stamp to %s: %s",
            stamp_path, exc,
        )
