"""Runtime contract tests for Stage A generator output alignment.

Promotes 6 consistency-spec breakpoints from paper checks to CI-enforced
runtime tests. Validates that ``_build_navigate_step``,
``_build_verify_step``, and ``_build_select_row_step`` in
``case_matrix_generators.py`` emit ``intent_hint`` dicts whose field
shape matches the contract consumed by Stage B (Standardize LLM) and
Stage C (executor).

Spec: harness-semantic-layer-integration-consistency P5 (Task 3)

Breakpoints covered:
  1. navigate step  → intent_hint.action == "navigate"
  2. navigate step  → target.type == "menu_item"
  3. navigate step  → wait_navigation is True
  4. verify step   → assertion.type field present
  5. select_row step → target.type == "cell"

These tests call the REAL builder methods (not static CONTRACT_CASES) so
any drift in generator output is caught at CI time, not at dry-run.
"""
from __future__ import annotations

import pytest

from semantic_harness._60_generator.case_matrix_generators import (
    DomainA,
    DomainGenerator,
)


# ── Autouse fixture: disable Pre-Generation Target Validation Gate ─────────
# Same isolation pattern as test_case_matrix_generators.py: patch
# _load_test_points_label_index to return empty dict so the gate fails-open
# (returns True for all labels). This isolates builder contract logic from
# test_points.json content — we are testing field SHAPE, not label validity.
@pytest.fixture(autouse=True)
def _disable_target_validation_gate():
    """Disable the Pre-Generation Target Validation Gate for all tests."""
    from unittest.mock import patch
    with patch(
        "semantic_harness._60_generator.element_case_builder."
        "_load_test_points_label_index",
        return_value={},
    ):
        yield


# ── Shared builder instance ────────────────────────────────────────────────
# DomainA is a concrete subclass of DomainGenerator; the builder methods under
# test live on the base class and are stateless w.r.t. domain identity, so a
# single instance is reused across tests.
@pytest.fixture(scope="module")
def builder() -> DomainGenerator:
    return DomainA()


# ── Breakpoint 1-3: navigate step contract ─────────────────────────────────


class TestNavigateStepContract:
    """Validate the 3 navigate-step breakpoints via _build_navigate_step."""

    def test_breakpoint1_action_is_navigate(self, builder):
        """Breakpoint 1: navigate step intent_hint.action == 'navigate'.

        Stage A must emit action='navigate' (NOT 'click') so the Stage C
        page_template SPA-wait branch (wait_navigation) fires. A drift to
        'click' would skip the SPA load wait and cause flaky verify failures.
        """
        step = builder._build_navigate_step(1, "Library", "Test Case Library")
        intent = step["intent_hint"]
        assert intent.get("action") == "navigate", (
            f"Breakpoint 1 violated: navigate step action should be 'navigate', "
            f"got {intent.get('action')!r}"
        )

    def test_breakpoint2_target_type_is_menu_item(self, builder):
        """Breakpoint 2: navigate step target.type == 'menu_item'.

        Stage C page_template routes on _target_type; 'menu_item' triggers
        the header-menu click path. A drift to 'menu' / 'link' would fall
        into the wrong template branch and miss the menu click.
        """
        step = builder._build_navigate_step(1, "Library", "Test Case Library")
        target = step["intent_hint"].get("target", {})
        assert target.get("type") == "menu_item", (
            f"Breakpoint 2 violated: navigate step target.type should be "
            f"'menu_item', got {target.get('type')!r}"
        )

    def test_breakpoint3_wait_navigation_is_true(self, builder):
        """Breakpoint 3: navigate step has wait_navigation == True.

        Without this flag, Stage C executor treats navigation as an
        instantaneous click and proceeds to verify before the SPA loads
        the new page → false-negative verify failures.
        """
        step = builder._build_navigate_step(1, "Library", "Test Case Library")
        intent = step["intent_hint"]
        assert "wait_navigation" in intent, (
            "Breakpoint 3 violated: navigate step missing 'wait_navigation' field"
        )
        assert intent["wait_navigation"] is True, (
            f"Breakpoint 3 violated: wait_navigation should be True, "
            f"got {intent['wait_navigation']!r}"
        )

    def test_navigate_step_all_three_breakpoints_together(self, builder):
        """All 3 navigate breakpoints hold on a single built step.

        Guards against a partial fix that satisfies one breakpoint while
        regressing another (e.g., setting action='navigate' but dropping
        wait_navigation).
        """
        step = builder._build_navigate_step(1, "Site", "Test Suite")
        intent = step["intent_hint"]
        assert intent.get("action") == "navigate"
        assert intent.get("target", {}).get("type") == "menu_item"
        assert intent.get("wait_navigation") is True

    def test_navigate_step_generic_fallback_still_satisfies_contract(self, builder):
        """The generic 'Navigate to {page} page' fallback (no nav menu entry)
        must ALSO satisfy Breakpoints 1-3 — the executor relies on the same
        field shape regardless of whether a real menu click exists.
        """
        # "NonExistentPage" has no nav menu entry → generic fallback path.
        step = builder._build_navigate_step(1, "NonExistentPageXYZ")
        intent = step["intent_hint"]
        assert intent.get("action") == "navigate"
        assert intent.get("target", {}).get("type") == "menu_item"
        assert intent.get("wait_navigation") is True


# ── Breakpoint 4: verify step contract ─────────────────────────────────────


class TestVerifyStepContract:
    """Validate Breakpoint 4 via _build_verify_step."""

    def test_breakpoint4_has_assertion_type(self, builder):
        """Breakpoint 4: verify step intent_hint.assertion.type present.

        Stage C executor dispatches on assertion.type (visible/text/...).
        A missing assertion.type makes the verify step a no-op → the case
        passes without actually verifying anything (false positive).
        """
        step = builder._build_verify_step(2, "Dashboard", "Dashboard is visible")
        intent = step["intent_hint"]
        assertion = intent.get("assertion", {})
        assert "type" in assertion, (
            f"Breakpoint 4 violated: verify step missing assertion.type, "
            f"intent_hint={intent!r}"
        )
        assert assertion["type"], (
            f"Breakpoint 4 violated: assertion.type is empty/falsy, "
            f"got {assertion['type']!r}"
        )

    def test_verify_step_action_is_verify(self, builder):
        """Sanity: verify step action verb is 'verify' (not 'check'/'assert').

        The Stage C page_template _action chain only has a 'verify' branch;
        any other verb falls through to the error else-block.
        """
        step = builder._build_verify_step(2, "Dashboard", "Dashboard is visible")
        assert step["intent_hint"].get("action") == "verify"

    def test_verify_step_assertion_type_is_visible(self, builder):
        """The default assertion.type emitted by _build_verify_step is 'visible'.

        Guards against a drift to 'present'/'exists' which the executor's
        assertion dispatcher does not recognize.
        """
        step = builder._build_verify_step(2, "Dashboard", "Dashboard is visible")
        assertion = step["intent_hint"].get("assertion", {})
        assert assertion.get("type") == "visible", (
            f"Expected assertion.type='visible', got {assertion.get('type')!r}"
        )


# ── Breakpoint 5: select_row step contract ─────────────────────────────────


class TestSelectRowStepContract:
    """Validate Breakpoint 5 via _build_select_row_step."""

    def test_breakpoint5_target_type_is_cell(self, builder):
        """Breakpoint 5: select_row step target.type == 'cell'.

        Stage C table_template has NO 'row' branch — only 'cell'. A drift
        to target.type='row' would cause the executor to hit the error
        else-block and fail every select-row step.
        """
        # Call without page_name → legacy path, always returns a step
        # (does not depend on snapshot/table presence).
        step = builder._build_select_row_step(2, row_label="first row")
        assert step is not None, "select_row step should not be None without page_name"
        target = step["intent_hint"].get("target", {})
        assert target.get("type") == "cell", (
            f"Breakpoint 5 violated: select_row target.type should be 'cell', "
            f"got {target.get('type')!r}"
        )

    def test_select_row_step_action_is_click(self, builder):
        """Sanity: select_row step uses action='click' (P-Fix-Topic3).

        dry_run_audit Check 1 (verb_matches_intent) validates the action
        verb against page_intents. 'select' has no matching intent, but
        'click' does — so the builder emits 'click' while preserving the
        select-row semantic in expectation text.
        """
        step = builder._build_select_row_step(2, row_label="first row")
        intent = step["intent_hint"]
        assert intent.get("action") == "click", (
            f"Expected action='click' for select_row step, got {intent.get('action')!r}"
        )

    def test_select_row_positional_label_clears_target_label(self, builder):
        """Positional phrase 'first row' → target.label is None + row_spec set.

        DOM has no element whose visible text is literally "first row" —
        keeping target.label='first row' would cause the executor to search
        for a non-existent element. The builder must clear label and move
        the positional word into semantic_locator.row_spec.
        """
        step = builder._build_select_row_step(2, row_label="first row")
        target = step["intent_hint"].get("target", {})
        assert target.get("label") is None, (
            f"Positional 'first row' should clear target.label, got {target.get('label')!r}"
        )
        locator = target.get("semantic_locator", {})
        assert locator.get("row_spec") == "first", (
            f"Expected row_spec='first', got {locator.get('row_spec')!r}"
        )


# ── P-Fix-ToastAssertionExpected (2026-09-13) ───────────────────────────────

class TestToastAssertionExpectedKey:
    """Operator-carrying toast assertions must keep the 'expected' key.

    The import-boundary contract rule ``intent_hints_required_fields``
    (stage_contracts.py) fails the pipeline with an ERROR-severity
    violation on ``{operator: X}`` without ``expected``. Evidence:
    dealforce rerun 2026-09-12 — ``_canonicalize_toast_hint`` wrote
    ``{operator: disappears}`` (no expected) → 1 error blocked
    import_postprocess (exit code 1) although the import itself succeeded.
    """

    @staticmethod
    def _canonicalize(hint: dict, action_text: str) -> dict:
        from semantic_harness._65_dryrun.batch_standardizer import (
            _canonicalize_toast_hint,
        )
        _canonicalize_toast_hint(hint, action_text)
        return hint

    def test_auto_dismiss_assertion_keeps_expected(self):
        """Auto-dismiss toast: {operator: disappears, expected: True}."""
        hint = {"action": "verify", "target_type": "toast", "label": ""}
        out = self._canonicalize(
            hint,
            "Verify the success message disappears after a short delay (toast auto-dismiss)",
        )
        assertion = out["assertion"]
        assert assertion == {"operator": "disappears", "expected": True}, (
            f"canonical disappears assertion drifted: {assertion!r}"
        )

    def test_presence_assertion_keeps_expected(self):
        """Presence toast: {operator: visible, expected: True} (regression)."""
        hint = {"action": "verify", "target_type": "toast", "label": ""}
        out = self._canonicalize(hint, "Verify a success toast is displayed")
        assertion = out["assertion"]
        assert assertion == {"operator": "visible", "expected": True}, (
            f"canonical visible assertion drifted: {assertion!r}"
        )

    def test_negative_toast_polarity_untouched(self):
        """Negative toast ('does NOT disappear') must keep expected=False."""
        hint = {
            "action": "verify",
            "target_type": "toast",
            "label": "",
            "expected": False,
            "assertion": {"operator": "disappears", "expected": False},
        }
        out = self._canonicalize(
            hint,
            "Verify the error toast does NOT disappear within the timeout",
        )
        assertion = out["assertion"]
        assert assertion == {"operator": "disappears", "expected": False}, (
            f"negative polarity must be preserved, got: {assertion!r}"
        )

    def test_canonical_assertions_pass_contract_rule(self):
        """Both canonical forms produce ZERO contract violations end-to-end."""
        from semantic_harness._90_pipeline.stage_contracts import (
            _check_intent_hints_required_fields,
        )

        auto = self._canonicalize(
            {"action": "verify", "target_type": "toast", "label": ""},
            "Verify the success message disappears after a short delay (toast auto-dismiss)",
        )
        pres = self._canonicalize(
            {"action": "verify", "target_type": "toast", "label": ""},
            "Verify a success toast is displayed",
        )
        cases = [
            {"case_name": "Auto Toast", "steps": [{"step_no": 1, "intent_hint": auto}]},
            {"case_name": "Presence Toast", "steps": [{"step_no": 1, "intent_hint": pres}]},
        ]
        violations = _check_intent_hints_required_fields(
            cases, __import__("pathlib").Path("generated_cases_v2_resolved.json"), {},
        )
        assert violations == [], (
            f"canonical toast assertions must pass the import contract, got: "
            f"{[v['detail'] for v in violations]}"
        )


class TestGuardAbsenceHintCanonicalize:
    """P71-Guard: empty-label absence verifies must get a searchable phrase.

    Evidence (dealforce 2026-09-17): the LLM hint for step3 "Verify the page
    shows no interactive form inputs and no action buttons …" persisted as
    ``{target_type: form_field, label: "", expected: False}`` on
    Users/Teams/Roles. verify_intent synthesized ``{type: visible,
    expected: True}`` (negative polarity lost, no search text) and the
    runtime failed with "Element '' should be visible but is not visible",
    while the DictionaryPage case whose hint carried label
    "interactive form inputs and action buttons" passed via the text
    negation path.
    """

    ACTION = (
        "Verify the page shows no interactive form inputs and no action "
        "buttons (only the access guard screen)"
    )

    @staticmethod
    def _canonicalize(hint: dict, action_text: str) -> dict:
        from semantic_harness._65_dryrun.batch_standardizer import (
            _canonicalize_guard_absence_hint,
        )
        _canonicalize_guard_absence_hint(hint, action_text)
        return hint

    def test_degraded_hint_gets_derived_label(self):
        """Empty-label form_field hint → label filled, expected=False kept."""
        hint = {
            "context": "page",
            "action": "verify",
            "target_type": "form_field",
            "label": "",
            "value": "",
            "expected": False,
        }
        out = self._canonicalize(hint, self.ACTION)
        assert out["label"] == (
            "interactive form inputs and action buttons"
        ), f"derived label drifted: {out['label']!r}"
        assert out["expected"] is False
        assert "assertion" not in out

    def test_contradictory_assertion_block_dropped(self):
        """A positive visible block riding along must be dropped."""
        hint = {
            "action": "verify",
            "target_type": "form_field",
            "label": "",
            "expected": False,
            "assertion": {"operator": "visible", "expected": True},
        }
        out = self._canonicalize(hint, self.ACTION)
        assert out["label"] == "interactive form inputs and action buttons"
        assert out["expected"] is False
        assert "assertion" not in out, (
            f"contradictory assertion must be dropped, got: {out['assertion']!r}"
        )

    def test_healthy_hint_untouched(self):
        """DictionaryPage regression guard: label already set → no rewrite."""
        hint = {
            "action": "verify",
            "target_type": "form_field",
            "label": "interactive form inputs and action buttons",
            "expected": False,
        }
        out = self._canonicalize(hint, self.ACTION)
        assert out == {
            "action": "verify",
            "target_type": "form_field",
            "label": "interactive form inputs and action buttons",
            "expected": False,
        }

    def test_non_absence_verify_untouched(self):
        """Plain verify without 'shows no X and no Y' must not be rewritten."""
        hint = {"action": "verify", "target_type": "text", "label": ""}
        out = self._canonicalize(
            hint, "Verify the table shows at least 1 row containing 'wall'",
        )
        assert out["label"] == ""
        assert "expected" not in out

    # ── P71-Roles (2026-09-19): second degraded form ──────────────────────

    ROLES_ACTION = (
        "Verify the page does not display interactive form inputs or action "
        "buttons (only the access guard screen is shown)"
    )

    def test_roles_parenthetical_label_rederived(self):
        """Non-empty positive-polarity label from the parenthetical is wrong.

        DB evidence (Roles P71, 2026-09-19): hint persisted as
        ``{label: 'access guard screen', expected: True, assertion:
        {operator: visible, expected: true}}`` — the runtime ran a positive
        visibility check on a nonexistent element ("Element 'access guard
        screen' should be visible but is not visible"). The canonical
        "<X> and <Y>" phrase from the step text must win.
        """
        hint = {
            "action": "verify",
            "target_type": "form_field",
            "label": "access guard screen",
            "expected": True,
            "assertion": {"operator": "visible", "expected": True},
        }
        out = self._canonicalize(hint, self.ROLES_ACTION)
        assert out["label"] == "interactive form inputs and action buttons", (
            f"parenthetical label must be re-derived, got: {out['label']!r}"
        )
        assert out["expected"] is False
        assert "assertion" not in out, (
            f"contradictory assertion must be dropped, got: {out['assertion']!r}"
        )

    def test_does_not_display_empty_label_form(self):
        """'does not display X or Y' alternate wording derives the label."""
        hint = {
            "action": "verify",
            "target_type": "form_field",
            "label": "",
            "expected": False,
        }
        out = self._canonicalize(hint, self.ROLES_ACTION)
        assert out["label"] == "interactive form inputs and action buttons"
        assert out["expected"] is False
        assert "assertion" not in out

    def test_polarity_pattern_matches_does_not_display(self):
        """_enforce_verify_polarity treats 'does not display' as negative."""
        from semantic_harness._65_dryrun.batch_standardizer import (
            _enforce_verify_polarity,
        )
        hint = {
            "action": "verify",
            "label": "access guard screen",
            "expected": True,
            "assertion": {"operator": "visible", "expected": True},
        }
        _enforce_verify_polarity(hint, self.ROLES_ACTION)
        assert hint["expected"] is False, (
            "'does not display' text must force flat expected=False"
        )
        assert hint["assertion"]["expected"] is False, (
            "contradictory positive assertion block must be neutralized"
        )

    def test_canonical_hint_passes_contract_rule(self):
        """Rewritten hint produces ZERO import-contract violations."""
        from semantic_harness._90_pipeline.stage_contracts import (
            _check_intent_hints_required_fields,
        )

        out = self._canonicalize(
            {
                "context": "page",
                "action": "verify",
                "target_type": "form_field",
                "label": "",
                "value": "",
                "expected": False,
            },
            self.ACTION,
        )
        cases = [
            {
                "case_name": "Guard Absence",
                "steps": [{"step_no": 1, "intent_hint": out}],
            },
        ]
        violations = _check_intent_hints_required_fields(
            cases, __import__("pathlib").Path("generated_cases_v2_resolved.json"), {},
        )
        assert violations == [], (
            f"canonical guard-absence hint must pass the import contract, "
            f"got: {[v['detail'] for v in violations]}"
        )
