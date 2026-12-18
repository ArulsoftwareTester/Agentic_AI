"""Unit tests for the P1 wall-semantics rewrite gap fix (2026-09-14).

Evidence: the failpool rerun showed 20 Reference Library P1 wall cases
failing at the positive row-appear verify ("No data rows found in table for
filter match") — the wall held, the write was rejected, yet the case still
asserted the new row appears. The Task 9-fix2 patterns
(:func:`_wall_negative_steps`) rewrote only the fuzzy toast verify, leaving
a self-contradicting case:

    step 6: "Verify no row containing 'AutoTest-{timestamp}' appears …"  (wall)
    step 7: "Verify a row containing 'AutoTest-{timestamp}' appears …"   (positive!)
    step 8: "Verify the 'Title *' field of the new row equals …"         (positive!)

Both P1 positive verifies now flip to the same negative row check as the
P10/P2 buckets. P3 delete semantics ("no row" in the ORIGINAL steps) are
guarded to still flip to row-survives, not to a second no-row.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._60_generator.test_wall_p1_semantics -v
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._60_generator.case_generator_v2 import (
    _build_case_dict,
    _wall_negative_steps,
)


def _step(no: int, action: str) -> dict:
    return {"step_no": no, "action": action, "expectation": "x"}


P1_STEPS = [
    _step(1, "Click header menu '⭐ Reference Library'"),
    _step(2, "Click '＋ New Case' button"),
    _step(3, "Fill 'AutoTest-{timestamp}' into the input field with label "
             "or placeholder 'Title *'"),
    _step(4, "Fill 'AutoTest-Desc-{timestamp}' into the input field with "
             "label or placeholder 'Account'"),
    _step(5, "Click 'Create Case' button"),
    _step(6, "Verify a success message or toast notification is displayed"),
    _step(7, "Verify a row containing 'AutoTest-{timestamp}' appears in the "
             "table"),
    _step(8, "Verify the 'Title *' field of the new row equals "
             "'AutoTest-{timestamp}'"),
]

NO_ROW = "Verify no row containing 'AutoTest-{timestamp}' appears in the table"


class P1WallRewriteTests(unittest.TestCase):
    def test_toast_verify_flips_to_no_row(self):
        out = _wall_negative_steps(P1_STEPS)
        self.assertEqual(out[5]["action"], NO_ROW)

    def test_positive_row_appear_flips_to_no_row(self):
        """The regression: step 7 stayed positive before the fix."""
        out = _wall_negative_steps(P1_STEPS)
        self.assertEqual(out[6]["action"], NO_ROW)

    def test_new_row_field_equals_flips_to_no_row(self):
        out = _wall_negative_steps(P1_STEPS)
        self.assertEqual(out[7]["action"], NO_ROW)

    def test_no_positive_row_verify_survives(self):
        """No step in the rewritten case may still assert row presence."""
        out = _wall_negative_steps(P1_STEPS)
        for s in out:
            self.assertNotRegex(s["action"],
                                r"Verify a row containing", re.IGNORECASE)
            self.assertNotRegex(s["action"],
                                r"field of the new row equals", re.IGNORECASE)

    def test_wall_expectation_stamped_on_every_flip(self):
        out = _wall_negative_steps(P1_STEPS)
        for s in out[5:]:
            self.assertIn("Wall held", s["expectation"])

    def test_renumbering_sequential(self):
        out = _wall_negative_steps(P1_STEPS)
        self.assertEqual([s["step_no"] for s in out], list(range(1, 9)))


class P3DeleteGuardTests(unittest.TestCase):
    """A P3-style ORIGINAL 'no row' step must flip to row-survives (not
    be swallowed by the new P1 patterns)."""

    def test_delete_row_survives_flip(self):
        steps = [
            _step(1, "Click header menu '🗂️ Deals'"),
            _step(2, "Click the delete button of the row 'AutoTest-{timestamp}'"),
            _step(3, "Verify no row containing 'AutoTest-{timestamp}' appears "
                     "in the table"),
        ]
        out = _wall_negative_steps(steps)
        self.assertIn("at least 1 row containing", out[2]["action"])

    def test_non_wall_steps_untouched_without_marker(self):
        steps = [_step(1, "Verify a row containing 'Fixed Name' appears in "
                          "the table")]
        out = _wall_negative_steps(steps)
        self.assertEqual(out, steps)


class WallDualTrackBuildTests(unittest.TestCase):
    """R4.2 (spec activate-ontology-consumption-layer1): on the SAME page,
    the positive case, the wall case, and the privileged twin must be
    distinguishable from the case dict alone (role_handle + expectation)."""

    def setUp(self):
        self.build = _build_case_dict

    def _p1_steps(self):
        return list(P1_STEPS)

    def test_writable_page_keeps_positive_case(self):
        with mock.patch(
            "semantic_harness._60_generator.case_generator_v2."
            "is_read_only_page", return_value=False,
        ):
            case = self.build("SomePage", "P1", self._p1_steps())
        self.assertEqual(case["role_handle"], "")
        self.assertEqual(case["role"], "")
        # Positive expectations survive untouched.
        joined = " ".join(s["action"] for s in case["steps"])
        self.assertIn("Verify a row containing", joined)
        for s in case["steps"]:
            self.assertNotIn("Wall held", s.get("expectation", ""))

    def test_readonly_page_wall_case_distinguishable(self):
        with mock.patch(
            "semantic_harness._60_generator.case_generator_v2."
            "is_read_only_page", return_value=True,
        ):
            case = self.build("WallPage", "P1", self._p1_steps())
        self.assertEqual(case["role_handle"], "role_wall")
        self.assertEqual(case["role"], "")
        # Every expectation flip is stamped and no positive row-assert
        # survives (the write cannot land on a read-only page).
        flips = [s for s in case["steps"] if "Wall held" in s.get("expectation", "")]
        self.assertTrue(flips, "wall case must carry stamped negative steps")
        for s in case["steps"]:
            self.assertNotRegex(s["action"],
                                r"Verify a row containing", re.IGNORECASE)

    def test_privileged_twin_distinct_from_wall(self):
        with mock.patch(
            "semantic_harness._60_generator.case_generator_v2."
            "is_read_only_page", return_value=True,
        ):
            wall = self.build("WallPage", "P1", self._p1_steps())
            twin = self.build(
                "WallPage", "P1", self._p1_steps(),
                {"privileged_role": "Admin"},
            )
        # Same page, same scenario — three disjoint signals.
        self.assertEqual(twin["role_handle"], "role_privileged")
        self.assertEqual(twin["role"], "Admin")
        self.assertIn(" (Privileged)", twin["case_name"])
        self.assertNotIn(" (Privileged)", wall["case_name"])
        # The twin keeps the positive steps: the write SHOULD land under
        # the forensics role.
        joined = " ".join(s["action"] for s in twin["steps"])
        self.assertIn("Verify a row containing", joined)
        for s in twin["steps"]:
            self.assertNotIn("Wall held", s.get("expectation", ""))


if __name__ == "__main__":
    unittest.main()
