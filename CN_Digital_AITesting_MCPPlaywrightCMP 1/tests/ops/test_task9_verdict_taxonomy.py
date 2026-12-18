"""Task 1 (P1 verdict taxonomy) unit tests for the ops-side batch validator.

Covers the ``is_functional_pass`` verdict→functional-pass mapping, the
``apply_vacuous_guard`` row mutation (Task 2 anti-vacuous rejudge), and the
delete-flow anti-vacuous guard layers (TSC text guard + mangled-TSC fallback
+ runtime observed-absence fallback) in ``scripts/ops/task9_batch_validate.py``.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_OPS = _REPO_ROOT / "scripts" / "ops"
if str(_OPS) not in sys.path:
    sys.path.insert(0, str(_OPS))

import task9_batch_validate as t9  # noqa: E402

# Canonical step forms shared with the generation-side guard (step_builder).
_PRECONDITION = "Verify the table shows at least 1 row containing '{token}'"
_NEG_VERIFY = "Verify no row containing '{token}' appears in the table"
_MANGLED_NEG = "verify '{token}' row"  # task9d mangled-TSC form
_DELETE_STEP = "Click the Delete button for row '{token}'"


def _steps(*actions: str) -> list:
    return [
        {"step_no": i + 1, "action": a}
        for i, a in enumerate(actions)
    ]


# ── is_functional_pass: P1 verdict taxonomy mapping ─────────────────────────


@pytest.mark.parametrize(
    "verdict,expected",
    [
        # The ONLY genuine functional pass.
        ("ok_pass", True),
        # Wall conclusions — RBAC evidence, NOT functional passes.
        ("wall_held", False),
        ("wall_neutral", False),
        ("wall_denied_ok", False),
        ("WALL_BROKEN", False),
        ("wall_pass_with_denial_review", False),
        ("wall_fail_other_review", False),
        ("wall_artifact_review", False),
        # Environment + vacuous conclusions.
        ("environment_blocked", False),
        ("vacuous", False),
        # Failures / suspicious / not_run.
        ("fail_403_denial", False),
        ("fail_other", False),
        ("suspicious_pass_with_denial", False),
        ("not_run", False),
    ],
)
def test_is_functional_pass_taxonomy(verdict: str, expected: bool):
    assert t9.is_functional_pass(verdict) is expected


def test_is_functional_pass_missing_values():
    assert t9.is_functional_pass(None) is False
    assert t9.is_functional_pass("") is False


# ── apply_vacuous_guard: pass-family flip only, idempotent ──────────────────


def test_apply_vacuous_guard_flips_ok_pass_row():
    row = {
        "verdict": "ok_pass",
        "is_functional_pass": True,
        "note": "",
        "verdict_source": "original_judge",
    }
    changed = t9.apply_vacuous_guard(row, "step 4: no precondition")
    assert changed is True
    assert row["verdict"] == t9.VACUOUS_VERDICT
    assert row["pre_vacuous_verdict"] == "ok_pass"
    assert row["is_functional_pass"] is False
    assert row["verdict_source"] == "rejudge_vacuous_guard_v2"
    assert t9.VACUOUS_NOTE in row["note"]


def test_apply_vacuous_guard_does_not_invent_verdict_source():
    row = {"verdict": "ok_pass", "note": ""}
    t9.apply_vacuous_guard(row, "step 4: no precondition")
    assert row["verdict"] == t9.VACUOUS_VERDICT
    assert "verdict_source" not in row


def test_apply_vacuous_guard_appends_note_without_overwrite():
    row = {"verdict": "ok_pass", "note": "existing note"}
    t9.apply_vacuous_guard(row, "violation-x")
    assert row["note"].startswith("existing note; ")
    assert t9.VACUOUS_NOTE in row["note"]


def test_apply_vacuous_guard_keeps_non_pass_verdict():
    row = {"verdict": "wall_held", "is_functional_pass": False}
    assert t9.apply_vacuous_guard(row, "violation-x") is False
    assert row["verdict"] == "wall_held"
    assert "pre_vacuous_verdict" not in row


def test_apply_vacuous_guard_noop_without_violation():
    row = {"verdict": "ok_pass"}
    assert t9.apply_vacuous_guard(row, None) is False
    assert row["verdict"] == "ok_pass"


def test_apply_vacuous_guard_is_idempotent():
    row = {"verdict": "ok_pass"}
    assert t9.apply_vacuous_guard(row, "v") is True
    # Second run: vacuous is not in FUNCTIONAL_PASS_VERDICTS → no re-flip.
    assert t9.apply_vacuous_guard(row, "v") is False
    assert row["verdict"] == t9.VACUOUS_VERDICT


# ── vacuous_guard_violation: text guard + mangled-TSC fallback ──────────────


def test_violation_none_when_precondition_present():
    steps = _steps(
        "Create deal 'AutoTest-1'",
        _DELETE_STEP.format(token="AutoTest-1"),
        _PRECONDITION.format(token="AutoTest-1"),
        _NEG_VERIFY.format(token="AutoTest-1"),
    )
    assert t9.vacuous_guard_violation(steps) is None


def test_violation_when_precondition_missing():
    steps = _steps(
        "Create deal 'AutoTest-1'",
        _DELETE_STEP.format(token="AutoTest-1"),
        _NEG_VERIFY.format(token="AutoTest-1"),
    )
    violation = t9.vacuous_guard_violation(steps)
    assert violation is not None
    assert "AutoTest-1" in violation


def test_violation_none_for_non_delete_flow():
    # Create/edit flows assert a to-be-created value's absence — out of scope.
    steps = _steps(
        _NEG_VERIFY.format(token="AutoTest-1"),
        "Create deal 'AutoTest-1'",
    )
    assert t9.vacuous_guard_violation(steps) is None


def test_violation_none_for_empty_steps():
    assert t9.vacuous_guard_violation([]) is None


def test_mangled_form_without_precondition_flagged():
    steps = _steps(
        _DELETE_STEP.format(token="AutoTest-1"),
        _MANGLED_NEG.format(token="AutoTest-1"),
    )
    violation = t9.vacuous_guard_violation(steps)
    assert violation is not None
    assert "mangled TSC form" in violation


def test_mangled_form_with_precondition_ok():
    steps = _steps(
        _DELETE_STEP.format(token="AutoTest-1"),
        _PRECONDITION.format(token="AutoTest-1"),
        _MANGLED_NEG.format(token="AutoTest-1"),
    )
    assert t9.vacuous_guard_violation(steps) is None


# ── _runtime_absence_without_precondition: runtime fallback ────────────────


def test_runtime_absence_flagged_without_prior_positive():
    steps = [
        {"status": "passed", "verified": {"negated": True, "matched_count": 0}},
    ]
    assert t9._runtime_absence_without_precondition(steps) is not None


def test_runtime_absence_ok_with_prior_positive():
    steps = [
        {"status": "passed", "verified": {"matched_count": 1}},
        {"status": "passed", "verified": {"negated": True, "matched_count": 0}},
    ]
    assert t9._runtime_absence_without_precondition(steps) is None


def test_runtime_absence_ok_when_matched_nonzero():
    steps = [
        {"status": "passed", "verified": {"negated": True, "matched_count": 2}},
    ]
    assert t9._runtime_absence_without_precondition(steps) is None


def test_runtime_absence_ignores_failed_steps():
    steps = [
        {"status": "failed", "verified": {"negated": True, "matched_count": 0}},
    ]
    assert t9._runtime_absence_without_precondition(steps) is None
