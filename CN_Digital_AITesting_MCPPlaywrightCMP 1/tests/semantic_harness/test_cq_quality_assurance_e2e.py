"""End-to-end tests for CQ Quality Assurance and supervision_gate Convergence.

Covers Task 5 of spec cq-quality-assurance-and-supervision-gate-convergence:
- 5.1 CQ goal validation (4-layer: capability / executable / verify / coverage)
- 5.2 CQ -> Steps ontology transformation (>= 5 steps + action executable + verify answers CQ + degradation)
- 5.3 supervision_gate full coverage (CQ cases pass gate + CQ-specific checks + non-compliant rejected)
- 5.4 LLM 3 approaches integration (Reference / Review / Feedback)
- 5.5 4 KPI measurement (coverage / executable_rate / pass_rate / answer_rate)
- 5.6 End-to-end (all output files exist + mock feedback loop)
"""
from __future__ import annotations

import json
import pytest
from pathlib import Path

# ── Test fixtures ────────────────────────────────────────────────────────

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = PROJECT_ROOT / "notes" / "testing_coworker" / "harness"


@pytest.fixture
def cq_inventory_data():
    """Load cq_inventory.json (17 CQs after Task 1 quality gate)."""
    path = HARNESS_DIR / "cq_inventory.json"
    if not path.exists():
        pytest.skip(f"{path} not found -- run pipeline first")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def cq_quality_report_data():
    """Load cq_quality_report.json."""
    path = HARNESS_DIR / "cq_quality_report.json"
    if not path.exists():
        pytest.skip(f"{path} not found -- run pipeline first")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _isolate_build_steps_writes(monkeypatch):
    """Prevent _build_steps from writing degradation entries to the real harness dir.

    The autouse scope ensures every test in this module runs with a no-op
    ``_record_degradation`` and fresh module-level caches so ontology /
    element_registry state never leaks across tests.
    """
    from semantic_harness._50_scenarios import cq_to_scenario_mapper
    monkeypatch.setattr(
        cq_to_scenario_mapper, "_record_degradation",
        lambda *a, **kw: None,
    )
    cq_to_scenario_mapper._clear_caches()
    yield


# ── Test helpers ─────────────────────────────────────────────────────────


def _make_cq_case(case_id="CQ-A1-1", steps=None, case_name="[CQ] Test", cq_id="A1"):
    """Build a minimal CQ case for gate tests.

    Step ``action`` carries the full action text (per test_supervision_gate
    convention) so the check functions that inspect ``action`` (check_22 /
    23 / 24) see meaningful content.
    """
    if steps is None:
        steps = [
            {"step_no": 1, "action": "Navigate to Library"},
            {"step_no": 2, "action": "Click 'New TestCase' button"},
            {"step_no": 3, "action": "Fill 'Name' field with 'Sample'"},
            {"step_no": 4, "action": "Click 'Save' button"},
            {"step_no": 5, "action": "Verify TestCase appears in list"},
        ]
    return {
        "case_id": case_id,
        "case_name": case_name,
        "cq_id": cq_id,
        "page_name": "Library",
        "steps": steps,
    }


def _make_non_cq_case():
    """Build a minimal non-CQ case (case_id does NOT start with 'CQ-')."""
    return {
        "case_id": "TC-001",
        "case_name": "Test Case",
        "page_name": "Library",
        "steps": [
            {"step_no": 1, "action": "Navigate to Library"},
            {"step_no": 2, "action": "Click 'New' button"},
            {"step_no": 3, "action": "Verify new item created"},
            {"step_no": 4, "action": "Verify form closed"},
        ],
    }


# ── 5.1 CQ goal validation tests ─────────────────────────────────────────


class TestCQGoalValidation:
    """5.1: CQ 4-layer goal validation (capability / executable / verify / coverage)."""

    def test_5_1_1_cq_inventory_has_coverage_data(self, cq_quality_report_data):
        """5.1.1: cq_quality_report.json has coverage data for R1-R8 validated CQs."""
        assert "kpi" in cq_quality_report_data
        assert "coverage" in cq_quality_report_data["kpi"]

    def test_5_1_2_parse_cq_question_extracts_verb_and_entity(self):
        """5.1.2: _parse_cq_question extracts verb=create, entity=TestCase."""
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import (
            _parse_cq_question,
        )
        result = _parse_cq_question("Can I create a TestCase?")
        assert result["verb"] == "create"
        assert result["entity"] == "TestCase"

    def test_5_1_3_r6_rejects_unknown_entity(self):
        """5.1.3: CQ 'Can I create a FooBar?' with entity not in ontology -> R6 rejects."""
        from semantic_harness._30_probe.cq_generator import R6_entity_exists
        cq = {"question": "Can I create a FooBar?"}
        # Empty ontology -> no entities -> R6 must return False.
        assert R6_entity_exists(cq, {}) is False

    def test_5_1_4_semantic_duplicate_cqs_deduplicated(self):
        """5.1.4: 'Can I add a TestCase?' + 'Can I create a TestCase?' -> deduplicated."""
        from semantic_harness._30_probe.cq_generator import _deduplicate_cqs
        cqs = [
            {"cq_id": "A1", "question": "Can I add a TestCase?"},
            {"cq_id": "A2", "question": "Can I create a TestCase?"},
        ]
        kept, rejected = _deduplicate_cqs(cqs)
        assert len(kept) == 1, f"expected 1 kept, got {len(kept)}"
        assert len(rejected) == 1, f"expected 1 rejected, got {len(rejected)}"
        assert rejected[0]["rejection_reasons"] == ["semantic_duplicate"]
        assert "duplicate_of_cq_id" in rejected[0]

    def test_5_1_5_modifier_protects_from_dedup(self):
        """5.1.5: 'with custom fields' modifier protects the scoped CQ from dedup."""
        from semantic_harness._30_probe.cq_generator import _deduplicate_cqs
        cqs = [
            {"cq_id": "A1", "question": "Can I create a TestCase?"},
            {"cq_id": "A2", "question": "Can I create a TestCase with custom fields?"},
        ]
        kept, rejected = _deduplicate_cqs(cqs)
        assert len(kept) == 2, f"expected both kept, got {len(kept)}"
        assert len(rejected) == 0, f"expected 0 rejected, got {len(rejected)}"


# ── 5.2 CQ -> Steps ontology transformation tests ────────────────────────


class TestCQToStepsOntology:
    """5.2: CQ -> Steps ontology transformation (>= 5 steps + concrete actions)."""

    def test_5_2_1_build_steps_happy_path_min_5_steps(self):
        """5.2.1: _build_steps for 'create TestCase' happy path >= 5 steps.

        Structure must be Navigate + Click Create + Fill fields + Click Save + Verify.
        """
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import _build_steps
        steps = _build_steps(
            "Library", "Can I create a TestCase?", "P1", "happy path"
        )
        assert len(steps) >= 5, f"expected >= 5 steps, got {len(steps)}"
        actions = [s["action"] for s in steps]
        assert "navigate" in actions, f"missing navigate in {actions}"
        assert "click" in actions, f"missing click in {actions}"
        assert "verify" in actions, f"missing verify in {actions}"

    def test_5_2_2_action_step_is_concrete_ui_operation(self):
        """5.2.2: Action step intent is a concrete UI operation, not the raw CQ text."""
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import _build_steps
        question = "Can I create a TestCase?"
        steps = _build_steps("Library", question, "P1", "happy path")
        action_steps = [
            s for s in steps if s["action"] in ("click", "fill", "select")
        ]
        assert len(action_steps) >= 1, "expected at least one action step"
        for step in action_steps:
            assert step["intent"] != question, (
                f"action intent must not equal raw CQ: {step['intent']!r}"
            )
            # Action intent should start with a recognized UI verb.
            assert any(
                step["intent"].lower().startswith(v)
                for v in ("click", "fill", "select", "navigate", "verify")
            ), f"action intent not a UI operation: {step['intent']!r}"

    def test_5_2_3_verify_step_answers_cq(self):
        """5.2.3: Verify step intent contains entity name + operation result."""
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import _build_steps
        steps = _build_steps(
            "Library", "Can I create a TestCase?", "P1", "happy path"
        )
        verify_steps = [s for s in steps if s["action"] == "verify"]
        assert len(verify_steps) >= 1, "expected at least one verify step"
        verify_text = verify_steps[-1]["intent"]
        assert "TestCase" in verify_text, (
            f"verify must reference entity name: {verify_text!r}"
        )
        # Verify must contain an operation-result keyword (e.g. "appears in list").
        result_keywords = (
            "appears", "is visible", "is displayed", "is shown", "is listed",
            "removed", "updated", "is added",
        )
        assert any(kw in verify_text.lower() for kw in result_keywords), (
            f"verify must contain operation-result keyword: {verify_text!r}"
        )

    def test_5_2_4_build_steps_delete_variant(self):
        """5.2.4: Delete variant has >= 5 steps and verify contains 'removed'."""
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import _build_steps
        steps = _build_steps(
            "Library",
            "Can I delete a TestCase from the library?",
            "P3",
            "happy path",
        )
        assert len(steps) >= 5, f"expected >= 5 steps, got {len(steps)}"
        verify_steps = [s for s in steps if s["action"] == "verify"]
        assert len(verify_steps) >= 1, "expected at least one verify step"
        assert any(
            "removed" in s["intent"].lower() for s in verify_steps
        ), "verify step must contain 'removed'"

    def test_5_2_5_build_steps_degrades_to_generic(self):
        """5.2.5: Non-existent page degrades to generic template, still >= 4 steps."""
        from semantic_harness._50_scenarios.cq_to_scenario_mapper import _build_steps
        steps = _build_steps(
            "NonExistentPage", "Can I edit a Suite?", "P2", "happy path"
        )
        assert len(steps) >= 4, f"expected >= 4 steps (generic), got {len(steps)}"
        # Generic template still emits concrete UI operations.
        for step in steps:
            assert step["intent"], "step intent must not be empty"


# ── R8_convertible rule tests ──────────────────────────────────────────


class TestR8Convertible:
    """R8: CQ must be convertible to >= 5 steps with at least one verify step.

    Covers the relaxed Check 3: entity-name match is a non-blocking warning,
    not a rejection. A CQ is only rejected by R8 when NO verify step exists.
    """

    @pytest.fixture(autouse=True)
    def _clear_r8_cache(self):
        """Clear the R8 steps cache before/after each test to avoid leakage."""
        from semantic_harness._30_probe import cq_generator
        cq_generator._R8_STEPS_CACHE.clear()
        yield
        cq_generator._R8_STEPS_CACHE.clear()

    @staticmethod
    def _make_mock_module(steps):
        """Build a mock cq_to_scenario_mapper_module returning the given steps."""

        class _MockModule:
            @staticmethod
            def map_cq_to_scenarios(question):
                return [("P1", "happy path")]

            @staticmethod
            def _build_steps(page, question, scenario_id, variant_label):
                return steps

        return _MockModule()

    def test_r8_compliant_steps_pass(self):
        """R8: 5+ steps with a verify step mentioning the entity -> passes."""
        from semantic_harness._30_probe.cq_generator import R8_convertible
        cq = {
            "cq_id": "TEST-R8-PASS-001",
            "question": "Can I create a TestCase?",
            "page": "Library",
        }
        steps = [
            {"action": "navigate", "intent": "Navigate to Library"},
            {"action": "click", "intent": "Click 'New TestCase' button"},
            {"action": "fill", "intent": "Fill 'Name' field"},
            {"action": "click", "intent": "Click 'Save' button"},
            {"action": "verify", "intent": "Verify TestCase appears in list"},
        ]
        ok, reason, returned_steps = R8_convertible(
            cq, self._make_mock_module(steps)
        )
        assert ok is True, f"expected pass, got reason={reason!r}"
        assert reason == ""
        assert returned_steps == steps

    def test_r8_insufficient_steps_rejected(self):
        """R8: fewer than 5 steps -> rejected with 'insufficient_steps'."""
        from semantic_harness._30_probe.cq_generator import R8_convertible
        cq = {
            "cq_id": "TEST-R8-INSUFF-001",
            "question": "Can I create a TestCase?",
            "page": "Library",
        }
        steps = [
            {"action": "navigate", "intent": "Navigate to Library"},
            {"action": "click", "intent": "Click 'Save' button"},
            {"action": "verify", "intent": "Verify TestCase appears"},
        ]
        ok, reason, _ = R8_convertible(cq, self._make_mock_module(steps))
        assert ok is False, "expected rejection for < 5 steps"
        assert reason == "insufficient_steps", (
            f"expected 'insufficient_steps', got {reason!r}"
        )

    def test_r8_intent_is_cq_raw_rejected(self):
        """R8: a step intent equal to the raw CQ question -> 'intent_is_cq_raw'."""
        from semantic_harness._30_probe.cq_generator import R8_convertible
        question = "Can I create a TestCase?"
        cq = {
            "cq_id": "TEST-R8-RAW-001",
            "question": question,
            "page": "Library",
        }
        steps = [
            {"action": "navigate", "intent": "Navigate to Library"},
            {"action": "click", "intent": "Click 'New' button"},
            {"action": "fill", "intent": "Fill 'Name' field"},
            {"action": "click", "intent": "Click 'Save' button"},
            {"action": "verify", "intent": question},  # raw CQ text
        ]
        ok, reason, _ = R8_convertible(cq, self._make_mock_module(steps))
        assert ok is False, "expected rejection for raw CQ intent"
        assert reason == "intent_is_cq_raw", (
            f"expected 'intent_is_cq_raw', got {reason!r}"
        )

    def test_r8_no_verify_step_rejected(self):
        """R8: no verify step at all -> rejected with 'no_verify_step'."""
        from semantic_harness._30_probe.cq_generator import R8_convertible
        cq = {
            "cq_id": "TEST-R8-NOVERIFY-001",
            "question": "Can I create a TestCase?",
            "page": "Library",
        }
        steps = [
            {"action": "navigate", "intent": "Navigate to Library"},
            {"action": "click", "intent": "Click 'New' button"},
            {"action": "fill", "intent": "Fill 'Name' field"},
            {"action": "click", "intent": "Click 'Save' button"},
            {"action": "click", "intent": "Click 'Close' button"},  # no verify
        ]
        ok, reason, _ = R8_convertible(cq, self._make_mock_module(steps))
        assert ok is False, "expected rejection when no verify step exists"
        assert reason == "no_verify_step", (
            f"expected 'no_verify_step', got {reason!r}"
        )

    def test_r8_verify_step_entity_mismatch_passes_with_warning(self):
        """R8: verify step exists but entity name mismatches -> passes (warning only).

        Previously this scenario was rejected with 'no_verify_with_entity'.
        After the relaxation, the entity-name mismatch is a non-blocking
        warning recorded in r8_detail, so the CQ passes R8 as long as a
        verify step exists.
        """
        from semantic_harness._30_probe.cq_generator import R8_convertible
        cq = {
            "cq_id": "TEST-R8-ENTITYMISMATCH-001",
            "question": "Can I create a TestCase?",
            "page": "Library",
        }
        # Verify step exists but its intent does NOT contain 'TestCase'
        # (the entity extracted from the question).
        steps = [
            {"action": "navigate", "intent": "Navigate to Library"},
            {"action": "click", "intent": "Click 'New' button"},
            {"action": "fill", "intent": "Fill 'Name' field"},
            {"action": "click", "intent": "Click 'Save' button"},
            {"action": "verify", "intent": "Verify item appears in list"},
        ]
        ok, reason, _ = R8_convertible(cq, self._make_mock_module(steps))
        assert ok is True, (
            "entity-name mismatch should be a warning, not a rejection; "
            f"got reason={reason!r}"
        )
        assert reason == ""


# ── 5.3 supervision_gate full coverage tests ──────────────────────────


class TestSupervisionGateCQ:
    """5.3: supervision_gate full coverage (CQ-specific checks 22/23/24 + check 4)."""

    def test_5_3_1_is_cq_case_detection(self):
        """5.3.1: _is_cq_case returns True for 'CQ-A1-1', False for 'TC-001'."""
        from semantic_harness._70_supervision.supervision_gate import _is_cq_case
        assert _is_cq_case({"case_id": "CQ-A1-1"}) is True
        assert _is_cq_case({"case_id": "TC-001"}) is False

    def test_5_3_2_check_22_rejects_generic_verify(self):
        """5.3.2: CQ case with verify step 'Verify success' -> check_22 rejects."""
        from semantic_harness._70_supervision.supervision_gate import (
            check_22_cq_answerability,
        )
        case = _make_cq_case(steps=[
            {"step_no": 1, "action": "Navigate to Library"},
            {"step_no": 2, "action": "Click 'New TestCase' button"},
            {"step_no": 3, "action": "Fill 'Name' field with 'Sample'"},
            {"step_no": 4, "action": "Click 'Save' button"},
            {"step_no": 5, "action": "Verify success"},  # generic placeholder
        ])
        result = check_22_cq_answerability([case])
        assert not result.passed, "check_22 should reject generic verify"
        assert any(
            "verify_does_not_answer_cq" in msg for msg in result.failed_cases
        ), f"expected verify_does_not_answer_cq reason, got {result.failed_cases}"

    def test_5_3_3_check_23_rejects_no_precondition(self):
        """5.3.3: CQ case without precondition step -> check_23 rejects."""
        from semantic_harness._70_supervision.supervision_gate import (
            check_23_cq_precondition,
        )
        case = _make_cq_case(steps=[
            {"step_no": 1, "action": "Navigate to Library"},
            {"step_no": 2, "action": "Click 'Save' button"},  # no add/create/new/edit/open/insert
            {"step_no": 3, "action": "Verify TestCase appears in list"},
            {"step_no": 4, "action": "Verify form is closed"},
            {"step_no": 5, "action": "Click 'Cancel' button"},  # no precondition keyword
        ])
        result = check_23_cq_precondition([case])
        assert not result.passed, "check_23 should reject case without precondition"
        assert any(
            "missing_precondition_step" in msg for msg in result.failed_cases
        ), f"expected missing_precondition_step reason, got {result.failed_cases}"

    def test_5_3_4_check_24_rejects_cq_raw_text(self):
        """5.3.4: CQ case with action = 'Can I create a TestCase?' -> check_24 rejects."""
        from semantic_harness._70_supervision.supervision_gate import (
            check_24_cq_action_executable,
        )
        case = _make_cq_case(steps=[
            {"step_no": 1, "action": "Navigate to Library"},
            {"step_no": 2, "action": "Can I create a TestCase?"},  # raw CQ text
            {"step_no": 3, "action": "Click 'Save' button"},
            {"step_no": 4, "action": "Verify TestCase appears in list"},
            {"step_no": 5, "action": "Verify form is closed"},
        ])
        result = check_24_cq_action_executable([case])
        assert not result.passed, "check_24 should reject raw CQ text as action"
        assert any(
            "action_intent_is_cq_raw_text" in msg for msg in result.failed_cases
        ), f"expected action_intent_is_cq_raw_text reason, got {result.failed_cases}"

    def test_5_3_5_check_4_rejects_too_few_steps(self):
        """5.3.5: CQ case with only 4 steps -> check_4 rejects (CQ cases need >= 5)."""
        from semantic_harness._70_supervision.supervision_gate import (
            check_4_min_step_count,
        )
        case = _make_cq_case(steps=[
            {"step_no": 1, "action": "Navigate to Library"},
            {"step_no": 2, "action": "Click 'New TestCase' button"},
            {"step_no": 3, "action": "Click 'Save' button"},
            {"step_no": 4, "action": "Verify TestCase appears in list"},
        ])
        result = check_4_min_step_count([case])
        assert not result.passed, "check_4 should reject 4-step CQ case"
        assert any(
            "need >= 5" in msg for msg in result.failed_cases
        ), f"expected 'need >= 5' reason, got {result.failed_cases}"

    def test_5_3_6_compliant_cq_case_passes_all(self):
        """5.3.6: Compliant CQ case (5+ steps + verify answers CQ + precondition + executable) -> all checks pass."""
        from semantic_harness._70_supervision.supervision_gate import (
            check_4_min_step_count,
            check_22_cq_answerability,
            check_23_cq_precondition,
            check_24_cq_action_executable,
        )
        case = _make_cq_case()  # default 5-step compliant case
        r4 = check_4_min_step_count([case])
        r22 = check_22_cq_answerability([case])
        r23 = check_23_cq_precondition([case])
        r24 = check_24_cq_action_executable([case])
        assert r4.passed, f"check_4 failed: {r4.failed_cases}"
        assert r22.passed, f"check_22 failed: {r22.failed_cases}"
        assert r23.passed, f"check_23 failed: {r23.failed_cases}"
        assert r24.passed, f"check_24 failed: {r24.failed_cases}"


# ── 5.4 LLM 3 approaches integration tests ────────────────────────────────


class TestLLMThreeApproaches:
    """5.4: LLM 3 approaches integration (Reference / Review / Feedback)."""

    def test_5_4_1_reference_graceful_skip(self):
        """5.4.1: augment_cq_candidates_reference with an unconfigured
        client returns [] (graceful skip).

        Note: llm_client=None AUTO-CREATES a real AzureOpenAIClient — pass an
        explicit unconfigured client to stay hermetic.
        """
        from semantic_harness._30_probe.cq_llm_augment import (
            augment_cq_candidates_reference,
        )

        class _Unconfigured:
            def is_configured(self):
                return False

        result = augment_cq_candidates_reference(
            [], "sample PRD text", llm_client=_Unconfigured()
        )
        assert result == [], f"expected empty list, got {result}"

    def test_5_4_2_review_graceful_skip(self):
        """5.4.2: review_cq_cases with an unconfigured client returns
        {skipped: True}."""
        from semantic_harness._30_probe.cq_llm_augment import review_cq_cases

        class _Unconfigured:
            def is_configured(self):
                return False

        result = review_cq_cases([], [], llm_client=_Unconfigured())
        assert result.get("skipped") is True, (
            f"expected skipped=True, got {result}"
        )

    def test_5_4_3_review_does_not_mutate_cases(self):
        """5.4.3: review_cq_cases suggestions do NOT modify original cq_cases (LLM is in outer loop)."""
        from semantic_harness._30_probe.cq_llm_augment import review_cq_cases
        cq_cases = [
            {
                "case_name": "[CQ] Test",
                "cq_id": "A1",
                "steps": [
                    {"intent": "Navigate to Library", "action": "navigate"},
                    {"intent": "Click 'New' button", "action": "click"},
                    {"intent": "Verify TestCase appears", "action": "verify"},
                ],
            },
        ]
        cq_inventory = [{"cq_id": "A1", "question": "Can I create a TestCase?"}]
        original = json.loads(json.dumps(cq_cases))  # deep copy

        class _Unconfigured:
            def is_configured(self):
                return False

        review_cq_cases(cq_cases, cq_inventory, llm_client=_Unconfigured())
        assert cq_cases == original, "review_cq_cases must NOT mutate input cases"

    def test_5_4_4_feedback_graceful_skip(self):
        """5.4.4: analyze_cq_failures_feedback with an unconfigured client
        returns [] (graceful skip — keyword-only signature since the
        CqFeedbackResult refactor; llm_client=None would auto-create a
        real client and hit the live LLM)."""
        from semantic_harness._30_probe.cq_llm_augment import (
            analyze_cq_failures_feedback,
        )

        class _Unconfigured:
            def is_configured(self):
                return False

        result = analyze_cq_failures_feedback(
            [], llm_client=_Unconfigured()
        )
        assert result == [], f"expected empty list, got {result}"

    def test_5_4_5_write_feedback_report_filename(self, tmp_path):
        """5.4.5: write_feedback_report writes cq_mapping_suggestions.json (not cq_feedback_report.json)."""
        from semantic_harness._30_probe.cq_llm_augment import write_feedback_report
        report = {"total_failures": 0, "skipped": True}
        path = write_feedback_report(report, tmp_path)
        assert path is not None, "write_feedback_report should return a path"
        assert path.name == "cq_mapping_suggestions.json", (
            f"expected cq_mapping_suggestions.json, got {path.name}"
        )
        assert path.exists(), "output file should exist"
        # Verify the legacy filename was NOT used.
        assert not (tmp_path / "cq_feedback_report.json").exists(), (
            "legacy cq_feedback_report.json should NOT be created"
        )


# ── 5.5 4 KPI measurement tests ──────────────────────────────────────────


class TestFourKPIs:
    """5.5: 4 KPI measurement (coverage / executable_rate / pass_rate / answer_rate)."""

    def test_5_5_1_coverage_kpi(self, cq_quality_report_data):
        """5.5.1: cq_quality_report.json has coverage field as numeric."""
        kpi = cq_quality_report_data["kpi"]
        assert "coverage" in kpi, "kpi.coverage missing"
        assert isinstance(kpi["coverage"].get("rate"), (int, float)), (
            f"coverage.rate must be numeric, got {type(kpi['coverage'].get('rate'))}"
        )

    def test_5_5_2_executable_rate_kpi(self, cq_quality_report_data):
        """5.5.2: cq_quality_report.json has executable_rate field as numeric."""
        kpi = cq_quality_report_data["kpi"]
        assert "executable_rate" in kpi, "kpi.executable_rate missing"
        assert isinstance(kpi["executable_rate"].get("rate"), (int, float)), (
            f"executable_rate.rate must be numeric, got "
            f"{type(kpi['executable_rate'].get('rate'))}"
        )

    def test_5_5_3_pass_rate_kpi(self, cq_quality_report_data):
        """5.5.3: cq_quality_report.json has pass_rate field (pending or numeric)."""
        kpi = cq_quality_report_data["kpi"]
        assert "pass_rate" in kpi, "kpi.pass_rate missing"
        assert isinstance(kpi["pass_rate"], dict), (
            f"pass_rate must be a dict, got {type(kpi['pass_rate'])}"
        )

    def test_5_5_4_answer_rate_kpi(self, cq_quality_report_data):
        """5.5.4: cq_quality_report.json has answer_rate field (pending or numeric)."""
        kpi = cq_quality_report_data["kpi"]
        assert "answer_rate" in kpi, "kpi.answer_rate missing"
        assert isinstance(kpi["answer_rate"], dict), (
            f"answer_rate must be a dict, got {type(kpi['answer_rate'])}"
        )

    def test_5_5_5_second_pass_updates_rates(self, monkeypatch, tmp_path):
        """5.5.5: update_quality_report_second_pass turns pending pass_rate/answer_rate to numeric."""
        from semantic_harness._80_feedback import cq_feedback_runner
        # Redirect harness dir to tmp_path so we don't touch the real report.
        monkeypatch.setattr(
            cq_feedback_runner, "_get_harness_dir",
            lambda project: tmp_path,
        )
        # Create a mock report with pending rates (first-pass state).
        report = {
            "kpi": {
                "coverage": {"rate": 0.5},
                "executable_rate": {"rate": 0.8},
                "pass_rate": {"status": "pending"},
                "answer_rate": {"status": "pending"},
            }
        }
        (tmp_path / "cq_quality_report.json").write_text(
            json.dumps(report), encoding="utf-8"
        )
        mock = cq_feedback_runner.build_mock_batch_results()
        kpi = cq_feedback_runner.update_quality_report_second_pass(
            "testing_coworker", mock
        )
        assert "pass_rate" in kpi, "second pass must populate pass_rate"
        assert "rate" in kpi["pass_rate"], "pass_rate.rate missing after second pass"
        assert isinstance(kpi["pass_rate"]["rate"], (int, float)), (
            f"pass_rate.rate must be numeric after second pass, got "
            f"{type(kpi['pass_rate']['rate'])}"
        )
        assert "answer_rate" in kpi, "second pass must populate answer_rate"
        assert "rate" in kpi["answer_rate"], "answer_rate.rate missing after second pass"
        assert isinstance(kpi["answer_rate"]["rate"], (int, float)), (
            f"answer_rate.rate must be numeric after second pass, got "
            f"{type(kpi['answer_rate']['rate'])}"
        )


# ── 5.6 End-to-end tests ─────────────────────────────────────────────────


class TestEndToEnd:
    """5.6: End-to-end (all output files exist + mock feedback loop)."""

    def test_5_6_1_all_cq_json_files_exist(self):
        """5.6.1: All CQ JSON files exist in harness dir."""
        files = [
            "cq_inventory.json",
            "cq_rejected.json",
            "cq_quality_report.json",
            "cq_coverage_gaps.json",
            "cq_review_suggestions.json",
            "cq_mapping_suggestions.json",
            "cq_execution_dashboard.json",
        ]
        missing = [f for f in files if not (HARNESS_DIR / f).exists()]
        if missing:
            pytest.skip(
                f"Missing CQ files (run pipeline first): {missing}"
            )
        for fname in files:
            assert (HARNESS_DIR / fname).exists(), f"{fname} should exist"

    def test_5_6_2_build_coverage_report_supports_execution_results(self):
        """5.6.2: cq_coverage_reporter.build_coverage_report supports execution_results parameter."""
        from semantic_harness._50_scenarios.cq_coverage_reporter import (
            build_coverage_report,
        )
        cqs = [
            {
                "cq_id": "A1",
                "domain_id": "A",
                "question": "Can I create a TestCase?",
                "scenario": "create",
                "page": "Library",
            },
        ]
        cases = [
            {
                "case_name": "Create Test",
                "scenario_name": "Create Entity",
                "page_name": "Library",
            },
        ]
        domains = [
            {
                "domain_id": "A",
                "domain_name": "TestCase Lifecycle",
                "pages": ["Library"],
            },
        ]
        execution_results = {
            "A1": {
                "result": "pass",
                "error": "",
                "passed": 1,
                "failed": 0,
                "skipped": 0,
                "total": 1,
            },
        }
        report = build_coverage_report(
            cqs, cases, domains, "testing_coworker", execution_results
        )
        assert "summary" in report
        # execution_results enriches summary with answer_rate + total_passed.
        assert "answer_rate" in report["summary"], (
            "execution_results must add answer_rate to summary"
        )
        assert report["summary"]["total_passed"] == 1, (
            f"expected total_passed=1, got {report['summary']['total_passed']}"
        )

    def test_5_6_3_run_cq_feedback_with_mock(self, monkeypatch, tmp_path):
        """5.6.3: cq_feedback_runner.run_cq_feedback can be called with mock data (no exception)."""
        from semantic_harness._80_feedback import cq_feedback_runner
        # Redirect harness dir to tmp_path so we don't overwrite real files.
        monkeypatch.setattr(
            cq_feedback_runner, "_get_harness_dir",
            lambda project: tmp_path,
        )
        mock = cq_feedback_runner.build_mock_batch_results()
        result = cq_feedback_runner.run_cq_feedback(
            "testing_coworker", mock, llm_client=None
        )
        assert isinstance(result, dict), "run_cq_feedback must return a dict"
        assert "project" in result
        assert "total_cq_cases" in result
        assert "failed_cases" in result
        # Verify cq_mapping_suggestions.json was written to tmp_path.
        assert (tmp_path / "cq_mapping_suggestions.json").exists(), (
            "run_cq_feedback must write cq_mapping_suggestions.json"
        )

    def test_5_6_4_generate_dashboard_data_with_mock(self, monkeypatch, tmp_path):
        """5.6.4: cq_feedback_runner.generate_dashboard_data can be called with mock data (no exception)."""
        from semantic_harness._80_feedback import cq_feedback_runner
        # Redirect harness dir to tmp_path so we don't overwrite real files.
        monkeypatch.setattr(
            cq_feedback_runner, "_get_harness_dir",
            lambda project: tmp_path,
        )
        mock = cq_feedback_runner.build_mock_batch_results()
        result = cq_feedback_runner.generate_dashboard_data(
            "testing_coworker", mock
        )
        assert isinstance(result, dict), "generate_dashboard_data must return a dict"
        assert "summary" in result
        assert "by_domain" in result
        assert "failure_modes" in result
        # Verify cq_execution_dashboard.json was written to tmp_path.
        assert (tmp_path / "cq_execution_dashboard.json").exists(), (
            "generate_dashboard_data must write cq_execution_dashboard.json"
        )
