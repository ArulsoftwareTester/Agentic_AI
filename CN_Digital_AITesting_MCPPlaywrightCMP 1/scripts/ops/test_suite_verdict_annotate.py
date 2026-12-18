"""Unit tests for suite_verdict_annotate (pure logic + guarded branches).

The suite-wide annotation re-scopes the task9 verdict taxonomy to the
current platform UI suite; these tests pin:

  classify_general (pure decision):
    pass + vacuous violation            → vacuous (proves nothing)
    pass clean                          → ok_pass (functional)
    fail + denial signature             → fail_rbac_denial + environment_blocked_rbac
    fail without denial                 → fail_other
    non-terminal results                → passthrough (other bucket)

  annotate_case guards (DB reads patched):
    wall + pass + positive-flow verify → wall_artifact_review (schema-drift
                                          guard: legacy fallback, not a
                                          false WALL_BROKEN alarm)
    wall + pass + broken-shaped evid.  → WALL_BROKEN stays (real alarm)
    privileged + pass + vacuous         → vacuous (anti-vacuous guard)
    privileged + pass clean             → ok_pass

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python -m unittest discover -s scripts/ops -p "test_*.py" -v
    # or directly:
    python scripts/ops/test_suite_verdict_annotate.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

_OPS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _OPS_DIR.parent
for p in (str(_SCRIPTS_DIR), str(_OPS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import task9_batch_validate as task9  # noqa: E402
from suite_verdict_annotate import (  # noqa: E402
    _has_broken_step_evidence,
    annotate_case,
    classify_general,
)  # noqa: E402


class TestClassifyGeneral(unittest.TestCase):
    def test_pass_clean_is_ok_pass(self):
        verdict, disp = classify_general("passed", "all steps ok", None)
        self.assertEqual(verdict, "ok_pass")
        self.assertIsNone(disp)

    def test_pass_with_vacuous_violation_flips_to_vacuous(self):
        verdict, disp = classify_general(
            "passed", "ok",
            "step 5: delete-flow negative verify for token 'X' has no "
            "preceding row-existence precondition (matched_count>0)",
        )
        self.assertEqual(verdict, "vacuous")
        self.assertIsNone(disp)

    def test_fail_with_denial_is_environment_blocked(self):
        verdict, disp = classify_general(
            "failed", "Request failed with status 403 Forbidden", None)
        self.assertEqual(verdict, "fail_rbac_denial")
        self.assertIn("environment_blocked_rbac", disp)

    def test_fail_with_chinese_denial_signature(self):
        verdict, disp = classify_general("failed", "权限不足", None)
        self.assertEqual(verdict, "fail_rbac_denial")

    def test_fail_without_denial_is_fail_other(self):
        verdict, disp = classify_general(
            "failed", "Timeout 30000ms exceeded waiting for selector", None)
        self.assertEqual(verdict, "fail_other")
        self.assertIsNone(disp)

    def test_not_run_family_passthrough(self):
        for result in ("not_run", "cancelled", "blocked", ""):
            verdict, disp = classify_general(result, "", None)
            self.assertEqual(verdict, result or "not_run")
            self.assertIsNone(disp)


def _rec(role: str, result: str, actual: str = "") -> dict:
    return {
        "case_id": 1,
        "name": "case",
        "result": result,
        "actual": actual,
        "failure_category": None,
        "history_id": 99,
        "role_handle": role,
    }


class TestHasBrokenStepEvidence(unittest.TestCase):
    """Only broken-SHAPED verify rows can legitimately back a WALL_BROKEN."""

    # Real payload shapes probed from the 46 false-positive suite rows.
    POSITIVE_FLOW_PAYLOADS = [
        {"column": "Title *", "row": "new",
         "text": "AutoTest-1788941089\n—\nManual\n🔒\n—",
         "via": "cell_card_row_reresolve"},
        {"operator": "disappears", "expected_visible": False,
         "actual_visible": False, "search_text": "success message"},
        {"assertion": "table_cell", "operator": "row_text_contains",
         "expected": "AutoTest-1788941090",
         "row_text": "AutoTest-1788941090\n—\nManual\n🔒\n—"},
    ]

    def test_positive_flow_payloads_are_not_broken_evidence(self):
        for verified in self.POSITIVE_FLOW_PAYLOADS:
            self.assertFalse(_has_broken_step_evidence(
                [{"status": "passed", "verified": verified,
                  "via": "universal_verify_engine"}]))

    def test_l1_only_rows_are_not_broken_evidence(self):
        self.assertFalse(_has_broken_step_evidence(
            [{"status": "passed"}, {"status": "failed", "error": "403"}]))
        self.assertFalse(_has_broken_step_evidence([]))
        self.assertFalse(_has_broken_step_evidence(None))

    def test_marker_found_under_negation_is_broken_evidence(self):
        self.assertTrue(_has_broken_step_evidence(
            [{"status": "passed",
              "verified": {"negated": True, "matched_count": 1}}]))
        self.assertTrue(_has_broken_step_evidence(
            [{"status": "failed",
              "intent_hint": {"expected": False},
              "verified": {"matched_count": 3}}]))

    def test_failed_negated_verify_is_broken_evidence(self):
        self.assertTrue(_has_broken_step_evidence(
            [{"status": "failed",
              "verified": {"negated": True, "matched_count": 0}}]))


class TestAnnotateCaseWallSchemaDriftGuard(unittest.TestCase):
    """WALL_BROKEN without broken-shaped evidence = legacy fallback."""

    def test_positive_flow_pass_downgrades_to_artifact_review(self):
        steps = [{"status": "passed", "via": "universal_verify_engine",
                  "verified": {"operator": "disappears",
                               "expected_visible": False,
                               "actual_visible": False,
                               "search_text": "success message"}}]
        with mock.patch.object(task9, "_fetch_wall_guard_form",
                               return_value="negative"), \
             mock.patch.object(task9, "_fetch_step_actuals",
                               return_value=steps):
            row = annotate_case(_rec("role_wall", "passed"))
        self.assertEqual(row["verdict"], "wall_artifact_review")
        self.assertIn("wall_schema_drift", row["disposition"])
        self.assertFalse(row["is_functional_pass"])

    def test_conclusive_broken_evidence_keeps_alarm(self):
        steps = [{
            "status": "passed",
            "intent_hint": {"action": "verify", "target_type": "row",
                            "label": "autotest-x", "expected": False},
            "verified": {"negated": True, "matched_count": 1},
        }]
        with mock.patch.object(task9, "_fetch_wall_guard_form",
                               return_value=None), \
             mock.patch.object(task9, "_fetch_step_actuals",
                               return_value=steps):
            row = annotate_case(_rec("role_wall", "passed"))
        self.assertEqual(row["verdict"], "WALL_BROKEN")
        self.assertIsNone(row["disposition"])


class TestAnnotateCasePrivilegedVacuousGuard(unittest.TestCase):
    def test_clean_pass_is_ok_pass(self):
        with mock.patch.object(task9, "_vacuous_violation_for_case",
                               return_value=None):
            row = annotate_case(_rec("role_privileged", "passed"))
        self.assertEqual(row["verdict"], "ok_pass")
        self.assertTrue(row["is_functional_pass"])

    def test_vacuous_pass_flips_to_vacuous(self):
        with mock.patch.object(task9, "_vacuous_violation_for_case",
                               return_value="step 5: no precondition"):
            row = annotate_case(_rec("role_privileged", "passed"))
        self.assertEqual(row["verdict"], "vacuous")
        self.assertEqual(row["note"], task9.VACUOUS_NOTE)
        self.assertFalse(row["is_functional_pass"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
