"""Unit tests for supervision_gate.py (Phase V — spec §13.5, §13.6, §9.1).

Covers all 12 supervision checks + case splitting + SupervisionReport.
"""
from __future__ import annotations

import pytest

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule, RuleCoverage
from semantic_harness._70_supervision.supervision_gate import (
    CheckResult,
    SupervisionReport,
    _extract_element_labels,
    check_1_navigation,
    check_10_rule_coverage,
    check_11_page_coverage,
    check_12_element_existence,
    check_20_dna_id_exists,
    check_2_core_steps,
    check_3_verify_exists,
    check_4_min_step_count,
    check_5_max_step_count,
    check_6_verify_ratio,
    check_7_english_only,
    check_8_single_clause,
    check_9_forbidden_verbs,
    run_supervision_gate,
    split_case_at_boundaries,
)


# ── Test fixtures ────────────────────────────────────────────────────────────

def _step(
    step_no: int,
    action: str,
    covers_rules: list | None = None,
) -> dict:
    """Build a minimal step dict for tests."""
    return {
        "step_no": step_no,
        "action": action,
        "expected": "",
        "scenario_id": "P1",
        "scenario_name": "Test",
        "covers_rules": list(covers_rules) if covers_rules else [],
    }


def _case(
    steps: list,
    *,
    case_name: str = "Test Case",
    page: str = "TestPage",
    scenario_id: str = "P1",
    covers_rules: list | None = None,
) -> dict:
    """Build a minimal case dict for tests."""
    return {
        "case_name": case_name,
        "scenario_id": scenario_id,
        "scenario_name": "Test",
        "steps": steps,
        "page": page,
        "covers_rules": list(covers_rules) if covers_rules else [],
        "module": "",
    }


def _valid_case(
    *,
    case_name: str = "Valid Case",
    page: str = "TestPage",
    covers_rules: list | None = None,
) -> dict:
    """Build a case that passes most checks (baseline for negative tests).

    Uses scenario_id="P8" (Chained Navigation, min 4 steps) so check 2
    (core steps complete) passes with 5 steps. Check 12 (element existence)
    depends on the snapshot/intent_hints provided by the caller — the
    baseline case references "Home", "Add", "Name", "Save" elements.
    """
    steps = [
        _step(1, "Click header menu 'Home'"),
        _step(2, "Click 'Add' button"),
        _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
        _step(4, "Click 'Save' button"),
        _step(5, "Verify the new row appears in the table"),
    ]
    return _case(steps, case_name=case_name, page=page, covers_rules=covers_rules,
                 scenario_id="P8")


def _rule(
    rule_id: str = "R-001",
    severity: str = "critical",
    source_file: str = "src/Test.tsx",
) -> BusinessRule:
    """Build a minimal BusinessRule for tests."""
    return BusinessRule(
        id=rule_id,
        source="ast",
        source_file=source_file,
        condition="x === ''",
        action="setError('error')",
        type="validation",
        severity=severity,
        dependencies=["x"],
        coverage=RuleCoverage(triggered_by="fill empty", verified_by="check error"),
    )


# ── Check 1: Navigation step exists ──────────────────────────────────────────

class TestCheck1Navigation:
    def test_case_without_navigate_first_step_is_rejected(self):
        """First step is NOT a navigation step → REJECT."""
        steps = [
            _step(1, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(2, "Click 'Save' button"),
            _step(3, "Verify the form is saved"),
            _step(4, "Verify the row appears"),
        ]
        case = _case(steps)
        result = check_1_navigation([case])
        assert not result.passed
        assert result.severity == "reject"
        assert len(result.failed_cases) == 1

    def test_case_with_navigate_first_step_passes(self):
        """First step IS a navigation step → PASS."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Verify the form appears"),
            _step(4, "Verify the field is visible"),
        ]
        case = _case(steps)
        result = check_1_navigation([case])
        assert result.passed
        assert result.severity == "reject"
        assert result.failed_cases == []


# ── Check 3: Verify step exists ──────────────────────────────────────────────

class TestCheck3VerifyExists:
    def test_case_without_verify_is_rejected(self):
        """No verify step → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Click 'Save' button"),
        ]
        case = _case(steps)
        result = check_3_verify_exists([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_case_with_verify_passes(self):
        """Has at least 1 verify step → PASS."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_3_verify_exists([case])
        assert result.passed


# ── Check 4: Min step count (>=4) ────────────────────────────────────────────

class TestCheck4MinStepCount:
    def test_case_with_3_steps_is_rejected(self):
        """3 steps < 4 → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Verify the form appears"),
        ]
        case = _case(steps)
        result = check_4_min_step_count([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_case_with_4_steps_passes(self):
        """4 steps = 4 → PASS."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form appears"),
        ]
        case = _case(steps)
        result = check_4_min_step_count([case])
        assert result.passed

    # Min-step unification (2026-09-12): boundary cases are no longer
    # exempt from the min-step rules. The generator emits a 4-step
    # non-Modal case (nav/fill/verify/recovery-fill), so a 3-step
    # boundary case is a generation bug and must be rejected.

    def test_boundary_case_with_3_steps_rejected_in_check_4(self):
        """3-step boundary triple (source=boundary_expansion) → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Fill '' into the input field with label or placeholder 'Name'"),
            _step(3, "Verify the validation error appears"),
        ]
        case = _case(steps, case_name="[Boundary] form on TestPage - empty_input #0")
        case["source"] = "boundary_expansion"
        result = check_4_min_step_count([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_boundary_case_with_3_steps_rejected_in_check_2(self):
        """3-step boundary triple (template_type=boundary) → check 2 REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Fill '' into the input field with label or placeholder 'Name'"),
            _step(3, "Verify the validation error appears"),
        ]
        case = _case(
            steps,
            case_name="[Boundary] form on TestPage - empty_input #0",
            # Unknown scenario_id → the global 4-step floor applies.
            scenario_id="",
        )
        result = check_2_core_steps([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_boundary_case_with_4_steps_passes(self):
        """4-step boundary case (nav/fill/verify/recovery-fill) → PASS."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Fill '' into the input field with label or placeholder 'Name'"),
            _step(3, "Verify the validation error appears"),
            _step(4, "Fill 'Name' with a valid value"),
        ]
        case = _case(
            steps,
            case_name="[Boundary] form on TestPage - empty_input #0",
            # Unknown scenario_id → the global 4-step floor applies.
            scenario_id="",
        )
        case["source"] = "boundary_expansion"
        result = check_2_core_steps([case])
        assert result.passed
        result = check_4_min_step_count([case])
        assert result.passed

    def test_non_boundary_3_step_case_still_rejected(self):
        """A 3-step NON-boundary case is still rejected by check 4."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Verify the form appears"),
        ]
        case = _case(steps)
        result = check_4_min_step_count([case])
        assert not result.passed


# ── Check 5: Max step count (<=20) ───────────────────────────────────────────

class TestCheck5MaxStepCount:
    def test_case_with_25_steps_is_rejected(self):
        """25 steps > 20 → REJECT (split needed)."""
        steps = [_step(i, f"Click 'Button{i}' button") for i in range(1, 26)]
        # Add a verify step to make it valid for other checks
        steps[24] = _step(25, "Verify all buttons clicked")
        case = _case(steps)
        result = check_5_max_step_count([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_case_with_20_steps_passes(self):
        """20 steps = 20 → PASS."""
        steps = [_step(i, f"Click 'Button{i}' button") for i in range(1, 21)]
        steps[19] = _step(20, "Verify all buttons clicked")
        case = _case(steps)
        result = check_5_max_step_count([case])
        assert result.passed


# ── Check 6: Verify ratio (>=18%) ────────────────────────────────────────────

class TestCheck6VerifyRatio:
    def test_case_with_0_percent_verify_is_rejected(self):
        """0% verify < 18% → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Click 'Save' button"),
        ]
        case = _case(steps)
        result = check_6_verify_ratio([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_case_with_20_percent_verify_passes(self):
        """20% verify >= 18% → PASS (1 verify out of 5 steps = 20%)."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Click 'Save' button"),
            _step(5, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_6_verify_ratio([case])
        assert result.passed

    def test_long_form_with_verify_pair_passes(self):
        """13 steps / 2 verify (15%) → PASS via the long-form floor.

        P10 shape after P-Fix-RequiredFieldsPrefill: multi-required-field
        forms need up to 10 prefill fills or the submit button stays
        disabled, diluting the 2-verify pair (toast appears + dismisses)
        to 2/13 = 15% < 18%. The 2026-09-04 06:49 batch lost 18/33 P10
        cases to the pure-ratio form — the floor keeps the intent (a
        complete verification pair) without blessing water cases.
        """
        steps = [_step(1, "Click header menu 'New Deal'")]
        steps += [
            _step(i, f"Fill 'AutoTest' into the input field with label or placeholder 'Field {i} *'")
            for i in range(2, 12)
        ]
        steps.append(_step(12, "Click 'Create Deal & Proceed to Scoring' button"))
        steps.append(_step(13, "Verify a success message or toast notification is displayed"))
        steps.append(_step(14, "Verify the success message disappears after a short delay"))
        case = _case(steps)  # 14 steps, 2 verify = 14% → floor applies
        result = check_6_verify_ratio([case])
        assert result.passed

    def test_long_form_with_single_verify_is_rejected(self):
        """13 steps / 1 verify (8%) → REJECT — the floor requires >= 2
        verify steps; a single verify never passes at any length."""
        steps = [_step(1, "Click header menu 'New Deal'")]
        steps += [
            _step(i, f"Fill 'AutoTest' into the input field with label or placeholder 'Field {i} *'")
            for i in range(2, 12)
        ]
        steps.append(_step(12, "Click 'Create Deal & Proceed to Scoring' button"))
        steps.append(_step(13, "Verify a success message or toast notification is displayed"))
        case = _case(steps)  # 13 steps, 1 verify = 8%
        result = check_6_verify_ratio([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_short_form_with_low_ratio_is_rejected(self):
        """9 steps / 1 verify (11%) → REJECT — the floor only applies at
        >= 10 steps; short cases still need the 18% ratio."""
        steps = [_step(1, "Click header menu 'Home'")]
        steps += [
            _step(i, f"Fill 'AutoTest' into the input field with label or placeholder 'Field {i}'")
            for i in range(2, 9)
        ]
        steps.append(_step(9, "Verify the form is saved"))
        case = _case(steps)  # 9 steps, 1 verify = 11% < 18%, len < 10
        result = check_6_verify_ratio([case])
        assert not result.passed

    def test_boundary_10_steps_2_verify_passes(self):
        """Exactly 10 steps / 2 verify (20% ≥ 18%) → PASS by ratio; the
        boundary of the floor is 10 steps, but ratio already suffices here."""
        steps = [_step(1, "Click header menu 'Home'")]
        steps += [
            _step(i, f"Fill 'v' into the input field with label or placeholder 'F{i}'")
            for i in range(2, 8)
        ]
        steps.append(_step(8, "Click 'Save' button"))
        steps.append(_step(9, "Verify the form is saved"))
        steps.append(_step(10, "Verify the success message is displayed"))
        case = _case(steps)  # 10 steps, 2 verify = 20%
        result = check_6_verify_ratio([case])
        assert result.passed

    def test_boundary_10_steps_1_verify_is_rejected(self):
        """Exactly 10 steps / 1 verify (10%) → REJECT — floor requires a
        verification PAIR, not one stray verify."""
        steps = [_step(1, "Click header menu 'Home'")]
        steps += [
            _step(i, f"Fill 'v' into the input field with label or placeholder 'F{i}'")
            for i in range(2, 10)
        ]
        steps.append(_step(10, "Verify the form is saved"))
        case = _case(steps)  # 10 steps, 1 verify = 10%
        result = check_6_verify_ratio([case])
        assert not result.passed


# ── Check 7: English-only action text ────────────────────────────────────────

class TestCheck7EnglishOnly:
    def test_case_with_chinese_action_text_is_rejected(self):
        """Non-ASCII (Chinese) action text → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "点击 '添加' 按钮"),  # Chinese: "Click 'Add' button"
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_7_english_only([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_case_with_english_only_passes(self):
        """All ASCII action text → PASS."""
        case = _valid_case()
        result = check_7_english_only([case])
        assert result.passed

    # P-Fix-UnicodeLabels (2026-09-03): real UI labels harvested by census
    # contain legitimate Unicode symbols. Quoting them verbatim is REQUIRED
    # for runtime label matching — the check must only reject non-Latin
    # LETTERS (actual non-English text), not typographic symbols.

    def test_unicode_arrow_label_passes(self):
        """Action quoting a real UI label with '→' (U+2192) → PASS.

        DealForce RFP Analyzer wizard button: 'Confirm & Continue →'.
        """
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Confirm & Continue →' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_7_english_only([case])
        assert result.passed

    def test_unicode_clockwise_arrow_label_passes(self):
        """Action quoting a real UI label with '⟳' (U+27F3) → PASS.

        DealForce Dashboard button: '⟳ Update Tracker'.
        """
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click '⟳ Update Tracker' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_7_english_only([case])
        assert result.passed

    def test_mixed_symbol_and_chinese_is_rejected(self):
        """Symbols pass but a Chinese letter in the same action → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click '⟳ 更新' button"),  # symbol + Chinese letters
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_7_english_only([case])
        assert not result.passed
        assert result.severity == "reject"

    def test_russian_label_is_rejected(self):
        """Cyrillic letters (non-Latin script) → REJECT."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Обновить' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_7_english_only([case])
        assert not result.passed


# ── Check 8: Single-clause actions (WARN, non-blocking) ──────────────────────

class TestCheck8SingleClause:
    def test_case_with_multi_clause_action_warns(self):
        """Action with 'and then' → WARN (non-blocking)."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button and then verify the form appears"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps)
        result = check_8_single_clause([case])
        assert not result.passed
        assert result.severity == "warn"  # Non-blocking

    def test_case_with_single_clause_passes(self):
        """All single-clause actions → PASS."""
        case = _valid_case()
        result = check_8_single_clause([case])
        assert result.passed


# ── Check 10: Rule coverage (critical rules) ─────────────────────────────────

class TestCheck10RuleCoverage:
    def test_critical_rule_not_covered_is_rejected(self):
        """Critical rule not in any case's covers_rules → REJECT."""
        case = _valid_case(covers_rules=["R-002"])  # Does NOT cover R-001
        rule = _rule(rule_id="R-001", severity="critical")
        result = check_10_rule_coverage([case], [rule])
        assert not result.passed
        assert result.severity == "reject"
        assert "R-001" in result.failed_cases

    def test_critical_rule_covered_passes(self):
        """Critical rule in case's covers_rules → PASS."""
        case = _valid_case(covers_rules=["R-001"])
        rule = _rule(rule_id="R-001", severity="critical")
        result = check_10_rule_coverage([case], [rule])
        assert result.passed

    def test_no_critical_rules_passes(self):
        """No critical rules → PASS (skip)."""
        case = _valid_case()
        rule = _rule(rule_id="R-001", severity="major")  # Not critical
        result = check_10_rule_coverage([case], [rule])
        assert result.passed


# ── Check 11: Page coverage ──────────────────────────────────────────────────

class TestCheck11PageCoverage:
    def test_page_without_cases_is_rejected(self):
        """Nav-menu page with actionable intents but no cases → WARN (non-blocking).

        Uses real nav-menu page names (Home, Library) so is_nav_menu_page()
        returns True. Both pages have click intents (actionable).

        Note: severity is WARN (not REJECT) — coverage gaps may be due to
        the pattern selector not having a matching scenario, not a quality
        issue with existing cases. Don't block delivery of valid cases.

        Note: failed_cases are reported as menu labels (normalized form),
        so 'Library' (route name) appears as 'Test Case Library' (menu label).
        """
        case = _valid_case(page="Home")
        intent_hints = {
            "Home": [{"action": "click"}],
            "Library": [{"action": "click"}],  # Actionable page, no case → WARN
        }
        result = check_11_page_coverage([case], intent_hints)
        assert not result.passed
        assert result.severity == "warn"  # WARN, not REJECT
        # 'Library' route name normalizes to 'Test Case Library' menu label
        assert "Test Case Library" in result.failed_cases

    def test_non_nav_menu_page_without_cases_passes(self):
        """Non-nav-menu page (e.g. /login) with intents but no cases → PASS.

        Pages without a nav menu entry are EXCLUDED from check 11 — they're
        not reachable via header menu click, so the case generator skips them.
        Requiring cases for them would false-positive.
        """
        case = _valid_case(page="Home")
        intent_hints = {
            "Home": [{"action": "click"}],
            "LoginPage": [{"action": "click"}],  # NOT a nav-menu page
        }
        result = check_11_page_coverage([case], intent_hints)
        assert result.passed  # LoginPage excluded, Home covered → PASS

    def test_navigate_only_page_without_cases_passes(self):
        """Page with ONLY navigate intents (no click/fill) → PASS (excluded).

        Informational pages (e.g. Documentation, MCP Guide) have no
        actionable elements — only navigate intents. Requiring cases for
        them would false-positive. Check 11 excludes them.
        """
        case = _valid_case(page="Home")
        intent_hints = {
            "Home": [{"action": "click"}],
            "Documentation": [{"action": "navigate"}],  # Navigate-only
        }
        result = check_11_page_coverage([case], intent_hints)
        assert result.passed  # Documentation excluded (navigate-only)

    def test_all_pages_with_cases_passes(self):
        """All nav-menu pages with intents have cases → PASS."""
        case_a = _valid_case(page="Home")
        case_b = _valid_case(page="Library")
        intent_hints = {
            "Home": [{"action": "click"}],
            "Library": [{"action": "click"}],
        }
        result = check_11_page_coverage([case_a, case_b], intent_hints)
        assert result.passed

    def test_route_name_normalized_to_menu_label(self):
        """Case page='Environment & Account' covers intent_hints['Account'].

        intent_hints keys are route names (e.g. 'Account'); case page fields
        are nav menu labels (e.g. 'Environment & Account'). Both sides must
        be normalized to menu labels before comparison, otherwise every
        nav-menu page appears "uncovered" (false positive).
        """
        # Case uses menu label 'Environment & Account'
        case = _valid_case(page="Environment & Account")
        # intent_hints uses route name 'Account' (which maps to 'Environment & Account')
        intent_hints = {"Account": [{"action": "click"}]}
        result = check_11_page_coverage([case], intent_hints)
        assert result.passed  # Should match after normalization
        assert result.failed_cases == []

    def test_route_name_in_case_normalized_to_menu_label(self):
        """Case page='Account' (route name) covers intent_hints['Account'].

        Defensive: even if a case is built with a route name instead of a
        menu label, normalization should still match it.
        """
        case = _valid_case(page="Account")  # Route name, not menu label
        intent_hints = {"Account": [{"action": "click"}]}
        result = check_11_page_coverage([case], intent_hints)
        assert result.passed


# ── Check 12: Element existence (LLM hallucination guard) ────────────────────

class TestCheck12ElementExistence:
    def test_case_references_nonexistent_element_is_rejected(self):
        """Case references element NOT in snapshot/intent_hints → REJECT (hallucination)."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'NonExistentButton' button"),  # NOT in snapshot
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps, page="TestPage")
        # Note: "Home" is a valid menu item, included in labels so check 12
        # focuses on the actual hallucination case ("NonExistentButton")
        snapshot = {"TestPage": {"labels": ["Home", "Add", "Edit", "Delete", "Save"]}}
        intent_hints = {
            "TestPage": [
                {"action": "click", "label": "Add"},
                {"action": "click", "label": "Edit"},
                {"action": "fill", "label": "Name"},
            ]
        }
        result = check_12_element_existence([case], snapshot, intent_hints)
        assert not result.passed
        assert result.severity == "reject"
        assert any("NonExistentButton" in f for f in result.failed_cases)

    def test_case_references_existing_element_passes(self):
        """Case references element IN snapshot → PASS."""
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button"),  # In snapshot
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),  # Name in intents
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps, page="TestPage")
        snapshot = {"TestPage": {"labels": ["Home", "Add", "Edit", "Delete", "Save"]}}
        intent_hints = {
            "TestPage": [
                {"action": "click", "label": "Add"},
                {"action": "click", "label": "Edit"},
                {"action": "fill", "label": "Name"},
            ]
        }
        result = check_12_element_existence([case], snapshot, intent_hints)
        assert result.passed

    def test_case_skipped_when_no_snapshot_data(self):
        """No snapshot/intent data for page → skip check (don't false-positive)."""
        case = _valid_case(page="UnknownPage")
        snapshot = {"OtherPage": {"labels": ["Add"]}}
        intent_hints = {"OtherPage": [{"action": "click", "label": "Add"}]}
        result = check_12_element_existence([case], snapshot, intent_hints)
        assert result.passed  # Skipped (no data to verify against)


# ── Element label extraction (helper for Check 12) ───────────────────────────

class TestExtractElementLabels:
    def test_click_button_extracts_label(self):
        labels = _extract_element_labels("Click 'Add User' button")
        assert "Add User" in labels

    def test_fill_extracts_label_not_value(self):
        """Fill 'VALUE' into ... label or placeholder 'LABEL' → only LABEL."""
        labels = _extract_element_labels(
            "Fill 'test_value' into the input field with label or placeholder 'Email'"
        )
        assert "Email" in labels
        assert "test_value" not in labels  # Value is NOT an element

    def test_containing_extracts_nothing(self):
        """'containing VALUE' → VALUE is data, not element."""
        labels = _extract_element_labels(
            "Click 'Delete' button on the row containing 'test_user'"
        )
        assert "Delete" in labels
        assert "test_user" not in labels

    def test_variable_filtered_out(self):
        """Variables like {AutoTest-{timestamp}} are filtered out."""
        labels = _extract_element_labels(
            "Fill '{AutoTest-{timestamp}}' into the input field with label or placeholder 'Name'"
        )
        assert "Name" in labels
        assert not any("{timestamp}" in l for l in labels)


# ── Case splitting (spec §13.6) ──────────────────────────────────────────────

class TestSplitCaseAtBoundaries:
    def test_case_under_max_steps_unchanged(self):
        """Case with <= 20 steps → returned unchanged."""
        steps = [_step(i, f"Click 'Button{i}' button") for i in range(1, 11)]
        steps[9] = _step(10, "Verify all done")
        case = _case(steps)
        result = split_case_at_boundaries(case, max_steps=20)
        assert len(result) == 1
        assert result[0] is case  # Same object (unchanged)

    def test_25_step_case_splits_into_multiple(self):
        """25-step case with split points → 2+ split cases."""
        # Build a 25-step case with a "Click 'Next' button" at step 10
        steps = []
        for i in range(1, 26):
            if i == 10:
                steps.append(_step(i, "Click 'Next' button"))
            elif i == 25:
                steps.append(_step(i, "Verify the wizard is complete"))
            else:
                steps.append(_step(i, f"Fill 'value{i}' into the input field with label or placeholder 'Field{i}'"))
        case = _case(steps, case_name="Long Wizard Case")
        result = split_case_at_boundaries(case, max_steps=20)
        assert len(result) >= 2
        # Each split case should have _split_index
        for idx, split_case in enumerate(result, start=1):
            assert split_case["_split_index"] == idx
        # Each split case should have <= max_steps
        for split_case in result:
            assert len(split_case["steps"]) <= 20
        # covers_rules should be preserved across splits
        original_covers = case.get("covers_rules", [])
        for split_case in result:
            assert split_case["covers_rules"] == original_covers

    def test_split_case_starts_with_navigate(self):
        """Each split case should start with a navigation step."""
        steps = []
        for i in range(1, 26):
            if i == 10:
                steps.append(_step(i, "Click 'Next' button"))
            elif i == 25:
                steps.append(_step(i, "Verify the wizard is complete"))
            else:
                steps.append(_step(i, f"Fill 'value{i}' into the input field with label or placeholder 'Field{i}'"))
        case = _case(steps, page="WizardPage")
        result = split_case_at_boundaries(case, max_steps=20)
        for split_case in result:
            first_action = split_case["steps"][0]["action"].lower()
            assert first_action.startswith("navigate to") or first_action.startswith("click header menu")


# ── run_supervision_gate (full report) ───────────────────────────────────────

class TestRunSupervisionGate:
    def test_returns_supervision_report_with_all_checks(self):
        """run_supervision_gate returns SupervisionReport with all checks."""
        case = _valid_case()
        rules = [_rule(rule_id="R-001", severity="critical")]
        case["covers_rules"] = ["R-001"]
        snapshot = {"TestPage": {"labels": ["Add", "Save", "Name"]}}
        intent_hints = {"TestPage": [{"action": "click", "label": "Add"}]}

        report = run_supervision_gate(
            cases=[case],
            rules=rules,
            snapshot=snapshot,
            intent_hints=intent_hints,
        )
        assert isinstance(report, SupervisionReport)
        # 18 checks originally; 3 more added since (P-OntologyCascade etc.)
        assert len(report.checks) == 21
        assert report.total_passed + report.total_failed == 21
        # Valid case should pass all reject checks (some warn checks may fail)
        # Verify the report has correct structure
        assert isinstance(report.blocked, bool)
        assert isinstance(report.summary, str)
        assert "checks passed" in report.summary

    def test_blocked_when_reject_check_fails(self):
        """Report is blocked when any reject-severity check fails."""
        # Case with only 2 steps → fails check 4 (min 4 steps)
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Verify the page loads"),
        ]
        case = _case(steps)
        report = run_supervision_gate([case], rules=[], snapshot={}, intent_hints={})
        assert report.blocked is True
        assert report.total_failed >= 1

    def test_not_blocked_when_only_warn_check_fails(self):
        """Report is NOT blocked when only warn-severity checks fail."""
        # Build a valid case with a multi-clause action (warn, not reject).
        # Use scenario_id="P8" (Chained Navigation, min 4 steps) so check 2
        # (core steps complete) passes with only 4 steps.
        # Use page="Home" (a real nav menu label) so check 13 passes.
        steps = [
            _step(1, "Click header menu 'Home'"),
            _step(2, "Click 'Add' button and then verify the form appears"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Verify the form is saved"),
        ]
        case = _case(steps, covers_rules=["R-001"], scenario_id="P8", page="Home")
        rule = _rule(rule_id="R-001", severity="critical")
        # Include all referenced elements so check 12 passes
        snapshot = {"Home": {"labels": ["Home", "Add", "Name", "Save"]}}
        intent_hints = {
            "Home": [
                {"action": "click", "label": "Add"},
                {"action": "fill", "label": "Name"},
            ]
        }

        report = run_supervision_gate(
            cases=[case],
            rules=[rule],
            snapshot=snapshot,
            intent_hints=intent_hints,
        )
        # Check 8 (single-clause) should fail with warn severity
        check_8 = next(c for c in report.checks if c.check_id == 8)
        assert not check_8.passed
        assert check_8.severity == "warn"
        # But delivery is NOT blocked (warn is non-blocking)
        # Note: blocked is True only if a REJECT check fails
        # This case has a valid 4-step structure with navigate + verify, so
        # reject checks should pass
        assert report.blocked is False

    def test_to_dict_serialization(self):
        """SupervisionReport.to_dict() produces a JSON-compatible dict."""
        case = _valid_case()
        report = run_supervision_gate([case], rules=[], snapshot={}, intent_hints={})
        d = report.to_dict()
        assert "checks" in d
        assert "total_passed" in d
        assert "total_failed" in d
        assert "blocked" in d
        assert "summary" in d
        assert len(d["checks"]) == 21
        # Each check dict should have all required fields
        for check in d["checks"]:
            assert "check_id" in check
            assert "check_name" in check
            assert "passed" in check
            assert "severity" in check
            assert "message" in check
            assert "failed_cases" in check


# ── Check 15: Placeholder blacklist ─────────────────────────────────────────

class TestCheck15PlaceholderBlacklist:
    """Check 15 rejects cases containing known placeholder values."""

    def test_case_with_test_row_value_is_rejected(self):
        """'test_row_value' in action text → REJECT."""
        from semantic_harness._70_supervision.supervision_gate import check_15_placeholder_blacklist
        case = {
            "case_name": "Bad P9",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {"step_no": 2, "action": "Verify a row containing 'test_row_value' appears"},
            ],
        }
        result = check_15_placeholder_blacklist([case])
        assert not result.passed
        assert result.severity == "reject"
        assert "test_row_value" in result.failed_cases[0]

    def test_case_with_menu_level_placeholder_is_rejected(self):
        """'Menu Level 1' in action text → REJECT."""
        from semantic_harness._70_supervision.supervision_gate import check_15_placeholder_blacklist
        case = {
            "case_name": "Bad P8",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Menu Level 1'"},
            ],
        }
        result = check_15_placeholder_blacklist([case])
        assert not result.passed

    def test_case_with_test_target_entity_is_rejected(self):
        """'test_target_entity' in action text → REJECT."""
        from semantic_harness._70_supervision.supervision_gate import check_15_placeholder_blacklist
        case = {
            "case_name": "Bad P23",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Click 'Delete' on row 'test_target_entity'"},
            ],
        }
        result = check_15_placeholder_blacklist([case])
        assert not result.passed

    def test_case_with_variable_pattern_passes(self):
        """'{AutoTest-{timestamp}}' is a variable, NOT a placeholder → PASS."""
        from semantic_harness._70_supervision.supervision_gate import check_15_placeholder_blacklist
        case = {
            "case_name": "Good P1",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Fill '{AutoTest-{timestamp}}' into 'Name'"},
            ],
        }
        result = check_15_placeholder_blacklist([case])
        assert result.passed

    def test_case_without_placeholders_passes(self):
        """Clean case with real values → PASS."""
        from semantic_harness._70_supervision.supervision_gate import check_15_placeholder_blacklist
        case = {
            "case_name": "Good Case",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {"step_no": 2, "action": "Verify 'Name' column is visible"},
            ],
        }
        result = check_15_placeholder_blacklist([case])
        assert result.passed


# ── Check 19: code-identifier label filter (P-Fix-CodeLabelFilter) ──────────


class TestCheck19CodeIdentifierLabel:
    """Tests for Check 19 — code-identifier label filter.

    P-Fix-CodeLabelFilter (2026-08-01): Defense-in-depth safety net that
    rejects cases whose action text references code-identifier labels
    (snake_case, PascalCase multi-word, pure CJK, project/context filter names).
    """

    def test_business_label_case_passes(self):
        from semantic_harness._70_supervision.supervision_gate import (
            check_19_code_identifier_label,
        )
        case = {
            "case_name": "Valid Case",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {"step_no": 2, "action": "Click 'Save' button"},
                {"step_no": 3, "action": "Verify form is saved and a success message appears"},
            ],
        }
        result = check_19_code_identifier_label([case])
        assert result.passed
        assert result.check_id == 19

    def test_snake_case_label_rejected(self):
        from semantic_harness._70_supervision.supervision_gate import (
            check_19_code_identifier_label,
        )
        case = {
            "case_name": "Debug Table Case",
            "page": "NewProjectOnline",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'New Project Online'"},
                {"step_no": 2, "action": "Verify 'form_executor' column is displayed in the table"},
            ],
        }
        result = check_19_code_identifier_label([case])
        assert not result.passed
        assert result.severity == "reject"
        assert "form_executor" in result.message

    def test_pascal_case_label_rejected(self):
        from semantic_harness._70_supervision.supervision_gate import (
            check_19_code_identifier_label,
        )
        case = {
            "case_name": "Insights Case",
            "page": "CapabilityInsights",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Capability Insights'"},
                {"step_no": 2, "action": "Verify 'TargetType' column is displayed in the table"},
            ],
        }
        result = check_19_code_identifier_label([case])
        assert not result.passed
        assert "TargetType" in result.message

    def test_cjk_label_rejected(self):
        from semantic_harness._70_supervision.supervision_gate import (
            check_19_code_identifier_label,
        )
        case = {
            "case_name": "TechShare Case",
            "page": "TechShare",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Tech Share'"},
                {"step_no": 2, "action": "Verify '说明' column is displayed in the table"},
            ],
        }
        result = check_19_code_identifier_label([case])
        assert not result.passed
        assert "说明" in result.message

    def test_project_name_filter_tab_rejected(self):
        from semantic_harness._70_supervision.supervision_gate import (
            check_19_code_identifier_label,
        )
        case = {
            "case_name": "Insights Tab Case",
            "page": "CapabilityInsights",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Capability Insights'"},
                {"step_no": 2, "action": "Click 'flow' tab"},
                {"step_no": 3, "action": "Verify the 'flow' tab content is displayed"},
            ],
        }
        result = check_19_code_identifier_label([case])
        assert not result.passed

    def test_status_value_tab_rejected(self):
        from semantic_harness._70_supervision.supervision_gate import (
            check_19_code_identifier_label,
        )
        case = {
            "case_name": "Status Tab Case",
            "page": "CapabilityInsights",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Capability Insights'"},
                {"step_no": 2, "action": "Click '1 = NoBuilder' tab"},
            ],
        }
        result = check_19_code_identifier_label([case])
        assert not result.passed

    def test_multiple_cases_some_failing(self):
        from semantic_harness._70_supervision.supervision_gate import (
            check_19_code_identifier_label,
        )
        cases = [
            {
                "case_name": "Good Case",
                "page": "Home",
                "steps": [
                    {"step_no": 1, "action": "Click header menu 'Home'"},
                    {"step_no": 2, "action": "Click 'Save' button"},
                ],
            },
            {
                "case_name": "Bad Case",
                "page": "NewProjectOnline",
                "steps": [
                    {"step_no": 1, "action": "Click header menu 'New Project Online'"},
                    {"step_no": 2, "action": "Verify 'page_executor' column is displayed"},
                ],
            },
        ]
        result = check_19_code_identifier_label(cases)
        assert not result.passed
        assert len(result.failed_cases) == 1
        assert "Bad Case" in result.failed_cases[0]


# ── Check 20: DNA id exists in registry ─────────────────────────────────────


class TestCheck20DnaIdExists:
    """Tests for Check 20 — dna_id references must exist in DNA registry."""

    def test_check_20_dna_id_exists_pass(self):
        """Case without dna_id in intent_hint → PASS (backward compatible)."""
        # Clear registry cache to ensure fresh state
        from semantic_harness._15_semantic_model.element_dna_registry import (
            clear_cache,
        )
        clear_cache()

        case = {
            "case_name": "No DNA Case",
            "page": "Home",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {
                    "step_no": 2,
                    "action": "Click 'Save' button",
                    # No intent_hint → skipped by Check 20
                },
                {
                    "step_no": 3,
                    "action": "Verify the form is saved",
                    "intent_hint": {"action": "click", "label": "Save"},
                    # intent_hint present but no dna_id → skipped
                },
            ],
        }
        result = check_20_dna_id_exists([case])
        assert result.passed
        assert result.check_id == 20
        assert result.severity == "reject"
        assert result.failed_cases == []

    def test_check_20_dna_id_exists_valid(self):
        """Case with dna_id='project_selector' (exists in global.yaml) → PASS."""
        from semantic_harness._15_semantic_model.element_dna_registry import (
            clear_cache,
        )
        clear_cache()

        case = {
            "case_name": "Project Selector Case",
            "project": "testing_coworker",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {
                    "step_no": 2,
                    "action": "Click the project switcher dropdown",
                    "intent_hint": {
                        "action": "click",
                        "label": "project switcher",
                        "dna_id": "project_selector",
                    },
                },
                {"step_no": 3, "action": "Verify the project is switched"},
            ],
        }
        result = check_20_dna_id_exists([case])
        assert result.passed
        assert result.check_id == 20
        assert result.failed_cases == []

    def test_check_20_dna_id_exists_invalid(self):
        """Case with dna_id='nonexistent' (not in registry) → REJECT."""
        from semantic_harness._15_semantic_model.element_dna_registry import (
            clear_cache,
        )
        clear_cache()

        case = {
            "case_name": "Bad DNA Case",
            "project": "testing_coworker",
            "steps": [
                {"step_no": 1, "action": "Click header menu 'Home'"},
                {
                    "step_no": 2,
                    "action": "Click the mystery element",
                    "intent_hint": {
                        "action": "click",
                        "label": "mystery",
                        "dna_id": "nonexistent_dna_id",
                    },
                },
                {"step_no": 3, "action": "Verify the page loads"},
            ],
        }
        result = check_20_dna_id_exists([case])
        assert not result.passed
        assert result.severity == "reject"
        assert len(result.failed_cases) == 1
        assert "nonexistent_dna_id" in result.failed_cases[0]
        assert "Bad DNA Case" in result.failed_cases[0]


# ── build_navigate_action fallback for non-menu pages ──────────────────────
# Fix for CoverageGap Id=1013377321492553728 (TestSuite 0% coverage).
# build_navigate_action used to return "" for pages without a nav_menu entry
# (TestSuite/Intent/Prd/RunPass), producing cases with an empty step 1 action
# → supervision Check 1 (Navigation step exists) rejected them all (216 cases
# in the 2026-08-28 run, including 102 TestSuite cases). The fix: return
# "Navigate to {page} page" as a fallback so step 1 is always a valid nav
# step (matches ^Navigate to pattern in _NAV_PATTERNS).


class TestBuildNavigateActionFallback:
    """Verify build_navigate_action returns a valid nav step for non-menu pages.

    Pages without a header menu (TestSuite, Intent, Prd, RunPass) are reachable
    via navigation_edges (parent-page links/buttons), so a generic "Navigate to
    {page} page" action is valid and must pass supervision Check 1.
    """

    def test_non_menu_page_returns_navigate_fallback(self):
        """TestSuite has no nav_menu entry → build_navigate_action must return
        'Navigate to TestSuite page' (NOT empty string).
        """
        from semantic_harness._48_action_handlers.helpers.page_navigator import (
            build_navigate_action,
        )

        # TestSuite is NOT in nav_menu (only reachable via navigation_edges
        # from GroupPage). Pass empty intents to force the fallback path.
        action = build_navigate_action("TestSuite", [])
        assert action == "Navigate to TestSuite page", (
            f"Expected 'Navigate to TestSuite page' for non-menu page, got {action!r}. "
            "build_navigate_action must NOT return empty string for pages without "
            "nav_menu — that produces cases with empty step 1 action which "
            "supervision Check 1 rejects (CoverageGap Id=1013377321492553728)."
        )

    def test_navigate_fallback_passes_check_1(self):
        """A case with step 1 = 'Navigate to TestSuite page' must pass Check 1."""
        case = _case(
            [
                _step(1, "Navigate to TestSuite page"),
                _step(2, "Click 'Add' button"),
                _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
                _step(4, "Click 'Save' button"),
                _step(5, "Verify the new row appears in the table"),
            ],
            case_name="TestSuite - Create Entity (P1)",
            page="TestSuite",
        )
        result = check_1_navigation([case])
        assert result.passed, (
            f"Check 1 should pass for 'Navigate to TestSuite page' step 1, "
            f"but failed: {result.message}"
        )

    def test_empty_step1_action_still_rejected(self):
        """Empty step 1 action must STILL be rejected by Check 1.

        This guards against accidentally regressing the fix — the empty-string
        return was the original bug, and Check 1 must continue to reject it
        so any future regression is caught immediately.
        """
        case = _case(
            [
                _step(1, ""),  # empty action — the original bug
                _step(2, "Click 'Add' button"),
                _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
                _step(4, "Click 'Save' button"),
                _step(5, "Verify the new row appears in the table"),
            ],
            case_name="Bad Empty Nav Case",
            page="TestSuite",
        )
        result = check_1_navigation([case])
        assert not result.passed
        assert len(result.failed_cases) == 1


# ── P-Fix-MinStepsWallVariants (2026-09-12): P10 5→4, P2 6→5 ────────────────


class TestMinStepsP10P2Relaxation:
    """P-Fix-MinStepsWallVariants (2026-09-12): MIN_STEPS P10 5→4, P2 6→5.

    The 'Core steps complete' check (check 2) rejected 32 valid cases in
    the dealforce full-profile rerun (e.g. 4-step Configuration P10 cases
    shaped nav→fill→submit→verify for an inline form). The lowered floor
    must let them through check 2 while check 4 (>=4 global floor) holds.
    """

    def test_min_steps_values(self):
        from semantic_harness._50_scenarios.scenario_templates import MIN_STEPS
        assert MIN_STEPS["P10"] == 4
        assert MIN_STEPS["P2"] == 5

    def test_4_step_p10_case_passes_check_2_and_4(self):
        steps = [
            _step(1, "Navigate to Configuration page"),
            _step(2, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(3, "Click 'Save' button"),
            _step(4, "Verify the row appears in the table"),
        ]
        case = _case(steps, case_name="Configuration P10", scenario_id="P10")
        r2 = check_2_core_steps([case])
        r4 = check_4_min_step_count([case])
        assert r2.passed, r2.message
        assert r4.passed, r4.message

    def test_5_step_p2_case_passes_check_2(self):
        steps = [
            _step(1, "Navigate to Home page"),
            _step(2, "Click 'Add' button"),
            _step(3, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(4, "Click 'Save' button"),
            _step(5, "Verify the new row appears in the table"),
        ]
        case = _case(steps, case_name="P2 Case", scenario_id="P2")
        r2 = check_2_core_steps([case])
        assert r2.passed, r2.message

    def test_p10_below_4_steps_still_rejected(self):
        """Floor not eliminated: a 3-step P10 case still fails check 2."""
        steps = [
            _step(1, "Navigate to Configuration page"),
            _step(2, "Fill 'test' into the input field with label or placeholder 'Name'"),
            _step(3, "Click 'Save' button"),
        ]
        case = _case(steps, case_name="Short P10", scenario_id="P10")
        r2 = check_2_core_steps([case])
        assert not r2.passed
