"""Unit tests for CoverageCheck case dry_run_audit skip logic.

Spec: llm-fallback-classifier-rule-resync (Task 6 — dry_run_audit integration)

Background:
    scenario_coverage_generator.synthesize_coverage_cases produces cases
    that deliberately use action verbs NOT in the page's static
    intent_hints (drag / retry / free-text verify / unknown target type
    / etc.). Without the ``is_coverage_check=True`` marker on the case
    and ``llm_fallback_eligible=True`` in step.intent_hint, dry_run_audit
    Check 1 (verb_matches_intent) BLOCKS the pipeline:

        [Stage 6] validation — dry_run_audit FAILED (BLOCKING):
          88/93 cases passed (0.2s)
          Failed cases (showing first 5):
            - [CoverageCheck] complex_verify for testing_coworker: 1/1 steps failed
                Step 1: 1_verb_matches_intent: No verify_* intent on page...
            - [CoverageCheck] template_not_implemented for testing_coworker: ...
            - [CoverageCheck] unknown_target_type for testing_coworker: ...
            - [CoverageCheck] multi_target for testing_coworker: ...
            - [CoverageCheck] error_recovery for testing_coworker: ...

    The fix (case_semantic_auditor.audit_case):
      - When ``case.is_coverage_check=True``, Check 1 + Check 2 failures
        are downgraded to warnings (non-blocking), mirroring the existing
        element-level case (P30-P47) downgrade logic.

    The fix (scenario_coverage_generator.synthesize_coverage_cases):
      - Injects ``is_coverage_check=True`` on the case dict.
      - Injects ``llm_fallback_eligible=True`` into each step's
        intent_hint (so C# IntentHintLoader reads it from
        TestStepComplete JSON and routes to LLM fallback at runtime).

This test file covers:
  A. Generator contract: synthesized cases carry the markers.
  B. Auditor behavior: CoverageCheck cases pass audit (warnings, no fails).
  C. Regression: non-CoverageCheck cases with the same action still fail
     Check 1 (the downgrade is NOT applied to normal cases).
  D. Regression: element-level cases (P30-P47) still downgrade (existing
     behavior unchanged).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

# Ensure repo root on sys.path so semantic_harness imports resolve when
# running from tests/adhoc/.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from semantic_harness._65_dryrun.scenario_coverage_generator import (  # noqa: E402
    SCENARIO_TEMPLATES,
    synthesize_coverage_cases,
)
from semantic_harness._99_audit.case_semantic_auditor import (  # noqa: E402
    CaseAudit,
    audit_case,
)


# ── Test fixtures ──────────────────────────────────────────────────────────

# The 6 scenarios that scenario_coverage_generator can synthesize (iframe
# is skipped when has_iframe=False — covered separately). These map 1:1
# to SCENARIO_TEMPLATES entries.
SYNTHESIZABLE_SCENARIOS: List[str] = [
    "complex_verify",
    "template_not_implemented",
    "unknown_target_type",
    "multi_target",
    "error_recovery",
    # conditional_branch and runtime_variable_dependency are also in
    # SCENARIO_TEMPLATES — include them so we cover all 7 synthesizable
    # templates (iframe_context is conditional on has_iframe).
    "conditional_branch",
    "runtime_variable_dependency",
]


def _make_coverage_check_case(scenario: str, project: str = "test_proj") -> Dict[str, Any]:
    """Build a CoverageCheck case for the given scenario via the generator."""
    synthesized = synthesize_coverage_cases(
        project=project,
        missing_scenarios=[scenario],
        snapshot={"has_iframe": False},
    )
    assert len(synthesized) == 1, (
        f"Expected 1 synthesized case for {scenario}, got {len(synthesized)}"
    )
    return synthesized[0]


def _make_plain_case(scenario: str) -> Dict[str, Any]:
    """Build a NON-CoverageCheck case with the same action/intent_hint.

    Used for regression tests — this case does NOT have
    ``is_coverage_check=True`` so Check 1 + Check 2 failures should NOT
    be downgraded (the case should fail audit, proving the downgrade is
    scoped to CoverageCheck cases only).
    """
    template = SCENARIO_TEMPLATES[scenario]
    return {
        "case_name": f"[PlainCase] {scenario}",
        "page_name": "SomePage",
        "steps": [
            {
                "step_no": 1,
                "action": template["action"],
                "intent_hint": dict(template["intent_hint"]),  # no llm_fallback_eligible
            },
        ],
        # NO is_coverage_check field — this is a normal case.
    }


# ── A. Generator contract: markers are present on synthesized cases ──────

class TestGeneratorInjectsMarkers:
    """Verify synthesize_coverage_cases injects the required markers."""

    @pytest.mark.parametrize("scenario", SYNTHESIZABLE_SCENARIOS)
    def test_case_has_is_coverage_check_true(self, scenario: str):
        """Case dict must carry is_coverage_check=True."""
        case = _make_coverage_check_case(scenario)
        assert case.get("is_coverage_check") is True, (
            f"Case for {scenario} missing is_coverage_check=True marker. "
            f"Got case keys: {list(case.keys())}"
        )

    @pytest.mark.parametrize("scenario", SYNTHESIZABLE_SCENARIOS)
    def test_step_intent_hint_has_llm_fallback_eligible_true(self, scenario: str):
        """Each step's intent_hint must carry llm_fallback_eligible=True.

        This is read by the C# IntentHintLoader from TestStepComplete
        JSON to route the step to LLM fallback (not IntentDirect) at
        execution time. Without this marker, the step would be routed
        to IntentDirect which has no builder for drag/iframe/etc.
        """
        case = _make_coverage_check_case(scenario)
        steps = case.get("steps", [])
        assert len(steps) >= 1
        for step in steps:
            intent_hint = step.get("intent_hint", {})
            assert intent_hint.get("llm_fallback_eligible") is True, (
                f"Step {step.get('step_no')} intent_hint missing "
                f"llm_fallback_eligible=True. intent_hint={intent_hint}"
            )

    @pytest.mark.parametrize("scenario", SYNTHESIZABLE_SCENARIOS)
    def test_template_intent_hint_not_mutated(self, scenario: str):
        """SCENARIO_TEMPLATES must NOT be mutated by the injection.

        The injection happens on a copy (dict(template["intent_hint"])),
        so the original template stays a pure intent definition without
        the marker. This keeps templates reusable and the marker applied
        consistently at synthesis time.
        """
        # Synthesize twice — second call should still produce the marker.
        _ = synthesize_coverage_cases(
            project="proj",
            missing_scenarios=[scenario],
            snapshot={"has_iframe": False},
        )
        case2 = _make_coverage_check_case(scenario)
        assert case2["steps"][0]["intent_hint"].get("llm_fallback_eligible") is True
        # Original template should NOT have the marker.
        original = SCENARIO_TEMPLATES[scenario]["intent_hint"]
        assert "llm_fallback_eligible" not in original, (
            f"SCENARIO_TEMPLATES[{scenario}].intent_hint was mutated — "
            f"llm_fallback_eligible should only be injected at synthesis "
            f"time, not stored in the template."
        )

    def test_iframe_skipped_when_no_iframe_in_snapshot(self):
        """iframe_context must be skipped when has_iframe=False."""
        synthesized = synthesize_coverage_cases(
            project="proj",
            missing_scenarios=["iframe_context"],
            snapshot={"has_iframe": False},
        )
        assert len(synthesized) == 0, (
            "iframe_context should be skipped when has_iframe=False"
        )

    def test_iframe_synthesized_when_has_iframe_true(self):
        """iframe_context must be synthesized when has_iframe=True."""
        synthesized = synthesize_coverage_cases(
            project="proj",
            missing_scenarios=["iframe_context"],
            snapshot={"has_iframe": True},
        )
        assert len(synthesized) == 1
        assert synthesized[0]["scenario_type"] == "iframe_context"
        assert synthesized[0]["is_coverage_check"] is True


# ── B. Auditor behavior: CoverageCheck cases pass audit ──────────────────

class TestCoverageCheckCaseAuditPasses:
    """Verify audit_case passes CoverageCheck cases (downgrade Check 1+2)."""

    @pytest.mark.parametrize("scenario", SYNTHESIZABLE_SCENARIOS)
    def test_coverage_check_case_passes_audit(self, scenario: str):
        """CoverageCheck case must pass audit even when verb/label not in
        static intent_hints.

        Before the fix, this case would BLOCK the pipeline:
            [Stage 6] validation — dry_run_audit FAILED (BLOCKING):
              5/93 cases failed semantic audit
        After the fix, Check 1 + Check 2 failures are downgraded to
        warnings (non-blocking), so the case passes.
        """
        case = _make_coverage_check_case(scenario)
        # Empty intent_hints and route_inventory — simulates a project
        # where the action verb/target/label are NOT in static layer.
        audit = audit_case(
            case=case,
            intent_hints={},  # no page intents at all
            route_inventory=[],
        )
        assert isinstance(audit, CaseAudit)
        assert audit.passed is True, (
            f"CoverageCheck case for {scenario} should pass audit "
            f"(Check 1+2 failures downgraded to warnings). "
            f"Failures: {[s.failures for s in audit.step_audits]}"
        )

    @pytest.mark.parametrize("scenario", SYNTHESIZABLE_SCENARIOS)
    def test_check1_failure_downgraded_to_warning(self, scenario: str):
        """When Check 1 fails for a CoverageCheck case, the failure must
        appear in step.warnings (not step.failures) and the check must
        be marked as passed (True)."""
        case = _make_coverage_check_case(scenario)
        audit = audit_case(case=case, intent_hints={}, route_inventory=[])
        assert len(audit.step_audits) >= 1
        step = audit.step_audits[0]

        # The check must be marked as passed (downgraded).
        assert step.checks.get("1_verb_matches_intent") is True, (
            f"Check 1 should be downgraded to pass=True for CoverageCheck "
            f"{scenario}. checks={step.checks}"
        )
        # If Check 1 originally failed, the message must be in warnings
        # (not failures). We check that there are no Check 1 failures.
        check1_failures = [
            f for f in step.failures
            if "verb_matches_intent" in f or "verify_" in f or "extract action verb" in f
        ]
        assert len(check1_failures) == 0, (
            f"Check 1 failures should be downgraded to warnings, not in "
            f"failures list. failures={step.failures}"
        )

    @pytest.mark.parametrize("scenario", SYNTHESIZABLE_SCENARIOS)
    def test_check2_failure_downgraded_to_warning(self, scenario: str):
        """When Check 2 (label_matches_intent) fails for a CoverageCheck
        case, the failure must be downgraded to a warning (non-blocking)."""
        case = _make_coverage_check_case(scenario)
        audit = audit_case(case=case, intent_hints={}, route_inventory=[])
        step = audit.step_audits[0]

        # Check 2 must be marked as passed (downgraded) — CoverageCheck
        # labels are synthetic and intentionally not in intent_hints.
        assert step.checks.get("2_label_matches_intent") is True, (
            f"Check 2 should be downgraded to pass=True for CoverageCheck "
            f"{scenario}. checks={step.checks}"
        )
        check2_failures = [
            f for f in step.failures if "label_matches_intent" in f
        ]
        assert len(check2_failures) == 0, (
            f"Check 2 failures should be downgraded to warnings. "
            f"failures={step.failures}"
        )

    def test_all_7_scenarios_pass_together(self):
        """All 7 synthesizable scenarios must pass audit simultaneously.

        This mirrors the real pipeline run: case_generator produces 88
        cases, scenario_coverage_check synthesizes 5-7 CoverageCheck
        cases (iframe depends on snapshot), then dry_run_audit runs on
        all 93 cases. Before the fix, 5/93 failed (BLOCKING). After the
        fix, all 93 should pass.
        """
        all_cases = [
            _make_coverage_check_case(scenario)
            for scenario in SYNTHESIZABLE_SCENARIOS
        ]
        # All cases should pass audit.
        for case in all_cases:
            audit = audit_case(case=case, intent_hints={}, route_inventory=[])
            assert audit.passed, (
                f"Case {case.get('case_name')} should pass audit. "
                f"Failures: {[s.failures for s in audit.step_audits]}"
            )


# ── C. Regression: non-CoverageCheck cases still fail Check 1 ─────────────

class TestPlainCaseRegression:
    """Verify the downgrade is scoped to CoverageCheck cases only.

    A plain case (no is_coverage_check marker) with the same action as
    a CoverageCheck case should STILL fail Check 1 (verb_matches_intent)
    when the verb is not in static intent_hints. This proves the
    downgrade is not applied indiscriminately.
    """

    @pytest.mark.parametrize("scenario", SYNTHESIZABLE_SCENARIOS)
    def test_plain_case_fails_check1(self, scenario: str):
        """Plain case (no marker) with mismatched verb should fail Check 1.

        This is the regression guard: if someone removes the
        ``_is_coverage_check`` guard from the downgrade logic, this test
        will fail (because Check 1 would be downgraded for all cases).
        """
        case = _make_plain_case(scenario)
        audit = audit_case(case=case, intent_hints={}, route_inventory=[])
        step = audit.step_audits[0]

        # The case should NOT pass — Check 1 failure not downgraded.
        # NOTE: We only assert that the case does not pass solely because
        # of Check 1 being downgraded. Other checks (3, 4, etc.) may also
        # fail, but the key assertion is that Check 1 is NOT marked as
        # passed via the COVERAGE_CHECK WARNING path.
        # If Check 1 originally failed, it should remain failed (not True).
        # However, Check 1 may genuinely pass for some scenarios (e.g.,
        # conditional_branch uses "Click" verb which might match). So we
        # only assert the negative: there should be NO COVERAGE_CHECK
        # WARNING in the warnings (proving the downgrade didn't fire).
        coverage_warnings = [
            w for w in step.warnings if "COVERAGE_CHECK WARNING" in w
        ]
        assert len(coverage_warnings) == 0, (
            f"Plain case (no is_coverage_check marker) should NOT get "
            f"COVERAGE_CHECK WARNING downgrade. warnings={step.warnings}"
        )

    def test_plain_case_with_click_verb_still_audited_normally(self):
        """A plain case with a normal click verb should be audited
        normally — Check 1 outcome depends on whether the verb is in
        intent_hints (no special treatment)."""
        case = {
            "case_name": "[PlainCase] normal click",
            "page_name": "SomePage",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Click 'Save' button",
                    "intent_hint": {
                        "action": "click",
                        "target": {"type": "button", "label": "Save"},
                    },
                },
            ],
            # NO is_coverage_check marker.
        }
        # With matching intent_hints, Check 1 should pass normally.
        intent_hints = {
            "SomePage": [
                {"action": "click", "target": {"type": "button", "label": "Save"}},
            ],
        }
        audit = audit_case(case=case, intent_hints=intent_hints, route_inventory=[])
        # Click verb should match — no COVERAGE_CHECK WARNING should appear.
        step = audit.step_audits[0]
        coverage_warnings = [
            w for w in step.warnings if "COVERAGE_CHECK WARNING" in w
        ]
        assert len(coverage_warnings) == 0


# ── D. Regression: element-level (P30-P47) downgrade unchanged ───────────

class TestElementLevelRegression:
    """Verify the existing element-level (P30-P47) Check 1 downgrade
    still works after adding the CoverageCheck downgrade logic.

    The CoverageCheck downgrade was added next to the element-level
    downgrade in audit_case. This test ensures the element-level path
    is not broken.
    """

    def test_element_level_case_check1_downgraded(self):
        """Element-level case (scenario_id=P30xxx) with mismatched verb
        should have Check 1 downgraded to warning (existing behavior)."""
        case = {
            "case_name": "[ElementCase] P30 fill",
            "page_name": "SomePage",
            "scenario_id": "P30-001",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Fill 'test' into the 'Filter' search box",
                    "intent_hint": {
                        "action": "fill",
                        "target": {"type": "search_input", "label": "Filter"},
                    },
                },
            ],
            # NO is_coverage_check — this is element-level, not CoverageCheck.
        }
        # Empty intent_hints — verb won't match.
        audit = audit_case(case=case, intent_hints={}, route_inventory=[])
        step = audit.step_audits[0]

        # Check 1 should be downgraded to pass=True via ELEMENT-LEVEL WARNING.
        assert step.checks.get("1_verb_matches_intent") is True, (
            f"Element-level case Check 1 should be downgraded to pass=True. "
            f"checks={step.checks}"
        )
        # Should have ELEMENT-LEVEL WARNING (not COVERAGE_CHECK WARNING).
        element_warnings = [
            w for w in step.warnings if "ELEMENT-LEVEL WARNING" in w
        ]
        # Note: warnings may or may not contain the message depending on
        # how the audit reports downgraded checks. The key assertion is
        # that Check 1 is marked as passed (downgraded).
        assert step.checks.get("1_verb_matches_intent") is True


# ── E. End-to-end: synthesized cases flow through audit like pipeline ─────

class TestEndToEndPipelineFlow:
    """Simulate the pipeline flow: synthesize → audit all together.

    This mirrors the real pipeline: scenario_coverage_check synthesizes
    CoverageCheck cases, appends them to generated_cases_v2.json, then
    dry_run_audit runs on the combined list. Before the fix, 5/93
    failed (BLOCKING). After the fix, all should pass.
    """

    def test_synthesize_then_audit_all_pass(self):
        """Synthesize all 7 CoverageCheck cases, then audit each —
        all must pass (simulating the pipeline flow)."""
        # Step 1: synthesize (as pipeline would).
        synthesized = synthesize_coverage_cases(
            project="testing_coworker",
            missing_scenarios=SYNTHESIZABLE_SCENARIOS,
            snapshot={"has_iframe": False},
        )
        # All 7 synthesizable scenarios should produce cases
        # (iframe_context is NOT in SYNTHESIZABLE_SCENARIOS).
        assert len(synthesized) == len(SYNTHESIZABLE_SCENARIOS)

        # Step 2: audit each (as dry_run_audit would).
        failed_cases = []
        for case in synthesized:
            audit = audit_case(
                case=case,
                intent_hints={},  # no static intents — worst case
                route_inventory=[],
            )
            if not audit.passed:
                failed_cases.append((case["case_name"], audit.to_dict()))

        assert len(failed_cases) == 0, (
            f"All {len(synthesized)} CoverageCheck cases should pass audit. "
            f"Failed: {[(n, d.get('steps')) for n, d in failed_cases]}"
        )

    def test_report_reflects_synthesized_count(self):
        """Verify the synthesized cases carry the marker that allows
        downstream code (run_pipeline._run_scenario_coverage_check) to
        inject them into the coverage report.

        This is a contract test: the generator must produce cases that
        the auditor can recognize as CoverageCheck cases via the
        ``is_coverage_check=True`` flag.
        """
        synthesized = synthesize_coverage_cases(
            project="proj",
            missing_scenarios=["complex_verify", "error_recovery"],
            snapshot={"has_iframe": False},
        )
        assert len(synthesized) == 2
        # Both cases must be recognizable as CoverageCheck.
        for case in synthesized:
            assert case.get("is_coverage_check") is True
            # The auditor should be able to detect the marker and apply
            # the downgrade — verified by audit_case passing.
            audit = audit_case(case=case, intent_hints={}, route_inventory=[])
            assert audit.passed
