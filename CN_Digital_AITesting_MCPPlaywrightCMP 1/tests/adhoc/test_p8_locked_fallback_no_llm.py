"""Task 8 contract tests: Locked script failure path uses IntentDirect, not LLM.

Background:
    The locked script failure path (OrchestratorStepExecutor.cs ~L4162-L4325)
    historically fell back to TWO LLM calls when a locked script execution
    failed:
      1. OrchestratorToolRouter.RouteViaLlmAsync — LLM routing fallback
      2. _openAiService.GeneratePlaywrightScript — LLM script generation

    User requirement: "我不希望每一个步骤内 还要fallback 到llm"
    ("I don't want each step to STILL fall back to LLM internally.")

    A locked script failure is a per-step internal fallback (same step tries
    a different script source), which violates this requirement.

Spec:
    enforce-intent-driven-execution-no-llm-redundancy Task 8

Fix:
    Replace both LLM fallbacks with `ExecuteViaIntentHintDirectAsync` — the
    same IntentHint + DNA + semantic_snapshot driven path used in the main
    execution flow. IntentDirect:
      - Reads IntentHint from DB (via ResolveStepIntentHint)
      - Applies 9 Inject*FromHint functions (recorded_locator, dna_id,
        positional_descriptor, etc.)
      - Calls MCP `structured_intent_executor` directly (no LLM)
      - Returns IntentDirectResult with script + tool args

    If IntentDirect also fails, the step fails (NO LLM fallback).

    HealRouter retry path (AutoHealScript / DefaultRetry / LmslReRoute) is
    NOT affected — those are failure-triggered retries, not per-step
    fallbacks (Task 9 keeps them).

Contract verified by this test:
    1. The locked script failure block (`if (resultStatus != "success" &&
       executionSource == "locked")`) does NOT call RouteViaLlmAsync.
    2. The same block does NOT call GeneratePlaywrightScript.
    3. The same block DOES call ExecuteViaIntentHintDirectAsync.
    4. The block emits `[StepExecutor-LockedFallback]` log markers.
    5. On success, executionSource is set to "locked_fallback_intent_direct".
    6. The LLM-removal intent is documented in a comment referencing Task 8.
    7. HealRouter retry path (separate block) STILL uses LLM — ensuring
       we didn't accidentally remove failure-retry LLM calls.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest


# ── File path resolution ────────────────────────────────────────────────────
_ROOT = Path(__file__).resolve().parent.parent.parent
_CS_PATH = (
    _ROOT.parent
    / "cn_digital_aitesting_mcpplaywright"
    / "YiSha.Business"
    / "YiSha.Business"
    / "AIMCPPlaywright"
    / "Orchestrator"
    / "OrchestratorStepExecutor.cs"
)


@pytest.fixture(scope="module")
def cs_source() -> str:
    """Load OrchestratorStepExecutor.cs as text for static contract checks."""
    assert _CS_PATH.exists(), f"Source file missing: {_CS_PATH}"
    return _CS_PATH.read_text(encoding="utf-8")


# ── Helper: extract the locked-fallback block ───────────────────────────────
# The block starts at `if (resultStatus != "success" && executionSource == "locked")`
# and ends at the matching closing brace. We extract it by scanning braces.

_LOCKED_BLOCK_START_RE = re.compile(
    r'if\s*\(\s*resultStatus\s*!=\s*"success"\s*&&\s*executionSource\s*==\s*"locked"\s*\)\s*\{',
    re.MULTILINE,
)


def _extract_locked_fallback_block(cs_source: str) -> str:
    """Extract the body of `if (resultStatus != "success" && executionSource == "locked") { ... }`."""
    match = _LOCKED_BLOCK_START_RE.search(cs_source)
    if not match:
        return ""
    # Walk from the opening `{` to its matching `}` (brace counting).
    start = match.end() - 1  # position of `{`
    depth = 0
    for i in range(start, len(cs_source)):
        ch = cs_source[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cs_source[match.start() : i + 1]
    # Unmatched — return the tail for inspection.
    return cs_source[match.start() :]


@pytest.fixture(scope="module")
def locked_fallback_block(cs_source) -> str:
    """The locked script failure fallback block (with LLM removed)."""
    block = _extract_locked_fallback_block(cs_source)
    assert block, (
        "Could not locate `if (resultStatus != \"success\" && executionSource == \"locked\")` block. "
        "Either the block was deleted or the conditional was changed."
    )
    return block


# ── HealRouter LLM call detection (for regression-guard: LLM still used) ────
# HealRouter retry path is in the AutoHealScript / DefaultRetry retry block.
# It still calls _openAiService.GeneratePlaywrightScript — this is OK because
# HealRouter is a failure-triggered retry (Task 9 keeps it).
#
# Strategy: locate all occurrences of `_openAiService.GeneratePlaywrightScript`
# in the source. At least one must exist OUTSIDE the locked fallback block
# (i.e., in the HealRouter retry area). This proves Task 8 didn't accidentally
# remove the failure-retry LLM calls (which Task 9 retains).

_OPENAI_SCRIPTGEN_RE = re.compile(
    r'_openAiService\.GeneratePlaywrightScript',
    re.MULTILINE,
)


def _find_openai_scriptgen_outside_locked_block(cs_source: str, locked_block: str) -> list:
    """Find all `_openAiService.GeneratePlaywrightScript` call sites
    OUTSIDE the locked fallback block.

    Returns a list of (line_number, char_offset) tuples for matches that
    are NOT inside `locked_block`.
    """
    # Find the absolute offset of the locked_block in the source.
    locked_start = cs_source.find(locked_block) if locked_block else -1
    locked_end = locked_start + len(locked_block) if locked_start >= 0 else -1

    out = []
    for match in _OPENAI_SCRIPTGEN_RE.finditer(cs_source):
        offset = match.start()
        # Skip matches inside the locked fallback block.
        if locked_start >= 0 and locked_start <= offset < locked_end:
            continue
        # Compute line number (1-based) for readability.
        line_no = cs_source.count("\n", 0, offset) + 1
        out.append((line_no, offset))
    return out


@pytest.fixture(scope="module")
def openai_scriptgen_outside_locked(cs_source, locked_fallback_block) -> list:
    """List of `_openAiService.GeneratePlaywrightScript` call sites OUTSIDE
    the locked fallback block (i.e., in HealRouter retry area)."""
    return _find_openai_scriptgen_outside_locked_block(cs_source, locked_fallback_block)


# ── Contract: Locked fallback must NOT use LLM ──────────────────────────────

class TestLockedFallbackNoLLM:
    """Task 8: Locked script failure path must not call LLM."""

    def test_no_routviallm_in_locked_fallback(self, locked_fallback_block):
        """RouteViaLlmAsync must NOT appear in the locked fallback block.

        Previously this block called OrchestratorToolRouter.RouteViaLlmAsync
        to re-route via LLM after the locked script failed. Per Task 8,
        this is replaced by ExecuteViaIntentHintDirectAsync.
        """
        assert "RouteViaLlmAsync" not in locked_fallback_block, (
            "RouteViaLlmAsync must NOT be called in the locked script failure path — "
            "Task 8 replaces it with ExecuteViaIntentHintDirectAsync."
        )

    def test_no_generateplaywrightscript_in_locked_fallback(self, locked_fallback_block):
        """GeneratePlaywrightScript must NOT appear in the locked fallback block.

        Previously this block called _openAiService.GeneratePlaywrightScript
        to generate a fresh script via LLM after the locked script failed.
        Per Task 8, this is replaced by ExecuteViaIntentHintDirectAsync.
        """
        assert "GeneratePlaywrightScript" not in locked_fallback_block, (
            "GeneratePlaywrightScript must NOT be called in the locked script failure path — "
            "Task 8 replaces it with ExecuteViaIntentHintDirectAsync."
        )

    def test_no_openaiservice_in_locked_fallback(self, locked_fallback_block):
        """_openAiService must NOT appear in the locked fallback block.

        Any reference to _openAiService in this block indicates an LLM call
        (either routing or script generation), which Task 8 removes.
        """
        assert "_openAiService" not in locked_fallback_block, (
            "_openAiService must NOT be referenced in the locked script failure path — "
            "Task 8 removes all LLM calls from this block."
        )

    def test_no_buildsemanticmemory_in_locked_fallback(self, locked_fallback_block):
        """BuildSemanticMemoryJsonAsync must NOT appear in the locked fallback block.

        BuildSemanticMemoryJsonAsync was used to inject DOM memory into the
        LLM routing prompt. With LLM routing removed, this helper is no
        longer needed in this path.
        """
        assert "BuildSemanticMemoryJsonAsync" not in locked_fallback_block, (
            "BuildSemanticMemoryJsonAsync must NOT be called in the locked script "
            "failure path — it was only used for LLM routing context injection."
        )


# ── Contract: Locked fallback must use IntentDirect ────────────────────────

class TestLockedFallbackUsesIntentDirect:
    """Task 8: Locked script failure path must call ExecuteViaIntentHintDirectAsync."""

    def test_calls_execute_via_intent_hint_direct(self, locked_fallback_block):
        """ExecuteViaIntentHintDirectAsync must be called in the locked fallback block."""
        assert "ExecuteViaIntentHintDirectAsync" in locked_fallback_block, (
            "ExecuteViaIntentHintDirectAsync must be called in the locked script failure path — "
            "Task 8 replaces LLM routing with IntentDirect (IntentHint + DNA + semantic_snapshot)."
        )

    def test_uses_intent_direct_execution_source(self, locked_fallback_block):
        """On success, executionSource must be set to 'locked_fallback_intent_direct'."""
        assert '"locked_fallback_intent_direct"' in locked_fallback_block, (
            "executionSource must be set to 'locked_fallback_intent_direct' on success — "
            "this distinguishes IntentDirect fallback from the legacy 'locked_fallback_llm'."
        )

    def test_no_locked_fallback_llm_source(self, locked_fallback_block):
        """The legacy 'locked_fallback_llm' executionSource must be removed."""
        assert '"locked_fallback_llm"' not in locked_fallback_block, (
            "The legacy 'locked_fallback_llm' executionSource must NOT appear — "
            "Task 8 replaces it with 'locked_fallback_intent_direct'."
        )

    def test_no_locked_fallback_mcp_source(self, locked_fallback_block):
        """The legacy 'locked_fallback_mcp:{tool}' executionSource must be removed.

        Previously the LLM router returned a tool name and we recorded
        'locked_fallback_mcp:structured_intent_executor'. With LLM removed,
        IntentDirect always uses structured_intent_executor directly, so
        we use the simpler 'locked_fallback_intent_direct' marker.
        """
        # Check the dynamic-interpolation form (with colon).
        assert "locked_fallback_mcp:" not in locked_fallback_block, (
            "The legacy 'locked_fallback_mcp:{tool}' executionSource must NOT appear — "
            "Task 8 replaces it with 'locked_fallback_intent_direct'."
        )


# ── Contract: Logging markers ───────────────────────────────────────────────

class TestLockedFallbackLogging:
    """Task 8: Locked fallback must emit [StepExecutor-LockedFallback] logs."""

    def test_locked_fallback_marker_present(self, locked_fallback_block):
        """`[StepExecutor-LockedFallback]` log marker must be present."""
        assert "[StepExecutor-LockedFallback]" in locked_fallback_block, (
            "Locked fallback must emit logs tagged [StepExecutor-LockedFallback] "
            "so the new path is traceable in production logs (replaces the old "
            "'falling back to MCP tool / LLM' message)."
        )

    def test_no_old_mcp_tool_llm_log_message(self, locked_fallback_block):
        """The old 'falling back to MCP tool / LLM' log message must be removed."""
        assert "falling back to MCP tool / LLM" not in locked_fallback_block, (
            "The old log message 'falling back to MCP tool / LLM' must NOT appear — "
            "Task 8 changes the message to reflect IntentDirect (no LLM)."
        )

    def test_logs_no_llm_disclaimer(self, locked_fallback_block):
        """The fallback warning must mention 'no LLM' to make the spec-compliance
        visible in production logs."""
        # Either the warning message or the trailing "IntentDirect returned no
        # script (LLM fallback disabled per spec Task 8)" should be present.
        assert (
            "no LLM" in locked_fallback_block
            or "LLM fallback disabled" in locked_fallback_block
        ), (
            "Locked fallback log must mention 'no LLM' or 'LLM fallback disabled' — "
            "makes spec Task 8 compliance visible during log triage."
        )


# ── Contract: Lock table update preserved ──────────────────────────────────

class TestLockTableUpdatePreserved:
    """Task 8: Lock table update behavior must be preserved.

    The original code updated the Lock table with the fallback script on
    success, so the next run could FastPath-hit the working script. Task 8
    preserves this behavior — only the script source changes (IntentDirect
    instead of LLM).
    """

    def test_lock_service_update_present(self, locked_fallback_block):
        """LockTestCaseQueryService.SaveForm must still be called on fallback success."""
        assert "LockTestCaseQueryService" in locked_fallback_block, (
            "LockTestCaseQueryService must still be used in the locked fallback block — "
            "Task 8 preserves the lock-update behavior (only the script source changes)."
        )
        assert "SaveForm" in locked_fallback_block, (
            "lockService.SaveForm must still be called on IntentDirect fallback success — "
            "preserves the original lock-update behavior."
        )

    def test_strip_debug_logs_preserved(self, locked_fallback_block):
        """ScriptHelper.StripDebugLogs must still be applied before saving to lock table."""
        assert "StripDebugLogs" in locked_fallback_block, (
            "ScriptHelper.StripDebugLogs must still be applied to the IntentDirect fallback "
            "script before saving to the lock table — preserves original behavior."
        )


# ── Contract: HealRouter retry path still uses LLM (regression guard) ───────

class TestHealRouterLLMRetained:
    """Task 9: HealRouter retry path must STILL use LLM.

    HealRouter is a failure-triggered retry mechanism (AutoHealScript /
    DefaultRetry / LmslReRoute), NOT a per-step fallback. Per Task 9,
    these LLM calls are retained because they handle "step failed → retry
    with smarter script" scenarios, which is distinct from "step is
    running → fall back to LLM within the same step attempt."

    This test verifies that `_openAiService.GeneratePlaywrightScript` is
    still called somewhere OUTSIDE the locked fallback block — i.e., in
    the HealRouter retry path.
    """

    def test_healrouter_still_calls_generateplaywrightscript(self, openai_scriptgen_outside_locked):
        """At least one `_openAiService.GeneratePlaywrightScript` call must
        exist OUTSIDE the locked fallback block.

        This proves Task 8 didn't accidentally remove the HealRouter
        failure-retry LLM calls (which Task 9 retains).
        """
        assert len(openai_scriptgen_outside_locked) > 0, (
            "HealRouter retry path MUST still call `_openAiService.GeneratePlaywrightScript` "
            "somewhere OUTSIDE the locked fallback block — Task 9 retains LLM-based retry "
            "for failed steps. If this assertion fails, Task 8 accidentally removed "
            "the failure-retry LLM calls (regression)."
        )

    def test_healrouter_still_references_openaiservice(self, openai_scriptgen_outside_locked):
        """Same as above — the call site references `_openAiService`."""
        # If GeneratePlaywrightScript is found outside the locked block,
        # then `_openAiService` is referenced there too (same call site).
        assert len(openai_scriptgen_outside_locked) > 0, (
            "HealRouter retry path MUST still reference `_openAiService` — "
            "Task 9 retains LLM-based retry for failed steps."
        )

    def test_healrouter_call_sites_reported(self, openai_scriptgen_outside_locked):
        """Diagnostic: report the call site line numbers so reviewers can
        verify the retained LLM calls are in the HealRouter area (not
        accidentally left in the locked fallback)."""
        # This test always passes — it just emits diagnostic info.
        if openai_scriptgen_outside_locked:
            line_nos = [ln for ln, _ in openai_scriptgen_outside_locked]
            print(
                f"\n[Task 9 regression guard] `_openAiService.GeneratePlaywrightScript` "
                f"call sites OUTSIDE locked fallback block: lines {line_nos} "
                f"(these should be in HealRouter AutoHealScript/DefaultRetry retry path)"
            )
        assert True, "Diagnostic test always passes"


# ── Contract: Spec documentation in source ──────────────────────────────────

class TestSpecDocumentation:
    """Task 8: Source code must document the spec compliance."""

    def test_locked_fallback_block_documents_task_8(self, locked_fallback_block):
        """The locked fallback block comment must reference 'Task 8'."""
        assert "Task 8" in locked_fallback_block, (
            "Locked fallback block comment must reference 'Task 8' — "
            "makes spec compliance visible in source code review."
        )

    def test_locked_fallback_block_documents_no_llm(self, locked_fallback_block):
        """The locked fallback block comment must mention 'no LLM'."""
        # Check the comment region (first ~600 chars typically contains the docblock).
        comment_region = locked_fallback_block[:800]
        assert (
            "no LLM" in comment_region or "无 LLM" in comment_region
        ), (
            "Locked fallback block must document 'no LLM' in its comment — "
            "Task 8 spec compliance must be visible in source."
        )


# ── Full-source regression guard ────────────────────────────────────────────

class TestFullSourceRegression:
    """Sanity checks across the entire OrchestratorStepExecutor.cs file."""

    def test_intent_direct_method_still_exists(self, cs_source):
        """ExecuteViaIntentHintDirectAsync method definition must still exist.

        Task 8 reuses this method (defined in Task 2) for the locked
        fallback path. If the method is deleted, both Task 2 and Task 8
        will break.
        """
        assert "internal async Task<IntentDirectResult> ExecuteViaIntentHintDirectAsync" in cs_source, (
            "ExecuteViaIntentHintDirectAsync method must exist — "
            "Task 8 reuses it for locked script fallback."
        )

    def test_intent_direct_result_class_still_exists(self, cs_source):
        """IntentDirectResult class must still exist (used by both Task 2 and Task 8)."""
        assert "internal class IntentDirectResult" in cs_source, (
            "IntentDirectResult class must exist — used by both main execution path (Task 2) "
            "and locked fallback path (Task 8)."
        )

    def test_main_execution_path_llm_fallback_still_removed(self, cs_source):
        """The main execution path's LLM fallback must remain removed (Task 7).

        Task 7 removed the LLM fallback in the main execution path
        (FastPath miss → IntentDirect → PrefetchLayer1 → fail).
        Task 8 must not reintroduce it.
        """
        # The "IntentDirect + PrefetchLayer1 exhausted, NOT falling back to LLM"
        # marker from Task 7 must still be present.
        assert (
            "IntentDirect + PrefetchLayer1" in cs_source
            and "NOT falling back to LLM" in cs_source
        ), (
            "Task 7's main execution path LLM fallback removal must remain in place — "
            "Task 8 must not reintroduce the removed LLM fallback."
        )

    def test_structured_intent_tool_constant_still_exists(self, cs_source):
        """STRUCTURED_INTENT_TOOL constant must still exist (used by IntentDirect)."""
        assert "STRUCTURED_INTENT_TOOL" in cs_source, (
            "OrchestratorToolRouter.STRUCTURED_INTENT_TOOL must still be referenced — "
            "IntentDirect (used by both Task 2 and Task 8) calls this MCP tool."
        )
