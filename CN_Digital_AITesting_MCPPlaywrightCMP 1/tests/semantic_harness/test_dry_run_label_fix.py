r"""Tests for dry_run label extraction fixes — Task 3 (P1).

Covers the two failing dry_run cases from dry_run_report.json:

1. **Test Suite - Update Entity (P2)** — step 5 failed with
   ``verify target 's ' not in element_registry``.
   Root cause: ``_extract_quotes`` regex ``r"'([^']*)'"`` matched the
   apostrophe in "row's" as a quote delimiter, capturing ``'s '``
   (between "row's" and "'Test Case ID'") instead of the real label
   ``'Test Case ID'``.
   Fix: apostrophe-aware regex ``r"(?<!\w)'([^']+)'(?!\w)"`` (mirrors
   case_semantic_auditor's ``_QUOTED_TARGET_RE``).

2. **Test Suite - Delete Entity (P3)** — step 4 failed with
   ``click step has no quoted label``.
   Root cause: P3 confirm-action text was emitted WITHOUT quotes
   (``Click OK button in the confirmation dialog``) when the default
   confirm label "OK" was not in intent_hints. The unquoted form was
   originally chosen to avoid audit Check 2/10 false-positives, but
   mock_runner requires quoted labels for click steps.
   Fix: (a) scenario_templates.py always emits the quoted form
   (``Click 'OK' button in the confirmation dialog``); (b) mock_runner
   adds a "confirmation dialog" exception (mirrors audit Check 11);
   (c) audit Check 2/10 add the same exception so the quoted form
   doesn't fail the audit.

Per spec SubTask 3.5.
"""
from __future__ import annotations

import pytest

from semantic_harness._50_scenarios.scenario_templates import (
    scenario_p2_update_entity,
    scenario_p3_delete_entity,
)
from semantic_harness._65_dryrun.mock_runner import (
    _extract_quotes,
    _simulate_click,
    _simulate_verify,
    build_virtual_dom,
    run_case,
)
from semantic_harness._99_audit.case_semantic_auditor import (
    _check_action_labels_in_registry,
    _check_action_text_unambiguous,
    _check_label_matches_intent,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def test_suite_element_registry():
    """Element registry entries for the TestSuite page (route name).

    Mirrors the real element_registry.json entries used by the failing
    dry_run cases. Includes the 'Test Case ID' form_field (P2 verify
    target) and the 'Remove' button (P3 delete trigger). Confirmation
    dialog buttons ('OK'/'Confirm') are intentionally ABSENT — they
    are dynamic and not captured by static probes.
    """
    return [
        {"element_id": "e1", "page": "TestSuite", "label": "Test Case ID",
         "element_type": "form_field", "field_type": "text"},
        {"element_id": "e2", "page": "TestSuite", "label": "Remove",
         "element_type": "button"},
        {"element_id": "e3", "page": "TestSuite", "label": "Edit",
         "element_type": "button"},
        {"element_id": "e4", "page": "TestSuite", "label": "Save",
         "element_type": "button"},
        {"element_id": "e5", "page": "TestSuite", "label": "Test Case ID",
         "element_type": "table_column"},
    ]


@pytest.fixture
def test_suite_intents():
    """Intent_hints for the TestSuite page (route name).

    Mirrors the real intent_hints.json structure used by the failing
    dry_run cases. Note: NO 'OK'/'Confirm' click intent — confirmation
    dialog buttons are dynamic and not captured by intent_extractor.
    """
    return [
        {"action": "click", "label": "Remove", "label_type": "button"},
        {"action": "click", "label": "Edit", "label_type": "button"},
        {"action": "click", "label": "Save", "label_type": "button"},
        {"action": "fill", "label": "Test Case ID", "label_type": "form_item"},
        {"action": "verify", "label": "Test Case ID", "label_type": "table_column"},
    ]


# ── P2: Verify label truncation fix ────────────────────────────────────────

class TestP2VerifyLabelExtraction:
    """P2 Update Entity — verify step label extraction.

    Bug: ``Verify the row's 'Test Case ID' field equals 'updated_{timestamp}'``
    extracted ``'s '`` (between "row's" and "'Test Case ID'") instead of
    ``'Test Case ID'`` because the regex ``r"'([^']*)'"`` matched the
    apostrophe in "row's" as a quote delimiter.
    """

    def test_extract_quotes_skips_apostrophe_in_row_possessive(self):
        """Apostrophe in "row's" must NOT be captured as a quote delimiter.

        Before fix: ``['s ', 'Test Case ID', 'updated_{timestamp}']`` (3 quotes,
        first is the truncated ``'s '``).
        After fix: ``['Test Case ID', 'updated_{timestamp}']`` (2 quotes,
        apostrophe in "row's" is skipped).
        """
        action = "Verify the row's 'Test Case ID' field equals 'updated_{timestamp}'"
        quotes = _extract_quotes(action)
        # Apostrophe in "row's" must NOT produce a 's ' capture
        assert "s " not in quotes, (
            f"apostrophe in 'row\\'s' leaked into quotes: {quotes!r}"
        )
        # The real labels must be captured
        assert "Test Case ID" in quotes, (
            f"real label 'Test Case ID' missing from quotes: {quotes!r}"
        )
        assert "updated_{timestamp}" in quotes, (
            f"value 'updated_{{timestamp}}' missing from quotes: {quotes!r}"
        )

    def test_extract_quotes_returns_full_label_first(self):
        """First quoted string must be the field label, not a truncated fragment.

        mock_runner's _simulate_verify uses quotes[0] as the verify target.
        Before fix: quotes[0] = 's ' (truncated) → 's ' not in element_registry.
        After fix: quotes[0] = 'Test Case ID' (full label) → found in registry.
        """
        action = "Verify the row's 'Test Case ID' field equals 'updated_{timestamp}'"
        quotes = _extract_quotes(action)
        assert quotes[0] == "Test Case ID", (
            f"first quote must be 'Test Case ID' (the field label), "
            f"got {quotes[0]!r}"
        )

    def test_simulate_verify_passes_with_apostrophe_action(self, test_suite_element_registry):
        """Verify step with "row's" possessive must pass mock_run.

        Before fix: failed with "verify target 's ' not in element_registry".
        After fix: passes (extracts 'Test Case ID' which is in the registry).
        """
        dom = build_virtual_dom(test_suite_element_registry, page="TestSuite")
        step = {
            "action": "Verify the row's 'Test Case ID' field equals 'updated_{timestamp}'",
        }
        passed, cause = _simulate_verify(step, dom)
        assert passed is True, (
            f"verify step must pass after apostrophe-aware regex fix, "
            f"got cause={cause!r}"
        )

    def test_simulate_verify_fails_for_genuinely_missing_label(self, test_suite_element_registry):
        """Regression guard: verify step with a real missing label still fails.

        Ensures the apostrophe-aware regex didn't accidentally break the
        "label not in registry" detection.
        """
        dom = build_virtual_dom(test_suite_element_registry, page="TestSuite")
        step = {"action": "Verify the row's 'NonExistentField' field equals 'X'"}
        passed, cause = _simulate_verify(step, dom)
        assert passed is False, (
            "verify step with genuinely missing label must still fail"
        )
        assert "NonExistentField" in cause, (
            f"cause must mention the missing label, got {cause!r}"
        )

    def test_simulate_verify_passes_for_access_guard_message(self, test_suite_element_registry):
        """P-Fix-MockGuardAccess (2026-09-20): permission-guard messages are
        conditional runtime UI states no static census registers — verify
        steps targeting them must pass mock_run (non-blocking semantics).

        Evidence: P71-Guard cases '⚙️Configuration' / '👥 Teams' failed with
        "verify target 'No access to Configuration/Members' not in
        element_registry" because their pages register 0/3 elements and the
        keyword whitelist lacked 'access'. 'Users'/'Roles' passed only via
        fuzzy coincidence ('user' ⊂ 'no access to users').
        """
        # Empty DOM mirrors ConfigurationPage (not in registry at all).
        dom = build_virtual_dom(test_suite_element_registry, page="__NoSuchPage__")
        for guard_text in (
            "Verify the access guard message 'No access to Configuration' is displayed",
            "Verify the access guard message 'No access to Members' is displayed",
        ):
            step = {"action": guard_text}
            passed, cause = _simulate_verify(step, dom)
            assert passed is True, (
                f"access-guard verify must pass as a runtime concept, "
                f"got cause={cause!r} for {guard_text!r}"
            )

    def test_p2_scenario_step_5_has_correct_verify_action(self):
        """P2 scenario step 5 must use the row's-possessive verify format.

        Ensures the scenario template still emits the expected action text
        (the apostrophe is in the template, the regex fix handles it).
        """
        intents = [
            {"action": "click", "label": "Edit", "label_type": "button"},
            {"action": "click", "label": "Save", "label_type": "button"},
            {"action": "fill", "label": "Test Case ID", "label_type": "form_item"},
        ]
        steps = scenario_p2_update_entity("TestSuite", intents, [])
        # Find the verify step (step 5 in P2)
        verify_steps = [s for s in steps if s["action"].strip().lower().startswith("verify")]
        assert len(verify_steps) >= 1, "P2 must produce at least one verify step"
        # The verify step must contain "row's" possessive
        verify_action = verify_steps[0]["action"]
        assert "row's" in verify_action, (
            f"P2 verify step must use row's-possessive format, got: {verify_action!r}"
        )
        # And the field label must be quoted
        assert "'Test Case ID'" in verify_action, (
            f"P2 verify step must quote the field label, got: {verify_action!r}"
        )

    def test_p2_full_case_passes_mock_run(self, test_suite_element_registry):
        """Full P2 case must pass mock_run end-to-end.

        Before fix: step 5 failed with "verify target 's ' not in element_registry".
        After fix: all steps pass.
        """
        intents = [
            {"action": "click", "label": "Edit", "label_type": "button"},
            {"action": "click", "label": "Save", "label_type": "button"},
            {"action": "fill", "label": "Test Case ID", "label_type": "form_item"},
        ]
        steps = scenario_p2_update_entity("TestSuite", intents, [])
        case = {
            "case_name": "Test Suite - Update Entity (P2)",
            "page": "TestSuite",
            "steps": steps,
        }
        result = run_case(case, test_suite_element_registry)
        assert result.passed is True, (
            f"P2 case must pass mock_run after fix, "
            f"failed_step={result.failed_step}, root_cause={result.root_cause!r}"
        )


# ── P3: Click step missing quotes fix ──────────────────────────────────────

class TestP3ClickConfirmQuotedLabel:
    """P3 Delete Entity — click confirm step must use quoted label.

    Bug: When the default confirm label "OK" was not in intent_hints,
    the action text was emitted WITHOUT quotes
    (``Click OK button in the confirmation dialog``), causing mock_run
    to fail with "click step has no quoted label".
    Fix: (a) scenario always emits quoted form; (b) mock_runner skips
    element_registry lookup for "in the confirmation dialog" actions;
    (c) audit Check 2/10 skip these actions too.
    """

    def test_p3_scenario_step_4_always_uses_quoted_confirm_label(self):
        """P3 confirm step must ALWAYS use quoted label, even for default 'OK'.

        Before fix: ``Click OK button in the confirmation dialog`` (no quotes).
        After fix: ``Click 'OK' button in the confirmation dialog`` (quoted).
        """
        # Use params to trigger the scenario-first path with default "OK"
        # (no Confirm/OK/Yes/Remove/Delete/Submit in intents).
        params = {"delete_button": "Remove", "table_columns": ["Test Case ID"]}
        steps = scenario_p3_delete_entity(
            "TestSuite",
            [],  # intents — no confirm intent → default "OK" path
            [],  # rules
            params=params,  # type: ignore[arg-type]
        )
        # Find the confirm step (contains "in the confirmation dialog")
        confirm_steps = [
            s for s in steps if "in the confirmation dialog" in s["action"]
        ]
        assert len(confirm_steps) == 1, (
            f"P3 must produce exactly 1 confirm step, got {len(confirm_steps)}"
        )
        confirm_action = confirm_steps[0]["action"]
        # Must use quoted form: Click 'OK' button in the confirmation dialog
        assert "'OK'" in confirm_action, (
            f"P3 confirm step must use quoted label 'OK', got: {confirm_action!r}"
        )
        # Must NOT use the bare unquoted form
        assert "Click OK button" not in confirm_action, (
            f"P3 confirm step must NOT use unquoted 'Click OK button' form, "
            f"got: {confirm_action!r}"
        )

    def test_p3_scenario_with_real_confirm_label_uses_quoted_form(self):
        """P3 confirm step with a real confirm label in intents also uses quotes.

        Ensures the quoted form is used consistently for BOTH paths
        (default OK and real confirm label).
        """
        intents = [
            {"action": "click", "label": "Remove", "label_type": "button"},
            {"action": "click", "label": "Confirm", "label_type": "button"},
        ]
        steps = scenario_p3_delete_entity("TestSuite", intents, [])
        confirm_steps = [
            s for s in steps if "in the confirmation dialog" in s["action"]
        ]
        assert len(confirm_steps) == 1
        confirm_action = confirm_steps[0]["action"]
        assert "'Confirm'" in confirm_action, (
            f"P3 confirm step with real label must use 'Confirm' (quoted), "
            f"got: {confirm_action!r}"
        )

    def test_mock_run_skips_element_registry_for_confirmation_dialog(self, test_suite_element_registry):
        """mock_run must pass "in the confirmation dialog" click steps.

        Before fix: failed with "click step has no quoted label" (unquoted)
        OR "click target 'OK' not in element_registry" (quoted, but OK
        not in registry).
        After fix: passes because mock_run recognizes the confirmation
        dialog context and skips the element_registry lookup (mirrors
        audit Check 11's exception).
        """
        dom = build_virtual_dom(test_suite_element_registry, page="TestSuite")
        step = {"action": "Click 'OK' button in the confirmation dialog"}
        passed, cause = _simulate_click(step, dom)
        assert passed is True, (
            f"confirmation dialog click must pass (dynamic button), "
            f"got cause={cause!r}"
        )

    def test_mock_run_confirmation_dialog_exception_only_for_click(self, test_suite_element_registry):
        """Regression guard: the confirmation dialog exception is click-only.

        A verify step mentioning "in the confirmation dialog" must NOT
        trigger the click exception — it must still go through normal
        verify processing.
        """
        dom = build_virtual_dom(test_suite_element_registry, page="TestSuite")
        # Verify step mentioning confirmation dialog — must NOT use the
        # click exception. It should go through _simulate_verify, which
        # extracts quotes and looks up the label.
        step = {"action": "Verify the confirmation dialog displays the target name 'AutoTest'"}
        # This verify step has "row containing" / "new row" pattern? No.
        # It has a quoted value 'AutoTest' which is NOT in element_registry.
        # So _simulate_verify should fail with "verify target 'AutoTest' not in element_registry".
        from semantic_harness._65_dryrun.mock_runner import _simulate_verify
        passed, cause = _simulate_verify(step, dom)
        # AutoTest is a value, not a label — should fail (not skipped by
        # the click exception).
        assert passed is False, (
            "verify step with confirmation dialog mention must NOT use "
            "the click exception — it must go through normal verify processing"
        )

    def test_p3_full_case_passes_mock_run(self, test_suite_element_registry):
        """Full P3 case must pass mock_run end-to-end.

        Before fix: step 4 failed with "click step has no quoted label".
        After fix: all steps pass.
        """
        params = {"delete_button": "Remove", "table_columns": ["Test Case ID"]}
        steps = scenario_p3_delete_entity(
            "TestSuite",
            [],  # intents — sparse intents → default "OK" confirm label
            [],  # rules
            params=params,  # type: ignore[arg-type]
        )
        case = {
            "case_name": "Test Suite - Delete Entity (P3)",
            "page": "TestSuite",
            "steps": steps,
        }
        result = run_case(case, test_suite_element_registry)
        assert result.passed is True, (
            f"P3 case must pass mock_run after fix, "
            f"failed_step={result.failed_step}, root_cause={result.root_cause!r}"
        )


# ── Audit Check 2/10/11 exceptions for confirmation dialog ─────────────────

class TestAuditConfirmationDialogExceptions:
    """Audit Check 2/10/11 must skip "in the confirmation dialog" actions.

    Ensures the quoted form ``Click 'OK' button in the confirmation dialog``
    doesn't fail audit Check 2 (label_matches_intent) or Check 10
    (action_labels_in_registry) when "OK" is not in page_intents.
    Mirrors the existing Check 11 exception.
    """

    def test_check_2_passes_for_confirmation_dialog_click_with_missing_label(self, test_suite_intents):
        """Check 2 must pass for confirmation dialog click even when label is not in intents.

        Before fix: would fail with "Label(s) ['OK'] not in static intent_hints".
        After fix: passes (confirmation dialog buttons are dynamic).
        """
        action = "Click 'OK' button in the confirmation dialog"
        passed, msg, is_warning = _check_label_matches_intent(
            action, test_suite_intents, extracted_label="OK"
        )
        assert passed is True, (
            f"Check 2 must pass for confirmation dialog click, "
            f"got msg={msg!r}"
        )

    def test_check_10_passes_for_confirmation_dialog_click_with_missing_label(self, test_suite_intents):
        """Check 10 must pass for confirmation dialog click even when label is not in intents.

        Before fix: would fail with "Label(s) ['OK'] not in static label_registry".
        After fix: passes (mirrors Check 2/11 exception).
        """
        action = "Click 'OK' button in the confirmation dialog"
        passed, msg, is_warning = _check_action_labels_in_registry(
            action, test_suite_intents, extracted_label="OK"
        )
        assert passed is True, (
            f"Check 10 must pass for confirmation dialog click, "
            f"got msg={msg!r}"
        )

    def test_check_11_passes_for_confirmation_dialog_click(self):
        """Check 11 must pass for confirmation dialog click (existing exception).

        Regression guard: the Check 11 exception for "in the confirmation
        dialog" was already in place before Task 3. Ensures it still works.
        """
        action = "Click 'OK' button in the confirmation dialog"
        passed, msg = _check_action_text_unambiguous(action)
        assert passed is True, (
            f"Check 11 must pass for confirmation dialog click, "
            f"got msg={msg!r}"
        )

    def test_check_2_still_fails_for_normal_click_with_missing_label(self, test_suite_intents):
        """Regression guard: Check 2 still fails for normal click with missing label.

        Ensures the confirmation dialog exception didn't accidentally
        silence all missing-label failures.
        """
        action = "Click 'NonExistentButton' button"
        passed, msg, is_warning = _check_label_matches_intent(
            action, test_suite_intents, extracted_label="NonExistentButton"
        )
        assert passed is False, (
            "Check 2 must still fail for normal click with missing label "
            "(only confirmation dialog clicks are exempted)"
        )

    def test_check_10_still_fails_for_normal_click_with_missing_label(self, test_suite_intents):
        """Regression guard: Check 10 still fails for normal click with missing label."""
        action = "Click 'NonExistentButton' button"
        passed, msg, is_warning = _check_action_labels_in_registry(
            action, test_suite_intents, extracted_label="NonExistentButton"
        )
        assert passed is False, (
            "Check 10 must still fail for normal click with missing label "
            "(only confirmation dialog clicks are exempted)"
        )


# ── Regression: existing _extract_quotes behavior ──────────────────────────

class TestExtractQuotesRegression:
    """Regression guards: ensure the apostrophe-aware regex didn't break
    existing quote extraction behavior for normal action texts.
    """

    def test_simple_quoted_label(self):
        """Simple quoted label ``'Save'`` is still extracted."""
        assert _extract_quotes("Click 'Save' button") == ["Save"]

    def test_two_quoted_strings(self):
        """Two quoted strings (value + label) are both extracted."""
        quotes = _extract_quotes("Fill 'value' into input field 'UserName'")
        assert quotes == ["value", "UserName"]

    def test_no_quotes_returns_empty(self):
        """No quotes in action text → empty list."""
        assert _extract_quotes("Click the button") == []

    def test_empty_quotes_not_matched(self):
        """Empty quotes ``''`` are NOT matched (regex uses ``[^']+``).

        This is intentional — empty labels are not useful and should be
        treated as "no label found". Before the fix, ``r"'([^']*)'"``
        would match empty quotes (capturing empty string).
        """
        assert _extract_quotes("Click '' button") == []

    def test_multiple_apostrophes_in_text(self):
        """Multiple apostrophes in text are all skipped, real quotes extracted.

        E.g., "Verify the user's account's 'Status' field equals 'Active'"
        should extract ['Status', 'Active'], not ['s account', 's ', ...].
        """
        action = "Verify the user's account's 'Status' field equals 'Active'"
        quotes = _extract_quotes(action)
        assert quotes == ["Status", "Active"], (
            f"multiple apostrophes must all be skipped, got: {quotes!r}"
        )

    def test_quoted_string_at_start_of_text(self):
        """Quoted string at the start of text is still extracted."""
        # First quote is at position 0 — preceded by nothing (start of string),
        # which passes the (?<!\w) lookbehind.
        assert _extract_quotes("'UserName' field is displayed") == ["UserName"]

    def test_quoted_string_at_end_of_text(self):
        """Quoted string at the end of text is still extracted."""
        # Last quote is at the end — followed by nothing (end of string),
        # which passes the (?!\w) lookahead.
        assert _extract_quotes("Fill 'UserName'") == ["UserName"]
