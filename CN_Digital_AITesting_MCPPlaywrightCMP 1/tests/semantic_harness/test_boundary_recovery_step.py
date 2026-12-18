"""Min-step unification (2026-09-12): non-Modal boundary cases must carry a
4th recovery fill step.

Before this change ``generate_project_boundary_cases`` emitted 3-step
nav/fill/verify triples for fields NOT inside a Modal/Drawer, while the
supervision gate (checks 2/4) and case_quality_gate enforce a >=4 step
floor. The three definitions of the minimum-step rule disagreed. The
generator now appends a recovery fill step ("Fill '<label>' with a valid
value") to non-Modal boundary cases; Modal-cascade cases keep their 5-step
shape (nav → open → fill → verify → cancel).

The generator depends on evidence files (element_registry.json), so these
tests monkeypatch the module-level evidence helpers with a single
controlled page/field, following the pattern of
``test_boundary_params.TestFormOpenInjection``.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

import semantic_harness._60_generator.case_matrix_generators as cmg
from semantic_harness._00_config import nav_menu_config
from semantic_harness._70_supervision.supervision_gate import (
    check_2_core_steps,
    check_4_min_step_count,
)

PROJECT = "fixture_project"
PAGE = "FixturePage"
URL = "https://fixture.example.com/fixture"

# Controlled field: a plain (non-Modal) required text field with validation
# evidence so it survives the evidence gate via the REAL _get_verify_text.
FIELD_META: Dict[str, Any] = {
    "label": "Name",
    "field_type": "text",
    "element_type": "form_field",
    "validators": [{"rule": "required", "message": "Name is required"}],
    "error_messages": ["Name is required"],
    "container_anchor": "",
    "container": "",
    "preconditions": {},
}

NO_MODAL_CASCADE: Dict[str, Any] = {
    "needs_form_open": False,
    "form_open_button": "",
    "requires_row_selected": False,
    "requires_data_loaded": False,
    "container_anchor": "",
    "precondition_signals": [],
}

MODAL_CASCADE: Dict[str, Any] = {
    **NO_MODAL_CASCADE,
    "needs_form_open": True,
    "form_open_button": "New",
    "container_anchor": "new fixture modal",
    "precondition_signals": ["container_anchor"],
}


def _patch_generator(monkeypatch: pytest.MonkeyPatch, cascade: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Run generate_project_boundary_cases against controlled evidence."""
    monkeypatch.setattr(
        cmg, "_load_page_form_field_labels", lambda: {PAGE: [dict(FIELD_META)]},
    )
    monkeypatch.setattr(
        cmg,
        "_get_field_meta",
        lambda field, page_name: (
            dict(FIELD_META)
            if page_name == PAGE and field.lower() in FIELD_META["label"].lower()
            else None
        ),
    )
    monkeypatch.setattr(
        cmg, "_resolve_cascade_preconditions", lambda page_name, field_meta: dict(cascade),
    )
    monkeypatch.setattr(cmg, "_get_page_url", lambda page_name: URL)
    # Keep nav deterministic (URL path) and avoid mutating global menu state.
    monkeypatch.setattr(nav_menu_config, "configure_for_project", lambda project: {})
    monkeypatch.setattr(nav_menu_config, "get_menu_label", lambda page_name: "")
    cases = cmg.generate_project_boundary_cases(PROJECT)
    return [c for c in cases if c.get("page_name") == PAGE]


class TestNonModalBoundaryRecoveryStep:
    """Non-Modal boundary cases: exactly 4 steps, 4th is the recovery fill."""

    def test_all_non_modal_cases_have_exactly_4_steps(self, monkeypatch):
        cases = _patch_generator(monkeypatch, NO_MODAL_CASCADE)
        assert cases, (
            "expected boundary cases for the controlled FixturePage/Name field"
        )
        for case in cases:
            steps = case["steps"]
            assert len(steps) == 4, (
                f"{case['case_id']}: expected 4 steps, got {len(steps)} "
                f"({[s.get('action') for s in steps]})"
            )
            assert [s["step_no"] for s in steps] == [1, 2, 3, 4], (
                f"{case['case_id']}: step_no must be sequential 1..4"
            )

    def test_fourth_step_is_recovery_fill(self, monkeypatch):
        cases = _patch_generator(monkeypatch, NO_MODAL_CASCADE)
        assert cases
        for case in cases:
            recovery = case["steps"][3]
            assert recovery["action"] == "Fill 'Name' with a valid value"
            assert recovery["intent"] == "form_submit"
            assert recovery["target"] == "Name"
            assert recovery["expectation"] == (
                "the 'Name' input field accepts a valid value"
            )

    def test_first_three_steps_keep_nav_fill_verify_shape(self, monkeypatch):
        cases = _patch_generator(monkeypatch, NO_MODAL_CASCADE)
        assert cases
        for case in cases:
            steps = case["steps"]
            assert steps[0]["action"] == f"Access page url {URL}"
            assert "boundary value" in steps[1]["action"]
            assert steps[1]["target"] == "Name"
            assert steps[1]["intent"] == "form_submit"
            assert steps[2]["action"].startswith("Verify ")

    def test_generated_cases_pass_supervision_min_step_checks(self, monkeypatch):
        """Integration: the unified >=4 floor accepts the generated cases."""
        cases = _patch_generator(monkeypatch, NO_MODAL_CASCADE)
        assert cases
        result = check_2_core_steps(cases)
        assert result.passed, f"check_2 failed: {result.failed_cases[:5]}"
        result = check_4_min_step_count(cases)
        assert result.passed, f"check_4 failed: {result.failed_cases[:5]}"


class TestModalCascadeUnchanged:
    """Modal-cascade boundary cases keep the 5-step shape (no recovery step)."""

    def test_modal_cases_have_exactly_5_steps(self, monkeypatch):
        cases = _patch_generator(monkeypatch, MODAL_CASCADE)
        assert cases, "expected Modal-cascade boundary cases"
        for case in cases:
            steps = case["steps"]
            assert len(steps) == 5, (
                f"{case['case_id']}: expected 5 steps, got {len(steps)} "
                f"({[s.get('action') for s in steps]})"
            )
            assert [s["step_no"] for s in steps] == [1, 2, 3, 4, 5]

    def test_modal_steps_keep_open_fill_verify_cancel_shape(self, monkeypatch):
        cases = _patch_generator(monkeypatch, MODAL_CASCADE)
        assert cases
        for case in cases:
            actions = [s["action"] for s in case["steps"]]
            assert any("button to open form" in a for a in actions)
            assert any("boundary value" in a for a in actions)
            assert any(a.startswith("Verify ") for a in actions)
            assert actions[-1] == "Click 'Cancel' button to close form"
            assert not any("with a valid value" in a for a in actions), (
                f"{case['case_id']}: Modal case must NOT carry a recovery step"
            )
