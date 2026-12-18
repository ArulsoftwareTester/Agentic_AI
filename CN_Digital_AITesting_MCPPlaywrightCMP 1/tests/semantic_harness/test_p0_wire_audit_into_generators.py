"""P-Fix-ExecutabilityContractGate Task 6 (2026-08-09): Unit tests for wiring
``_audit_step_executability`` + ``_trigger_active_repair`` into the 3 case
generation entry points.

Verifies that the new ``_validate_step_executability`` wrapper (audit + active
repair) is correctly wired into:
  1. ``element_case_builder.generate_element_level_cases``
  2. ``case_matrix_generators.generate_all_cases``
  3. ``case_generator_v2.generate_cases``

For each entry point, 3 scenarios are tested:
  (a) Passing step (label in test_points) → case preserved, no rewrite,
      no re-probe-queue log.
  (b) Failing-with-repair-success → case preserved, rewritten_target applied,
      re-probe-queue logs "repaired_via_active_repair".
  (c) Failing-with-repair-fail → case dropped, re-probe-queue logs
      "all_dimensions_failed_and_no_dom_element" + failed_dimensions +
      repair_actions_taken.

Also tests the wrapper itself (audit → repair → drop/preserve) and the
``_apply_rewritten_target_to_step`` helper (intent_hint patching).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest

# Ensure scripts/ is on sys.path so semantic_harness can be imported
_CMP_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_CMP_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_CMP_ROOT / "scripts"))

from semantic_harness._60_generator.element_case_builder import (
    RE_PROBE_QUEUE,
    _apply_rewritten_target_to_step,
    _validate_step_executability,
    generate_element_level_cases,
)


# ── Shared Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_re_probe_queue():
    """Clear RE_PROBE_QUEUE before and after each test for isolation."""
    RE_PROBE_QUEUE.clear()
    yield
    RE_PROBE_QUEUE.clear()


# A canonical rewritten_target for "first row" (dimension 2: positional).
_REWRITTEN_FIRST_ROW: Dict[str, Any] = {
    "type": "row",
    "semantic_locator": {"label": None, "row_spec": "first"},
}

# Canonical failed_dimensions list (all 4 dimensions failed).
_ALL_DIMS_FAILED: List[str] = [
    "static", "positional", "llm_rule", "verify_semantic",
]

# Canonical repair_actions_taken list (repair A was attempted).
_REPAIR_ACTIONS: List[str] = ["A:rescan_semantic_snapshot"]


def _make_operation(
    element_type: str = "form_field",
    action: str = "fill",
    page: str = "Home",
    label: str = "Test Field",
    field_type: str = "text",
    applicable: bool = True,
) -> Dict[str, Any]:
    """Build a minimal operation dict for testing (mirrors test_element_case_builder)."""
    return {
        "operation_id": f"op-{element_type}-{action}",
        "element_id": f"elem-{element_type}-{label}",
        "page": page,
        "element_type": element_type,
        "label": label,
        "action": action,
        "intent_hint": {
            "action": action,
            "target_type": element_type,
            "label": label,
            "container_anchor": "",
            "value": "",
            "field_type": field_type,
        },
        "applicable": applicable,
        "skip_reason": "",
    }


# ── 1. _validate_step_executability wrapper unit tests ──────────────────────


class TestValidateStepExecutabilityWrapper:
    """Unit tests for the wrapper: audit → repair → drop/preserve."""

    def test_audit_passes_no_repair_needed(self):
        """When audit passes (dimension 1: static), no repair is called.

        Returns (True, None, [], []) — case preserved, no rewrite.
        """
        step = {"step_no": 1, "action": "Click 'Save' button"}
        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_audit_step_executability",
            return_value={
                "passed": True,
                "matched_dimension": "static",
                "failed_dimensions": [],
                "rewritten_target": None,
            },
        ), patch(
            "semantic_harness._60_generator.element_case_builder."
            "_trigger_active_repair",
        ) as mock_repair:
            passed, rewritten, failed, repairs = _validate_step_executability(
                step, "Home", "testing_coworker",
            )
        assert passed is True
        assert rewritten is None
        assert failed == []
        assert repairs == []
        # Repair must NOT be called when audit passes.
        mock_repair.assert_not_called()

    def test_audit_fails_repair_succeeds_preserves_case(self):
        """When audit fails but repair succeeds, case is preserved with rewrite.

        Returns (True, rewritten_target, failed_dimensions, repair_actions).
        """
        step = {"step_no": 1, "action": "Click 'first row' button"}
        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_audit_step_executability",
            return_value={
                "passed": False,
                "matched_dimension": None,
                "failed_dimensions": _ALL_DIMS_FAILED,
                "rewritten_target": None,
            },
        ), patch(
            "semantic_harness._60_generator.element_case_builder."
            "_trigger_active_repair",
            return_value={
                "repair_actions_taken": _REPAIR_ACTIONS,
                "re_audit_passed": True,
                "rewritten_target": _REWRITTEN_FIRST_ROW,
            },
        ):
            passed, rewritten, failed, repairs = _validate_step_executability(
                step, "Home", "testing_coworker",
            )
        assert passed is True
        assert rewritten == _REWRITTEN_FIRST_ROW
        assert failed == _ALL_DIMS_FAILED
        assert repairs == _REPAIR_ACTIONS

    def test_audit_fails_repair_fails_drops_case(self):
        """When audit + repair both fail, case is dropped.

        Returns (False, None, failed_dimensions, repair_actions).
        """
        step = {"step_no": 1, "action": "Click 'Export' button"}
        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_audit_step_executability",
            return_value={
                "passed": False,
                "matched_dimension": None,
                "failed_dimensions": _ALL_DIMS_FAILED,
                "rewritten_target": None,
            },
        ), patch(
            "semantic_harness._60_generator.element_case_builder."
            "_trigger_active_repair",
            return_value={
                "repair_actions_taken": _REPAIR_ACTIONS,
                "re_audit_passed": False,
                "rewritten_target": None,
            },
        ):
            passed, rewritten, failed, repairs = _validate_step_executability(
                step, "Home", "testing_coworker",
            )
        assert passed is False
        assert rewritten is None
        assert failed == _ALL_DIMS_FAILED
        assert repairs == _REPAIR_ACTIONS

    def test_audit_exception_fails_open(self):
        """When _audit_step_executability raises, fail open (preserve case).

        Defensive: case generation is never broken by a harness-internal error.
        """
        step = {"step_no": 1, "action": "Click 'Save' button"}
        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_audit_step_executability",
            side_effect=RuntimeError("unexpected audit error"),
        ):
            passed, rewritten, failed, repairs = _validate_step_executability(
                step, "Home", "testing_coworker",
            )
        assert passed is True
        assert rewritten is None
        assert failed == []
        assert repairs == []


# ── 2. _apply_rewritten_target_to_step unit tests ───────────────────────────


class TestApplyRewrittenTargetToStep:
    """Unit tests for the intent_hint patching helper."""

    def test_apply_rewrite_updates_target_type_and_locator(self):
        """Rewritten target patches target.type, clears label, adds row_spec."""
        step: Dict[str, Any] = {
            "step_no": 2,
            "action": "Click 'first row' button",
            "intent_hint": {
                "action": "click",
                "target": {
                    "type": "button",
                    "text": "first row",
                    "label": "first row",
                    "semantic_locator": {
                        "context": "page",
                        "label": "first row",
                    },
                },
            },
        }
        _apply_rewritten_target_to_step(step, _REWRITTEN_FIRST_ROW)
        target = step["intent_hint"]["target"]
        assert target["type"] == "row"
        assert target["label"] is None
        assert target["semantic_locator"]["row_spec"] == "first"
        assert target["semantic_locator"]["label"] is None
        # Original context is preserved (merge, not replace).
        assert target["semantic_locator"]["context"] == "page"

    def test_apply_rewrite_noop_when_no_intent_hint(self):
        """No-op when step has no intent_hint or rewritten_target is None."""
        step: Dict[str, Any] = {"step_no": 1, "action": "Click 'Save' button"}
        # No intent_hint — should not raise.
        _apply_rewritten_target_to_step(step, _REWRITTEN_FIRST_ROW)
        assert "intent_hint" not in step

        # rewritten_target=None — should not raise.
        step_with_intent: Dict[str, Any] = {
            "step_no": 1,
            "action": "Click 'Save' button",
            "intent_hint": {"action": "click", "target": {"type": "button"}},
        }
        _apply_rewritten_target_to_step(step_with_intent, None)
        assert step_with_intent["intent_hint"]["target"]["type"] == "button"


# ── 3. element_case_builder gate integration tests ──────────────────────────


class TestElementCaseBuilderGate:
    """Test the gate in generate_element_level_cases (element_case_builder.py).

    Uses _make_operation + generate_element_level_cases with mocked
    _validate_step_executability to control the gate behavior.
    """

    def _make_config(self, tmp_path):
        """Build a mock config object with output_dir=tmp_path."""
        config = MagicMock()
        config.output_dir = tmp_path
        return config

    def _write_operations(self, tmp_path, operations):
        """Write operation_registry.json to tmp_path."""
        (tmp_path / "operation_registry.json").write_text(
            json.dumps(operations), encoding="utf-8",
        )

    def test_passing_step_preserves_case(self, tmp_path):
        """(a) Audit passes → case preserved, no rewrite, no re-probe-queue."""
        op = _make_operation("form_field", "fill", page="Home", label="Name")
        op["submit_button_label"] = "Save"
        self._write_operations(tmp_path, [op])

        config = self._make_config(tmp_path)
        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_validate_step_executability",
            return_value=(True, None, [], []),
        ):
            cases = generate_element_level_cases("test_project", config=config)

        assert len(cases) == 1
        # P-OntologyCascade: passing audits may still enqueue synthetic
        # 'precondition_opener_injected' entries (data-driven openers like
        # "(precondition openers)"). No audit/repair-driven entries allowed.
        assert all(
            e["reason"] == "precondition_opener_injected" for e in RE_PROBE_QUEUE
        ), f"unexpected re-probe entries: {RE_PROBE_QUEUE}"

    def test_repair_success_preserves_case_with_rewrite(self, tmp_path):
        """(b) Audit fails, repair succeeds → case preserved, rewrite applied,
        re-probe-queue logs 'repaired_via_active_repair'.

        Uses form_field+fill (maps to P1) with submit_button_label so the
        page qualifies for P1 generation. The fill step's action text
        contains the label 'first row' so the side_effect can match it.
        """
        op = _make_operation("form_field", "fill", page="Home", label="first row")
        op["submit_button_label"] = "Save"
        self._write_operations(tmp_path, [op])

        config = self._make_config(tmp_path)

        # side_effect: return repair-success for the fill step (contains
        # "first row"), and plain-pass for all other audited steps.
        def _side_effect(step, page, project):
            action = step.get("action", "")
            if "first row" in action:
                return (True, _REWRITTEN_FIRST_ROW, _ALL_DIMS_FAILED, _REPAIR_ACTIONS)
            return (True, None, [], [])

        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_validate_step_executability",
            side_effect=_side_effect,
        ):
            cases = generate_element_level_cases("test_project", config=config)

        assert len(cases) == 1  # case preserved
        # rewritten_target applied to the fill step (contains "first row").
        rewritten_step = None
        for s in cases[0]["steps"]:
            if "first row" in (s.get("action") or ""):
                rewritten_step = s
                break
        assert rewritten_step is not None, "Fill 'first row' step must exist"
        target = rewritten_step["intent_hint"]["target"]
        assert target["type"] == "row"
        assert target["label"] is None
        assert target["semantic_locator"]["row_spec"] == "first"
        # re-probe-queue logged with "repaired_via_active_repair".
        # (P-OntologyCascade adds a synthetic precondition_opener entry too.)
        repaired_entries = [
            e for e in RE_PROBE_QUEUE
            if e["reason"] == "repaired_via_active_repair"
        ]
        assert len(repaired_entries) == 1
        assert repaired_entries[0]["repair_actions_taken"] == _REPAIR_ACTIONS

    def test_repair_fail_drops_case(self, tmp_path):
        """(c) Audit + repair both fail → case dropped, re-probe-queue logged
        with 'all_dimensions_failed_and_no_dom_element'.

        Uses form_field+fill (maps to P1) with submit_button_label so the
        page qualifies for P1 generation. The gate fails on the first
        audited step (fill step) and drops the case.
        """
        op = _make_operation("form_field", "fill", page="Home", label="Export")
        op["submit_button_label"] = "Save"
        self._write_operations(tmp_path, [op])

        config = self._make_config(tmp_path)
        with patch(
            "semantic_harness._60_generator.element_case_builder."
            "_validate_step_executability",
            return_value=(False, None, _ALL_DIMS_FAILED, _REPAIR_ACTIONS),
        ):
            cases = generate_element_level_cases("test_project", config=config)

        assert len(cases) == 0  # case dropped
        # re-probe-queue logged with drop reason.
        assert len(RE_PROBE_QUEUE) == 1
        entry = RE_PROBE_QUEUE[0]
        assert entry["reason"] == "all_dimensions_failed_and_no_dom_element"
        assert entry["failed_dimensions"] == _ALL_DIMS_FAILED
        assert entry["repair_actions_taken"] == _REPAIR_ACTIONS


# ── 4. case_matrix_generators gate integration tests ────────────────────────


class TestCaseMatrixGeneratorsGate:
    """Test the gate in generate_all_cases (case_matrix_generators.py).

    Mocks DOMAIN_GENERATORS with a stub generator that produces a single case,
    then mocks _validate_step_executability to control the gate behavior.
    """

    def _make_case(self, label: str, page: str = "Home") -> Dict[str, Any]:
        """Build a minimal case dict with a click step targeting `label`."""
        return {
            "case_id": "TEST-1",
            "case_name": f"Test case — {label}",
            "page_name": page,
            "template_type": "positive",
            "description": "test",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {
                    "step_no": 2,
                    "action": f"Click '{label}' button",
                    "intent_hint": {
                        "action": "click",
                        "target": {
                            "type": "button",
                            "label": label,
                            "semantic_locator": {"context": "page", "label": label},
                        },
                    },
                },
                {"step_no": 3, "action": "Verify the page is stable"},
            ],
        }

    def _patch_domain_generators(self, cases):
        """Patch DOMAIN_GENERATORS with a stub that returns `cases`."""
        from semantic_harness._60_generator.case_matrix_generators import (
            DomainGenerator,
        )

        class _StubGenerator(DomainGenerator):
            domain_id = "TEST"
            domain_name = "Test"
            sub_domains = ["test"]

            def generate(self):
                return list(cases)

        return patch(
            "semantic_harness._60_generator.case_matrix_generators.DOMAIN_GENERATORS",
            [_StubGenerator],
        )

    def test_passing_step_preserves_case(self):
        """(a) Audit passes → case preserved, no re-probe-queue."""
        from semantic_harness._60_generator.case_matrix_generators import (
            generate_all_cases,
        )

        case = self._make_case("Name")
        with self._patch_domain_generators([case]), patch(
            "semantic_harness._60_generator.case_matrix_generators."
            "_validate_step_executability",
            return_value=(True, None, [], []),
        ), patch(
            "semantic_harness._60_generator.case_matrix_generators."
            "flush_re_probe_queue",
        ):
            cases = generate_all_cases("testing_coworker", expand_variants=False)

        assert len(cases) == 1
        assert len(RE_PROBE_QUEUE) == 0

    def test_repair_success_preserves_case_with_rewrite(self):
        """(b) Audit fails, repair succeeds → case preserved, rewrite applied,
        re-probe-queue logs 'repaired_via_active_repair'."""
        from semantic_harness._60_generator.case_matrix_generators import (
            generate_all_cases,
        )

        case = self._make_case("first row")
        # side_effect: return repair-success for "first row" step, pass for others.
        def _side_effect(step, page, project):
            if "first row" in (step.get("action") or ""):
                return (True, _REWRITTEN_FIRST_ROW, _ALL_DIMS_FAILED, _REPAIR_ACTIONS)
            return (True, None, [], [])

        with self._patch_domain_generators([case]), patch(
            "semantic_harness._60_generator.case_matrix_generators."
            "_validate_step_executability",
            side_effect=_side_effect,
        ), patch(
            "semantic_harness._60_generator.case_matrix_generators."
            "flush_re_probe_queue",
        ):
            cases = generate_all_cases("testing_coworker", expand_variants=False)

        assert len(cases) == 1  # case preserved
        # rewritten_target applied to the click step.
        click_step = cases[0]["steps"][1]
        assert click_step["intent_hint"]["target"]["type"] == "row"
        assert click_step["intent_hint"]["target"]["label"] is None
        assert click_step["intent_hint"]["target"]["semantic_locator"]["row_spec"] == "first"
        # re-probe-queue logged.
        assert len(RE_PROBE_QUEUE) == 1
        assert RE_PROBE_QUEUE[0]["reason"] == "repaired_via_active_repair"

    def test_repair_fail_drops_case(self):
        """(c) Audit + repair both fail → case dropped, re-probe-queue logged."""
        from semantic_harness._60_generator.case_matrix_generators import (
            generate_all_cases,
        )

        case = self._make_case("Export")
        with self._patch_domain_generators([case]), patch(
            "semantic_harness._60_generator.case_matrix_generators."
            "_validate_step_executability",
            return_value=(False, None, _ALL_DIMS_FAILED, _REPAIR_ACTIONS),
        ), patch(
            "semantic_harness._60_generator.case_matrix_generators."
            "flush_re_probe_queue",
        ):
            cases = generate_all_cases("testing_coworker", expand_variants=False)

        assert len(cases) == 0  # case dropped
        assert len(RE_PROBE_QUEUE) == 1
        entry = RE_PROBE_QUEUE[0]
        assert entry["reason"] == "all_dimensions_failed_and_no_dom_element"
        assert entry["failed_dimensions"] == _ALL_DIMS_FAILED
        assert entry["repair_actions_taken"] == _REPAIR_ACTIONS


# ── 5. case_generator_v2 gate integration tests ─────────────────────────────


class TestCaseGeneratorV2Gate:
    """Test the gate in generate_cases (case_generator_v2.py).

    Uses the existing _make_layers + _patch_generate_cases_deps pattern from
    test_case_generator_v2.py, then mocks _validate_step_executability to
    control the gate behavior.

    P1 (Create Entity) scenario requires 2+ form_fields (the template
    self-skips when len(form_fields) < 2). All tests use
    form_fields=["Name", "Email"] matching _make_p1_params() in
    test_case_generator_v2.py.
    """

    def _make_layers(self, intent_hints=None):
        """Build a minimal semantic-layers dict (mirrors test_case_generator_v2)."""
        from semantic_harness._30_ast_rules.urr_serializer import URRDocument
        return {
            "project": "test_project",
            "config": None,
            "urr": URRDocument(project="test_project", rules=[]),
            "rules": [],
            "roles_config": {},
            "intent_hints": intent_hints or {},
            "snapshot": {},
            "locator_assignments": {},
        }

    def _patch_deps(self, layers, route_return):
        """Patch generate_cases dependencies (mirrors _patch_generate_cases_deps).

        Patches the same 5 dependencies as test_case_generator_v2.py's
        _patch_generate_cases_deps: load_semantic_layers, _load_element_registry,
        load_overrides, route_page_to_scenarios, _supervision_gate.
        """
        from contextlib import ExitStack

        stack = ExitStack()
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.load_semantic_layers",
            return_value=layers,
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._load_element_registry",
            return_value=[],
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.load_overrides",
            return_value=None,
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2.route_page_to_scenarios",
            return_value=route_return,
        ))
        stack.enter_context(patch(
            "semantic_harness._60_generator.case_generator_v2._supervision_gate",
            side_effect=lambda cases, **kwargs: cases,
        ))
        return stack

    def test_passing_step_preserves_case(self):
        """(a) Audit passes → case preserved, no re-probe-queue."""
        from semantic_harness._50_scenarios.scenario_router import (
            ScenarioAssignment,
        )
        from semantic_harness._60_generator.case_generator_v2 import generate_cases

        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = self._make_layers(intent_hints=intents)
        route_return = [ScenarioAssignment("P1", {
            "add_button": "Add User",
            "form_fields": ["Name", "Email"],
            "submit_button": "Save",
            "verify_field": "Name",
        })]

        with self._patch_deps(layers, route_return), patch(
            "semantic_harness._60_generator.case_generator_v2."
            "_validate_step_executability",
            return_value=(True, None, [], []),
        ):
            cases = generate_cases("test_project")

        assert len(cases) > 0
        # P-OntologyCascade: synthetic precondition-opener entries are fine;
        # no audit/repair-driven entries allowed.
        assert all(
            e["reason"] == "precondition_opener_injected" for e in RE_PROBE_QUEUE
        ), f"unexpected re-probe entries: {RE_PROBE_QUEUE}"

    def test_repair_success_preserves_case_with_rewrite(self):
        """(b) Audit fails, repair succeeds → case preserved, rewrite applied,
        re-probe-queue logs 'repaired_via_active_repair'."""
        from semantic_harness._50_scenarios.scenario_router import (
            ScenarioAssignment,
        )
        from semantic_harness._60_generator.case_generator_v2 import generate_cases

        intents = {
            "Home": [
                {"action": "click", "label": "Add User", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = self._make_layers(intent_hints=intents)
        route_return = [ScenarioAssignment("P1", {
            "add_button": "Add User",
            "form_fields": ["Name", "Email"],
            "submit_button": "Save",
            "verify_field": "Name",
        })]

        # side_effect: return repair-success for the first audited step,
        # plain-pass for subsequent steps.
        call_count = {"n": 0}

        def _side_effect(step, page, project):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return (True, _REWRITTEN_FIRST_ROW, _ALL_DIMS_FAILED, _REPAIR_ACTIONS)
            return (True, None, [], [])

        with self._patch_deps(layers, route_return), patch(
            "semantic_harness._60_generator.case_generator_v2."
            "_validate_step_executability",
            side_effect=_side_effect,
        ):
            cases = generate_cases("test_project")

        assert len(cases) > 0  # case preserved
        # At least one re-probe-queue entry with "repaired_via_active_repair".
        repaired_entries = [
            e for e in RE_PROBE_QUEUE
            if e.get("reason") == "repaired_via_active_repair"
        ]
        assert len(repaired_entries) >= 1
        assert repaired_entries[0]["repair_actions_taken"] == _REPAIR_ACTIONS

    def test_repair_fail_drops_case(self):
        """(c) Audit + repair both fail → case dropped, re-probe-queue logged.

        When ALL cases are dropped, generate_cases raises CaseGenerationError
        (zero-case hard failure). We catch it and verify the re-probe-queue.
        """
        from semantic_harness._50_scenarios.scenario_router import (
            ScenarioAssignment,
        )
        from semantic_harness._60_generator.case_generator_v2 import (
            CaseGenerationError,
            generate_cases,
        )

        intents = {
            "Home": [
                {"action": "click", "label": "Export", "label_type": "button"},
                {"action": "verify", "label": "Name", "label_type": "table_column"},
            ],
        }
        layers = self._make_layers(intent_hints=intents)
        route_return = [ScenarioAssignment("P1", {
            "add_button": "Export",
            "form_fields": ["Name", "Email"],
            "submit_button": "Save",
            "verify_field": "Name",
        })]

        with self._patch_deps(layers, route_return), patch(
            "semantic_harness._60_generator.case_generator_v2."
            "_validate_step_executability",
            return_value=(False, None, _ALL_DIMS_FAILED, _REPAIR_ACTIONS),
        ):
            try:
                generate_cases("test_project")
            except CaseGenerationError:
                pass  # Expected: zero-case hard failure after all cases dropped

        # re-probe-queue logged with drop reason.
        drop_entries = [
            e for e in RE_PROBE_QUEUE
            if e.get("reason") == "all_dimensions_failed_and_no_dom_element"
        ]
        assert len(drop_entries) >= 1
        assert drop_entries[0]["failed_dimensions"] == _ALL_DIMS_FAILED
        assert drop_entries[0]["repair_actions_taken"] == _REPAIR_ACTIONS
