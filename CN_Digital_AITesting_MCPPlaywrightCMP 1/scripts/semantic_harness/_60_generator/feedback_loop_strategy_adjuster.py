"""Feedback-loop strategy adjuster — closes L2 rupture A (case generation side).

Spec: consistency-e2e-closure v1.3 Phase 6.5 SubTask 5.5 (case generation
strategy adjustment — mandatory, not optional).

v1.2 only emitted ``[harness][feedback-loop] avoiding pattern`` warnings
but did NOT actually change case generation strategy. The next pipeline
run still produced the same high-failure (context, action) combinations.
This is the "half-closed loop" self-deception that v1.3 closes: warnings
that don't change behavior are documentation, not feedback.

This module is called from case_generator_v2.generate_cases() AFTER all
cases are produced but BEFORE they are returned to the caller. It:

  1. Reads failure_classification_report.json (via feedback_loop_reader).
  2. Builds a (context, action) → failure_rate lookup from the patterns.
  3. For each generated case:
     a. Compute its (context, action) signature from steps.
     b. Look up the failure_rate for that signature.
     c. Apply strategy:
        - failure_rate > 0.70 → SKIP (drop the case entirely)
        - 0.50 < failure_rate <= 0.70 → REDUCE_DENSITY (drop ~50% of cases
          with this signature — deterministic by case index modulo 2)
        - failure_rate > 0.50 (any) → ADD_REPAIR (inject a
          ``repair_actions`` field on the case dict)
  4. Log ``[harness][feedback-loop] strategy adjusted: {action} → {strategy}``
     for every applied adjustment (one log line per case, not per pattern,
     so the verification grep can count actual adjustments).

Non-blocking contract (mirrors feedback_loop_reader):
  - Missing report file → return cases unchanged (no-op).
  - Invalid JSON → return cases unchanged.
  - Any exception → return cases unchanged (logged at WARN level).

The worst case is "no adjustment this run" — identical to pre-v1.3 behavior.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Tuple

from semantic_harness._00_common.feedback_loop_reader import (
    FEEDBACK_LOOP_LOG_PREFIX,
    get_high_failure_patterns,
    load_failure_patterns,
)

logger = logging.getLogger(__name__)

# Strategy name constants (used in log lines + case dict for verification).
STRATEGY_SKIP = "skip"
STRATEGY_REDUCE_DENSITY = "reduce_density"
STRATEGY_ADD_REPAIR = "add_repair"

# Failure-rate thresholds (per spec v1.3 Phase 6.5.5).
# - rate > SKIP_THRESHOLD (0.70): drop case entirely.
# - REDUCE_THRESHOLD < rate <= SKIP_THRESHOLD (0.50 < rate <= 0.70):
#   drop every other case with this signature.
# - rate > REDUCE_THRESHOLD (> 0.50): also inject repair_actions.
SKIP_THRESHOLD = 0.70
REDUCE_THRESHOLD = 0.50


def _case_signature(case: Dict[str, Any]) -> Tuple[str, str]:
    """Compute (context, action) signature for a case.

    Strategy:
      - context: from the first step's intent_hint.context, fallback to
        case's "page" field, fallback to "<unknown>".
      - action: from the first non-navigate step's intent_hint.action,
        fallback to first step's action text (truncated), fallback to
        "<unknown>".

    Using the first non-navigate step (instead of the first step) avoids
    every case having signature (page, "navigate") — the action that
    matters for failure classification is the business action, not the
    navigation entry.
    """
    steps = case.get("steps") or []
    context = case.get("page") or "<unknown>"
    action = "<unknown>"

    for step in steps:
        if not isinstance(step, dict):
            continue
        ih = step.get("intent_hint")
        if not isinstance(ih, dict):
            continue
        ih_action = ih.get("action") or ih.get("Action")
        if not ih_action:
            continue
        # Skip navigate — it's a precondition step, not the business action.
        if str(ih_action).lower() == "navigate":
            ih_context = ih.get("context") or ih.get("Context")
            if ih_context:
                context = str(ih_context)
            continue
        action = str(ih_action).lower()
        ih_context = ih.get("context") or ih.get("Context")
        if ih_context:
            context = str(ih_context)
        break

    return (context.lower() if isinstance(context, str) else context,
            action.lower() if isinstance(action, str) else action)


def _build_failure_rate_lookup(
    patterns: List[Dict[str, Any]],
) -> Dict[Tuple[str, str], float]:
    """Build (context, action) → failure_rate lookup from patterns.

    Resolves failure_rate per pattern (handles both spec & backend shapes):
      - Explicit ``failure_rate`` / ``rate`` field (numeric) — spec shape.
      - Backend shape: no explicit rate, but has ``failure_category`` →
        rate=1.0 (a real failure record).
      - Otherwise: rate=0.0 (won't trigger adjustments).

    If the same (context, action) appears in multiple patterns, takes the
    MAX rate (worst case wins).
    """
    lookup: Dict[Tuple[str, str], float] = {}
    for p in patterns:
        rate: float = 0.0
        explicit = p.get("failure_rate")
        if explicit is None:
            explicit = p.get("rate")
        if explicit is not None:
            try:
                rate = float(explicit)
            except (TypeError, ValueError):
                rate = 0.0
        elif p.get("failure_category"):
            rate = 1.0  # backend-shape entry IS a failure

        ctx = (p.get("context") or p.get("Context")
               or p.get("failure_category") or "<unknown>")
        act = (p.get("action") or p.get("Action")
               or p.get("root_cause") or "<unknown>")
        key = (str(ctx).lower(), str(act).lower())
        # MAX aggregation: worst-case rate wins
        if rate > lookup.get(key, 0.0):
            lookup[key] = rate
    return lookup


def _inject_repair_actions(case: Dict[str, Any]) -> None:
    """Inject ``repair_actions`` field on a case dict.

    Adds a list of repair strategies the runtime can try when the original
    locator fails. Currently the only strategy is ``rescan_for_label`` —
    a non-blocking instruction for the runtime to re-scan the DOM for the
    label after the initial locator_engine miss.

    This is a soft signal — the runtime is free to ignore it. But when
    present, the runtime's StepExecutor can use it as a hint to invoke
    a rescan_before_fail path instead of the standard fail-fast path.
    """
    existing = case.get("repair_actions")
    if isinstance(existing, list) and existing:
        return  # already has repair actions — don't overwrite
    case["repair_actions"] = [
        {
            "strategy": "rescan_for_label",
            "trigger": "locator_engine_miss",
            "description": (
                "Re-scan DOM for the step's target.label after the initial "
                "locator_engine miss, before falling back to LLM. Reduces "
                "false-failure rate for high-instability targets."
            ),
        }
    ]


def apply_failure_feedback_adjustments(
    cases: List[Dict[str, Any]],
    project: str,
) -> List[Dict[str, Any]]:
    """Apply v1.3 SubTask 5.5 case generation strategy adjustments.

    Reads failure_classification_report.json (non-blocking — missing file
    returns cases unchanged), then for each case whose (context, action)
    signature has high failure rate, applies:
      - SKIP: drop the case entirely (rate > 0.70)
      - REDUCE_DENSITY: drop ~50% of cases with this signature
        (0.50 < rate <= 0.70), deterministic by case index modulo 2
      - ADD_REPAIR: inject ``repair_actions`` field (rate > 0.50)

    Each adjustment logs ``[harness][feedback-loop] strategy adjusted``
    so the verification grep can confirm the strategy was actually applied
    (not just the warning emitted).

    Args:
        cases: Generated case dicts from generate_cases().
        project: Project slug (e.g. "testing_coworker") for locating the
            failure_classification_report.json.

    Returns:
        Adjusted list of case dicts. May be shorter than input (SKIP +
        REDUCE_DENSITY drops). Each surviving case may have a new
        ``repair_actions`` field.
    """
    if not cases:
        return cases

    patterns = load_failure_patterns(project)
    if not patterns:
        # Non-blocking: no report → no adjustments (identical to pre-v1.3).
        return cases

    # Also emit the v1.2 avoiding-pattern warnings (unchanged behavior).
    high_patterns = get_high_failure_patterns(patterns)
    if high_patterns:
        # Re-use the existing warning emitter so v1.2 logs still appear.
        from semantic_harness._00_common.feedback_loop_reader import (
            emit_avoid_warnings,
        )
        emit_avoid_warnings(high_patterns)

    # v1.3 NEW: build (context, action) → failure_rate lookup and apply
    # strategy adjustments to each generated case.
    rate_lookup = _build_failure_rate_lookup(patterns)
    if not rate_lookup:
        # Patterns exist but none with detectable failure rate → no-op.
        return cases

    logger.info(
        "%s applying v1.3 strategy adjustments: %d unique (context, action) "
        "signatures with failure_rate > %.2f",
        FEEDBACK_LOOP_LOG_PREFIX,
        len(rate_lookup),
        REDUCE_THRESHOLD,
    )

    adjusted: List[Dict[str, Any]] = []
    signature_index: Dict[Tuple[str, str], int] = {}
    skipped_count = 0
    reduced_count = 0
    repaired_count = 0

    for case in cases:
        sig = _case_signature(case)
        rate = rate_lookup.get(sig, 0.0)

        if rate > SKIP_THRESHOLD:
            # SKIP strategy: drop the case entirely.
            logger.warning(
                "%s strategy adjusted: %s/%s → %s (failure_rate=%.2f > %.2f)",
                FEEDBACK_LOOP_LOG_PREFIX,
                sig[0], sig[1],
                STRATEGY_SKIP,
                rate, SKIP_THRESHOLD,
            )
            skipped_count += 1
            continue

        if rate > REDUCE_THRESHOLD:
            # REDUCE_DENSITY: drop every other case with this signature.
            # Deterministic by signature-local index modulo 2.
            idx = signature_index.get(sig, 0)
            signature_index[sig] = idx + 1
            if idx % 2 == 1:
                logger.warning(
                    "%s strategy adjusted: %s/%s → %s (failure_rate=%.2f, "
                    "case_index=%d — density-reduced)",
                    FEEDBACK_LOOP_LOG_PREFIX,
                    sig[0], sig[1],
                    STRATEGY_REDUCE_DENSITY,
                    rate, idx,
                )
                reduced_count += 1
                continue

            # ADD_REPAIR: inject repair_actions on surviving case.
            _inject_repair_actions(case)
            logger.warning(
                "%s strategy adjusted: %s/%s → %s (failure_rate=%.2f, "
                "case_index=%d — repair_actions injected)",
                FEEDBACK_LOOP_LOG_PREFIX,
                sig[0], sig[1],
                STRATEGY_ADD_REPAIR,
                rate, signature_index.get(sig, 1) - 1,
            )
            repaired_count += 1

        adjusted.append(case)

    logger.info(
        "%s v1.3 strategy adjustments complete: skipped=%d, reduced=%d, "
        "repaired=%d, surviving=%d (input=%d)",
        FEEDBACK_LOOP_LOG_PREFIX,
        skipped_count, reduced_count, repaired_count,
        len(adjusted), len(cases),
    )

    return adjusted
