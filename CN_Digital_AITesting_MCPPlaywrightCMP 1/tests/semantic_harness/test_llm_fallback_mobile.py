"""App-case LLM-fallback classification tests — Task 7 (design doc 决策 8).

The Web 9-rule classifier assumes the Playwright IntentDirect chain
(KNOWN_ACTION_VERBS / KNOWN_TARGET_TYPES / iframe context). For app cases
it would misjudge mobile steps (deep_link / scroll_to_element read as
template_not_implemented). classify_case_steps therefore short-circuits
app cases to (False, "mobile_appium_executor") — honest: app execution
failures self-heal via the execution-side appium chain
(engine_self_healing_appium + llm_locator), NOT the Web LLM fallback.

Covers:
  1. classify_case_steps — app case (platform field / app:// fallback)
     short-circuits to all-False; entry shape unchanged.
  2. classify_llm_fallback_eligible (pure 9-rule fn) — unchanged for web
     steps (regression anchor).
  3. aggregate_case_level_eligible — app entries aggregate to False.
  4. import_pre_sediment._build_intent_hint_entries_for_case — autotag
     path honors the short-circuit and never prepends the Web navigator
     step for app cases.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._75_import.llm_fallback_classifier import (
    aggregate_case_level_eligible,
    classify_case_steps,
    classify_llm_fallback_eligible,
)
from semantic_harness._75_import.import_pre_sediment import (
    _build_intent_hint_entries_for_case,
)


def _app_steps() -> list:
    """Steps that the Web 9 rules would ALL misjudge as eligible=True."""
    return [
        # Rule 2: deep_link / drag are not in KNOWN_ACTION_VERBS.
        {"step_no": 1, "action": "Deep link to order detail",
         "intent_hint": {"action": "deep_link",
                         "target": {"type": "page", "label": "order",
                                    "semantic_locator": {"url": "app://order"}}}},
        # Rule 2 + Rule 4: drag ... "from ... to ...".
        {"step_no": 2, "action": "Drag item from list to cart",
         "intent_hint": {"action": "drag",
                         "target": {"type": "element", "label": "item"}}},
        # Rule 3: mobile target type not in KNOWN_TARGET_TYPES.
        {"step_no": 3, "action": "Tap 'Submit'",
         "intent_hint": {"action": "click",
                         "target": {"type": "widget", "label": "Submit"}}},
    ]


def _app_case() -> dict:
    return {
        "case_name": "App Flow",
        "project": "testing_coworker",
        "platform": "app",
        "start_url": "app://main",
        "steps": _app_steps(),
    }


# ── 1. classify_case_steps app short-circuit ────────────────────────────────

class TestClassifyCaseStepsAppShortCircuit:
    @pytest.mark.parametrize("platform", ["app", "mobile", "APP"])
    def test_all_steps_false_with_appium_reason(self, platform):
        case = _app_case()
        case["platform"] = platform
        entries = classify_case_steps(case, case_id=42)
        assert len(entries) == 3
        for e in entries:
            assert e["LlmFallbackEligible"] is False
            assert e["LlmFallbackReason"] == "mobile_appium_executor"

    def test_app_scheme_fallback_channel(self):
        case = _app_case()
        case.pop("platform")  # judgment must fall through to app:// start_url
        entries = classify_case_steps(case)
        assert entries
        assert all(e["LlmFallbackEligible"] is False for e in entries)
        assert all(e["LlmFallbackReason"] == "mobile_appium_executor"
                   for e in entries)

    def test_entry_shape_unchanged(self):
        # Envelope keys must stay identical to the Web path (+ the reason
        # diagnostic field) so downstream consumers need no branch.
        entries = classify_case_steps(_app_case())
        assert set(entries[0]) == {
            "StepNo", "Action", "Target", "LlmFallbackEligible",
            "Source", "LlmFallbackReason",
        }
        assert entries[0]["Source"] == "harness_standardize"
        assert entries[0]["Target"] == _app_case()["steps"][0]["intent_hint"]

    def test_steps_without_intent_hint_skipped(self):
        case = _app_case()
        case["steps"] = [{"step_no": 1, "action": "no hint here"}]
        assert classify_case_steps(case) == []

    def test_aggregate_case_level_is_false(self):
        entries = classify_case_steps(_app_case())
        assert aggregate_case_level_eligible(entries) is False


# ── 2. Web path regression anchors ──────────────────────────────────────────

class TestWebClassificationUnchanged:
    def test_web_case_steps_still_classified_by_9_rules(self):
        case = {
            "case_name": "Web Flow",
            "project": "dealforce",
            "platform": "web",
            "start_url": "?view=teams",
            "steps": _app_steps(),
        }
        entries = classify_case_steps(case)
        # Same steps that the app short-circuit pins to False are Web-
        # eligible under the 9 rules (drag → Rule 2, widget → Rule 3).
        assert [e["LlmFallbackEligible"] for e in entries] == [True, True, True]

    def test_pure_fn_regular_web_step_default_static(self):
        eligible, reason = classify_llm_fallback_eligible(
            "Click 'Save' button", "button", "Save",
            intent_hint={"action": "click", "target_type": "button",
                         "label": "Save"},
        )
        assert (eligible, reason) == (False, "default_static")

    def test_pure_fn_still_fires_for_drag(self):
        # The pure function is NOT modified — only the case-level entry point
        # short-circuits app cases.
        eligible, reason = classify_llm_fallback_eligible(
            "Drag row", "element", "row",
            intent_hint={"action": "drag", "target": {"type": "element"}},
        )
        assert (eligible, reason) == (True, "template_not_implemented")


# ── 3. pre_sediment autotag path ────────────────────────────────────────────

class TestPreSedimentAppCaseEntries:
    def test_app_case_autotag_no_navigator_and_appium_reason(self, monkeypatch):
        monkeypatch.setenv("ENABLE_LLM_FALLBACK_AUTOTAG", "1")
        entries = _build_intent_hint_entries_for_case(_app_case(), project_id=123)
        assert entries
        assert all(e.get("LlmFallbackReason") == "mobile_appium_executor"
                   for e in entries)
        assert all(e["LlmFallbackEligible"] is False for e in entries)
        # The Web project navigator Step-1 (dna_id=project_selector) must
        # never be prepended for an app case — even a platform-named one.
        assert not any(e["Target"].get("dna_id") == "project_selector"
                       for e in entries)
        assert entries[0]["StepNo"] == 1  # unshifted

    def test_app_case_without_autotag_all_false(self, monkeypatch):
        monkeypatch.delenv("ENABLE_LLM_FALLBACK_AUTOTAG", raising=False)
        entries = _build_intent_hint_entries_for_case(_app_case(), project_id=123)
        assert entries
        assert all(e["LlmFallbackEligible"] is False for e in entries)
        assert not any(e["Target"].get("dna_id") == "project_selector"
                       for e in entries)
