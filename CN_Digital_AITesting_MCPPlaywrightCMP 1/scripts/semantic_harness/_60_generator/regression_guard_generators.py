"""Phase 4 D9 — Regression Guard generator (B1-B10 + P-Fix-* rollback guards).

Produces 30 guard cases (3 per breakpoint B1-B10) that protect already-shipped
bug fixes from being silently rolled back by future refactors. Each breakpoint
gets three variants:

  - **001 (Main path)**: trigger the original failure scenario and verify the
    fix is effective (the symptom no longer reproduces).
  - **002 (Boundary)**: exercise the fix's boundary conditions (e.g. B5's
    Recording vs Finished vs Running tri-state; B7's warning vs failed
    root_cause split).
  - **003 (Rollback detection)**: directly verify the code/DB field that the
    fix introduced. If a refactor reverts the field/method/branch, the case
    fails at the assertion.

Each case extends the standard case format with three extra fields:

  - ``guard_for``: breakpoint ID (e.g. "B1").
  - ``guard_assertion``: the invariant the case asserts (SQL/code contract).
  - ``rollback_symptom``: what the case observes if the fix is rolled back.

Cases are intentionally low-fidelity UI scripts (Navigate + Verify) — the
real guard value lives in ``guard_assertion`` / ``rollback_symptom`` which
downstream tooling (DB inspector / code grepper) consumes directly. The UI
steps exist primarily to make the cases importable by the standard
case_matrix pipeline.

Usage:
    python -c "import sys; sys.path.insert(0,'scripts'); \\
        from semantic_harness._60_generator.regression_guard_generators \\
        import RegressionGuardGenerator; \\
        cases=RegressionGuardGenerator().generate(); \\
        print(f'RegressionGuard: {len(cases)} cases')"

Note: RegressionGuardGenerator is NOT auto-registered into
``case_matrix_generators.DOMAIN_GENERATORS`` to avoid breaking the existing
``test_domain_generator_registry_has_14`` test (which asserts exactly 14
domains A-N). Call ``register()`` explicitly to append it when D9 cases
should be merged into the main matrix.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from semantic_harness._60_generator.case_matrix_generators import DomainGenerator

logger = logging.getLogger(__name__)


# ── Breakpoint metadata ────────────────────────────────────────────────────
# Source of truth: d:\EDGE\AI\codenew\.trae\rules\case-fail-diagnostic-sop.md
# "已知断点" table. Each entry records: BLL/C# file, Python file, fix summary.

_BREAKPOINT_META: Dict[str, Dict[str, str]] = {
    "B1": {
        "title": "CapabilityGap project field not normalized (pid_xxx vs oneforma)",
        "fix_location": "BLL layer NormalizeProjectKey",
        "page": "CapabilityInsights",
    },
    "B2": {
        "title": "strict mode retry bypasses HealRouter",
        "fix_location": "OrchestratorStepExecutor L1574 retry block -> HealRouter.Classify(caseContext)",
        "page": "RunPass",
    },
    "B3": {
        "title": "cascaded_failure does not trigger early fail-fast",
        "fix_location": "HealRouter FailFast enum + IsCascadedFailure check; Classify returns FailFast -> goto skipRetry",
        "page": "RunPass",
    },
    "B4": {
        "title": "AutoLockHealedStepsAsync is dead code (never invoked)",
        "fix_location": "ClosedLoopService.RecordHealedStep static cache + FinalizeAsync -> AutoLockHealedStepsAsync; OrchestratorStepExecutor retry-success branch -> RecordHealedStep",
        "page": "RunPass",
    },
    "B5": {
        "title": "ClosedLoopService does not skip Recording status",
        "fix_location": "ClosedLoopService.cs L131-138 FinalizeAsync checks RunStatus == Recording and returns",
        "page": "RunPass",
    },
    "B6": {
        "title": "MODAL_NOT_OPENED_BUT_CLICKED silent false-pass when dom_delta=0",
        "fix_location": "l1_verdict_engine.py _judge_modal_trigger MODAL_NOT_OPENED_ZERO_EFFECT failed branch; OrchestratorStepExecutor L4811 l1IsRealFailure",
        "page": "RunPass",
    },
    "B7": {
        "title": "L1Verify whitelist downgrades Python failed to C# warning",
        "fix_location": "OrchestratorStepExecutor L4833 l1IsRealFailure = true (whitelist deleted); playwright_manager.py L723-724 only sets _l1_root_cause on status==failed",
        "page": "RunPass",
    },
    "B8": {
        "title": "Recording panel auto-dismisses on Complete",
        "fix_location": "useRecordingPoller.ts L264-292: RecordingCompleted no longer auto setShowModal(false); shows success message, user closes manually",
        "page": "RunPass",
    },
    "B9": {
        "title": "Recorder drops framework-controlled <select> change events (isTrusted=false)",
        "fix_location": "recording_manager.py L1073: <select> + change event allows isTrusted=false through",
        "page": "RunPass",
    },
    "B10": {
        "title": "CrossStepAutoLink collects search input + Python DOM fallback unconditionally reads search input",
        "fix_location": "VerifyIntentBuilder.InjectCrossStepValues stepVariableLabels param (C#) + verify_runtime.py.tpl L2636-2682 DOM fallback `if not _cross_step_values:` gate (Python)",
        "page": "RunPass",
    },
}


class RegressionGuardGenerator(DomainGenerator):
    """Domain RG — RegressionGuard.

    Generates 30 guard cases (3 per B1-B10) that prevent already-shipped
    fixes from being rolled back. Each case's primary value is its
    ``guard_assertion`` (SQL/code contract) and ``rollback_symptom``
    (observable failure if the fix reverts), not the UI steps themselves.

    The UI steps are kept minimal (Navigate + Verify) so the cases remain
    importable by the standard case_matrix pipeline and the dry-run
    verifier. Downstream tooling (DB inspector, code grepper) consumes
    the guard fields directly.
    """

    domain_id = "RG"
    domain_name = "RegressionGuard"
    sub_domains = [f"B{n}" for n in range(1, 11)]

    def generate(self) -> List[Dict[str, Any]]:
        cases: List[Dict[str, Any]] = []
        for n in range(1, 11):
            bid = f"B{n}"
            cases.append(self._build_main_path(bid))
            cases.append(self._build_boundary(bid))
            cases.append(self._build_rollback_detection(bid))
        return cases

    # ── Public registration helper ──────────────────────────────────────

    @staticmethod
    def register() -> None:
        """Append RegressionGuardGenerator to the main DOMAIN_GENERATORS list.

        Idempotent: safe to call multiple times. Does NOT auto-register on
        import (would break test_domain_generator_registry_has_14). Call
        explicitly when D9 cases should be merged into the main matrix.
        """
        from semantic_harness._60_generator.case_matrix_generators import (
            DOMAIN_GENERATORS,
        )
        if RegressionGuardGenerator not in DOMAIN_GENERATORS:
            DOMAIN_GENERATORS.append(RegressionGuardGenerator)
            logger.info(
                "Registered RegressionGuardGenerator into DOMAIN_GENERATORS "
                "(now %d domains)", len(DOMAIN_GENERATORS),
            )

    # ── Case assembly helpers ───────────────────────────────────────────

    def _build_guard_case(
        self,
        sub_domain: str,
        variant: str,
        page_name: str,
        description: str,
        steps: List[Dict[str, Any]],
        guard_for: str,
        guard_assertion: str,
        rollback_symptom: str,
    ) -> Dict[str, Any]:
        """Assemble a guard case with extra regression-guard metadata.

        Args:
            sub_domain: e.g. "B1-001" (breakpoint + variant).
            variant: Variant label ("Main path" / "Boundary" / "Rollback detection").
            page_name: Target page.
            description: Human-readable description.
            steps: List of step dicts (from _build_* helpers).
            guard_for: Breakpoint ID (e.g. "B1").
            guard_assertion: SQL/code contract the case asserts.
            rollback_symptom: Observable failure if the fix is rolled back.

        Returns:
            Case dict with standard fields + guard_for/guard_assertion/
            rollback_symptom.
        """
        case = self._build_case(sub_domain, page_name, "verify", description, steps)
        meta = _BREAKPOINT_META[guard_for]
        case["case_id"] = f"RG-{sub_domain}"
        case["case_name"] = (
            f"[{self.domain_name}] {guard_for} {variant} - {meta['title']}"
        )
        case["guard_for"] = guard_for
        case["guard_assertion"] = guard_assertion
        case["rollback_symptom"] = rollback_symptom
        case["fix_location"] = meta["fix_location"]
        case["variant"] = variant
        return case

    def _build_main_path(self, bid: str) -> Dict[str, Any]:
        """001 — Main path: trigger original failure scenario, verify fix effective."""
        method = getattr(self, f"_main_{bid.lower()}")
        return method()

    def _build_boundary(self, bid: str) -> Dict[str, Any]:
        """002 — Boundary: exercise fix's boundary conditions."""
        method = getattr(self, f"_bound_{bid.lower()}")
        return method()

    def _build_rollback_detection(self, bid: str) -> Dict[str, Any]:
        """003 — Rollback detection: verify code/DB field introduced by fix."""
        method = getattr(self, f"_roll_{bid.lower()}")
        return method()

    # ── B1: CapabilityGap project field normalization ──────────────────

    def _main_b1(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_step(
                2,
                "Trigger a step failure that creates a CapabilityGap entry for project 'oneforma'",
                "A new CapabilityGapEntity row is created with Project field populated",
                intent_hint={
                    "action": "verify",
                    "target": {"type": "text", "label": "CapabilityGap created"},
                },
            ),
            self._build_verify_step(
                3, "Project field value",
                "DB query returns Project = 'oneforma' (NOT 'pid_oneforma' or 'pid_xxx')",
            ),
        ]
        return self._build_guard_case(
            "B1-001", "Main path", "CapabilityInsights",
            "Verify CapabilityGap entries store normalized project key 'oneforma' "
            "instead of raw 'pid_xxx' input",
            steps,
            guard_for="B1",
            guard_assertion=(
                "SELECT Project FROM CapabilityGapEntity WHERE RunGuid = '{runGuid}' "
                "should return 'oneforma' (or 'flow'/'centrifuge_pricing' for those "
                "projects), never 'pid_oneforma' or 'pid_xxx'"
            ),
            rollback_symptom=(
                "If B1 NormalizeProjectKey is rolled back, Project field stores raw "
                "input value 'pid_oneforma' and the Step 3 verify fails (expected "
                "'oneforma', actual 'pid_oneforma')"
            ),
        )

    def _bound_b1(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_step(
                2,
                "Trigger failures across 3 projects: oneforma / flow / centrifuge_pricing",
                "3 CapabilityGapEntity rows are created, one per project",
            ),
            self._build_verify_step(
                3, "All 3 Project field values",
                "Project values are 'oneforma', 'flow', 'centrifuge_pricing' "
                "(no 'pid_' prefix on any)",
            ),
        ]
        return self._build_guard_case(
            "B1-002", "Boundary", "CapabilityInsights",
            "Verify NormalizeProjectKey handles all known project inputs uniformly",
            steps,
            guard_for="B1",
            guard_assertion=(
                "Verify via DB query: SELECT DISTINCT Project FROM CapabilityGapEntity "
                "WHERE RunGuid IN (...). For inputs 'pid_oneforma', 'pid_flow', "
                "'pid_centrifuge_pricing' and bare 'oneforma'/'flow'/"
                "'centrifuge_pricing', NormalizeProjectKey returns the bare form for "
                "all 6 inputs"
            ),
            rollback_symptom=(
                "If NormalizeProjectKey is rolled back or its prefix-strip logic is "
                "removed, at least one of the 6 inputs stores a 'pid_*' value — "
                "reverting the fix breaks the boundary contract"
            ),
        )

    def _roll_b1(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "CapabilityInsights", "Capability Insights"),
            self._build_step(
                2,
                "Verify BLL layer exposes NormalizeProjectKey method",
                "Code grep finds NormalizeProjectKey in CapabilityGapBLL",
            ),
            self._build_verify_step(
                3, "NormalizeProjectKey method present",
                "Method 'NormalizeProjectKey' is defined in CapabilityGapBLL.cs "
                "and called from the CapabilityGap insert path",
            ),
        ]
        return self._build_guard_case(
            "B1-003", "Rollback detection", "CapabilityInsights",
            "Verify the fix's method (NormalizeProjectKey) still exists in BLL",
            steps,
            guard_for="B1",
            guard_assertion=(
                "Grep 'def NormalizeProjectKey' OR 'NormalizeProjectKey(' in "
                "YiSha.Business/AIMCPPlaywright/CapabilityGapBLL.cs returns >= 1 match"
            ),
            rollback_symptom=(
                "If B1 fix is reverted (method deleted), grep returns 0 matches and "
                "Step 3 fails"
            ),
        )

    # ── B2: strict mode retry via HealRouter ────────────────────────────

    def _main_b2(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a case whose step triggers strict mode violation (locator matches >1 element)",
                "OrchestratorStepExecutor enters the retry block",
            ),
            self._build_verify_step(
                3, "HealRouter.Classify invoked",
                "Backend log shows [HealRouter] strategy=... entry during the retry "
                "(not a raw retry without classification)",
            ),
        ]
        return self._build_guard_case(
            "B2-001", "Main path", "RunPass",
            "Verify strict mode retry now flows through HealRouter.Classify",
            steps,
            guard_for="B2",
            guard_assertion=(
                "Grep backend log for runGuid + '[HealRouter]' returns >= 1 entry "
                "in the retry block (L1574 region of OrchestratorStepExecutor.cs)"
            ),
            rollback_symptom=(
                "If B2 fix is rolled back, retry block no longer calls HealRouter; "
                "log shows retry without [HealRouter] entry, Step 3 fails"
            ),
        )

    def _bound_b2(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Trigger strict mode violation with a known caseContext (failed step + prior failures)",
                "Retry block invokes HealRouter.Classify WITH caseContext parameter",
            ),
            self._build_verify_step(
                3, "caseContext passed to Classify",
                "Backend log shows HealRouter.Classify receives caseContext "
                "(not null/empty) — IsCascadedFailure can be evaluated",
            ),
        ]
        return self._build_guard_case(
            "B2-002", "Boundary", "RunPass",
            "Verify HealRouter.Classify receives caseContext (not just exception)",
            steps,
            guard_for="B2",
            guard_assertion=(
                "OrchestratorStepExecutor L1574 retry block source: "
                "HealRouter.Classify(..., caseContext) — caseContext argument present "
                "and non-null when retry is triggered"
            ),
            rollback_symptom=(
                "If B2 fix is rolled back to pass only the exception, caseContext is "
                "null and IsCascadedFailure cannot be evaluated (B3 also breaks)"
            ),
        )

    def _roll_b2(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify OrchestratorStepExecutor retry block calls HealRouter.Classify",
                "Code grep finds HealRouter.Classify invocation in retry block",
            ),
            self._build_verify_step(
                3, "HealRouter.Classify call present in retry block",
                "Source contains HealRouter.Classify call between L1570-L1600 of "
                "OrchestratorStepExecutor.cs",
            ),
        ]
        return self._build_guard_case(
            "B2-003", "Rollback detection", "RunPass",
            "Verify the retry-block HealRouter.Classify call still exists in source",
            steps,
            guard_for="B2",
            guard_assertion=(
                "Grep 'HealRouter.Classify' in OrchestratorStepExecutor.cs returns "
                ">= 1 match in the retry-block region (around L1574)"
            ),
            rollback_symptom=(
                "If B2 fix is reverted, the HealRouter.Classify call is removed "
                "from the retry block; grep returns 0 matches in that region"
            ),
        )

    # ── B3: cascaded_failure fail-fast ──────────────────────────────────

    def _main_b3(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a case where Step N fails AND Step N-1 also failed (cascade)",
                "HealRouter.Classify returns FailFast strategy",
            ),
            self._build_verify_step(
                3, "skipRetry hit (no retry attempted)",
                "Backend log shows 'goto skipRetry' branch taken; no retry log "
                "entries after the failure",
            ),
        ]
        return self._build_guard_case(
            "B3-001", "Main path", "RunPass",
            "Verify cascaded failures trigger fail-fast (skipRetry) instead of retrying",
            steps,
            guard_for="B3",
            guard_assertion=(
                "Verify in backend log: when IsCascadedFailure=true, "
                "HealRouter.Classify returns FailFast; OrchestratorStepExecutor "
                "goto skipRetry branch is taken (no retry log entries)"
            ),
            rollback_symptom=(
                "If B3 fix is rolled back, retry is attempted on cascaded failures; "
                "Step 3 fails (retry log entries present after cascade failure)"
            ),
        )

    def _bound_b3(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a case where Step N fails BUT Step N-1 passed (NOT a cascade)",
                "HealRouter.Classify returns Retry/Heal strategy (not FailFast)",
            ),
            self._build_verify_step(
                3, "Retry attempted (NOT skipRetry)",
                "Backend log shows retry entries (IsCascadedFailure=false path)",
            ),
        ]
        return self._build_guard_case(
            "B3-002", "Boundary", "RunPass",
            "Verify non-cascaded failures still retry (FailFast only for cascades)",
            steps,
            guard_for="B3",
            guard_assertion=(
                "Verify in backend log: IsCascadedFailure=false => Classify returns "
                "Retry/Heal (NOT FailFast); retry branch is taken. FailFast is "
                "reserved for cascade cases only."
            ),
            rollback_symptom=(
                "If B3 fix is over-applied (always returns FailFast), non-cascade "
                "failures stop retrying — this is the over-rollback case. If B3 fix "
                "is reverted entirely, cascaded failures retry again (no skipRetry); "
                "Step 3 fails (retry log entries present after cascade failure)"
            ),
        )

    def _roll_b3(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify HealRouter exposes FailFast enum value",
                "Code grep finds FailFast in HealRouter strategy enum",
            ),
            self._build_verify_step(
                3, "FailFast enum + IsCascadedFailure check present",
                "HealRouter defines FailFast strategy AND IsCascadedFailure property; "
                "Classify returns FailFast when IsCascadedFailure=true",
            ),
        ]
        return self._build_guard_case(
            "B3-003", "Rollback detection", "RunPass",
            "Verify HealRouter FailFast enum and IsCascadedFailure check still exist",
            steps,
            guard_for="B3",
            guard_assertion=(
                "Grep 'FailFast' in HealRouter.cs returns >= 1 match (enum value); "
                "Grep 'IsCascadedFailure' returns >= 1 match (property/check)"
            ),
            rollback_symptom=(
                "If B3 fix is reverted (FailFast enum deleted or IsCascadedFailure "
                "check removed), grep returns 0 matches for one or both terms"
            ),
        )

    # ── B4: AutoLockHealedStepsAsync接入 ────────────────────────────────

    def _main_b4(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Trigger a step that fails on first attempt and passes on retry (heal)",
                "OrchestratorStepExecutor retry-success branch calls RecordHealedStep",
            ),
            self._build_verify_step(
                3, "RecordHealedStep invoked",
                "ClosedLoopService.RecordHealedStep static cache receives the step "
                "(backend log shows the call)",
            ),
        ]
        return self._build_guard_case(
            "B4-001", "Main path", "RunPass",
            "Verify retry-success path records healed step (no longer dead code)",
            steps,
            guard_for="B4",
            guard_assertion=(
                "Verify in source code: OrchestratorStepExecutor retry-success "
                "branch contains ClosedLoopService.RecordHealedStep(...) call; "
                "static cache stores the (runGuid, stepNo) pair"
            ),
            rollback_symptom=(
                "If B4 fix is rolled back, retry-success branch no longer calls "
                "RecordHealedStep; FinalizeAsync has nothing to lock"
            ),
        )

    def _bound_b4(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a case to completion with at least 1 healed step",
                "ClosedLoopService.FinalizeAsync is invoked at run end",
            ),
            self._build_verify_step(
                3, "FinalizeAsync calls AutoLockHealedStepsAsync",
                "Backend log shows AutoLockHealedStepsAsync invocation inside "
                "FinalizeAsync (healed steps locked for future runs)",
            ),
        ]
        return self._build_guard_case(
            "B4-002", "Boundary", "RunPass",
            "Verify FinalizeAsync calls AutoLockHealedStepsAsync at run end",
            steps,
            guard_for="B4",
            guard_assertion=(
                "ClosedLoopService.FinalizeAsync source contains "
                "AutoLockHealedStepsAsync() call (not commented out, not behind a "
                "false flag)"
            ),
            rollback_symptom=(
                "If B4 FinalizeAsync wiring is reverted, AutoLockHealedStepsAsync is "
                "dead code again; healed steps never locked"
            ),
        )

    def _roll_b4(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify RecordHealedStep static method exists on ClosedLoopService",
                "Code grep finds RecordHealedStep static method definition",
            ),
            self._build_verify_step(
                3, "RecordHealedStep + AutoLockHealedStepsAsync both present",
                "ClosedLoopService.cs defines RecordHealedStep (static cache) AND "
                "AutoLockHealedStepsAsync; both are reachable",
            ),
        ]
        return self._build_guard_case(
            "B4-003", "Rollback detection", "RunPass",
            "Verify the fix's static cache method still exists in source",
            steps,
            guard_for="B4",
            guard_assertion=(
                "Grep 'static.*RecordHealedStep' in ClosedLoopService.cs returns "
                ">= 1 match; Grep 'AutoLockHealedStepsAsync' returns >= 1 match"
            ),
            rollback_symptom=(
                "If B4 fix is reverted (RecordHealedStep deleted), grep returns 0; "
                "AutoLockHealedStepsAsync reverts to dead code"
            ),
        )

    # ── B5: ClosedLoopService Recording status skip ────────────────────

    def _main_b5(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Trigger a step failure that puts the run into Recording status",
                "TestCaseRunStatus transitions to Recording (5)",
            ),
            self._build_verify_step(
                3, "ClosedLoop FinalizeAsync returns early",
                "ClosedLoop does NOT mark the run as Finished while Recording; "
                "recording panel stays open",
            ),
        ]
        return self._build_guard_case(
            "B5-001", "Main path", "RunPass",
            "Verify ClosedLoopService skips runs in Recording status",
            steps,
            guard_for="B5",
            guard_assertion=(
                "Verify in source code: ClosedLoopService.cs L131-138 FinalizeAsync "
                "condition 'if (runHistory?.Data == null || RunStatus == Finished "
                "|| RunStatus == Recording) return;' — Recording branch present"
            ),
            rollback_symptom=(
                "If B5 fix is rolled back (Recording branch removed), FinalizeAsync "
                "marks run as Finished during Recording; recording panel disappears "
                "prematurely (B8 symptom reappears)"
            ),
        )

    def _bound_b5(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Exercise 3 run states: Recording / Finished / Running",
                "FinalizeAsync behavior: Recording=skip, Finished=skip, Running=proceed",
            ),
            self._build_verify_step(
                3, "Tri-state skip/proceed logic correct",
                "Only Running status triggers closedloop processing; Recording and "
                "Finished both return early",
            ),
        ]
        return self._build_guard_case(
            "B5-002", "Boundary", "RunPass",
            "Verify Recording (skip) + Finished (skip) + Running (proceed) tri-state",
            steps,
            guard_for="B5",
            guard_assertion=(
                "Verify in source code: FinalizeAsync condition covers BOTH Recording "
                "AND Finished on the early-return branch; Running falls through to "
                "processing. The 3-state truth table is preserved."
            ),
            rollback_symptom=(
                "If B5 fix is rolled back to only handle Recording (drops Finished) "
                "or vice versa, one state leaks into closedloop processing; verify "
                "fails — partial rollback breaks the tri-state contract"
            ),
        )

    def _roll_b5(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify ClosedLoopService.cs has TestCaseRunStatus.Recording check",
                "Code grep finds 'TestCaseRunStatus.Recording' in FinalizeAsync",
            ),
            self._build_verify_step(
                3, "Recording literal present in early-return branch",
                "Source contains 'Recording' literal in the FinalizeAsync early-return "
                "condition (B5 fix comment marker present)",
            ),
        ]
        return self._build_guard_case(
            "B5-003", "Rollback detection", "RunPass",
            "Verify the Recording status check still exists in ClosedLoopService source",
            steps,
            guard_for="B5",
            guard_assertion=(
                "Grep 'TestCaseRunStatus.Recording' in ClosedLoopService.cs returns "
                ">= 1 match in FinalizeAsync method"
            ),
            rollback_symptom=(
                "If B5 fix is reverted (Recording check deleted), grep returns 0; "
                "Recording runs get marked Finished by closedloop"
            ),
        )

    # ── B6: MODAL_NOT_OPENED_ZERO_EFFECT ───────────────────────────────

    def _main_b6(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a case with a click step where the click lands on an icon/disabled "
                "element (script_action_ok=True, no_effect=True, dom_delta=0)",
                "L1Verify judges MODAL_NOT_OPENED_ZERO_EFFECT (status=failed, not warning)",
            ),
            self._build_verify_step(
                3, "Step marked as failed (not silent pass)",
                "TestCaseRunResult.StepStatus = failed; recording is triggered; "
                "downstream steps are skipped (not silently executed)",
            ),
        ]
        return self._build_guard_case(
            "B6-001", "Main path", "RunPass",
            "Verify MODAL_NOT_OPENED_ZERO_EFFECT is judged as failed (not warning)",
            steps,
            guard_for="B6",
            guard_assertion=(
                "Decode ActualResult of the click step: _l1_verify.verdict.root_cause "
                "== 'MODAL_NOT_OPENED_ZERO_EFFECT' AND _l1_verify.verdict.status "
                "== 'failed' (not 'warning')"
            ),
            rollback_symptom=(
                "If B6 fix is rolled back, root_cause reverts to "
                "MODAL_NOT_OPENED_BUT_CLICKED (warning); step shows passed, "
                "downstream cascades fail with no recording"
            ),
        )

    def _bound_b6(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a click step with script_action_ok=True AND dom_delta>0 (partial effect)",
                "L1Verify judges MODAL_NOT_OPENED_BUT_CLICKED (warning, NOT failed)",
            ),
            self._build_verify_step(
                3, "Boundary: dom_delta>0 stays as warning",
                "Step judged as warning (NOT failed); case continues — confirms B6 fix "
                "only fires when dom_delta=0 AND no_effect=True",
            ),
        ]
        return self._build_guard_case(
            "B6-002", "Boundary", "RunPass",
            "Verify dom_delta>0 cases still judge as warning (B6 only fires on dom_delta=0)",
            steps,
            guard_for="B6",
            guard_assertion=(
                "Verify by decoding ActualResult: when script_action_ok=True + "
                "no_effect=True + dom_delta>0, root_cause = "
                "MODAL_NOT_OPENED_BUT_CLICKED (warning); B6 ZERO_EFFECT branch is "
                "NOT triggered"
            ),
            rollback_symptom=(
                "If B6 fix is over-applied (always failed for any no_effect), "
                "dom_delta>0 cases incorrectly judged failed; Step 3 fails — "
                "over-rollback breaks the warning class"
            ),
        )

    def _roll_b6(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify l1_verdict_engine.py defines MODAL_NOT_OPENED_ZERO_EFFECT",
                "Code grep finds MODAL_NOT_OPENED_ZERO_EFFECT root_cause constant",
            ),
            self._build_verify_step(
                3, "ZERO_EFFECT branch + l1IsRealFailure entry both present",
                "l1_verdict_engine.py has MODAL_NOT_OPENED_ZERO_EFFECT branch; "
                "OrchestratorStepExecutor L4811 l1IsRealFailure includes "
                "ModalNotOpenedZeroEffect",
            ),
        ]
        return self._build_guard_case(
            "B6-003", "Rollback detection", "RunPass",
            "Verify MODAL_NOT_OPENED_ZERO_EFFECT still defined in l1_verdict_engine",
            steps,
            guard_for="B6",
            guard_assertion=(
                "Grep 'MODAL_NOT_OPENED_ZERO_EFFECT' in l1_verdict_engine.py returns "
                ">= 1 match; Grep 'ModalNotOpenedZeroEffect' in "
                "OrchestratorStepExecutor.cs returns >= 1 match"
            ),
            rollback_symptom=(
                "If B6 fix is reverted, root_cause constant deleted; grep returns 0; "
                "false-pass reappears on zero-effect clicks"
            ),
        )

    # ── B7: L1Verify whitelist downgrade ────────────────────────────────

    def _main_b7(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Trigger a step whose Python L1Verify returns status='failed' "
                "(e.g. NAV_NOT_TRIGGERED / WIZARD_STUCK / TAB_NOT_SWITCHED / "
                "INPUT_REJECTED)",
                "C# OrchestratorStepExecutor treats it as failed (l1IsRealFailure=true)",
            ),
            self._build_verify_step(
                3, "Recording triggered (not silently Finished)",
                "Run transitions to Recording (not Finished); recording panel appears; "
                "no ClosedLoop mark-Finished within 2s",
            ),
        ]
        return self._build_guard_case(
            "B7-001", "Main path", "RunPass",
            "Verify Python failed => C# failed (whitelist downgrade removed)",
            steps,
            guard_for="B7",
            guard_assertion=(
                "Verify in source code: OrchestratorStepExecutor.cs L4833 "
                "l1IsRealFailure = true (no whitelist check). For Python "
                "status='failed', C# always treats as failure regardless of root_cause."
            ),
            rollback_symptom=(
                "If B7 fix is rolled back, NAV_NOT_TRIGGERED/WIZARD_STUCK/etc. are "
                "downgraded to warning; no recording triggered; ClosedLoop marks "
                "Finished within 1.8s"
            ),
        )

    def _bound_b7(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Trigger a step whose Python L1Verify returns status='warning' "
                "(e.g. SPA_INPAGE_NO_URL_CHANGE / NO_SIDE_EFFECT / SUBMIT_NO_FEEDBACK)",
                "C# treats it as warning (l1IsRealFailure=false); case continues",
            ),
            self._build_verify_step(
                3, "Warning root_causes stay as warning",
                "Step NOT marked failed; case proceeds to next step (B7 fix only "
                "removed the failed->warning downgrade, not the warning class)",
            ),
        ]
        return self._build_guard_case(
            "B7-002", "Boundary", "RunPass",
            "Verify warning root_causes stay as warning (B7 only affects failed class)",
            steps,
            guard_for="B7",
            guard_assertion=(
                "Verify by decoding ActualResult: for Python status='warning' "
                "root_causes (SPA_INPAGE_NO_URL_CHANGE, NO_SIDE_EFFECT, "
                "SUBMIT_NO_FEEDBACK, SELECT_NO_EFFECT, MODAL_NOT_OPENED_BUT_CLICKED), "
                "C# l1IsRealFailure=false; case continues. Failed class and warning "
                "class remain distinct."
            ),
            rollback_symptom=(
                "If B7 fix is over-applied (treats all L1 signals as failed), warning "
                "cases incorrectly trigger recording; Step 3 fails — over-rollback "
                "collapses the warning class into failed"
            ),
        )

    def _roll_b7(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify l1IsRealFailure is unconditionally true (no whitelist)",
                "Code grep finds 'l1IsRealFailure = true' in OrchestratorStepExecutor",
            ),
            self._build_verify_step(
                3, "No whitelist downgrade branch + unit test exists",
                "Source has no L1 root_cause whitelist check before l1IsRealFailure "
                "assignment; tests/adhoc/test_b7_l1_is_real_failure.py exists (16 tests)",
            ),
        ]
        return self._build_guard_case(
            "B7-003", "Rollback detection", "RunPass",
            "Verify l1IsRealFailure = true (no whitelist) + unit test exists",
            steps,
            guard_for="B7",
            guard_assertion=(
                "Grep 'l1IsRealFailure = true' in OrchestratorStepExecutor.cs L4833 "
                "region returns >= 1 match; Path "
                "tests/adhoc/test_b7_l1_is_real_failure.py exists"
            ),
            rollback_symptom=(
                "If B7 fix is reverted (whitelist re-added), grep finds "
                "'l1IsRealFailure = !whitelist.Contains(...)' instead of '= true'; "
                "unit test file may also be deleted"
            ),
        )

    # ── B8: Recording panel does not auto-dismiss ──────────────────────

    def _main_b8(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Trigger recording; user clicks 'Complete' on the recording panel",
                "Recording status transitions to RecordingCompleted; poller receives steps",
            ),
            self._build_verify_step(
                3, "Modal stays open with success message",
                "Recording panel remains visible; success toast 'N recorded step(s) "
                "inserted. Close the panel when ready.' is shown (modal NOT auto-closed)",
            ),
        ]
        return self._build_guard_case(
            "B8-001", "Main path", "RunPass",
            "Verify recording panel stays open after RecordingCompleted",
            steps,
            guard_for="B8",
            guard_assertion=(
                "Verify in source code: useRecordingPoller.ts L264-292 — when "
                "RecordingCompleted detected, setShowModal(false) is NOT called "
                "automatically. Success message is shown; modal state remains true."
            ),
            rollback_symptom=(
                "If B8 fix is rolled back, modal auto-dismisses on RecordingCompleted; "
                "Step 3 fails (modal state false, success message absent)"
            ),
        )

    def _bound_b8(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "After RecordingCompleted, perform each user-initiated close action "
                "(click X / click Cancel / click outside / press Esc / click 'Done')",
                "Each user action closes the modal as expected",
            ),
            self._build_verify_step(
                3, "5 user-initiated close actions still work",
                "All 5 user close paths still call setShowModal(false); B8 fix only "
                "removed the auto-dismiss, not user close paths",
            ),
        ]
        return self._build_guard_case(
            "B8-002", "Boundary", "RunPass",
            "Verify user-initiated close actions still work (5 paths regression guard)",
            steps,
            guard_for="B8",
            guard_assertion=(
                "Verify test file exists at CN_Digital_AITesting_MCPPlaywrightWeb/"
                "src/pages/SiteDetail/commponents/testCasePage/__tests__/"
                "useRecordingPoller.complete.test.ts with 18 tests including 5 "
                "user-close-action regression guards"
            ),
            rollback_symptom=(
                "If B8 fix is over-applied (blocks user close too), 5 user actions "
                "fail to close modal; Step 3 fails — over-rollback removes user "
                "close paths"
            ),
        )

    def _roll_b8(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify useRecordingPoller has no auto-dismiss on RecordingCompleted",
                "Code grep confirms no setShowModal(false) in RecordingCompleted branch",
            ),
            self._build_verify_step(
                3, "Auto-dismiss call removed from RecordingCompleted branch",
                "useRecordingPoller.ts L264-292 RecordingCompleted branch does NOT "
                "contain setShowModal(false); success message branch present",
            ),
        ]
        return self._build_guard_case(
            "B8-003", "Rollback detection", "RunPass",
            "Verify auto-dismiss call is absent from RecordingCompleted branch",
            steps,
            guard_for="B8",
            guard_assertion=(
                "Verify in source code: Read useRecordingPoller.ts L264-292 "
                "(RecordingCompleted branch); assert NO 'setShowModal(false)' call "
                "inside the branch body"
            ),
            rollback_symptom=(
                "If B8 fix is reverted, setShowModal(false) reappears in the "
                "RecordingCompleted branch; auto-dismiss symptom returns"
            ),
        )

    # ── B9: Recorder <select> change event capture ─────────────────────

    def _main_b9(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Record a case interacting with a framework-controlled <select> "
                "(e.g. centrifuge_pricing 'Adjustor Type'); user selects an option",
                "Framework dispatches change event with isTrusted=false",
            ),
            self._build_verify_step(
                3, "Change event captured (not dropped)",
                "stop_recording returns >= 1 step; RAW event log shows the select "
                "change event (NOT silently dropped by isTrusted guard)",
            ),
        ]
        return self._build_guard_case(
            "B9-001", "Main path", "RunPass",
            "Verify <select>+change events with isTrusted=false are captured",
            steps,
            guard_for="B9",
            guard_assertion=(
                "recording_manager.py L1073: 'if (!event.isTrusted) return;' has an "
                "exception for tag=select + event_type=change; the event flows through "
                "to RAW event processing"
            ),
            rollback_symptom=(
                "If B9 fix is rolled back, isTrusted=false always returns; "
                "stop_recording returns 0 steps; UI shows 'Recording completed but "
                "no steps captured'"
            ),
        )

    def _bound_b9(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Record interactions with non-select elements dispatching isTrusted=false "
                "events (e.g. div/span/checkbox synthetic events)",
                "These isTrusted=false events are still dropped (regression guard)",
            ),
            self._build_verify_step(
                3, "Non-select isTrusted=false events still dropped",
                "Only <select>+change is exempt; all other isTrusted=false events "
                "are dropped as before (no over-capture)",
            ),
        ]
        return self._build_guard_case(
            "B9-002", "Boundary", "RunPass",
            "Verify non-select isTrusted=false events are still dropped",
            steps,
            guard_for="B9",
            guard_assertion=(
                "Verify in source code: recording_manager.py L1073 isTrusted guard "
                "— select+change passes; all other (tag, event_type) pairs with "
                "isTrusted=false are dropped. 4 non-select elements verified by "
                "test_p_fix_controlled_select.py"
            ),
            rollback_symptom=(
                "If B9 fix is over-applied (drops the isTrusted guard entirely), "
                "synthetic events from React/Vue re-renders pollute recordings; "
                "Step 3 fails (extra captured steps) — over-rollback captures noise"
            ),
        )

    def _roll_b9(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify recording_manager.py L1073 has select+change exception",
                "Code grep finds select+change exception in isTrusted guard",
            ),
            self._build_verify_step(
                3, "Exception branch + unit test present",
                "recording_manager.js has 'select' + 'change' exception in isTrusted "
                "check; tests/adhoc/test_p_fix_controlled_select.py exists (13 tests)",
            ),
        ]
        return self._build_guard_case(
            "B9-003", "Rollback detection", "RunPass",
            "Verify the select+change exception still exists in recorder source",
            steps,
            guard_for="B9",
            guard_assertion=(
                "Read recording_manager.js L1073 region: assert an OR branch checking "
                "(event.target.tagName === 'SELECT' && event.type === 'change') "
                "exists before the 'return' on isTrusted=false"
            ),
            rollback_symptom=(
                "If B9 fix is reverted (exception removed), isTrusted=false always "
                "returns; controlled <select> recordings come back empty"
            ),
        )

    # ── B10: CrossStepAutoLink search exclusion + DOM fallback gating ──

    def _main_b10(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a case with: Step N fills 'search' field; Step N+1 verifies a table "
                "cell value",
                "VerifyIntentBuilder.InjectCrossStepValues excludes the 'search' fill "
                "from cross-step variables",
            ),
            self._build_verify_step(
                3, "'search' value NOT in expected_values",
                "C# log shows expected_values WITHOUT the search input value; "
                "Python filter_tokens does not contain the search term",
            ),
        ]
        return self._build_guard_case(
            "B10-001", "Main path", "RunPass",
            "Verify 'search' fill values are excluded from cross-step variables",
            steps,
            guard_for="B10",
            guard_assertion=(
                "Backend log for verify step: expected_values array does NOT contain "
                "the search input value (e.g. 'test' is absent when search field was "
                "filled with 'test'). C# excludes via stepVariableLabels filter."
            ),
            rollback_symptom=(
                "If B10 C# fix is rolled back, expected_values contains the search "
                "term; verify step fails with 'Filter mismatch: N of N rows do not "
                "match filter criteria'"
            ),
        )

    def _bound_b10(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Run a case where C# InjectCrossStepValues is bypassed (no expected_values "
                "injected); Python DOM fallback runs",
                "Python verify_runtime.py.tpl L2636-2682 DOM fallback is gated by "
                "'if not _cross_step_values:' — does NOT read DOM search input",
            ),
            self._build_verify_step(
                3, "DOM fallback gated (4 label variants + gating)",
                "For fill labels 'search'/'filter'/'find'/'query' AND when C# injects "
                "expected_values, Python DOM fallback is skipped; filter_tokens clean",
            ),
        ]
        return self._build_guard_case(
            "B10-002", "Boundary", "RunPass",
            "Verify 4 label exclusions + Python DOM fallback gating both hold",
            steps,
            guard_for="B10",
            guard_assertion=(
                "C# VerifyIntentBuilder.InjectCrossStepValues stepVariableLabels param "
                "excludes labels containing 'search'/'filter'/'find'/'query' (4 keywords). "
                "Python verify_runtime.py.tpl L2636-2682 DOM fallback wrapped in "
                "'if not _cross_step_values:' gate."
            ),
            rollback_symptom=(
                "If either layer is rolled back: C# rollback -> expected_values contains "
                "search term; Python rollback -> DOM fallback re-adds it even when C# "
                "excluded it. Both must hold (B10 lesson: 2-layer fix)."
            ),
        )

    def _roll_b10(self) -> Dict[str, Any]:
        steps = [
            self._build_navigate_step(1, "RunPass", "Run Pass"),
            self._build_step(
                2,
                "Verify C# stepVariableLabels param + Python DOM fallback gate",
                "Code grep finds both layers of the B10 fix",
            ),
            self._build_verify_step(
                3, "Both C# and Python layers present + 2 unit tests exist",
                "VerifyIntentBuilder.InjectCrossStepValues has stepVariableLabels param; "
                "verify_runtime.py.tpl L2636-2682 has 'if not _cross_step_values:' gate; "
                "test_p_fix_search_noise_filter.py + test_p_fix_dom_fallback_gating.py "
                "both exist",
            ),
        ]
        return self._build_guard_case(
            "B10-003", "Rollback detection", "RunPass",
            "Verify both layers of B10 fix still exist (C# + Python + 2 unit tests)",
            steps,
            guard_for="B10",
            guard_assertion=(
                "Grep 'stepVariableLabels' in VerifyIntentBuilder.cs returns >= 1 match; "
                "Grep 'if not _cross_step_values' in verify_runtime.py.tpl returns "
                ">= 1 match; BOTH test files exist:"
                "tests/adhoc/test_p_fix_search_noise_filter.py (16 tests) AND "
                "tests/adhoc/test_p_fix_dom_fallback_gating.py (11 tests)"
            ),
            rollback_symptom=(
                "If either layer is reverted: grep returns 0 for that layer; "
                "corresponding unit test file may also be deleted"
            ),
        )


# ── Module-level registry (separate from main DOMAIN_GENERATORS) ────────────
# Exposes RegressionGuardGenerator as a standalone generator. To merge into
# the main case matrix, call RegressionGuardGenerator.register() explicitly.

REGRESSION_GUARD_GENERATORS: List[type] = [RegressionGuardGenerator]


def generate_all_regression_guard_cases() -> List[Dict[str, Any]]:
    """Run RegressionGuardGenerator and return all 30 guard cases.

    Convenience function for callers that want only D9 cases without going
    through the main generate_all_cases pipeline.
    """
    return RegressionGuardGenerator().generate()
