"""Task 5.4 (assess-harness-strategic-goal-gap) tests: cases-only policy guard.

Covers the fail-fast contract guard for ``--cases-only`` mode:

  1. Import-time invariant: every STAGE_ORDER stage has a declared
     CASES_ONLY_STAGE_POLICY token (module import would already fail
     otherwise — asserted explicitly here for a readable failure).
  2. Guard verdicts:
     - stage missing a policy            → ValueError (startup failure)
     - policy entry for unknown stage    → ValueError (dead config)
     - clean dicts                       → no error
  3. Token domain: every declared policy is one of R/W/A/S.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest scripts/semantic_harness/_90_pipeline/test_cases_only_stage_policy_guard.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# parents: [_90_pipeline, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline import run_pipeline as rp


class TestCasesOnlyStagePolicyGuard:
    """set(policy) == set(STAGE_ORDER) — enforced at startup, tested here."""

    def test_policy_covers_all_stages(self):
        assert set(rp.CASES_ONLY_STAGE_POLICY) == set(rp.STAGE_ORDER), (
            "every STAGE_ORDER stage must declare a cases-only policy token "
            "(guard should have failed at import otherwise)"
        )

    def test_all_tokens_in_contract_domain(self):
        assert set(rp.CASES_ONLY_STAGE_POLICY.values()) <= {"R", "W", "A", "S"}, (
            "policy tokens must be R (reuse) / W (run) / A (advisory) / S (skip) "
            "per repair-cases-only-pipeline-drop-gates contract"
        )

    def test_guard_passes_when_in_sync(self):
        rp._validate_cases_only_stage_policy()  # must not raise

    def test_guard_fails_on_missing_stage_policy(self):
        mutated = dict(rp.CASES_ONLY_STAGE_POLICY)
        mutated.pop("precheck")
        with pytest.raises(ValueError, match="missing a policy.*precheck"):
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(rp, "CASES_ONLY_STAGE_POLICY", mutated)
                rp._validate_cases_only_stage_policy()

    def test_guard_fails_on_unknown_stage_policy(self):
        mutated = dict(rp.CASES_ONLY_STAGE_POLICY)
        mutated["stage_that_got_removed"] = "R"
        with pytest.raises(ValueError, match="unknown stages.*stage_that_got_removed"):
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(rp, "CASES_ONLY_STAGE_POLICY", mutated)
                rp._validate_cases_only_stage_policy()

    def test_guard_fails_on_both_directions(self):
        mutated = dict(rp.CASES_ONLY_STAGE_POLICY)
        mutated.pop("resolver")
        mutated["ghost_stage"] = "S"
        with pytest.raises(ValueError, match="missing a policy.*resolver.*unknown stages.*ghost_stage"):
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(rp, "CASES_ONLY_STAGE_POLICY", mutated)
                rp._validate_cases_only_stage_policy()
