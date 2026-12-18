"""P-Task15: Dirty-flag detection + strategy + harness delegation unit tests.

Spec: Task 15 — Eliminate Dual-Track Standardization. Runtime delegates to
harness. Dirty-flag detection (BaseModifyTime vs IntentHintObtainedAt) decides
whether a case needs re-standardization.

Test coverage:
    Group 1 (Task 14.1): STAGE_ORDER contains "standardize" and "resolver".
        - Verify presence, ordering, length, and _STAGE_REGISTRY membership.
    Group 2 (Task 15.5): standardize_resolver_only strategy is a C# HarnessBLL
        concern — skipped here (would need a C# test project).
    Group 3 (Task 15.1): dirty-flag detection pattern.
        - Fresh case: BaseModifyTime <= IntentHintObtainedAt -> not stale.
        - Stale case: BaseModifyTime >  IntentHintObtainedAt -> stale.
        - NULL IntentHintObtainedAt -> always stale (never harnessed).
    Group 4 (Task 12.9): BatchStandardizer with project+api_base is already
        covered in test_p_task12_chicken_egg_fix.py — skipped here.

The dirty-flag logic tested in Group 3 mirrors the C# `IsIntentHintStale`
method (OrchestratorEngine.cs). We test the Python-side pattern using a
standalone helper that replicates the same comparison semantics, so the
contract is locked in even though the source of truth lives in C#.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_task15_dirty_flag_and_strategy.py -v --tb=short
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._90_pipeline.run_pipeline import (  # noqa: E402
    CASE_LEVEL_STAGES,
    DEFAULT_CASE_LEVEL_STAGES,
    STAGE_ORDER,
    _STAGE_REGISTRY,
)


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 1: STAGE_ORDER contains standardize & resolver (Task 14.1)
# ─────────────────────────────────────────────────────────────────────────────


def test_stage_order_contains_standardize():
    """STAGE_ORDER must include 'standardize' (Task 14.1)."""
    assert "standardize" in STAGE_ORDER


def test_stage_order_contains_resolver():
    """STAGE_ORDER must include 'resolver' (Task 14.1)."""
    assert "resolver" in STAGE_ORDER


def test_stage_order_standardize_before_validation():
    """'standardize' must come before 'validation' so IntentHints are ready
    when the audit stage runs (Task 14.1 ordering contract)."""
    assert STAGE_ORDER.index("standardize") < STAGE_ORDER.index("validation")


def test_stage_order_resolver_after_standardize():
    """'resolver' must come after 'standardize' (resolver injects
    resolved_url/resolved_menu_path into IntentHints produced by standardize)."""
    assert STAGE_ORDER.index("resolver") > STAGE_ORDER.index("standardize")


def test_stage_order_length_is_11():
    """STAGE_ORDER must have exactly 11 stages (8 original + standardize +
    resolver + precheck). Guards against accidental stage additions/removals."""
    assert len(STAGE_ORDER) == 11


def test_stage_registry_contains_standardize():
    """_STAGE_REGISTRY must register a runner for 'standardize'."""
    assert "standardize" in _STAGE_REGISTRY


def test_stage_registry_contains_resolver():
    """_STAGE_REGISTRY must register a runner for 'resolver'."""
    assert "resolver" in _STAGE_REGISTRY


def test_stage_order_resolver_before_validation():
    """'resolver' must come before 'validation' (validation audits resolved
    IntentHints). Complements the standardize-before-validation check."""
    assert STAGE_ORDER.index("resolver") < STAGE_ORDER.index("validation")


def test_stage_order_standardize_after_scenario_coverage_check():
    """'standardize' must come after 'scenario_coverage_check' so synthesized
    coverage cases are also standardized (Task 14.1 ordering contract)."""
    assert STAGE_ORDER.index("standardize") > STAGE_ORDER.index(
        "scenario_coverage_check"
    )


def test_case_level_stages_still_contains_standardize_and_resolver():
    """CASE_LEVEL_STAGES must still include 'standardize' and 'resolver' so
    --case-id / --batch incremental runs continue to work (Task 14 spec:
    do NOT remove them from CASE_LEVEL_STAGES)."""
    assert "standardize" in CASE_LEVEL_STAGES
    assert "resolver" in CASE_LEVEL_STAGES


def test_default_case_level_stages_unchanged():
    """DEFAULT_CASE_LEVEL_STAGES still runs standardize + resolver +
    scenario_coverage_check for --case-id/--batch (unchanged by Task 14)."""
    assert DEFAULT_CASE_LEVEL_STAGES == [
        "standardize",
        "resolver",
        "scenario_coverage_check",
    ]


def test_stage_registry_standardize_upstream_is_scenario_coverage_check():
    """_STAGE_REGISTRY must declare scenario_coverage_check as the upstream
    dependency for standardize (Task 14 wiring contract)."""
    _runner, upstream = _STAGE_REGISTRY["standardize"]
    assert upstream == ["scenario_coverage_check"]


def test_stage_registry_resolver_upstream_is_standardize():
    """_STAGE_REGISTRY must declare standardize as the upstream dependency
    for resolver (Task 14 wiring contract)."""
    _runner, upstream = _STAGE_REGISTRY["resolver"]
    assert upstream == ["standardize"]


def test_stage_registry_validation_upstream_is_resolver():
    """_STAGE_REGISTRY must declare resolver as the upstream dependency for
    validation (Task 14: validation depends on resolver, which depends on
    standardize — so IntentHints are ready when audit runs)."""
    _runner, upstream = _STAGE_REGISTRY["validation"]
    assert upstream == ["resolver"]


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 3: dirty-flag detection logic (Task 15.1)
#
# These tests lock in the comparison contract used by the C#
# `IsIntentHintStale(TestCaseEntity tc)` method. The Python helper below
# replicates the exact semantics so the contract is testable without a C#
# test harness. If the C# logic changes, update both sides.
# ─────────────────────────────────────────────────────────────────────────────


def _is_intent_hint_stale(base_modify_time, intent_hint_obtained_at):
    """Mirror of C# OrchestratorEngine.IsIntentHintStale.

    Returns True when the case needs (re-)standardization:
        - IntentHintObtainedAt is None  -> never standardized -> stale
        - BaseModifyTime > IntentHintObtainedAt -> edited after standardize -> stale
        - BaseModifyTime <= IntentHintObtainedAt -> fresh -> not stale
    """
    if intent_hint_obtained_at is None:
        return True
    if base_modify_time is None:
        # Defensive: no BaseModifyTime means we cannot prove freshness -> stale.
        return True
    return base_modify_time > intent_hint_obtained_at


def test_dirty_flag_pattern_fresh_case():
    """When BaseModifyTime <= IntentHintObtainedAt the case is fresh (not stale).

    Scenario: case was standardized at 10:00, last edited at 09:55 (before
    standardize). Dirty flag must NOT fire — runtime can use DB IntentHints
    directly with zero LLM calls.
    """
    obtained = datetime(2026, 8, 14, 10, 0, 0)
    modified = datetime(2026, 8, 14, 9, 55, 0)  # edited BEFORE standardize
    assert _is_intent_hint_stale(modified, obtained) is False


def test_dirty_flag_pattern_stale_case():
    """When BaseModifyTime > IntentHintObtainedAt the case is stale.

    Scenario: case was standardized at 10:00, then edited at 10:05 (after
    standardize). Dirty flag must fire — runtime must delegate to harness
    standardize to regenerate IntentHints.
    """
    obtained = datetime(2026, 8, 14, 10, 0, 0)
    modified = datetime(2026, 8, 14, 10, 5, 0)  # edited AFTER standardize
    assert _is_intent_hint_stale(modified, obtained) is True


def test_dirty_flag_pattern_null_obtained_at():
    """When IntentHintObtainedAt is None the case is always stale.

    Scenario: legacy case that has never been harnessed. Runtime must
    delegate to harness standardize (Task 12 chicken-and-egg fix path).
    """
    modified = datetime(2026, 8, 14, 10, 0, 0)
    assert _is_intent_hint_stale(modified, None) is True


def test_dirty_flag_pattern_null_base_modify_time():
    """When BaseModifyTime is None the case is treated as stale (defensive).

    We cannot prove the case is fresh without a BaseModifyTime, so the safe
    default is to re-standardize.
    """
    obtained = datetime(2026, 8, 14, 10, 0, 0)
    assert _is_intent_hint_stale(None, obtained) is True


def test_dirty_flag_pattern_equal_timestamps_is_fresh():
    """When BaseModifyTime == IntentHintObtainedAt the case is fresh.

    Boundary case: the comparison is strict `>`, so equality means the case
    was not edited after standardize. This matches the C# contract:
        `BaseModifyTime > IntentHintObtainedAt` -> stale
    """
    same = datetime(2026, 8, 14, 10, 0, 0)
    assert _is_intent_hint_stale(same, same) is False


def test_dirty_flag_pattern_both_null_is_stale():
    """When both timestamps are None the case is stale (never harnessed +
    no edit record). Defensive: trigger standardize."""
    assert _is_intent_hint_stale(None, None) is True


def test_dirty_flag_pattern_microsecond_difference_is_stale():
    """A BaseModifyTime even 1 microsecond after IntentHintObtainedAt is stale.

    Guards against accidental `>=` comparison in the C# mirror. The contract
    is strict: only `<=` is fresh.
    """
    obtained = datetime(2026, 8, 14, 10, 0, 0)
    modified = obtained + timedelta(microseconds=1)
    assert _is_intent_hint_stale(modified, obtained) is True


def test_dirty_flag_pattern_microsecond_before_is_fresh():
    """A BaseModifyTime even 1 microsecond before IntentHintObtainedAt is fresh.

    Complementary boundary case to the above.
    """
    obtained = datetime(2026, 8, 14, 10, 0, 0)
    modified = obtained - timedelta(microseconds=1)
    assert _is_intent_hint_stale(modified, obtained) is False
