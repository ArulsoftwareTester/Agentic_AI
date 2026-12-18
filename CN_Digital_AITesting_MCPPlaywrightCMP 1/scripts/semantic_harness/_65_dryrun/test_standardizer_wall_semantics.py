"""Unit tests for the wall-semantics standardizer fixes (P-Fix batch 2026-09-10).

Task 9b evidence being covered:

  1. P-Fix-PossessiveLabelTruncation — "Verify the row's 'Value' field"
     derived label "s" (persisted as ``verify 's' cell``).
  2. P-Fix-WallNegativeSemantics — a negative wall-guard verify text must
     produce hint expected=false AND kill a contradictory positive
     assertion block; the fix2 P3 row-survival form must stay positive.
  3. P-Fix-WallVerifySemantics — _reconstruct_action_text must emit the
     executable wall forms ("verify no row containing ..." / "verify the
     table shows at least 1 row containing ...") instead of the generic
     "verify 'X' row" / "verify 'table' table" that lost the semantics.
  4. P-Fix-TimestampSkew — every {timestamp} occurrence within ONE case
     resolves to ONE concrete value, reusing a carried concrete marker.
  5. P-Fix-MenuLabelFlattening — "Click header menu 'X'" keeps X as the
     label instead of the generic "menu".

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._65_dryrun.test_standardizer_wall_semantics -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import semantic_harness._65_dryrun.batch_standardizer as bs


# ── 1. Label derivation ──────────────────────────────────────────────────────


class DeriveLabelTests(unittest.TestCase):
    def test_possessive_apostrophe_does_not_truncate(self):
        self.assertEqual(
            bs._derive_label_from_action("Verify the row's 'Value' field"),
            "Value",
        )

    def test_empty_quote_pair_still_skipped(self):
        """P-Fix-EmptyQuotePairLabel regression guard."""
        self.assertEqual(
            bs._derive_label_from_action(
                "Fill '' into the input field with label or placeholder "
                "'Account Name'"
            ),
            "Account Name",
        )

    def test_plain_quoted_label(self):
        self.assertEqual(
            bs._derive_label_from_action("Click 'Submit' button"), "Submit"
        )

    def test_contraction_before_label(self):
        self.assertEqual(
            bs._derive_label_from_action("don't click 'Cancel' button"),
            "Cancel",
        )

    def test_one_char_label_rederived(self):
        """Already-corrupted 's' hints are re-derived when the action text
        carries the real label."""
        hint = {"action": "verify", "target_type": "cell", "label": "s"}
        out = bs._validate_and_fill_hint(hint, "Verify the row's 'Value' field")
        self.assertEqual(out["label"], "Value")


# ── 2. Verify polarity enforcement ───────────────────────────────────────────


class VerifyPolarityTests(unittest.TestCase):
    def test_negative_text_forces_expected_false(self):
        hint = {
            "action": "verify",
            "target_type": "row",
            "label": "AutoTest-1",
            "expected": True,
            "assertion": {"operator": "visible", "expected": True},
        }
        bs._enforce_verify_polarity(
            hint, "Verify no row containing 'AutoTest-1' appears in the table"
        )
        self.assertFalse(hint["expected"])
        self.assertFalse(hint["assertion"]["expected"])

    def test_row_survives_text_stays_positive(self):
        hint = {
            "action": "verify",
            "target_type": "table",
            "label": "table",
            "value": "AutoTest-1",
            "expected": False,  # LLM inversion — must be corrected
        }
        bs._enforce_verify_polarity(
            hint,
            "Verify the table shows at least 1 row containing 'AutoTest-1'",
        )
        self.assertTrue(hint["expected"])

    def test_non_verify_text_untouched(self):
        hint = {"action": "click", "target_type": "button", "label": "Delete"}
        bs._enforce_verify_polarity(hint, "Click the 'Delete' button")
        self.assertNotIn("expected", hint)

    def test_validate_and_fill_end_to_end_negative(self):
        """Full post-LLM path: negative text in, consistent hint out."""
        hint = {
            "action": "verify",
            "target_type": "row",
            "label": "AutoTest-1789037341",
            "expected": True,
            "assertion": {"type": "visible", "operator": "visible",
                          "expected": True},
        }
        out = bs._validate_and_fill_hint(
            hint, "Verify no row containing 'AutoTest-1789037341' appears "
                  "in the table"
        )
        self.assertFalse(out["expected"])
        self.assertFalse(out["assertion"]["expected"])


# ── 2b. Row-survival hint canonicalization ───────────────────────────────────


class RowSurvivalCanonicalizationTests(unittest.TestCase):
    """P-Fix-RowSurvivalHintForm — degraded P3 S5 hint (target_type=text,
    marker parked in label, no assertion) must canonicalize to
    table + value + row_count gte_1 so the runtime runs the row_count
    engine instead of a strict token search."""

    DEGRADED_S5_HINT = {
        "action": "verify",
        "target_type": "text",
        "label": "AutoTest-1789039173",
        "value": "",
    }

    def test_degraded_text_hint_canonicalized(self):
        hint = dict(self.DEGRADED_S5_HINT)
        out = bs._validate_and_fill_hint(
            hint,
            "Verify the table shows at least 1 row containing "
            "'AutoTest-1789039173'",
        )
        self.assertEqual(out["target_type"], "table")
        self.assertEqual(out["value"], "AutoTest-1789039173")
        self.assertEqual(out["assertion"]["operator"], "row_count")
        self.assertEqual(out["assertion"]["expected"], "gte_1")
        # Marker must not stay parked in the label slot.
        self.assertNotEqual(out.get("label"), "AutoTest-1789039173")

    def test_contradictory_assertion_block_replaced(self):
        hint = {
            "action": "verify",
            "target_type": "table",
            "label": "table",
            "value": "AutoTest-1789039173",
            "assertion": {"type": "visible", "operator": "visible",
                          "expected": True},
        }
        out = bs._validate_and_fill_hint(
            hint,
            "Verify the table shows at least 1 row containing "
            "'AutoTest-1789039173'",
        )
        self.assertEqual(out["assertion"]["operator"], "row_count")
        self.assertEqual(out["assertion"]["expected"], "gte_1")
        self.assertNotIn("type", out["assertion"])

    def test_non_survival_verify_untouched(self):
        hint = {"action": "verify", "target_type": "text",
                "label": "Error toast"}
        out = bs._validate_and_fill_hint(hint, "Verify 'Error toast' text")
        self.assertEqual(out["target_type"], "text")
        self.assertNotIn("assertion", out)

    def test_multi_row_count_preserved(self):
        hint = dict(self.DEGRADED_S5_HINT)
        out = bs._validate_and_fill_hint(
            hint,
            "Verify the table shows at least 3 rows containing "
            "'AutoTest-1'",
        )
        self.assertEqual(out["assertion"]["expected"], "gte_3")


# ── 3. Action-text reconstruction ────────────────────────────────────────────


def _entry(target: dict) -> dict:
    return {"StepNo": 5, "Action": "verify", "Target": target,
            "LlmFallbackEligible": False, "Source": "harness_standardize"}


class ReconstructActionTextTests(unittest.TestCase):
    def test_negative_row_hint_rebuilds_no_row_text(self):
        entry = _entry({
            "action": "verify", "target_type": "row",
            "label": "AutoTest-1789037341", "value": "AutoTest-1789037341",
            "expected": False,
        })
        self.assertEqual(
            bs._reconstruct_action_text(entry),
            "verify no row containing 'AutoTest-1789037341' appears in the "
            "table",
        )

    def test_table_survival_hint_rebuilds_row_count_text(self):
        """The P3 mangling regression: {target_type: table, label: 'table',
        value: marker} must not degrade to "verify 'table' table"."""
        entry = _entry({
            "action": "verify", "target_type": "table",
            "label": "table", "value": "AutoTest-1789039173",
            "expected": True,
        })
        self.assertEqual(
            bs._reconstruct_action_text(entry),
            "verify the table shows at least 1 row containing "
            "'AutoTest-1789039173'",
        )

    def test_positive_row_hint_keeps_generic_form(self):
        entry = _entry({
            "action": "verify", "target_type": "row",
            "label": "Configurations", "expected": True,
        })
        self.assertEqual(
            bs._reconstruct_action_text(entry), "verify 'Configurations' row"
        )

    def test_non_table_negative_keeps_not_visible_form(self):
        entry = _entry({
            "action": "verify", "target_type": "text",
            "label": "Error toast", "expected": False,
        })
        self.assertEqual(
            bs._reconstruct_action_text(entry),
            "verify 'Error toast' text is not visible",
        )


# ── 4. {timestamp} single resolution ─────────────────────────────────────────


class TimestampResolutionTests(unittest.TestCase):
    def test_all_occurrences_resolve_to_one_value(self):
        entries = [
            {"StepNo": 3, "Action": "fill", "Target": {
                "action": "fill", "label": "Name", "value": "updated_{timestamp}"}},
            {"StepNo": 5, "Action": "verify", "Target": {
                "action": "verify", "target_type": "row",
                "label": "updated_{timestamp}", "value": "updated_{timestamp}"}},
        ]
        with patch.object(bs.time, "time", return_value=1789039600.5):
            bs._resolve_case_timestamps(entries)
        fill = entries[0]["Target"]["value"]
        verify_label = entries[1]["Target"]["label"]
        self.assertEqual(fill, "updated_1789039600")
        self.assertEqual(fill, verify_label)

    def test_carried_concrete_marker_is_reused(self):
        """Partial re-standardize: carried fill step holds a concrete marker,
        the new verify hint still has the placeholder — the carried marker
        must win so fill and verify stay on the same string."""
        entries = [
            {"StepNo": 3, "Action": "fill", "Target": {
                "action": "fill", "label": "Name", "value": "updated_1789039600"}},
            {"StepNo": 5, "Action": "verify", "Target": {
                "action": "verify", "target_type": "row",
                "label": "updated_{timestamp}", "value": "updated_{timestamp}"}},
        ]
        bs._resolve_case_timestamps(entries)
        self.assertEqual(entries[1]["Target"]["label"], "updated_1789039600")

    def test_no_placeholder_is_noop(self):
        entries = [{"StepNo": 1, "Action": "click", "Target": {
            "action": "click", "label": "Submit"}}]
        bs._resolve_case_timestamps(entries)
        self.assertEqual(entries[0]["Target"]["label"], "Submit")


# ── 5. Header-menu label guard ───────────────────────────────────────────────


class MenuLabelTests(unittest.TestCase):
    def test_generic_menu_label_restored(self):
        hint = {"action": "click", "target_type": "menu_item", "label": "menu"}
        out = bs._validate_and_fill_hint(
            hint, "Click header menu '⚙️Configuration'"
        )
        self.assertEqual(out["label"], "⚙️Configuration")

    def test_specific_label_kept(self):
        hint = {"action": "click", "target_type": "menu_item",
                "label": "Capability Insights"}
        out = bs._validate_and_fill_hint(
            hint, "Click header menu '⚙️Configuration'"
        )
        self.assertEqual(out["label"], "Capability Insights")

    # task9d (2026-09-11): the generic set is ANY menu-kind phrase.
    def test_header_menu_phrase_label_restored(self):
        """task9d rerun evidence — label='header menu' persisted and broke
        15 cases ("Tab/menu 'header menu' not found"); must be restored."""
        hint = {"action": "navigate", "target_type": "menu_item",
                "label": "header menu", "value": "⚙️Configuration"}
        out = bs._validate_and_fill_hint(
            hint, "Click header menu '⚙️Configuration'"
        )
        self.assertEqual(out["label"], "⚙️Configuration")

    def test_nav_menu_phrase_label_restored(self):
        hint = {"action": "click", "target_type": "menu_item",
                "label": "Nav Menu"}
        out = bs._validate_and_fill_hint(
            hint, "Click header menu '👥 Teams'"
        )
        self.assertEqual(out["label"], "👥 Teams")

    def test_value_fallback_without_quoted_name(self):
        """No quoted menu name in the text → fall back to the hint's own
        non-generic value (incremental reload form)."""
        hint = {"action": "navigate", "target_type": "menu_item",
                "label": "header menu", "value": "⚙️Configuration"}
        out = bs._validate_and_fill_hint(hint, "Click the header menu")
        self.assertEqual(out["label"], "⚙️Configuration")

    def test_generic_label_with_generic_value_untouched(self):
        """Both label and value generic → no fabrication (empty kept)."""
        hint = {"action": "click", "target_type": "menu_item",
                "label": "header menu", "value": "menu"}
        out = bs._validate_and_fill_hint(hint, "Click the header menu")
        self.assertEqual(out["label"], "header menu")


# ── 6. Error-message verify canonicalization (task9d) ────────────────────────


class FieldErrorCanonicalizationTests(unittest.TestCase):
    """task9d rule 6 — "Verify an error message is displayed for 'X'"
    degraded to a literal text search ("Text not found: validation error
    message", Teams P19) must canonicalize to the engine's
    P-Fix-FieldErrorVisible shape."""

    def test_degraded_text_hint_canonicalized(self):
        hint = {
            "action": "verify",
            "target_type": "text",
            "value": "validation error message",
        }
        out = bs._validate_and_fill_hint(
            hint, "Verify an error message is displayed for 'Member email'"
        )
        self.assertEqual(out["target_type"], "form_field")
        self.assertEqual(out["label"], "Member email")
        self.assertEqual(out["assertion"]["operator"], "visible")
        self.assertEqual(out["assertion"]["expected"], "error")
        # Degraded generic search text must be dropped, not searched.
        self.assertEqual(out["value"], "")

    def test_label_parked_hint_overwritten(self):
        hint = {
            "action": "verify",
            "target_type": "text",
            "label": "an error message",
            "value": "validation error messages",
        }
        out = bs._validate_and_fill_hint(
            hint, "Check that a validation error message is shown for 'Email'"
        )
        self.assertEqual(out["target_type"], "form_field")
        self.assertEqual(out["label"], "Email")
        self.assertEqual(out["value"], "")

    def test_real_expected_value_survives(self):
        hint = {"action": "verify", "target_type": "text",
                "value": "Email is required"}
        out = bs._validate_and_fill_hint(
            hint, "Confirm an error message is displayed for 'Email'"
        )
        self.assertEqual(out["value"], "Email is required")

    def test_absence_check_skipped(self):
        """P24-D: "no error message is displayed" must NOT route into the
        error-PRESENCE assertion — a false pass would mask real validation
        failures."""
        hint = {"action": "verify", "target_type": "text",
                "label": "Email", "value": ""}
        out = bs._validate_and_fill_hint(
            hint, "Verify no error message is displayed for 'Email'"
        )
        self.assertEqual(out["target_type"], "text")
        self.assertNotIn("assertion", out)

    def test_non_error_verify_untouched(self):
        hint = {"action": "verify", "target_type": "text",
                "label": "Configurations"}
        out = bs._validate_and_fill_hint(hint, "Verify 'Configurations' text")
        self.assertEqual(out["target_type"], "text")
        self.assertNotIn("assertion", out)

    def test_non_verify_untouched(self):
        hint = {"action": "fill", "target_type": "input", "label": "Email"}
        out = bs._validate_and_fill_hint(
            hint, "Fill 'a@b.c' into the input field with label 'Email'"
        )
        self.assertEqual(out["target_type"], "input")

    def test_no_field_label_no_rewrite(self):
        """Without a quoted field there is no anchor for the field_error
        machinery — leave the hint as-is rather than guessing."""
        hint = {"action": "verify", "target_type": "text",
                "value": "error message"}
        out = bs._validate_and_fill_hint(
            hint, "Verify an error message is displayed"
        )
        self.assertEqual(out["target_type"], "text")


# ── 7. Success-toast verify canonicalization (task9d) ────────────────────────


class ToastCanonicalizationTests(unittest.TestCase):
    """task9d rule 7 — "Verify a success message or toast notification is
    displayed …" degraded to a sentence-length text search (P10 privileged)
    must canonicalize into the engine's toast machinery (P6 CSS locate +
    P11 soft-pass)."""

    def test_degraded_sentence_label_canonicalized(self):
        hint = {
            "action": "verify",
            "target_type": "text",
            "label": ("a success message or toast notification is displayed "
                      "confirming the submission"),
            "value": "",
        }
        out = bs._validate_and_fill_hint(
            hint,
            "Verify a success message or toast notification is displayed "
            "confirming the submission",
        )
        self.assertEqual(out["target_type"], "toast")
        self.assertEqual(out["label"], "")
        self.assertEqual(out["assertion"]["operator"], "visible")
        self.assertTrue(out["assertion"]["expected"])

    def test_confirmation_message_variant(self):
        hint = {"action": "verify", "target_type": "text", "value": ""}
        out = bs._validate_and_fill_hint(
            hint, "Check a confirmation message is shown"
        )
        self.assertEqual(out["target_type"], "toast")
        self.assertEqual(out["assertion"]["operator"], "visible")

    def test_disappear_text_maps_to_disappears(self):
        hint = {"action": "verify", "target_type": "text", "value": ""}
        out = bs._validate_and_fill_hint(
            hint, "Verify the success toast disappears after a few seconds"
        )
        self.assertEqual(out["target_type"], "toast")
        self.assertEqual(out["assertion"], {"operator": "disappears", "expected": True})

    def test_real_label_kept(self):
        """A short UI-ish label does not match the sentence pattern and is
        preserved for the toast text match."""
        hint = {"action": "verify", "target_type": "toast", "label": "Saved"}
        out = bs._validate_and_fill_hint(hint, "Verify 'Saved' toast is shown")
        self.assertEqual(out["label"], "Saved")
        self.assertEqual(out["assertion"]["operator"], "visible")

    def test_quoted_toast_label_not_hijacked(self):
        """task9d regression guard: bare "toast" inside a quoted label is a
        target reference, not an expectation sentence — the text verify must
        stay a text verify."""
        hint = {"action": "verify", "target_type": "text",
                "label": "Error toast"}
        out = bs._validate_and_fill_hint(hint, "Verify 'Error toast' text")
        self.assertEqual(out["target_type"], "text")
        self.assertNotIn("assertion", out)

    def test_negative_toast_verify_skipped(self):
        """Negative toast checks must not be rewritten into a positive
        visible assertion — that would false-pass wall/no-error checks."""
        hint = {"action": "verify", "target_type": "text", "value": ""}
        out = bs._validate_and_fill_hint(
            hint, "Verify no success message is displayed"
        )
        self.assertEqual(out["target_type"], "text")
        self.assertNotIn("assertion", out)

    def test_negative_polarity_hint_skipped(self):
        hint = {"action": "verify", "target_type": "text", "value": "",
                "expected": False}
        out = bs._validate_and_fill_hint(
            hint, "Verify a success message is displayed"
        )
        self.assertEqual(out["target_type"], "text")
        self.assertFalse(out["expected"])

    def test_non_toast_verify_untouched(self):
        hint = {"action": "verify", "target_type": "text",
                "label": "Configurations"}
        out = bs._validate_and_fill_hint(hint, "Verify 'Configurations' text")
        self.assertEqual(out["target_type"], "text")
        self.assertNotIn("assertion", out)

    def test_non_verify_untouched(self):
        hint = {"action": "click", "target_type": "button", "label": "Save"}
        out = bs._validate_and_fill_hint(hint, "Click 'Save' button")
        self.assertEqual(out["target_type"], "button")


class ToastDegradedLabelTests(unittest.TestCase):
    """task9d rerun evidence (2026-09-11): the carried hint's LABEL carries
    the expectation sentence ("success message") while the incremental action
    text is sparse — an empty-valued text verify cannot execute ("Text verify
    requires non-empty expected text"). The toast machinery must accept the
    label as the semantics source, and a pre-computed auto-dismiss polarity
    must survive the rewrite."""

    def test_degraded_label_canonicalized_to_toast(self):
        hint = {"action": "verify", "target_type": "text",
                "label": "success message", "value": None}
        out = bs._validate_and_fill_hint(hint, "Verify text ''")
        self.assertEqual(out["target_type"], "toast")
        self.assertEqual(out["label"], "")
        self.assertEqual(out["assertion"]["operator"], "visible")

    def test_disappears_polarity_preserved(self):
        """P10 evidence form: assertion.operator="disappears" was already
        computed; the sparse action text must not flip it to visible."""
        hint = {"action": "verify", "target_type": "text",
                "label": "success message", "value": None,
                "assertion": {"operator": "disappears", "expected": True}}
        out = bs._validate_and_fill_hint(hint, "Verify text ''")
        self.assertEqual(out["target_type"], "toast")
        self.assertEqual(out["assertion"], {"operator": "disappears", "expected": True})

    def test_negative_label_not_canonicalized(self):
        hint = {"action": "verify", "target_type": "text",
                "label": "no success message", "value": None}
        out = bs._validate_and_fill_hint(hint, "Verify text ''")
        self.assertEqual(out["target_type"], "text")
        self.assertNotIn("assertion", out)

    def test_valued_text_verify_not_hijacked(self):
        """A concrete expected value is authoritative — never rewrite a real
        text assertion into the structural toast check."""
        hint = {"action": "verify", "target_type": "text",
                "label": "success message", "value": "Saved successfully"}
        out = bs._validate_and_fill_hint(hint, "Verify text ''")
        self.assertEqual(out["target_type"], "text")
        self.assertEqual(out["value"], "Saved successfully")

    def test_empty_action_text_still_canonicalizes_degraded_toast(self):
        """P-Fix-EmptyTextDegradedValidate: the P10 hint's TestCaseDetail
        action text is EMPTY (why the fix never fired in the sweep) — the
        degraded canonicalization must not depend on the text."""
        hint = {"action": "verify", "target_type": "text",
                "label": "success message", "value": None,
                "assertion": {"operator": "disappears", "expected": True}}
        out = bs._validate_and_fill_hint(hint, "")
        self.assertEqual(out["target_type"], "toast")
        self.assertEqual(out["assertion"], {"operator": "disappears", "expected": True})

    def test_empty_action_text_leaves_healthy_hint_untouched(self):
        hint = {"action": "click", "target_type": "button", "label": "Save"}
        out = bs._validate_and_fill_hint(hint, "")
        self.assertEqual(out["target_type"], "button")
        self.assertEqual(out["label"], "Save")


# ── 8. Standardizer version stamping (P-Fix-StandardizerVersionGate) ─────────


class StandardizerVersionStampTests(unittest.TestCase):
    """The version stamp lets the runtime dirty-flag auto-refresh hints after
    a guard upgrade (instead of waiting for a manual hint_refresh_sweep)."""

    def test_stamp_covers_new_and_carried_entries(self):
        by_case = {
            101: [
                {"StepNo": 1, "Target": {"action": "click",
                                         "label": "Save"}},
                # carried entry with a STALE stamp must be overwritten
                {"StepNo": 2, "Target": {"action": "verify",
                                         "standardizer_version": 1}},
            ],
            102: [
                {"StepNo": 1, "Target": None},  # skipped, not counted
            ],
        }
        stamped = bs._stamp_standardizer_version(by_case)
        self.assertEqual(stamped, 2)
        self.assertEqual(
            by_case[101][0]["Target"]["standardizer_version"],
            bs.STANDARDIZER_VERSION,
        )
        self.assertEqual(
            by_case[101][1]["Target"]["standardizer_version"],
            bs.STANDARDIZER_VERSION,
        )
        self.assertNotIn("standardizer_version", by_case[102][0])

    def test_stamp_returns_zero_for_empty_input(self):
        self.assertEqual(bs._stamp_standardizer_version({}), 0)

    def test_resolve_conn_str_passthrough(self):
        self.assertEqual(bs._resolve_conn_str("Server=x;"), "Server=x;")

    def test_resolve_conn_str_falls_back_to_default(self):
        """P-Fix-ConnStrFallback: empty conn_str must resolve from
        case_importer.DEFAULT_CONN_STR (HARNESS_DB_CONN_STR). task9d
        evidence: the sweep chain passed "" and degraded the TSC to a
        skeleton even though the env var was set."""
        from semantic_harness._90_pipeline import case_importer
        with patch.object(case_importer, "DEFAULT_CONN_STR",
                          "Server=tcp:test,1433;Database=T;"):
            self.assertEqual(
                bs._resolve_conn_str(""),
                "Server=tcp:test,1433;Database=T;",
            )

    def test_resolve_conn_str_empty_when_unresolvable(self):
        from semantic_harness._90_pipeline import case_importer
        with patch.object(case_importer, "DEFAULT_CONN_STR", ""):
            self.assertEqual(bs._resolve_conn_str(""), "")


if __name__ == "__main__":
    unittest.main()
