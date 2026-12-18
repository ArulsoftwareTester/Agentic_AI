"""Unit tests for generation-readiness fixes in batch_standardizer.

Covers two generation-stage defects confirmed by batch 39dadc40 analysis
(2026-08-31):

1. P-Fix-EmptyQuotePairLabel — ``_derive_label_from_action`` mis-paired
   quotes on ``Fill '' into the input field ... 'Account Name'`` and
   returned the instruction boilerplate fragment
   ``" into the input field with label or placeholder "`` as the label
   (30 cases in DB).

2. P-Fix-ProjectNavDropdownHallucination — the Step 1 project-navigator
   DNA injection guard only matched the menu-navigation interpretation;
   the dropdown-hallucination interpretation (action=select,
   target_type=dropdown, label=<project name>,
   context/container_anchor="Project navigator") never received
   dna_id=project_selector and failed 100% at Step 1 (101/753 cases).
"""
from __future__ import annotations

from semantic_harness._65_dryrun import batch_standardizer


# ── Tests: _derive_label_from_action ───────────────────────────────────────


class TestDeriveLabelFromAction:
    def test_simple_quoted_label(self):
        assert batch_standardizer._derive_label_from_action(
            "Click 'Submit' button") == "Submit"

    def test_header_menu_label(self):
        assert batch_standardizer._derive_label_from_action(
            "Click header menu 'Capability Insights'") == "Capability Insights"

    def test_fill_with_two_quoted_segments_takes_first(self):
        assert batch_standardizer._derive_label_from_action(
            "Fill 'Name' with 'test'") == "Name"

    def test_no_quotes_returns_empty(self):
        assert batch_standardizer._derive_label_from_action(
            "Click the submit button") == ""

    def test_empty_quote_pair_does_not_produce_boilerplate_fragment(self):
        # P-Fix-EmptyQuotePairLabel regression: the old regex skipped the
        # empty '' pair and captured the span between the two real quotes.
        action = ("Fill '' into the input field with label or placeholder "
                  "'Account Name' (intentionally empty)")
        assert batch_standardizer._derive_label_from_action(action) == "Account Name"

    def test_double_quoted_empty_pair(self):
        action = ('Fill "" into the input field with label or placeholder '
                  '"Account Name"')
        assert batch_standardizer._derive_label_from_action(action) == "Account Name"

    def test_whitespace_only_quote_pair_skipped(self):
        action = "Fill ' ' into the field labeled 'Role'"
        assert batch_standardizer._derive_label_from_action(action) == "Role"


# ── Tests: _normalize_project_nav_step1 ────────────────────────────────────


class TestNormalizeProjectNavStep1:
    def _dropdown_hallucination_entry(self):
        """The failing variant observed in DB (101/753 cases)."""
        return {
            "StepNo": 1,
            "Action": "select",
            "Target": {
                "context": "Project navigator",
                "action": "select",
                "target_type": "dropdown",
                "label": "Testing Coworker",
                "value": "",
                "column": "",
                "row": "",
                "text": "",
                "menu_path": "",
                "container_anchor": "Project navigator",
                "wait_navigation": False,
                "expected": "Testing Coworker is selected in the project navigator",
                "llm_fallback_eligible": False,
            },
            "LlmFallbackEligible": False,
            "Source": "harness_standardize",
        }

    def test_dropdown_hallucination_is_normalized(self):
        entry = self._dropdown_hallucination_entry()
        assert batch_standardizer._normalize_project_nav_step1(entry) is True

        target = entry["Target"]
        assert target["action"] == "navigate"
        assert target["target_type"] == "menu_item"
        assert target["context"] == "menu"
        assert target["label"] == "project navigator"
        # project name recovered from label (value was empty)
        assert target["value"] == "Testing Coworker"
        assert target["dna_params"] == {"project_name": "Testing Coworker"}
        assert target["dna_id"] == "project_selector"
        assert target["fallback_ead_alias"] == "project_navigator"
        assert target["wait_navigation"] is True
        assert entry["Action"] == "navigate"
        assert entry["Source"] == "harness_dna_restored"

    def test_correct_menu_variant_is_idempotent(self):
        entry = {
            "StepNo": 1,
            "Action": "navigate",
            "Target": {
                "context": "menu",
                "action": "navigate",
                "target_type": "menu_item",
                "label": "project navigator",
                "value": "Testing Coworker",
                "wait_navigation": True,
            },
            "Source": "harness_standardize",
        }
        assert batch_standardizer._normalize_project_nav_step1(entry) is True
        target = entry["Target"]
        assert target["action"] == "navigate"
        assert target["target_type"] == "menu_item"
        assert target["label"] == "project navigator"
        assert target["value"] == "Testing Coworker"
        assert target["dna_params"] == {"project_name": "Testing Coworker"}
        assert target["dna_id"] == "project_selector"

    def test_entry_with_existing_dna_is_untouched(self):
        entry = self._dropdown_hallucination_entry()
        entry["Target"]["dna_id"] = "project_selector"
        snapshot = dict(entry["Target"])
        assert batch_standardizer._normalize_project_nav_step1(entry) is False
        assert entry["Target"] == snapshot

    def test_step2_header_menu_is_never_touched(self):
        # P-Fix-ProjectNavOverMatch guard: header menu click on Step 2 must
        # not be rewritten even though it is menu_item with a value.
        entry = {
            "StepNo": 2,
            "Action": "click",
            "Target": {
                "context": "menu",
                "action": "click",
                "target_type": "menu_item",
                "label": "Test Case Library",
                "value": "Test Case Library",
                "wait_navigation": True,
            },
        }
        assert batch_standardizer._normalize_project_nav_step1(entry) is False
        assert entry["Target"]["label"] == "Test Case Library"
        assert "dna_id" not in entry["Target"]

    def test_non_navigator_dropdown_on_step1_is_untouched(self):
        # A genuine dropdown elsewhere (not project navigator) must not be
        # converted to menu navigation.
        entry = {
            "StepNo": 1,
            "Action": "select",
            "Target": {
                "context": "form",
                "action": "select",
                "target_type": "dropdown",
                "label": "Priority",
                "value": "High",
            },
        }
        assert batch_standardizer._normalize_project_nav_step1(entry) is False
        assert entry["Target"]["target_type"] == "dropdown"
        assert "dna_id" not in entry["Target"]

    def test_click_action_is_never_normalized(self):
        entry = {
            "StepNo": 1,
            "Action": "click",
            "Target": {
                "context": "Project navigator",
                "action": "click",
                "target_type": "dropdown",
                "label": "Testing Coworker",
            },
        }
        assert batch_standardizer._normalize_project_nav_step1(entry) is False

    # ── P-Fix-NavStepHijackExternal (2026-09-01) ────────────────────────────
    # Evidence: dealforce batch 2026-09-01 18:53 — Step 1
    # "Click header menu 'Historical Data'" standardized as
    # (action=navigate, target_type=menu_item, label="header menu",
    #  value="Historical Data") matched the old value-based fallback and was
    # rewritten to dna_id=project_selector → executor opened testing coworker.

    def test_header_menu_click_with_value_on_step1_not_hijacked(self):
        # navigate + menu_item + value: an ordinary header-menu click —
        # the fallback must NOT fire (requires action=select now).
        entry = {
            "StepNo": 1,
            "Action": "navigate",
            "Target": {
                "context": "menu",
                "action": "navigate",
                "target_type": "menu_item",
                "label": "header menu",
                "value": "Historical Data",
                "wait_navigation": True,
            },
        }
        assert batch_standardizer._normalize_project_nav_step1(entry) is False
        assert entry["Target"]["label"] == "header menu"
        assert "dna_id" not in entry["Target"]

    def test_external_project_step1_never_normalized(self):
        # External SUT project gate: even a genuine-looking navigator entry
        # must not be rewritten for non-platform projects.
        entry = self._dropdown_hallucination_entry()
        assert batch_standardizer._normalize_project_nav_step1(
            entry, project="dealforce") is False
        assert entry["Target"]["target_type"] == "dropdown"
        assert "dna_id" not in entry["Target"]

    def test_external_project_menu_variant_not_normalized(self):
        entry = {
            "StepNo": 1,
            "Action": "navigate",
            "Target": {
                "context": "menu",
                "action": "navigate",
                "target_type": "menu_item",
                "label": "project navigator",
                "value": "Historical Data",
                "wait_navigation": True,
            },
        }
        assert batch_standardizer._normalize_project_nav_step1(
            entry, project="dealforce") is False
        assert "dna_id" not in entry["Target"]

    def test_platform_project_keeps_normalization(self):
        # Regression guard: platform project name still normalizes.
        entry = self._dropdown_hallucination_entry()
        assert batch_standardizer._normalize_project_nav_step1(
            entry, project="testing_coworker") is True
        assert entry["Target"]["dna_id"] == "project_selector"

    def test_select_menu_item_with_value_still_normalized(self):
        # The preserved fallback: action=select + menu_item + value with no
        # navigator text (empty-label variant) still gets the DNA injected.
        entry = {
            "StepNo": 1,
            "Action": "select",
            "Target": {
                "context": "menu",
                "action": "select",
                "target_type": "menu_item",
                "label": "",
                "value": "Testing Coworker",
            },
        }
        assert batch_standardizer._normalize_project_nav_step1(entry) is True
        assert entry["Target"]["dna_id"] == "project_selector"
        assert entry["Target"]["value"] == "Testing Coworker"
