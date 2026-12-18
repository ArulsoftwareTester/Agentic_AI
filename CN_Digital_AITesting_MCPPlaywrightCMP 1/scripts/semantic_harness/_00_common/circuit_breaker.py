"""Circuit Breaker — high-level failure pattern detector for harness pipeline.

Purpose
=======
When a pipeline stage (precheck, batch-run, etc.) produces a high failure rate
with a homogeneous error pattern, the root cause is almost always UPSTREAM
(generation layer: templates, IntentHints, scenario mapping) — NOT case-specific.
Continuing to debug at the execution layer wastes time "spinning in circles".

This module detects such patterns and emits actionable upstream-rewind alerts,
so the engineer jumps out of the execution loop and inspects the generation
logic instead.

Trigger conditions (ALL must hold)
==================================
1. Total cases >= min_total (default 20) — small batches are noisy
2. Failure rate >= fail_rate_threshold (default 0.50)
3. Top-1 error pattern share >= top1_share_threshold (default 0.60)
   → indicates a SINGLE root cause, not scattered issues

When triggered, the circuit breaker:
- Logs a prominent [CircuitBreaker] ALERT with the dominant pattern
- Maps the pattern to a likely upstream stage via ERROR_TO_STAGE_MAP
- Suggests concrete rewind actions
- Returns a structured verdict for the pipeline to consume

Integration points
==================
- After RuntimeExecutabilityPrecheck.run() completes
- After batch-run summary is computed
- After case_importer reports failures
- Any stage that aggregates per-case results

Spec reference: P-Fix-CircuitBreaker (2026-08-23), introduced after the
strip_constants bug burned 251/256 cases at precheck with the same
"TrimSafety P1: unexpected indent" error — a generation-layer bug that
masqueraded as execution-layer flakiness.
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Error pattern → upstream stage mapping ────────────────────────────────
# Each entry: regex pattern matching error message → (stage, rewind_action)
# When the top-1 error matches, suggest rewinding to that stage.
ERROR_TO_STAGE_MAP: List[Dict[str, str]] = [
    {
        "pattern": r"TrimSafety P1|unexpected indent|syntax error",
        "stage": "MCP template / build_header_base",
        "rewind": (
            "Script template corruption — likely a strip_constants or "
            "strip_comments bug in base_executor.build_header_base. "
            "Inspect _HEADER_BASE compile (wrap in async def first). "
            "Check for triple-quoted string constants leaking as bare code."
        ),
    },
    {
        "pattern": r"B4 safety|import os|forbidden.*pattern|safety check",
        "stage": "MCP template / nl_tools_registry",
        "rewind": (
            "Template contains forbidden patterns (import os, subprocess). "
            "Inspect nl_tools_registry.py templates and B4 _forbiddenScriptPatterns. "
            "Remove dangerous imports from templates; relax B4 to use regex "
            "for genuinely dangerous system calls only."
        ),
    },
    {
        "pattern": r"KeyError.*action.*not in ACTION_BLOCKS|action '(\w+)' not in",
        "stage": "case_generator / scenario_mapper",
        "rewind": (
            "Case references an action that has no template (e.g. 'drag'). "
            "Inspect case_matrix_generators / cq_to_scenario_mapper — filter "
            "out unsupported actions at generation time, or add the missing "
            "ACTION_BLOCK to the project's executor."
        ),
    },
    {
        "pattern": r"NameError|name '(\w+)' is not defined",
        "stage": "helper_bundle / constants externalization",
        "rewind": (
            "Script references a name not in the helper_bundle namespace. "
            "Inspect _EXTERNALIZE_CONSTANTS and helper_bundle.inject_helpers_to_exec_env. "
            "Likely a constant was stripped from HEADER_BASE but not added to the bundle."
        ),
    },
    {
        "pattern": r"IntentHint|null intent|InferIntentHintFromAction",
        "stage": "IntentHint inference (C# backend)",
        "rewind": (
            "IntentHint is null — StepActionSemantics.InferIntentHintFromAction "
            "failed to recognize the action pattern. Inspect the C# inference "
            "logic and add the missing pattern (e.g. 'navigator' keyword for "
            "project selector navigation)."
        ),
    },
    {
        "pattern": r"template.*gap|no registered builder|fallback_builder",
        "stage": "action_codegen registry",
        "rewind": (
            "Action has no registered builder — register via "
            "register_action_builder in the project's executor."
        ),
    },
    {
        "pattern": r"timeout|TimeoutError|navigation timeout",
        "stage": "runtime environment / target URL",
        "rewind": (
            "Timeouts are usually environment issues — check start_url reachability, "
            "account credentials, and browser launch args. NOT a generation bug."
        ),
    },
]


@dataclass
class CircuitBreakerVerdict:
    """Structured verdict from the circuit breaker."""
    triggered: bool = False
    fail_rate: float = 0.0
    top1_pattern: str = ""
    top1_share: float = 0.0
    suggested_stage: str = ""
    rewind_action: str = ""
    total_cases: int = 0
    failed_cases: int = 0
    pattern_counts: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "triggered": self.triggered,
            "fail_rate": round(self.fail_rate, 3),
            "top1_pattern": self.top1_pattern,
            "top1_share": round(self.top1_share, 3),
            "suggested_stage": self.suggested_stage,
            "rewind_action": self.rewind_action,
            "total_cases": self.total_cases,
            "failed_cases": self.failed_cases,
            "pattern_counts": self.pattern_counts,
        }


def _normalize_error(msg: str) -> str:
    """Normalize an error message by stripping case-specific details.

    Examples:
        "TrimSafety P1: SyntaxError at line 419: unexpected indent"
        → "TrimSafety P1: SyntaxError at line N: unexpected indent"

        "KeyError: action 'drag' not in ACTION_BLOCKS"
        → "KeyError: action 'X' not in ACTION_BLOCKS"
    """
    if not msg:
        return "(empty)"
    # Strip line numbers
    s = re.sub(r"line \d+", "line N", msg)
    # Strip case_ids (long numeric strings)
    s = re.sub(r"\b\d{15,}\b", "<id>", s)
    # Strip quoted action names like 'drag' → 'X'
    s = re.sub(r"'[a-z_]+'", "'X'", s)
    # Truncate
    return s[:120]


def analyze_results(
    results: List[Dict[str, Any]],
    *,
    min_total: int = 20,
    fail_rate_threshold: float = 0.50,
    top1_share_threshold: float = 0.60,
    error_field: str = "error",
    result_field: str = "precheck_result",
    failed_values: Optional[List[str]] = None,
) -> CircuitBreakerVerdict:
    """Analyze per-case results and emit a circuit-breaker verdict.

    Args:
        results: List of per-case result dicts. Each dict should have a
            ``result_field`` key (e.g. "precheck_result") and, when failed,
            an ``error_field`` key (e.g. "error") with the error message.
        min_total: Minimum total cases to trigger (avoid noise on small runs).
        fail_rate_threshold: Failure rate >= this triggers the breaker.
        top1_share_threshold: Top-1 pattern share >= this triggers the breaker.
        error_field: Key name for the error message in each result.
        result_field: Key name for the result status in each result.
        failed_values: Values of result_field that count as "failed".
            Defaults to ["failed", "error", "blocked"].

    Returns:
        CircuitBreakerVerdict with trigger status and rewind suggestion.
    """
    if failed_values is None:
        failed_values = ["failed", "error", "blocked"]

    total = len(results)
    if total < min_total:
        return CircuitBreakerVerdict(
            total_cases=total,
            failed_cases=0,
            fail_rate=0.0,
            top1_pattern="",
            top1_share=0.0,
        )

    # Collect error messages from failed cases
    errors: List[str] = []
    failed_count = 0
    for r in results:
        status = r.get(result_field, "")
        if status in failed_values:
            failed_count += 1
            err = r.get(error_field, "") or r.get("error_message", "") or str(status)
            errors.append(_normalize_error(err))

    fail_rate = failed_count / total if total > 0 else 0.0

    if failed_count == 0:
        return CircuitBreakerVerdict(
            triggered=False,
            total_cases=total,
            failed_cases=0,
            fail_rate=0.0,
            top1_pattern="",
            top1_share=0.0,
        )

    # Cluster error patterns
    counter = Counter(errors)
    top1_pattern, top1_count = counter.most_common(1)[0]
    top1_share = top1_count / failed_count if failed_count > 0 else 0.0

    verdict = CircuitBreakerVerdict(
        triggered=False,
        fail_rate=fail_rate,
        top1_pattern=top1_pattern,
        top1_share=top1_share,
        total_cases=total,
        failed_cases=failed_count,
        pattern_counts=dict(counter.most_common(10)),
    )

    # Check trigger conditions
    if fail_rate >= fail_rate_threshold and top1_share >= top1_share_threshold:
        verdict.triggered = True
        # Map pattern to upstream stage
        for entry in ERROR_TO_STAGE_MAP:
            if re.search(entry["pattern"], top1_pattern, re.IGNORECASE):
                verdict.suggested_stage = entry["stage"]
                verdict.rewind_action = entry["rewind"]
                break
        if not verdict.suggested_stage:
            verdict.suggested_stage = "(unknown — pattern not in ERROR_TO_STAGE_MAP)"
            verdict.rewind_action = (
                "Add a new entry to ERROR_TO_STAGE_MAP for this pattern. "
                "Likely an upstream generation-layer issue — inspect case_generator, "
                "cq_to_scenario_mapper, or template_base."
            )

        logger.warning(
            "[CircuitBreaker] HIGH-LEVEL ALERT — stop debugging at execution "
            "layer, rewind to upstream stage.\n"
            "  Total cases:     %d\n"
            "  Failed cases:    %d (%.1f%%)\n"
            "  Top-1 pattern:   %s\n"
            "  Top-1 share:     %.1f%% of failures\n"
            "  Suggested stage: %s\n"
            "  Rewind action:   %s",
            total, failed_count, fail_rate * 100,
            top1_pattern, top1_share * 100,
            verdict.suggested_stage, verdict.rewind_action,
        )
    else:
        logger.info(
            "[CircuitBreaker] not triggered — fail_rate=%.1f%% (threshold %.0f%%), "
            "top1_share=%.1f%% (threshold %.0f%%). Scattered failures — "
            "debug at execution layer is appropriate.",
            fail_rate * 100, fail_rate_threshold * 100,
            top1_share * 100, top1_share_threshold * 100,
        )

    return verdict


__all__ = [
    "CircuitBreakerVerdict",
    "analyze_results",
    "ERROR_TO_STAGE_MAP",
]
