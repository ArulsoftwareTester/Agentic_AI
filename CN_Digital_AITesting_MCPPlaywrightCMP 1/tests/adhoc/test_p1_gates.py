"""P1 quality gates (close-quality-loop spec): P1-A + P1-C.

Spec: close-quality-loop-hint-gate-and-ontology-freshness.

P1-A hint↔action consistency gate:
    Before an LLM-generated IntentHint is injected into a case step, its
    ``action`` verb must be derivable from the step's action text. A
    mismatched hint (e.g. a drag hint for a "Click header menu ..." step,
    the exact bug that produced precheck KeyError "action 'drag' not in
    ACTION_BLOCKS") is rejected: the step keeps its original generator
    hint, a REJECTED audit line is logged, and the count surfaces as
    ``hint_gate_rejected`` in the batch_standardize_cases return dict.
    When the action text yields no derivable verb the gate passes (never
    over-block on coverage holes).

P1-C step_no stable fallback key:
    When a step's ``step_no`` is missing/0 or duplicates an earlier
    step_no within the SAME case, the 1-based enumeration position is used
    as a stable fallback key. StepRef building
    (``_build_step_refs_from_cases``) and hint injection
    (``_inject_intent_hints_into_cases``) share the same key space via
    ``_effective_step_no``, so hints can never be silently lost or
    overwritten by key collisions.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p1_gates.py -v --tb=short
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    _build_step_refs_from_cases,
    _derive_expected_action_verbs,
    _effective_step_no,
    _inject_intent_hints_into_cases,
    _validate_hint_action_consistency,
    batch_standardize_cases,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


class FakeLLMClient:
    """Minimal fake LLM client (same contract as the task3 test file)."""

    def __init__(self, responses=None, *, configured=True):
        self._configured = configured
        self._call_log = []
        self.endpoint = "https://fake.test"
        self.deployment = "fake-deployment"
        self.api_key = "fake-key" if configured else ""
        if isinstance(responses, str):
            responses = [responses]
        self._responses = list(responses or [])

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self._call_log.append({"prompt": prompt, "context": context})
        if self._responses:
            return self._responses.pop(0)
        return ""

    @property
    def call_count(self):
        return len(self._call_log)


# ─────────────────────────────────────────────────────────────────────────────
# P1-A: hint↔action consistency gate (pure function)
# ─────────────────────────────────────────────────────────────────────────────


class TestHintActionConsistencyGate:
    """_validate_hint_action_consistency: reject / pass decisions."""

    def test_click_action_rejects_drag_hint(self):
        """Spec scenario 1: drag hint for a 'Click header menu' step → reject."""
        hint = {"action": "drag", "target_type": "row", "label": "row"}
        assert _validate_hint_action_consistency(
            hint, "Click header menu 'Test Case Library'",
        ) is False

    def test_drag_action_accepts_drag_hint(self):
        """Spec scenario 2: drag hint for a 'Drag the row' step → pass."""
        hint = {"action": "drag", "target_type": "row", "label": "row"}
        assert _validate_hint_action_consistency(
            hint, "Drag the row to position 5",
        ) is True

    def test_underivable_action_text_passes(self):
        """Spec scenario 3: no derivable verb → pass (never over-block)."""
        hint = {"action": "click", "target_type": "button", "label": "?"}
        assert _validate_hint_action_consistency(
            hint, "Perform the ritual",
        ) is True

    def test_missing_hint_action_passes(self):
        """Hint without an ``action`` field cannot be judged → pass."""
        assert _validate_hint_action_consistency({}, "Click 'Save' button") is True
        assert _validate_hint_action_consistency(
            {"action": ""}, "Click 'Save' button",
        ) is True

    def test_hint_verb_outside_whitelist_passes(self):
        """Hint verbs outside the gate vocabulary cannot be judged → pass."""
        assert _validate_hint_action_consistency(
            {"action": "press_button"}, "Click 'Save' button",
        ) is True

    def test_press_key_derives_keyboard_not_click(self):
        """Order matters: 'Press Enter key' → keyboard, NOT click."""
        assert _derive_expected_action_verbs("Press Enter key") == {"keyboard"}
        assert _validate_hint_action_consistency(
            {"action": "keyboard"}, "Press Enter key",
        ) is True
        assert _validate_hint_action_consistency(
            {"action": "click"}, "Press Enter key",
        ) is False

    def test_fill_synonyms_derive_fill(self):
        """enter/type/input are fill synonyms."""
        assert _derive_expected_action_verbs(
            "Enter 'admin' in the username field",
        ) == {"fill"}
        assert _validate_hint_action_consistency(
            {"action": "fill"}, "Enter 'admin' in the username field",
        ) is True

    def test_navigate_menu_derives_navigate(self):
        """'Open ... menu/page' derives navigate."""
        assert "navigate" in _derive_expected_action_verbs(
            "Open the 'Settings' menu",
        )

    def test_compound_action_derives_multiple_verbs(self):
        """Compound action text yields every implied verb (set semantics)."""
        derived = _derive_expected_action_verbs("Fill 'Name' then click 'Save'")
        assert derived == {"fill", "click"}

    def test_select_and_verify_synonyms(self):
        """select/choose/pick → select; verify/check/assert/confirm → verify."""
        assert "select" in _derive_expected_action_verbs(
            "Select 'Testing Coworker' in project navigator",
        )
        assert "verify" in _derive_expected_action_verbs(
            "Verify 'Test Case Library' is visible",
        )


class TestGateQuotedKeywordExclusion:
    """P-Fix-QuotedKeywordExclusion at the gate layer: verbs are matched on
    unquoted text only — quoted element names / expected values must not
    contribute verbs.

    Evidence (hint_refresh_sweep 2026-09-24, Upload files-1/2/3 steps
    5/6/11): the LLM emitted correct hints but the incremental gate DROPPED
    9 entries because 'Upload Files' triggered the upload rule and 'File
    Content Type' triggered the fill (\btype\b) rule.
    """

    def test_upload_files_button_click_hint_passes(self):
        """点击'Upload Files'按钮: quoted element name must not derive upload."""
        text = "点击‘Upload Files’按钮"
        assert _derive_expected_action_verbs(text) == set()
        assert _validate_hint_action_consistency({"action": "click"}, text) is True

    def test_file_content_type_verify_hint_passes(self):
        """验证'File Content Type'…'Source Content': quoted "type" must not
        derive fill; the correct verify hint must pass."""
        text = "验证‘File Content Type’字段下显示文本‘Source Content’"
        assert _derive_expected_action_verbs(text) == set()
        assert _validate_hint_action_consistency({"action": "verify"}, text) is True

    def test_upload_successfully_toast_verify_hint_passes(self):
        """验证页面提示'Upload successfully!': quoted toast text must not
        derive upload."""
        text = "验证页面提示‘Upload successfully!’"
        assert _derive_expected_action_verbs(text) == set()
        assert _validate_hint_action_consistency({"action": "verify"}, text) is True

    def test_english_quoted_element_name_does_not_derive_verb(self):
        """English counterpart: the verb stays derivable from unquoted text,
        but quoted words contribute nothing."""
        assert _derive_expected_action_verbs("Click 'Upload Files' button") == {
            "click",
        }
        assert _validate_hint_action_consistency(
            {"action": "click"}, "Click 'Upload Files' button",
        ) is True

    def test_verb_outside_quotes_still_derives(self):
        """Element-type words phrased OUTSIDE the quotes still drive
        derivation (no over-stripping)."""
        assert "upload" in _derive_expected_action_verbs(
            "Upload the 'report.csv' file",
        )


# ─────────────────────────────────────────────────────────────────────────────
# P1-A: gate wiring in _inject_intent_hints_into_cases
# ─────────────────────────────────────────────────────────────────────────────


class TestGateWiringInInjection:
    """The gate runs during hint injection; rejections keep the original hint."""

    def test_mismatched_hint_rejected_original_preserved(self, caplog):
        """Rejected hint → step keeps its original intent_hint + audit log."""
        cases = [{
            "case_name": "c1",
            "steps": [{
                "step_no": 1,
                "action": "Click header menu 'Test Case Library'",
                "intent_hint": {
                    "action": "click", "target_type": "menu_item",
                    "label": "Test Case Library",
                },
            }],
        }]
        llm_hint = {
            "action": "drag", "target_type": "row", "label": "row",
            "value": "position 5",
        }
        with caplog.at_level(logging.WARNING):
            injected, rejected = _inject_intent_hints_into_cases(
                cases, {(1, 1): llm_hint},
            )
        assert injected == 0
        assert rejected == 1
        # Original generator hint preserved — the drag hint was dropped.
        assert cases[0]["steps"][0]["intent_hint"]["action"] == "click"
        assert cases[0]["steps"][0]["intent_hint"]["label"] == "Test Case Library"
        # Audit log line per spec.
        rejected_lines = [
            r for r in caplog.messages
            if r.startswith("[HintConsistencyGate] REJECTED")
        ]
        assert len(rejected_lines) == 1
        assert "case_id=1" in rejected_lines[0]
        assert "step_no=1" in rejected_lines[0]
        assert "hint_action=drag" in rejected_lines[0]

    def test_consistent_hint_injected(self):
        """Consistent hint → injected normally, no rejection."""
        cases = [{
            "case_name": "c1",
            "steps": [{
                "step_no": 1,
                "action": "Drag the row to position 5",
                "intent_hint": {
                    "action": "drag", "target_type": "row", "label": "old",
                },
            }],
        }]
        llm_hint = {
            "action": "drag", "target_type": "row", "label": "row",
            "value": "position 5",
        }
        injected, rejected = _inject_intent_hints_into_cases(
            cases, {(1, 1): llm_hint},
        )
        assert injected == 1
        assert rejected == 0
        assert cases[0]["steps"][0]["intent_hint"] is llm_hint

    def test_gate_rejected_count_surfaces_in_batch_standardize_cases(
        self, tmp_path,
    ):
        """Source-driven end-to-end: hint_gate_rejected lands in the return dict."""
        cases = [
            {
                "case_name": "case-click",
                "template_type": "smoke",
                "steps": [{
                    "step_no": 1,
                    "action": "Click header menu 'Test Case Library'",
                    "intent_hint": {
                        "action": "click", "target_type": "menu_item",
                        "label": "Test Case Library",
                    },
                }],
            },
            {
                "case_name": "case-drag",
                "template_type": "smoke",
                "steps": [{
                    "step_no": 1,
                    "action": "Drag the row to position 5",
                    "intent_hint": {
                        "action": "drag", "target_type": "row",
                        "label": "old",
                    },
                }],
            },
        ]
        cases_json = tmp_path / "generated_cases_v2.json"
        cases_json.write_text(
            json.dumps({"cases": cases}), encoding="utf-8",
        )

        # LLM echoes case_id/step_no (P1-B) and returns a drag hint for
        # BOTH steps — the click step's hint must be gate-rejected.
        llm = FakeLLMClient(responses=json.dumps([
            {"case_id": 1, "step_no": 1, "action": "drag",
             "target_type": "row", "label": "row", "value": "position 5",
             "llm_fallback_eligible": False},
            {"case_id": 2, "step_no": 1, "action": "drag",
             "target_type": "row", "label": "row", "value": "position 5",
             "llm_fallback_eligible": False},
        ]))
        result = batch_standardize_cases(
            project="",
            case_ids=[],
            backend_api_url="http://localhost:5001",
            llm_client=llm,
            cases_json_path=str(cases_json),
        )

        assert result["hint_gate_rejected"] == 1
        out = result["standardized_cases"]
        # Click step: LLM drag hint REJECTED — original click hint kept.
        assert out[0]["steps"][0]["intent_hint"]["action"] == "click"
        # Drag step: LLM drag hint accepted.
        assert out[1]["steps"][0]["intent_hint"]["action"] == "drag"
        assert llm.call_count == 1


# ─────────────────────────────────────────────────────────────────────────────
# P1-C: step_no stable fallback key
# ─────────────────────────────────────────────────────────────────────────────


class TestStepNoFallback:
    """_effective_step_no + shared key space between build and inject."""

    def test_missing_step_no_falls_back_to_position(self):
        """Spec scenario: missing step_no → 1-based position key, hint lands."""
        cases = [{
            "case_name": "c1",
            "steps": [
                {"action": "Click 'Alpha' button"},  # no step_no
                {"step_no": 2, "action": "Click 'Beta' button"},
            ],
        }]
        refs = _build_step_refs_from_cases(cases)
        assert [r["step_no"] for r in refs] == [1, 2]

        hint = {"action": "click", "label": "Alpha"}
        injected, rejected = _inject_intent_hints_into_cases(
            cases, {(1, 1): hint},
        )
        assert injected == 1
        assert rejected == 0
        assert cases[0]["steps"][0]["intent_hint"] is hint

    def test_zero_step_no_falls_back_to_position(self):
        """step_no=0 is treated as missing → position fallback."""
        cases = [{
            "case_name": "c1",
            "steps": [
                {"step_no": 0, "action": "Click 'Alpha' button"},
                {"step_no": 2, "action": "Click 'Beta' button"},
            ],
        }]
        refs = _build_step_refs_from_cases(cases)
        assert [r["step_no"] for r in refs] == [1, 2]

    def test_duplicate_step_no_both_steps_get_own_hints(self):
        """Spec scenario: duplicate step_no → both steps get their OWN hints."""
        cases = [{
            "case_name": "c1",
            "steps": [
                {"step_no": 1, "action": "Click 'Alpha' button"},
                {"step_no": 1, "action": "Click 'Beta' button"},  # duplicate
            ],
        }]
        refs = _build_step_refs_from_cases(cases)
        # Second step gets fallback key 2 (its position) — unique keys.
        assert [r["step_no"] for r in refs] == [1, 2]

        hint_a = {"action": "click", "label": "Alpha"}
        hint_b = {"action": "click", "label": "Beta"}
        injected, rejected = _inject_intent_hints_into_cases(
            cases, {(1, 1): hint_a, (1, 2): hint_b},
        )
        assert injected == 2
        assert rejected == 0
        # No loss / no overwrite — each step received its own hint.
        assert cases[0]["steps"][0]["intent_hint"] is hint_a
        assert cases[0]["steps"][1]["intent_hint"] is hint_b

    def test_duplicate_step_no_position_collision_resolved(self):
        """Fallback key must stay unique even when it collides with a raw
        step_no: steps [{step_no:2}, {step_no:2}] → keys [2, 3]."""
        cases = [{
            "case_name": "c1",
            "steps": [
                {"step_no": 2, "action": "Click 'Alpha' button"},
                {"step_no": 2, "action": "Click 'Beta' button"},
            ],
        }]
        refs = _build_step_refs_from_cases(cases)
        assert [r["step_no"] for r in refs] == [2, 3]

        hint_a = {"action": "click", "label": "Alpha"}
        hint_b = {"action": "click", "label": "Beta"}
        injected, _rejected = _inject_intent_hints_into_cases(
            cases, {(1, 2): hint_a, (1, 3): hint_b},
        )
        assert injected == 2
        assert cases[0]["steps"][0]["intent_hint"] is hint_a
        assert cases[0]["steps"][1]["intent_hint"] is hint_b

    def test_empty_action_step_consumes_position(self):
        """Steps with empty action are skipped from refs but still consume
        their enumeration position — build and inject share one key space."""
        cases = [{
            "case_name": "c1",
            "steps": [
                {"step_no": 1, "action": ""},  # skipped from refs, position 1
                {"action": "Click 'Beta' button"},  # no step_no → key 2
            ],
        }]
        refs = _build_step_refs_from_cases(cases)
        assert len(refs) == 1
        assert refs[0]["step_no"] == 2

        hint = {"action": "click", "label": "Beta"}
        injected, _rejected = _inject_intent_hints_into_cases(
            cases, {(1, 2): hint},
        )
        assert injected == 1
        assert cases[0]["steps"][1]["intent_hint"] is hint

    def test_string_step_no_coerced(self):
        """Numeric-string step_no ("3") is coerced and used as-is."""
        seen: set = set()
        assert _effective_step_no({"step_no": "3"}, 1, seen) == 3
        assert _effective_step_no({"step_no": "garbage"}, 2, seen) == 2

    def test_fallback_logs_warning(self, caplog):
        """Fallback application is logged for audit."""
        cases = [{
            "case_name": "c1",
            "steps": [{"action": "Click 'Alpha' button"}],
        }]
        with caplog.at_level(logging.WARNING):
            _build_step_refs_from_cases(cases)
        fallback_lines = [
            m for m in caplog.messages
            if m.startswith("[StepNoFallback]")
        ]
        assert len(fallback_lines) == 1
        assert "missing" in fallback_lines[0]

    def test_well_formed_case_uses_raw_step_no(self):
        """Well-formed cases keep raw step_nos — no behavior change."""
        cases = [{
            "case_name": "c1",
            "steps": [
                {"step_no": 1, "action": "Click 'Alpha' button"},
                {"step_no": 2, "action": "Click 'Beta' button"},
                {"step_no": 3, "action": "Click 'Gamma' button"},
            ],
        }]
        refs = _build_step_refs_from_cases(cases)
        assert [r["step_no"] for r in refs] == [1, 2, 3]
        hints = {
            (1, i): {"action": "click", "label": str(i)} for i in (1, 2, 3)
        }
        injected, rejected = _inject_intent_hints_into_cases(cases, hints)
        assert injected == 3
        assert rejected == 0
