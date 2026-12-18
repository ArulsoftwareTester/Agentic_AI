"""Unit tests for the P2 anti-vacuous negative-verify guard (spec Phase P2).

Problem (ledger specimen P3-Delete-Privileged): a Delete-style case ends with
a negative verification ("no row contains {{token}}"). When the delete write
silently fails (RBAC 403, matched_count=0), the negative assertion passes
VACUOUSLY — a false pass. The generation-time guard injects a positive
row-existence precondition (matched_count>0) for the SAME token before every
negative verify; if the token cannot be resolved the case is SKIPPED
(fail-visible) instead of emitting a vacuous negative verify.

Tested module: scripts/semantic_harness/_48_action_handlers/helpers/step_builder.py
Wired into:    scripts/semantic_harness/_50_scenarios/scenario_templates.py (P3/P51/P55)
Spec: .trae/specs/add-journey-e2e-cases-project-overview-verdict-taxonomy/
      spec.md Phase P2 (负向验证反空洞守卫)
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

# Add scripts/ to sys.path so the semantic_harness package is importable.
# The root tests/conftest.py adds PROJECT_ROOT and src/ but NOT scripts/.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import pytest

from semantic_harness._48_action_handlers.helpers.step_builder import (
    ensure_negative_verify_precondition,
    extract_negative_verify_token,
    is_negative_verify_action,
    is_row_existence_precondition,
    row_existence_token,
    validate_negative_verify_guard,
)
from semantic_harness._50_scenarios.scenario_templates import (
    scenario_p3_delete_entity,
    scenario_p51_delete_parent_cascade,
    scenario_p55_delete_in_b_verify_gone_in_a,
)


TOKEN = "AutoTest-{timestamp}"

# Canonical step texts used across the tests.
PRECONDITION = f"Verify the table shows at least 1 row containing '{TOKEN}'"
NEG_VERIFY = f"Verify no row containing '{TOKEN}' appears in the table"
DELETE_CLICK = f"Click 'Delete' button on the row containing '{TOKEN}' and confirm"


def _step(no: int, action: str, expected: str = "") -> Dict[str, Any]:
    """Minimal step dict in the universal format."""
    return {"step_no": no, "action": action, "expectation": expected or action}


def _make_step(no: int, action: str, expected: str) -> Dict[str, Any]:
    """Step factory passed to ensure_negative_verify_precondition."""
    return _step(no, action, expected)


# ── Negative-verify detection ───────────────────────────────────────────────


class TestIsNegativeVerifyAction:
    """Data-absence (negative) verify classification."""

    @pytest.mark.parametrize(
        "action",
        [
            f"Verify no row containing '{TOKEN}' appears in the table",
            "Verify the table shows 0 rows or a no-data message",
            "Verify no new row containing 'X' is added",
            f"Verify the parent entity '{TOKEN}' is no longer visible in PageA",
        ],
    )
    def test_negative_forms_detected(self, action):
        assert is_negative_verify_action(action) is True

    @pytest.mark.parametrize(
        "action",
        [
            # Dialog visibility is a UI-state check, NOT data absence.
            "Verify the dialog is no longer visible",
            "Verify the modal is closed",
            # Positive / non-verify actions.
            PRECONDITION,
            "Verify the row containing 'X' appears in the table",
            "Click 'Delete' button",
            "Fill 'X' into the 'Name' search field",
        ],
    )
    def test_non_negative_actions_excluded(self, action):
        assert is_negative_verify_action(action) is False


class TestTokenExtraction:
    """Token resolution from action text."""

    def test_extracts_first_quoted_token(self):
        action = f"Verify no row containing '{TOKEN}' appears in the table"
        assert extract_negative_verify_token(action) == TOKEN

    def test_empty_when_no_quoted_token(self):
        assert extract_negative_verify_token(
            "Verify the table shows 0 rows or a no-data message"
        ) == ""


class TestRowExistencePrecondition:
    """Positive row-existence precondition (matched_count>0) classification."""

    def test_canonical_form_detected(self):
        assert is_row_existence_precondition(PRECONDITION) is True
        assert row_existence_token(PRECONDITION) == TOKEN

    def test_negative_and_other_forms_not_matched(self):
        assert is_row_existence_precondition(NEG_VERIFY) is False
        assert is_row_existence_precondition("Verify the row appears") is False
        assert row_existence_token(NEG_VERIFY) == ""


# ── ensure_negative_verify_precondition ─────────────────────────────────────


class TestEnsurePrecondition:
    """Guard enforcement: precondition insertion / pass-through / skip."""

    def test_no_negative_verify_returns_steps_unchanged(self):
        steps = [_step(1, "Click 'Add' button"), _step(2, "Fill 'X' into 'Name'")]
        result = ensure_negative_verify_precondition(steps, _make_step)
        assert result == steps
        assert len(result) == 2

    def test_inserts_precondition_before_negative_verify(self):
        steps = [
            _step(1, "Click 'Add' button"),
            _step(2, DELETE_CLICK),
            _step(3, NEG_VERIFY),
        ]
        result = ensure_negative_verify_precondition(steps, _make_step)
        assert len(result) == 4
        # Inserted immediately BEFORE the negative verify (index 2)
        assert result[2]["action"] == PRECONDITION
        assert result[3]["action"] == NEG_VERIFY
        # Steps renumbered contiguously 1..N
        assert [s["step_no"] for s in result] == [1, 2, 3, 4]

    def test_no_duplicate_when_already_guarded(self):
        steps = [_step(1, PRECONDITION), _step(2, DELETE_CLICK), _step(3, NEG_VERIFY)]
        result = ensure_negative_verify_precondition(steps, _make_step)
        assert len(result) == 3  # no insertion
        assert result[0]["action"] == PRECONDITION

    def test_inserts_when_guarded_with_different_token(self):
        other = _step(1, "Verify the table shows at least 1 row containing 'Other'")
        steps = [other, _step(2, DELETE_CLICK), _step(3, NEG_VERIFY)]
        result = ensure_negative_verify_precondition(steps, _make_step)
        assert len(result) == 4
        assert result[2]["action"] == PRECONDITION

    def test_insert_before_places_precondition_before_delete_click(self):
        """P51/P55 wiring: precondition must run on the SAME page as the row,
        i.e. before the delete click, not before the (post-navigation) verify."""
        steps = [
            _step(1, "Click header menu 'PageB'"),
            _step(2, "Click 'Add' button"),
            _step(3, DELETE_CLICK),
            _step(4, "Click header menu 'PageA'"),
            _step(5, NEG_VERIFY),
        ]
        result = ensure_negative_verify_precondition(
            steps, _make_step, insert_before="button on the row containing"
        )
        assert len(result) == 6
        assert result[2]["action"] == PRECONDITION  # before the delete click
        assert result[3]["action"] == DELETE_CLICK
        assert result[5]["action"] == NEG_VERIFY
        assert [s["step_no"] for s in result] == [1, 2, 3, 4, 5, 6]

    def test_unresolvable_token_raises_valueerror(self):
        """Fail-visible: no token anywhere → ValueError, caller must SKIP."""
        steps = [
            _step(1, "Click 'Delete' button on the first row"),
            _step(2, "Verify the table shows 0 rows or a no-data message"),
        ]
        with pytest.raises(ValueError, match="vacuous"):
            ensure_negative_verify_precondition(steps, _make_step)

    def test_search_chain_token_resolved_from_fill_step(self):
        """Search-aware negation carries no quoted token — the token lives in
        the preceding 'Fill ... search field' step of the same chain."""
        steps = [
            _step(1, DELETE_CLICK),
            _step(2, f"Fill '{TOKEN}' into the 'Name' search field"),
            _step(3, "Click 'Search' button"),
            _step(4, "Verify the table shows 0 rows or a no-data message"),
        ]
        result = ensure_negative_verify_precondition(steps, _make_step)
        assert len(result) == 5
        # Inserted before the 0-rows verify (end of the search chain)
        assert result[3]["action"] == PRECONDITION
        assert TOKEN in result[3]["action"]


# ── validate_negative_verify_guard ──────────────────────────────────────────


class TestValidateGuard:
    """Sequence-level validation (used by tests / future gates)."""

    def test_guarded_sequence_returns_none(self):
        steps = [_step(1, PRECONDITION), _step(2, DELETE_CLICK), _step(3, NEG_VERIFY)]
        assert validate_negative_verify_guard(steps) is None

    def test_unguarded_sequence_reports_vacuous_violation(self):
        steps = [_step(1, DELETE_CLICK), _step(2, NEG_VERIFY)]
        error = validate_negative_verify_guard(steps)
        assert error is not None
        assert "vacuous" in error.lower()
        assert TOKEN in error

    def test_unresolvable_token_reports_error(self):
        steps = [_step(1, "Verify the table shows 0 rows or a no-data message")]
        error = validate_negative_verify_guard(steps)
        assert error is not None
        assert "no resolvable token" in error

    def test_no_negative_verify_returns_none(self):
        assert validate_negative_verify_guard([_step(1, "Click 'Add' button")]) is None


# ── Integration: guard wired into the Delete-style scenario templates ───────


class TestScenariosWiredGuard:
    """P3/P51/P55 generated sequences must satisfy the guard."""

    def test_p3_step2_precondition_satisfies_guard_no_duplicate(self):
        """P3 already emits the canonical precondition at step 2 with the same
        token — the guard must validate WITHOUT inserting a duplicate."""
        params = {"delete_button": "Remove", "table_columns": ["Test Case ID"]}
        steps = scenario_p3_delete_entity("TestSuite", [], [], params=params)  # type: ignore[arg-type]
        assert steps, "P3 must generate steps for the fixture params"
        preconditions = [
            s for s in steps if is_row_existence_precondition(s["action"])
        ]
        assert len(preconditions) == 1, (
            f"P3 must have exactly ONE row-existence precondition (step 2), "
            f"got {len(preconditions)}"
        )
        assert validate_negative_verify_guard(steps) is None

    def test_p51_precondition_inserted_before_delete(self):
        params = {"parent_page": "ParentList", "child_page": "ChildDetail"}
        steps = scenario_p51_delete_parent_cascade("ParentList", [], params=params)  # type: ignore[arg-type]
        assert len(steps) == 7, (
            f"P51 base 6 steps + 1 guard precondition = 7, got {len(steps)}"
        )
        pre_idx = next(
            i for i, s in enumerate(steps)
            if is_row_existence_precondition(s["action"])
        )
        # Precondition sits immediately before the delete click
        assert "on the row containing" in steps[pre_idx + 1]["action"]
        # Negative verify anchored to the SAME token the precondition asserts
        assert validate_negative_verify_guard(steps) is None

    def test_p55_precondition_inserted_before_delete(self):
        params = {
            "parent_page": "ParentList",
            "child_page": "ChildDetail",
            "child_add_button": "Add Related",
            "child_form_fields": ["Title"],
            "child_submit_button": "Save",
            "child_delete_button": "Remove",
            "parent_navigate_label": "ParentList",
            "child_navigate_label": "ChildDetail",
        }
        steps = scenario_p55_delete_in_b_verify_gone_in_a("ParentList", [], params=params)  # type: ignore[arg-type]
        assert len(steps) == 7, (
            f"P55 base 6 steps + 1 guard precondition = 7, got {len(steps)}"
        )
        # Step 4 = precondition, step 5 = delete click (same page B), step 7 =
        # negative verify on page A — all contiguous step numbers.
        assert is_row_existence_precondition(steps[3]["action"])
        assert "on the row containing" in steps[4]["action"]
        assert "no longer visible" in steps[-1]["action"]
        assert [s["step_no"] for s in steps] == list(range(1, len(steps) + 1))
        assert validate_negative_verify_guard(steps) is None
