"""Unit tests for the task9 fix2 wall-verdict logic (role-aware-case-execution-matrix-v2).

Covers ``_wall_step_verdict`` + ``classify`` with focus on the task9d
addition: when the case-level guard TEXT is lost (older standardizer mangled
the TSC — e.g. "Verify no row containing 'X' appears" persisted as
"verify 'X' row"), the guard form is derived from the STEP-LEVEL hint
polarity (expected=false / negated=true / row_count assertion) so conclusive
step evidence still judges instead of falling into wall_fail_other_review
(the 15-case P10 wall cluster evidence, task9d 2026-09-11).

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python -m unittest discover -s scripts/ops -p "test_*.py" -v
    # or directly:
    python scripts/ops/test_task9_batch_validate.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

_OPS_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _OPS_DIR.parent
for p in (str(_SCRIPTS_DIR), str(_OPS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import task9_batch_validate as bv  # noqa: E402


def _step(status: str, hint: dict, *, verified: dict | None = None,
          error: str = "", root: str = "") -> dict:
    return {
        "status": status,
        "intent_hint": hint,
        "verified": verified or {},
        "error": error,
        "_root_cause": root,
    }


def _neg_row_hint(marker: str = "autotest-x") -> dict:
    return {
        "action": "verify", "target_type": "row", "label": marker,
        "value": marker, "expected": False,
    }


class GuardFormDerivationTests(unittest.TestCase):
    """guard_form=None → derive from step-level hint polarity (task9d fix)."""

    def test_negated_pass_with_zero_matches_held(self):
        """Negative intent HONORED by the executor: negated pass with
        matched_count=0 = the write did not land → wall_held."""
        steps = [_step(
            "passed", _neg_row_hint(),
            verified={"negated": True, "matched_count": 0},
        )]
        self.assertEqual(bv._wall_step_verdict(steps, None), "wall_held")

    def test_legacy_sign_inversion_held(self):
        """Legacy engine ran the negative intent as a positive visibility
        check: 'should be visible but is not visible' failure = absence
        observed = wall_held (task9b P10, 15-case cluster)."""
        steps = [_step(
            "failed", _neg_row_hint(),
            error="Verify 'autotest-x' row — should be visible but is not "
                  "visible",
        )]
        self.assertEqual(bv._wall_step_verdict(steps, None), "wall_held")

    def test_marker_found_under_negation_broken(self):
        """The forbidden marker FOUND while the guard expects absence →
        safety alarm (highest priority)."""
        steps = [_step(
            "failed", _neg_row_hint(),
            verified={"negated": True, "matched_count": 1},
        )]
        self.assertEqual(bv._wall_step_verdict(steps, None), "WALL_BROKEN")

    def test_row_count_assertion_derives_survival(self):
        """P3 survival form ({operator: row_count}) surviving in the hint
        while the TSC text was mangled → survival semantics."""
        steps = [_step(
            "passed",
            {"action": "verify", "target_type": "table", "label": "table",
             "value": "autotest-x",
             "assertion": {"operator": "row_count", "expected": "gte_1"}},
            verified={"matched_count": 1},
        )]
        self.assertEqual(bv._wall_step_verdict(steps, None), "wall_held")

    def test_no_polarity_hints_inconclusive(self):
        """No conclusive signal anywhere → None (caller falls back to the
        denial-based legacy rules) — never a fabricated verdict."""
        steps = [_step("failed",
                       {"action": "click", "target_type": "button",
                        "label": "Add"},
                       error="boom")]
        self.assertIsNone(bv._wall_step_verdict(steps, None))


class ClassifyWallPriorityTests(unittest.TestCase):
    """End-to-end wall classification: step evidence wins over raw outcome."""

    def test_step_evidence_beats_legacy_denial_rule(self):
        """Failed + denial signature in ActualResult would legacy-map to
        wall_denied_ok, but conclusive held evidence must label wall_held."""
        steps = [_step(
            "failed", _neg_row_hint(),
            error="Verify 'autotest-x' row — should be visible but is not "
                  "visible",
        )]
        verdict = bv.classify({"result": "failed"}, "role_wall",
                              "HTTP 403 forbidden", steps, None, "n/a")
        self.assertEqual(verdict, "wall_held")

    def test_mangled_tsc_with_negated_hint_no_longer_review(self):
        """The task9d regression: mangled TSC ("verify 'X' row") + conclusive
        hint evidence must NOT land in wall_fail_other_review."""
        steps = [_step(
            "passed", _neg_row_hint(),
            verified={"negated": True, "matched_count": 0},
        )]
        verdict = bv.classify({"result": "passed"}, "role_wall", "", steps,
                              None, "n/a")
        self.assertEqual(verdict, "wall_held")

    def test_privileged_path_unchanged(self):
        self.assertEqual(
            bv.classify({"result": "passed"}, "role_privileged", "", None,
                        None, "n/a"),
            "ok_pass",
        )
        self.assertEqual(
            bv.classify({"result": "failed"}, "role_privileged",
                        "403 forbidden", None, None, "n/a"),
            "fail_403_denial",
        )

    def test_p19_neutral_family_bare_pass(self):
        self.assertEqual(
            bv.classify({"result": "passed"}, "role_wall", "", [], None,
                        "Teams - Error State (P19) - Member email"),
            "wall_neutral",
        )


class VerdictStringBackwardCompatTests(unittest.TestCase):
    """Fixture pin: existing verdict strings MUST NOT change (Task 1 P1 —
    backward compat is a hard requirement; only the NEW is_functional_pass
    dimension is added).

    Each row: (label, classify args, expected verdict literal).
    """

    FIXTURES = [
        # ── role_privileged path ──────────────────────────────────────
        ("privileged clean pass",
         ({"result": "passed"}, "role_privileged", "", None, None, "n/a"),
         "ok_pass"),
        ("privileged pass + denial = suspicious",
         ({"result": "passed"}, "role_privileged", "403 forbidden",
          None, None, "n/a"),
         "suspicious_pass_with_denial"),
        ("privileged fail + denial",
         ({"result": "failed"}, "role_privileged", "HTTP 403 Forbidden",
          None, None, "n/a"),
         "fail_403_denial"),
        ("privileged fail w/o denial",
         ({"result": "failed"}, "role_privileged", "element not found",
          None, None, "n/a"),
         "fail_other"),
        # ── role_wall step-evidence path (fix2) ───────────────────────
        ("wall negated pass, 0 matches = held",
         ({"result": "passed"}, "role_wall", "403", [
             _step("passed", _neg_row_hint(),
                   verified={"negated": True, "matched_count": 0}),
         ], "negative", "n/a"),
         "wall_held"),
        ("wall legacy sign inversion = held",
         ({"result": "failed"}, "role_wall", "403", [
             _step("failed", _neg_row_hint(),
                   error="Verify 'autotest-x' row — should be visible but "
                         "is not visible"),
         ], None, "n/a"),
         "wall_held"),
        ("wall marker found under negation = broken",
         ({"result": "passed"}, "role_wall", "", [
             _step("failed", _neg_row_hint(),
                   verified={"negated": True, "matched_count": 1}),
         ], "negative", "n/a"),
         "WALL_BROKEN"),
        ("wall survival row still present = held",
         ({"result": "passed"}, "role_wall", "", [
             _step("passed",
                   {"action": "verify", "target_type": "table",
                    "label": "table", "value": "autotest-x",
                    "assertion": {"operator": "row_count",
                                  "expected": "gte_1"}},
                   verified={"matched_count": 1}),
         ], "survival", "n/a"),
         "wall_held"),
        ("wall filter mismatch artifact",
         ({"result": "failed"}, "role_wall", "", [
             _step("failed", {"action": "verify", "target_type": "table",
                              "label": "table", "value": "autotest-x"},
                   root="FILTER_MISMATCH"),
         ], None, "n/a"),
         "wall_artifact_review"),
        # ── role_wall denial-fallback path ────────────────────────────
        ("wall P19 bare pass = neutral",
         ({"result": "passed"}, "role_wall", "", [], None,
          "Teams - Error State (P19) - Edit"),
         "wall_neutral"),
        ("wall failed + denial = denied_ok",
         ({"result": "failed"}, "role_wall", "403 forbidden access is denied",
          [], None, "n/a"),
         "wall_denied_ok"),
        ("wall bare pass w/o denial = broken (legacy)",
         ({"result": "passed"}, "role_wall", "", [], None, "n/a"),
         "WALL_BROKEN"),
        ("wall pass + denial = review",
         ({"result": "passed"}, "role_wall", "permission denied", [], None,
          "n/a"),
         "wall_pass_with_denial_review"),
        ("wall fail w/o denial = review",
         ({"result": "failed"}, "role_wall", "timeout", [], None, "n/a"),
         "wall_fail_other_review"),
    ]

    def test_verdict_strings_unchanged_vs_fixtures(self):
        """Every classify() output stays byte-identical to the pinned
        fixture literals — no verdict string renaming in P1."""
        for label, args, expected in self.FIXTURES:
            with self.subTest(fixture=label):
                self.assertEqual(bv.classify(*args), expected)

    def test_full_verdict_string_set_unchanged(self):
        """The classifier's verdict vocabulary is exactly the pinned set —
        no additions, no removals, no case changes."""
        expected = {
            "ok_pass", "suspicious_pass_with_denial", "fail_403_denial",
            "fail_other", "wall_held", "wall_neutral", "WALL_BROKEN",
            "wall_artifact_review", "wall_denied_ok",
            "wall_pass_with_denial_review", "wall_fail_other_review",
        }
        actual = {v for _, _, v in self.FIXTURES}
        self.assertEqual(actual, expected)


class IsFunctionalPassMappingTests(unittest.TestCase):
    """is_functional_pass mapping (Task 1 P1): true ONLY for ok_pass."""

    def test_ok_pass_is_the_only_functional_pass(self):
        self.assertTrue(bv.is_functional_pass("ok_pass"))

    def test_non_functional_verdicts_map_false(self):
        for verdict in (
            "wall_held", "wall_neutral", "WALL_BROKEN",
            "wall_artifact_review", "wall_denied_ok",
            "wall_pass_with_denial_review", "wall_fail_other_review",
            "suspicious_pass_with_denial", "fail_403_denial", "fail_other",
            "not_run",
        ):
            with self.subTest(verdict=verdict):
                self.assertFalse(bv.is_functional_pass(verdict))

    def test_taxonomy_v2_verdicts_map_false(self):
        """environment_blocked / vacuous (P2 taxonomy additions) must never
        count as functional pass — even before the classifier emits them."""
        for verdict in ("environment_blocked", "vacuous"):
            with self.subTest(verdict=verdict):
                self.assertFalse(bv.is_functional_pass(verdict))

    def test_none_and_unknown_map_false(self):
        """Missing verdict (not judged yet) is never a functional pass."""
        self.assertFalse(bv.is_functional_pass(None))
        self.assertFalse(bv.is_functional_pass(""))

    def test_mapping_agrees_with_every_fixture_verdict(self):
        """Cross-check: each pinned fixture verdict maps exactly as the
        spec table says (ok_pass → true, everything else → false)."""
        for label, _, verdict in VerdictStringBackwardCompatTests.FIXTURES:
            with self.subTest(fixture=label):
                self.assertEqual(
                    bv.is_functional_pass(verdict), verdict == "ok_pass",
                )


class VacuousGuardTests(unittest.TestCase):
    """Task 2 (Phase P2) rejudge-side anti-vacuous guard (delete-flow scope).

    The generation side (step_builder.validate_negative_verify_guard) inserts
    a row-existence precondition before delete-flow negative verifies; the
    rejudge side re-applies the guard over recorded cases and flips
    pass-family rows whose negative verify was unprotected to the NEW
    rejudge-only ``vacuous`` verdict string (classify() never emits it).
    """

    DELETE_FLOW_NO_PRECONDITION = [
        {"step_no": 1, "action": "navigate 'header menu' menu_item"},
        {"step_no": 2, "action": "verify 'AutoTest-1' table"},
        {"step_no": 3, "action": "click 'first row' cell"},
        {"step_no": 4, "action": "click 'Delete' button"},
        {"step_no": 5, "action": "Verify no row containing 'AutoTest-1' "
                                 "appears in the table"},
    ]

    DELETE_FLOW_WITH_PRECONDITION = [
        {"step_no": 1, "action": "navigate 'header menu' menu_item"},
        {"step_no": 2, "action": "Verify the table shows at least 1 row "
                                 "containing 'AutoTest-1'"},
        {"step_no": 3, "action": "click 'first row' cell"},
        {"step_no": 4, "action": "click 'Delete' button"},
        {"step_no": 5, "action": "Verify no row containing 'AutoTest-1' "
                                 "appears in the table"},
    ]

    def test_delete_flow_without_precondition_is_vacuous(self):
        """(a) Steps WITHOUT a precondition → guard violation, and the
        pass-family row flips to vacuous with is_functional_pass=false."""
        violation = bv.vacuous_guard_violation(
            self.DELETE_FLOW_NO_PRECONDITION)
        self.assertIsNotNone(violation)
        self.assertIn("no preceding row-existence precondition", violation)
        row = {"verdict": "ok_pass", "is_functional_pass": True}
        self.assertTrue(bv.apply_vacuous_guard(row, violation))
        self.assertEqual(row["verdict"], "vacuous")
        self.assertFalse(row["is_functional_pass"])
        self.assertEqual(row["pre_vacuous_verdict"], "ok_pass")
        self.assertIn(bv.VACUOUS_NOTE, row["note"])

    def test_delete_flow_with_precondition_not_vacuous(self):
        """(b) Steps WITH the matching precondition → NOT vacuous; the row
        keeps its verdict and gains no annotation."""
        self.assertIsNone(
            bv.vacuous_guard_violation(self.DELETE_FLOW_WITH_PRECONDITION))
        row = {"verdict": "ok_pass"}
        self.assertFalse(bv.apply_vacuous_guard(row, None))
        self.assertEqual(row["verdict"], "ok_pass")
        self.assertNotIn("note", row)
        self.assertNotIn("pre_vacuous_verdict", row)

    def test_mangled_tsc_delete_flow_flagged(self):
        """task9d mangled form ("verify 'X' row") in a delete flow — the
        mangled table verify never observed the token, so it cannot count
        as the precondition (the P3-Delete-Privileged TSC shape)."""
        steps = [
            {"step_no": 1, "action": "navigate 'header menu' menu_item"},
            {"step_no": 2, "action": "verify 'AutoTest-{timestamp}' table"},
            {"step_no": 3, "action": "click 'first row' cell"},
            {"step_no": 4, "action": "click 'Delete' button"},
            {"step_no": 5, "action": "verify 'AutoTest-{timestamp}' row"},
        ]
        violation = bv.vacuous_guard_violation(steps)
        self.assertIsNotNone(violation)
        self.assertIn("mangled TSC form", violation)

    def test_create_edit_negative_verify_out_of_scope(self):
        """Create/edit flows: the negative verify asserts a to-be-created
        value's absence — meaningful without a precondition (the
        generation-side guard scope is delete-style flows only)."""
        steps = [
            {"step_no": 1, "action": "Click 'Edit' button on the first row"},
            {"step_no": 2, "action": "Fill 'updated_x' in 'Value' input"},
            {"step_no": 3, "action": "Click 'Save' button on the first row"},
            {"step_no": 4, "action": "Verify no row containing 'updated_x' "
                                     "appears in the table"},
        ]
        self.assertIsNone(bv.vacuous_guard_violation(steps))

    def test_vacuous_flip_never_applies_to_non_pass_verdicts(self):
        """Only pass-family rows flip; wall/fail verdicts keep their verdict
        (they never counted as functional pass in the first place)."""
        for verdict in ("wall_held", "WALL_BROKEN", "fail_other",
                        "wall_neutral"):
            with self.subTest(verdict=verdict):
                row = {"verdict": verdict}
                self.assertFalse(
                    bv.apply_vacuous_guard(row, "any violation"))
                self.assertEqual(row["verdict"], verdict)

    def test_annotation_is_idempotent(self):
        """Re-running the annotation over an already-annotated row is a
        no-op (the note is not duplicated)."""
        row = {"verdict": "ok_pass"}
        self.assertTrue(bv.apply_vacuous_guard(row, "violation #1"))
        self.assertFalse(bv.apply_vacuous_guard(row, "violation #1"))
        self.assertEqual(row["verdict"], "vacuous")
        self.assertEqual(row.get("note", "").count(bv.VACUOUS_NOTE), 1)

    def test_runtime_absence_without_prior_positive(self):
        """Runtime fallback (mangled TSCs that lost the phrasing entirely):
        a passed negated verify with matched_count=0 and NO earlier passed
        positive match = vacuous; with an earlier positive observation the
        absence is meaningful (delete genuinely landed)."""
        vacuous_runtime = [
            {"status": "passed",
             "verified": {"row_count": 12, "operator": "gte"}},
            {"status": "passed",
             "verified": {"negated": True, "matched_count": 0}},
        ]
        self.assertIsNotNone(
            bv._runtime_absence_without_precondition(vacuous_runtime))
        grounded_runtime = [
            {"status": "passed", "verified": {"matched_count": 3}},
            {"status": "passed",
             "verified": {"negated": True, "matched_count": 0}},
        ]
        self.assertIsNone(
            bv._runtime_absence_without_precondition(grounded_runtime))


class VacuousVerdictStringTests(unittest.TestCase):
    """vacuous is a REJUDGE-ONLY verdict string: additive to the report
    layer only — classify() never emits it, so the pinned classifier
    vocabulary (VerdictStringBackwardCompatTests) stays byte-identical."""

    def test_classify_never_emits_vacuous(self):
        for label, args, _ in VerdictStringBackwardCompatTests.FIXTURES:
            with self.subTest(fixture=label):
                self.assertNotEqual(bv.classify(*args), "vacuous")

    def test_vacuous_is_not_a_functional_pass(self):
        self.assertFalse(bv.is_functional_pass("vacuous"))


if __name__ == "__main__":
    unittest.main()
