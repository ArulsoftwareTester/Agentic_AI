"""Unit tests for TSC rebuild in batch_standardizer.

Verifies that ``_build_tsc_from_intent_hints`` rebuilds a Base64-encoded
TestStepComplete JSON payload from standardized IntentHint entries.

Spec:
  - harness-semantic-layer-integration-consistency (Task 1.4)
  - unify-harness-update-flow-and-promote-intenthint (Task 4): the TSC is now
    an execution skeleton only — the ``intent_hint`` field is NO LONGER
    embedded in TestStepComplete steps. IntentHint lives exclusively in the
    ``TestCaseEntity.IntentHints`` column (persisted by ``_persist_to_db``).
"""
from __future__ import annotations

import base64
import json
from unittest.mock import MagicMock, patch

import pytest

# The builder function is private (leading underscore), so access it via the
# module rather than importing the symbol directly.
from semantic_harness._65_dryrun import batch_standardizer


# ── Helpers ────────────────────────────────────────────────────────────────


def _decode_tsc(tsc_b64: str) -> dict:
    """Decode Base64-encoded TSC JSON."""
    raw = base64.b64decode(tsc_b64).decode("utf-8")
    return json.loads(raw)


def _make_entry(step_no, action="click", target_type="button", label="Test"):
    """Build a mock IntentHint entry."""
    return {
        "StepNo": step_no,
        "Action": action,
        "Target": {
            "action": action,
            "target_type": target_type,
            "label": label,
        },
        "LlmFallbackEligible": False,
        "Source": "harness_standardize",
    }


# ── Tests ──────────────────────────────────────────────────────────────────


class TestBuildTscFromIntentHints:
    """Verify the TSC rebuild contract from standardized IntentHint entries."""

    def test_empty_entries_returns_valid_empty_steps(self):
        # An empty entries list must still yield a well-formed JSON payload
        # with an empty steps array and the harness_standardize source tag,
        # so the backend always receives a valid TestStepComplete column.
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=42, intent_hints_entries=[],
        )
        payload = _decode_tsc(tsc_b64)
        assert payload == {"steps": [], "source": "harness_standardize"}

    def test_single_entry_builds_correct_step(self):
        # A single IntentHint entry must produce a single step whose fields
        # are mapped from the entry (step_no, action). Per Task 4 the step
        # no longer carries an ``intent_hint`` field — IntentHint lives
        # exclusively in the IntentHints DB column (persisted by _persist_to_db).
        entry = _make_entry(
            step_no=1, action="click",
            target_type="button", label="Submit",
        )
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=[entry],
        )
        payload = _decode_tsc(tsc_b64)
        steps = payload["steps"]
        assert len(steps) == 1
        step = steps[0]
        assert step["step_no"] == 1
        # P-Fix-TscActionText: action is now reconstructed as full text
        # (verb + label + target_type) for readability in Run/Edit View.
        assert step["action"] == "click 'Submit' button"
        # Task 4: intent_hint is NO LONGER embedded in the TSC step dict.
        assert "intent_hint" not in step

    def test_multiple_entries_preserve_input_order(self):
        # _build_tsc_from_intent_hints preserves the input order of entries.
        # The caller (_persist_to_db) pre-sorts entries by StepNo before
        # calling this function, so the function itself does not need to
        # sort. This test verifies the order-preservation contract.
        entries = [
            _make_entry(step_no=3),
            _make_entry(step_no=1),
            _make_entry(step_no=2),
        ]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=7, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        step_nos = [s["step_no"] for s in payload["steps"]]
        # Order preserved as-is (caller is responsible for pre-sorting)
        assert step_nos == [3, 1, 2]

    def test_tsc_is_base64_encoded(self):
        # The return value must be a Base64-encoded ASCII string, not raw
        # JSON, matching the case_importer.build_test_step_complete format.
        entries = [_make_entry(step_no=1)]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=entries,
        )
        assert isinstance(tsc_b64, str)
        # Base64 decoder must accept it without raising.
        decoded_bytes = base64.b64decode(tsc_b64)
        # Decoded bytes must be valid UTF-8 JSON.
        json.loads(decoded_bytes.decode("utf-8"))

    def test_tsc_contains_source_harness_standardize(self):
        # The payload must tag itself as coming from the harness standardize
        # stage so downstream consumers can distinguish it from other sources.
        entries = [_make_entry(step_no=1)]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        assert payload["source"] == "harness_standardize"

    def test_step_does_not_embed_intent_hint(self):
        # Task 4 (unify-harness-update-flow): the TSC step dict must NOT
        # contain an ``intent_hint`` field. IntentHint is stored exclusively
        # in the TestCaseEntity.IntentHints column (persisted by _persist_to_db
        # via POST /TestCase/UpdateIntentHints), removing the prior
        # dual-source ambiguity between TestStepComplete.intent_hint
        # (legacy_file) and the IntentHints column (db).
        entry = _make_entry(
            step_no=2, action="input",
            target_type="text_field", label="Username",
        )
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=5, intent_hints_entries=[entry],
        )
        payload = _decode_tsc(tsc_b64)
        step = payload["steps"][0]
        assert "intent_hint" not in step
        # The entry's Target is intentionally dropped (it lives in the
        # IntentHints column, not TestStepComplete).
        assert set(step.keys()) == {"step_no", "action", "expectation"}

    def test_step_action_from_entry_action(self):
        # The step's action field must come from the entry's Action field,
        # not from Target.action, so the orchestrator dispatches correctly.
        # P-Fix-TscActionText: action is now reconstructed as full text.
        entry = _make_entry(step_no=1, action="hover")
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=[entry],
        )
        payload = _decode_tsc(tsc_b64)
        step = payload["steps"][0]
        assert step["action"] == "hover 'Test' button"

    def test_step_expectation_is_empty(self):
        # The harness standardize stage does not generate expectations; the
        # expectation field must be an empty string so the orchestrator does
        # not assert a stale expectation from the legacy TestStepComplete.
        entries = [_make_entry(step_no=1)]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        step = payload["steps"][0]
        assert step["expectation"] == ""


# ── _persist_to_db tests (Task 1) ─────────────────────────────────────────


def _make_hint(action="click", label="Save", llm_fallback_eligible=False):
    """Build a minimal IntentHint dict for _persist_to_db tests."""
    return {
        "action": action,
        "target_type": "button",
        "label": label,
        "llm_fallback_eligible": llm_fallback_eligible,
    }


def _intent_hints_post_calls(mock_requests):
    """Filter post calls to the UpdateIntentHints endpoint only."""
    return [
        c for c in mock_requests.post.call_args_list
        if "UpdateIntentHints" in str(c)
    ]


def _tsc_post_calls(mock_requests):
    """Filter post calls to the UpdateTestStepComplete endpoint only."""
    return [
        c for c in mock_requests.post.call_args_list
        if "UpdateTestStepComplete" in str(c)
    ]


class TestPersistToDb:
    """Verify _persist_to_db calls both endpoints and returns correct counts.

    Spec: unify-harness-update-flow-and-promote-intenthint (Task 1).
    """

    def test_non_empty_hints_calls_both_endpoints(self):
        # Given non-empty intent_hints, _persist_to_db must call both
        # POST /TestCase/UpdateIntentHints and POST /TestCase/UpdateTestStepComplete
        # per case, and return counts reflecting the successful persists.
        hints = {
            (1, 1): _make_hint(label="Save"),
            (1, 2): _make_hint(label="Submit"),
        }
        mock_requests = MagicMock()
        mock_requests.RequestException = Exception
        mock_requests.exceptions = MagicMock(RequestException=Exception)
        success_resp = MagicMock()
        success_resp.status_code = 200
        success_resp.json.return_value = {"Tag": 1}
        mock_requests.post.return_value = success_resp

        with patch.object(batch_standardizer, "requests", mock_requests):
            counts = batch_standardizer._persist_to_db(
                [1], hints, "http://localhost:5001",
            )

        assert counts == {
            "intent_hints_persisted": 1,
            "tsc_persisted": 1,
        }
        # One UpdateIntentHints POST + one UpdateTestStepComplete POST.
        assert len(_intent_hints_post_calls(mock_requests)) == 1
        assert len(_tsc_post_calls(mock_requests)) == 1

    def test_tsc_body_has_no_intent_hint_field(self):
        # The TestStepComplete JSON built by _build_tsc_from_intent_hints
        # (called inside _persist_to_db) must NOT embed intent_hint per step.
        hints = {
            (1, 1): _make_hint(label="Save"),
        }
        mock_requests = MagicMock()
        mock_requests.RequestException = Exception
        mock_requests.exceptions = MagicMock(RequestException=Exception)
        success_resp = MagicMock()
        success_resp.status_code = 200
        success_resp.json.return_value = {"Tag": 1}
        mock_requests.post.return_value = success_resp

        with patch.object(batch_standardizer, "requests", mock_requests):
            batch_standardizer._persist_to_db([1], hints, "http://localhost:5001")

        tsc_calls = _tsc_post_calls(mock_requests)
        assert len(tsc_calls) == 1
        tsc_body = tsc_calls[0].kwargs.get("json", {})
        tsc_b64 = tsc_body["TestStepCompleteJson"]
        payload = _decode_tsc(tsc_b64)
        for step in payload["steps"]:
            assert "intent_hint" not in step

    def test_none_project_does_not_pollute_nav_config(self):
        # P-Fix-NavPolluteNoneProject (2026-09-22): _persist_to_db's project
        # parameter is OPTIONAL and defaults to None. It used to call
        # configure_for_project(None) unconditionally, which rebound the
        # module-global nav_menu_config.CURRENT_PROJECT to None and wiped
        # ROUTE_TO_MENU — poisoning every later consumer in the same process
        # (cross-test pollution: ~150 downstream pytest failures in a full
        # suite run). With project=None the nav config must stay untouched.
        from semantic_harness._00_config import nav_menu_config

        hints = {
            (1, 1): _make_hint(label="Save"),
        }
        mock_requests = MagicMock()
        mock_requests.RequestException = Exception
        mock_requests.exceptions = MagicMock(RequestException=Exception)
        success_resp = MagicMock()
        success_resp.status_code = 200
        success_resp.json.return_value = {"Tag": 1}
        mock_requests.post.return_value = success_resp

        original_project = nav_menu_config.CURRENT_PROJECT
        try:
            with patch.object(batch_standardizer, "requests", mock_requests):
                batch_standardizer._persist_to_db(
                    [1], hints, "http://localhost:5001", project=None,
                )
            assert nav_menu_config.CURRENT_PROJECT == original_project
            assert nav_menu_config.ACTUAL_MENUS, (
                "ROUTE_TO_MENU/ACTUAL_MENUS must not be wiped by a "
                "project=None persist call"
            )
        finally:
            nav_menu_config.CURRENT_PROJECT = original_project

    def test_real_project_rescopes_nav_config(self):
        # When a REAL project is passed, _persist_to_db still re-scopes the
        # nav config for that project (existing P-Fix-MenuResolvedUrlAtImport
        # behavior) and restores it afterwards so the test stays hermetic.
        from semantic_harness._00_config import nav_menu_config

        hints = {
            (1, 1): _make_hint(label="Save"),
        }
        mock_requests = MagicMock()
        mock_requests.RequestException = Exception
        mock_requests.exceptions = MagicMock(RequestException=Exception)
        success_resp = MagicMock()
        success_resp.status_code = 200
        success_resp.json.return_value = {"Tag": 1}
        mock_requests.post.return_value = success_resp

        original_project = nav_menu_config.CURRENT_PROJECT
        try:
            with patch.object(batch_standardizer, "requests", mock_requests):
                batch_standardizer._persist_to_db(
                    [1], hints, "http://localhost:5001", project="dealforce",
                )
            assert nav_menu_config.CURRENT_PROJECT == "dealforce"
        finally:
            nav_menu_config.CURRENT_PROJECT = original_project
