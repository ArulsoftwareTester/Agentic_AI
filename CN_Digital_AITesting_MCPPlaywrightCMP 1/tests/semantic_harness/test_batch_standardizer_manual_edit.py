"""Unit tests for manual_edit protection and the carry-over consistency guard
in ``batch_standardizer._persist_to_db``.

- A ``manual_edit`` IntentHint whose label still matches the step action
  survives re-standardization verbatim (the regenerated hint is discarded).
- A ``manual_edit`` hint whose label no longer matches the edited step is
  replaced by the regenerated hint.
- When the LLM produced no hint for a step, an existing hint is carried over
  only when its label matches the step action; otherwise it is dropped.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from semantic_harness._65_dryrun import batch_standardizer


CASE_ID = 1


def _existing(step_no, label, value, action="click", source="manual_edit"):
    return {
        "StepNo": step_no,
        "Action": action,
        "Target": {
            "action": action,
            "target_type": "element",
            "label": label,
            "value": value,
        },
        "LlmFallbackEligible": False,
        "Source": source,
    }


def _new_hint(label, value, action="click"):
    return {
        "action": action,
        "target_type": "element",
        "label": label,
        "value": value,
        "llm_fallback_eligible": False,
    }


def _persist(intent_hints, existing, step_actions):
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions = MagicMock(RequestException=Exception)
    ok = MagicMock(status_code=200)
    ok.json.return_value = {"Tag": 1}
    mock_requests.post.return_value = ok
    with patch.object(batch_standardizer, "requests", mock_requests), \
            patch.object(batch_standardizer, "_strip_intent_hint_from_tsc", return_value="{}"):
        batch_standardizer._persist_to_db(
            [CASE_ID], intent_hints, "http://localhost:5001",
            existing_hints={CASE_ID: existing},
            step_actions={(CASE_ID, no): text for no, text in step_actions.items()},
        )
    calls = [c for c in mock_requests.post.call_args_list if "UpdateIntentHints" in str(c)]
    assert len(calls) == 1
    entries = json.loads(calls[0].kwargs["json"]["IntentHints"])
    return {e["StepNo"]: e for e in entries}


def test_matching_manual_edit_hint_survives_restandardize():
    manual = _existing(7, "test.pdf", {"strategy": "accessibility_id", "value": "test.pdf"})
    result = _persist(
        {(CASE_ID, 7): _new_hint("test.pdf more button",
                                 {"strategy": "accessibility_id", "value": "test.pdf more button"})},
        {7: manual},
        {7: 'Click "test.pdf" more button'},
    )
    assert result[7] == manual


def test_stale_manual_edit_hint_is_replaced_by_regenerated_hint():
    manual = _existing(7, "test.pdf", {"strategy": "accessibility_id", "value": "test.pdf"})
    result = _persist(
        {(CASE_ID, 7): _new_hint("Share", {"strategy": "accessibility_id", "value": "Share"})},
        {7: manual},
        {7: 'Click "Share" menu item'},
    )
    assert result[7]["Source"] == "harness_standardize"
    assert result[7]["Target"]["value"] == {"strategy": "accessibility_id", "value": "Share"}


def test_manual_edit_back_hint_without_label_is_kept_when_llm_produced_none():
    manual = _existing(4, "", None, action="back")
    result = _persist(
        {(CASE_ID, 1): _new_hint("Outlook", {"strategy": "accessibility_id", "value": "Outlook"})},
        {4: manual},
        {1: 'Launch "Outlook" app', 4: "Press Back to close drawer"},
    )
    assert result[4] == manual


def test_mismatched_existing_hint_is_dropped_instead_of_carried_over():
    stale = _existing(
        4, "First email with attachment",
        {"strategy": "android_uiautomator", "value": "new UiSelector().className(\"android.widget.ListView\")"},
        source="harness_standardize",
    )
    result = _persist(
        {(CASE_ID, 1): _new_hint("Outlook", {"strategy": "accessibility_id", "value": "Outlook"})},
        {4: stale},
        {1: 'Launch "Outlook" app', 4: "Press Back to close drawer"},
    )
    assert 4 not in result


def test_matching_existing_hint_is_still_carried_over():
    existing = _existing(
        5, "First email (Inbox list item)",
        {"strategy": "xpath", "value": "(//android.widget.ListView/*)[1]"},
        source="harness_standardize",
    )
    result = _persist(
        {(CASE_ID, 1): _new_hint("Outlook", {"strategy": "accessibility_id", "value": "Outlook"})},
        {5: existing},
        {1: 'Launch "Outlook" app', 5: "Click first email in Inbox list"},
    )
    assert result[5]["Target"]["label"] == "First email (Inbox list item)"
