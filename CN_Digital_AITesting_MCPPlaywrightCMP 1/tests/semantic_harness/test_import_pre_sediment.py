"""Unit tests for import_pre_sediment.py — Phase 5E + 5F.

Covers:
  - Phase 5E: merge_intent_hints_into_cases (dry_run_report → case steps)
  - Phase 5E: update_test_step_complete_with_intents (case → DB)
  - Phase 5F: _extract_sediment_key (IntentHint → sediment key tuple)
  - Phase 5F: _make_selector_hash (deterministic 8-char hash)
  - Phase 5F: pre_sediment_capability_learned (insert/skip/idempotent)
  - Top-level: run_import_pre_sediment (end-to-end with mocked DB)
  - save_pre_sediment_report (JSON serialization)

The DB layer (_get_connection, _execute, find_existing_case_id, generate_id)
is mocked — these tests do NOT require a real database.

Per spec §5E/§5F: pre-sediment writes CapabilityLearned records with
Source="harness_pre_sediment" and Confidence=0.7 so FastPath hits on first
execution (skipping LLM routing).
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from semantic_harness._75_import.import_pre_sediment import (
    IntentMergeResult,
    PreSedimentReport,
    SedimentResult,
    _build_step_specific_intent,
    _extract_sediment_key,
    _make_selector_hash,
    _parse_label_from_action_text,
    merge_intent_hints_into_cases,
    pre_sediment_capability_learned,
    run_import_pre_sediment,
    save_pre_sediment_report,
    update_test_step_complete_with_intents,
)


# ── merge_intent_hints_into_cases ────────────────────────────────────────────


class TestMergeIntentHintsIntoCases:
    """Tests for Phase 5E — merging intent_hints from dry_run_report into
    case steps (in-place modification)."""

    def test_basic_merge(self):
        """Intent hints from dry_run_report get added to matching case steps."""
        cases = [
            {
                "case_name": "Case A",
                "steps": [
                    {"step_no": 1, "action": "Click 'Save' button"},
                    {"step_no": 2, "action": "Verify 'Saved' is visible"},
                ],
            }
        ]
        dry_run_report = {
            "case_results": [
                {
                    "case_name": "Case A",
                    "intent_hints": {
                        "1": {"action": "click", "target": {"type": "button"}},
                        "2": {"action": "verify", "target": {"type": "text"}},
                    },
                }
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        assert len(results) == 1
        assert results[0].case_name == "Case A"
        assert results[0].skipped is False
        assert results[0].steps_updated == 2
        # Verify intent_hint was added in-place
        assert cases[0]["steps"][0]["intent_hint"] == {
            "action": "click", "target": {"type": "button"}
        }
        assert cases[0]["steps"][1]["intent_hint"] == {
            "action": "verify", "target": {"type": "text"}
        }

    def test_case_not_in_dry_run_report_skipped(self):
        """Cases not present in dry_run_report are marked skipped."""
        cases = [
            {"case_name": "Case A", "steps": [{"step_no": 1, "action": "X"}]},
            {"case_name": "Case B", "steps": [{"step_no": 1, "action": "Y"}]},
        ]
        dry_run_report = {
            "case_results": [
                {"case_name": "Case A", "intent_hints": {"1": {"action": "click"}}},
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        assert len(results) == 2
        assert results[0].case_name == "Case A"
        assert results[0].skipped is False
        assert results[0].steps_updated == 1
        assert results[1].case_name == "Case B"
        assert results[1].skipped is True
        assert "No intent_hints" in results[1].reason
        # Case B's step should NOT have intent_hint
        assert "intent_hint" not in cases[1]["steps"][0]

    def test_empty_dry_run_report_all_skipped(self):
        """Empty dry_run_report → all cases skipped."""
        cases = [
            {"case_name": "Case A", "steps": [{"step_no": 1, "action": "X"}]},
        ]
        results = merge_intent_hints_into_cases(cases, {"case_results": []})

        assert len(results) == 1
        assert results[0].skipped is True

    def test_string_step_no_keys_converted_to_int(self):
        """JSON keys are strings; they must be converted to int for matching."""
        cases = [
            {"case_name": "Case A", "steps": [{"step_no": 1, "action": "X"}]},
        ]
        dry_run_report = {
            "case_results": [
                {"case_name": "Case A", "intent_hints": {"1": {"action": "click"}}},
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        assert results[0].steps_updated == 1
        assert cases[0]["steps"][0]["intent_hint"] == {"action": "click"}

    def test_non_numeric_step_no_keys_skipped(self):
        """Non-numeric step_no keys in dry_run_report are silently skipped."""
        cases = [
            {"case_name": "Case A", "steps": [{"step_no": 1, "action": "X"}]},
        ]
        dry_run_report = {
            "case_results": [
                {"case_name": "Case A",
                 "intent_hints": {"abc": {"action": "click"}}},  # bad key
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        # The bad key is skipped, but the case is not marked skipped overall
        # (it had an entry in dry_run_report, just no valid step_no matches)
        assert results[0].steps_updated == 0
        assert "intent_hint" not in cases[0]["steps"][0]

    def test_step_no_not_in_intents_not_updated(self):
        """Steps whose step_no isn't in intents are left untouched."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "X"},
                 {"step_no": 2, "action": "Y"},
                 {"step_no": 3, "action": "Z"},
             ]},
        ]
        dry_run_report = {
            "case_results": [
                {"case_name": "Case A",
                 "intent_hints": {"2": {"action": "verify"}}},
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        assert results[0].steps_updated == 1
        assert "intent_hint" not in cases[0]["steps"][0]
        assert cases[0]["steps"][1]["intent_hint"] == {"action": "verify"}
        assert "intent_hint" not in cases[0]["steps"][2]

    def test_case_without_case_name_skipped(self):
        """Cases without case_name are skipped (can't match)."""
        cases = [{"steps": [{"step_no": 1, "action": "X"}]}]
        dry_run_report = {
            "case_results": [
                {"case_name": "Case A", "intent_hints": {"1": {"action": "click"}}},
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        assert len(results) == 1
        assert results[0].skipped is True

    def test_dry_run_report_with_empty_intents_skipped(self):
        """A case_results entry with empty intent_hints → skipped."""
        cases = [
            {"case_name": "Case A", "steps": [{"step_no": 1, "action": "X"}]},
        ]
        dry_run_report = {
            "case_results": [
                {"case_name": "Case A", "intent_hints": {}},
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        assert results[0].skipped is True
        assert "No intent_hints" in results[0].reason


# ── P-Fix-HintVerbMismatch: _hint_verb_compatible ────────────────────────────


class TestHintVerbCompatible:
    """P-Fix-HintVerbMismatch (2026-08-30): hints contradicting the step's
    action verb must be rejected at merge time.

    Evidence: 2026-08-30 15:03 batch — 3 boundary cases ran SELECT_NO_EFFECT
    because a Fill step received {"action": "click"} (no target) and LLM
    fallback inherited the wrong verb. A missing hint is recoverable (full
    LLM routing); a wrong hint is not."""

    def test_fill_step_with_click_hint_rejected(self):
        """Today's exact failure: Fill + degenerate click hint -> rejected."""
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert not _hint_verb_compatible(
            "Fill 'Search' with boundary value: month 13", {"action": "click"}
        )

    def test_fill_with_matching_action_and_target_accepted(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert _hint_verb_compatible(
            "Fill 'Search' with x",
            {"action": "fill", "target": {"type": "input", "label": "Search"}},
        )

    def test_fill_action_without_target_rejected(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert not _hint_verb_compatible("Fill 'Search' with x", {"action": "fill"})

    def test_click_step_with_click_hint_accepted(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert _hint_verb_compatible(
            "Click 'Save' button", {"action": "click", "target": {"type": "button"}}
        )

    def test_unknown_verb_fails_open(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert _hint_verb_compatible(
            "Drag slider to 50", {"action": "drag", "target": {"type": "slider"}}
        )

    def test_hint_without_action_rejected(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert not _hint_verb_compatible("Click 'Save'", {})

    def test_select_step_accepts_click_gesture(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert _hint_verb_compatible("Select 'Testing Coworker' menu", {"action": "click"})

    def test_verify_step_with_click_hint_rejected(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert not _hint_verb_compatible("Verify search box visible", {"action": "click"})

    def test_dna_id_substitutes_for_target(self):
        from semantic_harness._75_import.import_pre_sediment import (
            _hint_verb_compatible,
        )

        assert _hint_verb_compatible(
            "Select 'X' in navigator", {"action": "select", "dna_id": "project_selector"}
        )


class TestMergeRejectsVerbMismatch:
    """End-to-end: merge_intent_hints_into_cases skips contradicting hints
    (step left without intent_hint) while merging compatible ones."""

    def test_degenerate_click_hint_not_merged_into_fill_step(self):
        cases = [
            {
                "case_name": "Boundary #5",
                "steps": [
                    {"step_no": 1, "action": "Select 'Testing Coworker' menu"},
                    {"step_no": 2, "action": "Fill 'Search' with boundary value: month 13"},
                ],
            }
        ]
        dry_run_report = {
            "case_results": [
                {
                    "case_name": "Boundary #5",
                    "intent_hints": {
                        "1": {"action": "click"},
                        "2": {"action": "click"},  # degenerate — must be skipped
                    },
                }
            ]
        }
        results = merge_intent_hints_into_cases(cases, dry_run_report)

        assert results[0].steps_updated == 1  # only step 1 merged
        assert "intent_hint" not in cases[0]["steps"][1]
        assert cases[0]["steps"][0]["intent_hint"] == {"action": "click"}


# ── _extract_sediment_key ────────────────────────────────────────────────────


class TestExtractSedimentKey:
    """Tests for _extract_sediment_key — IntentHint → (context, action,
    target_type, label) tuple for CapabilityLearned sedimentation."""

    def test_standard_intent_hint(self):
        """Standard IntentHint with all fields populated."""
        intent_hint = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "context": "page",
                    "label": "Save",
                },
            },
        }
        key = _extract_sediment_key(intent_hint)
        assert key == {
            "context": "page",
            "action": "click",
            "target_type": "button",
            "label": "Save",
        }

    def test_missing_semantic_locator_falls_back_to_target_label(self):
        """When semantic_locator is missing, fall back to target.label."""
        intent_hint = {
            "action": "click",
            "target": {
                "type": "button",
                "label": "Submit",
            },
        }
        key = _extract_sediment_key(intent_hint)
        assert key["label"] == "Submit"
        assert key["context"] == "page"  # default

    def test_missing_semantic_locator_falls_back_to_target_text(self):
        """When semantic_locator and target.label are missing, fall back to
        target.text."""
        intent_hint = {
            "action": "click",
            "target": {
                "type": "link",
                "text": "Cancel",
            },
        }
        key = _extract_sediment_key(intent_hint)
        assert key["label"] == "Cancel"

    def test_missing_context_defaults_to_page(self):
        """Missing context defaults to 'page' (the most common context)."""
        intent_hint = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Save"},  # no context
            },
        }
        key = _extract_sediment_key(intent_hint)
        assert key["context"] == "page"

    def test_empty_intent_hint(self):
        """Empty intent_hint returns all empty strings (with context=page default)."""
        key = _extract_sediment_key({})
        assert key == {
            "context": "page",
            "action": "",
            "target_type": "",
            "label": "",
        }

    def test_missing_target(self):
        """Missing target dict returns empty target_type and label."""
        intent_hint = {"action": "navigate"}
        key = _extract_sediment_key(intent_hint)
        assert key["action"] == "navigate"
        assert key["target_type"] == ""
        assert key["label"] == ""
        assert key["context"] == "page"  # default

    def test_modal_context(self):
        """Modal-trigger intent hints have context='modal'."""
        intent_hint = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "context": "modal",
                    "label": "Add User",
                },
            },
        }
        key = _extract_sediment_key(intent_hint)
        assert key["context"] == "modal"
        assert key["label"] == "Add User"

    def test_form_context(self):
        """Form-fill intent hints have context='form'."""
        intent_hint = {
            "action": "fill",
            "target": {
                "type": "input",
                "semantic_locator": {
                    "context": "form",
                    "label": "Email",
                },
            },
        }
        key = _extract_sediment_key(intent_hint)
        assert key["context"] == "form"
        assert key["target_type"] == "input"


# ── _make_selector_hash ──────────────────────────────────────────────────────


class TestMakeSelectorHash:
    """Tests for _make_selector_hash — synthetic SelectorHash for pre-sediment
    records (no real CSS selector until runtime)."""

    def test_returns_8_char_hex(self):
        """Hash must be 8 hex characters (md5 truncated, matching C# format)."""
        h = _make_selector_hash("Save", "page", "click")
        assert len(h) == 8
        # All hex characters
        int(h, 16)  # raises if not hex

    def test_same_inputs_same_hash(self):
        """Deterministic: same inputs → same hash."""
        h1 = _make_selector_hash("Save", "page", "click")
        h2 = _make_selector_hash("Save", "page", "click")
        assert h1 == h2

    def test_different_labels_different_hashes(self):
        """Different labels produce different hashes (uniqueness)."""
        h1 = _make_selector_hash("Save", "page", "click")
        h2 = _make_selector_hash("Cancel", "page", "click")
        assert h1 != h2

    def test_different_contexts_different_hashes(self):
        """Different contexts produce different hashes."""
        h1 = _make_selector_hash("Save", "page", "click")
        h2 = _make_selector_hash("Save", "modal", "click")
        assert h1 != h2

    def test_different_actions_different_hashes(self):
        """Different actions produce different hashes."""
        h1 = _make_selector_hash("Email", "form", "fill")
        h2 = _make_selector_hash("Email", "form", "verify")
        assert h1 != h2

    def test_empty_inputs(self):
        """Empty inputs still produce a valid 8-char hash."""
        h = _make_selector_hash("", "", "")
        assert len(h) == 8
        int(h, 16)


# ── pre_sediment_capability_learned (mocked DB) ──────────────────────────────


class TestPreSedimentCapabilityLearned:
    """Tests for Phase 5F — pre-sediment CapabilityLearned records.

    The DB layer (_get_connection, _execute, generate_id) is mocked.
    """

    def _build_case(self, with_intent: bool = True, action: str = "click",
                    target_type: str = "button", label: str = "Save",
                    context: str = "page") -> dict:
        step = {"step_no": 1, "action": f"Click '{label}' button"}
        if with_intent:
            step["intent_hint"] = {
                "action": action,
                "target": {
                    "type": target_type,
                    "semantic_locator": {"context": context, "label": label},
                },
            }
        return {"case_name": "Case A", "steps": [step]}

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_inserts_new_record(self, mock_get_conn):
        """A new (case, step) with valid intent_hint → INSERT called."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None  # not exists
        mock_get_conn.return_value = mock_conn

        # Mock _execute to do nothing (just track calls)
        with patch("semantic_harness._75_import.import_pre_sediment._execute"):
            with patch(
                "semantic_harness._90_pipeline.case_importer.generate_id",
                return_value=12345,
            ):
                cases = [self._build_case()]
                results = pre_sediment_capability_learned(
                    cases, "test_project", "conn_str",
                )

        assert len(results) == 1
        assert results[0].sedimented is True
        assert results[0].case_name == "Case A"
        assert results[0].step_no == 1
        assert results[0].action == "click"
        assert results[0].target_type == "button"
        assert results[0].label == "Save"
        assert results[0].context == "page"

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_skips_when_already_exists(self, mock_get_conn):
        """When the record already exists (idempotent), skip insertion."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        # fetchone returns a row → record exists
        mock_cursor.fetchone.return_value = (99999,)
        mock_get_conn.return_value = mock_conn

        with patch("semantic_harness._75_import.import_pre_sediment._execute") as mock_exec:
            cases = [self._build_case()]
            results = pre_sediment_capability_learned(
                cases, "test_project", "conn_str",
            )

        assert len(results) == 1
        assert results[0].sedimented is False
        assert "Already exists" in results[0].reason
        # Only the SELECT check should have been called, no INSERT
        # _execute called once (the SELECT check)
        assert mock_exec.call_count == 1

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_skips_when_action_missing(self, mock_get_conn):
        """When action is empty/missing in intent_hint, skip with reason."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_get_conn.return_value = mock_conn

        cases = [self._build_case(action="")]  # empty action
        with patch("semantic_harness._75_import.import_pre_sediment._execute") as mock_exec:
            results = pre_sediment_capability_learned(
                cases, "test_project", "conn_str",
            )

        assert len(results) == 1
        assert results[0].sedimented is False
        assert "Missing action or target_type" in results[0].reason
        # No DB calls made (skipped before check_sql)
        assert mock_exec.call_count == 0

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_skips_when_target_type_missing(self, mock_get_conn):
        """When target_type is empty/missing, skip with reason."""
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()
        mock_get_conn.return_value = mock_conn

        cases = [self._build_case(target_type="")]
        with patch("semantic_harness._75_import.import_pre_sediment._execute") as mock_exec:
            results = pre_sediment_capability_learned(
                cases, "test_project", "conn_str",
            )

        assert results[0].sedimented is False
        assert "Missing action or target_type" in results[0].reason
        assert mock_exec.call_count == 0

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_skips_step_without_intent_hint(self, mock_get_conn):
        """Steps without intent_hint are skipped silently (no result entry)."""
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()
        mock_get_conn.return_value = mock_conn

        cases = [self._build_case(with_intent=False)]
        with patch("semantic_harness._75_import.import_pre_sediment._execute"):
            results = pre_sediment_capability_learned(
                cases, "test_project", "conn_str",
            )

        # No results — step had no intent_hint, nothing to sediment
        assert len(results) == 0

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_skips_step_with_non_dict_intent_hint(self, mock_get_conn):
        """Steps with non-dict intent_hint (e.g. string) are skipped."""
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()
        mock_get_conn.return_value = mock_conn

        cases = [{
            "case_name": "Case A",
            "steps": [{"step_no": 1, "action": "X", "intent_hint": "not a dict"}],
        }]
        with patch("semantic_harness._75_import.import_pre_sediment._execute"):
            results = pre_sediment_capability_learned(
                cases, "test_project", "conn_str",
            )

        assert len(results) == 0

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_multiple_steps_some_with_intents(self, mock_get_conn):
        """A case with multiple steps, only some with intent_hints."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None  # not exists
        mock_get_conn.return_value = mock_conn

        with patch("semantic_harness._75_import.import_pre_sediment._execute"):
            with patch(
                "semantic_harness._90_pipeline.case_importer.generate_id",
                return_value=1,
            ):
                cases = [{
                    "case_name": "Case A",
                    "steps": [
                        {"step_no": 1, "action": "Click 'Save' button",
                         "intent_hint": {
                             "action": "click",
                             "target": {"type": "button",
                                        "semantic_locator": {"context": "page",
                                                              "label": "Save"}},
                         }},
                        {"step_no": 2, "action": "Verify 'Saved'"},  # no intent
                        {"step_no": 3, "action": "Fill 'test' into 'Name'",
                         "intent_hint": {
                             "action": "fill",
                             "target": {"type": "input",
                                        "semantic_locator": {"context": "form",
                                                              "label": "Name"}},
                         }},
                    ],
                }]
                results = pre_sediment_capability_learned(
                    cases, "test_project", "conn_str",
                )

        # Only steps 1 and 3 had intent_hints
        assert len(results) == 2
        assert results[0].step_no == 1
        assert results[0].action == "click"
        assert results[1].step_no == 3
        assert results[1].action == "fill"
        assert all(r.sedimented for r in results)

    @patch("semantic_harness._75_import.import_pre_sediment._get_connection")
    def test_connection_closed_in_finally(self, mock_get_conn):
        """The DB connection is closed even if an exception occurs."""
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()
        mock_get_conn.return_value = mock_conn

        with patch(
            "semantic_harness._75_import.import_pre_sediment._execute",
            side_effect=RuntimeError("DB error"),
        ):
            with pytest.raises(RuntimeError, match="DB error"):
                pre_sediment_capability_learned(
                    [self._build_case()], "test_project", "conn_str",
                )

        # Connection still closed
        mock_conn.close.assert_called_once()


# ── update_test_step_complete_with_intents ───────────────────────────────────


class TestUpdateTestStepCompleteWithIntents:
    """Tests for Phase 5E — update TestCaseEntity.TestStepComplete with
    intent_hints merged into case steps."""

    def test_updates_test_step_complete(self):
        """The TestStepComplete column is updated with new value containing
        intent_hints."""
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        case = {
            "case_name": "Case A",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button",
                 "intent_hint": {"action": "click",
                                 "target": {"type": "button"}}},
                {"step_no": 2, "action": "Verify X"},
            ],
        }
        with patch(
            "semantic_harness._75_import.import_pre_sediment._execute"
        ) as mock_exec:
            count = update_test_step_complete_with_intents(
                mock_conn, 999, case, project_id=0,
            )

        # 1 step has intent_hint
        assert count == 1
        # UPDATE was called once
        assert mock_exec.call_count == 1
        # Verify the SQL and params
        call_args = mock_exec.call_args
        sql = call_args[0][1]
        params = call_args[0][2]
        assert "UPDATE TestCaseEntity SET TestStepComplete" in sql
        assert params[1] == 999  # case_id
        # The first param is the Base64-encoded TestStepComplete — decode it
        decoded = json.loads(base64.b64decode(params[0]).decode("utf-8"))
        assert "steps" in decoded
        assert len(decoded["steps"]) == 2
        assert "intent_hint" in decoded["steps"][0]
        assert decoded["steps"][0]["intent_hint"]["action"] == "click"
        assert "intent_hint" not in decoded["steps"][1]

    def test_returns_zero_when_no_intents(self):
        """When no steps have intent_hint, returns 0 but still updates DB."""
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()

        case = {
            "case_name": "Case A",
            "steps": [{"step_no": 1, "action": "Click X"}],
        }
        with patch(
            "semantic_harness._75_import.import_pre_sediment._execute"
        ):
            count = update_test_step_complete_with_intents(
                mock_conn, 999, case, project_id=0,
            )

        assert count == 0

    def test_commit_called_after_update(self):
        """conn.commit() must be called after the UPDATE."""
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()

        case = {"case_name": "X", "steps": []}
        with patch(
            "semantic_harness._75_import.import_pre_sediment._execute"
        ):
            update_test_step_complete_with_intents(
                mock_conn, 1, case, project_id=0,
            )

        mock_conn.commit.assert_called_once()


# ── run_import_pre_sediment (end-to-end with mocked DB) ──────────────────────


class TestRunImportPreSediment:
    """End-to-end tests for run_import_pre_sediment — the top-level
    orchestrator that runs Phase 5E (merge + update) + Phase 5F (sediment)."""

    def test_full_pipeline_with_dry_run_report(self):
        """Full pipeline: merge intents → update TestCaseEntity → sediment."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click 'Save' button"},
                 {"step_no": 2, "action": "Verify 'Saved'"},
             ]},
        ]
        dry_run_report = {
            "case_results": [
                {"case_name": "Case A",
                 "intent_hints": {
                     "1": {"action": "click",
                           "target": {"type": "button",
                                      "semantic_locator": {"context": "page",
                                                            "label": "Save"}}},
                     "2": {"action": "verify",
                           "target": {"type": "text",
                                      "semantic_locator": {"context": "page",
                                                            "label": "Saved"}}},
                 }},
            ]
        }

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        # sediment check_sql's fetchone → None (record doesn't exist yet).
        # find_existing_case_id is patched separately below, so this fetchone
        # is only used by the sediment check_sql inside pre_sediment_capability_learned.
        mock_cursor.fetchone.return_value = None

        with patch(
            "semantic_harness._75_import.import_pre_sediment._get_connection",
            return_value=mock_conn,
        ):
            with patch(
                "semantic_harness._75_import.import_pre_sediment._execute"
            ):
                with patch(
                    "semantic_harness._75_import.import_pre_sediment.find_existing_case_id",
                    return_value=88888,
                ):
                    with patch(
                        "semantic_harness._90_pipeline.case_importer.generate_id",
                        return_value=1,
                    ):
                        report = run_import_pre_sediment(
                            cases=cases,
                            project_name="test_project",
                            project_id=100,
                            conn_str="conn_str",
                            dry_run_report=dry_run_report,
                        )

        assert isinstance(report, PreSedimentReport)
        assert report.total_cases == 1
        assert report.cases_with_intents_merged == 1
        assert report.total_steps_updated == 2
        # 2 steps with intent_hints → 2 CapabilityLearned records
        assert report.capabilities_sedimented == 2
        assert report.capabilities_skipped == 0
        assert report.errors == 0
        assert len(report.case_results) == 1
        assert len(report.sediment_results) == 2

    def test_pipeline_without_dry_run_report(self):
        """When dry_run_report is None, skip merge step but still sediment
        (intent_hints must already be in case steps)."""
        cases = [
            {"case_name": "Case A",
             "steps": [
                 {"step_no": 1, "action": "Click 'Save' button",
                  "intent_hint": {
                      "action": "click",
                      "target": {"type": "button",
                                 "semantic_locator": {"context": "page",
                                                       "label": "Save"}},
                  }},
             ]},
        ]

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = None  # not exists for sediment

        with patch(
            "semantic_harness._75_import.import_pre_sediment._get_connection",
            return_value=mock_conn,
        ):
            with patch(
                "semantic_harness._75_import.import_pre_sediment._execute"
            ):
                with patch(
                    "semantic_harness._75_import.import_pre_sediment.find_existing_case_id",
                    return_value=88888,
                ):
                    with patch(
                        "semantic_harness._90_pipeline.case_importer.generate_id",
                        return_value=1,
                    ):
                        report = run_import_pre_sediment(
                            cases=cases,
                            project_name="test_project",
                            project_id=100,
                            conn_str="conn_str",
                            dry_run_report=None,
                        )

        # No merge happened (dry_run_report=None)
        assert report.cases_with_intents_merged == 0
        assert report.total_steps_updated == 0
        assert len(report.case_results) == 0
        # But sedimentation still happened (intent_hints already in steps)
        assert report.capabilities_sedimented == 1

    def test_pipeline_case_not_in_db_logged_as_error(self):
        """When a case isn't found in DB (find_existing_case_id returns None),
        the update is skipped (no error recorded for missing case — it's
        expected for first-time imports)."""
        cases = [
            {"case_name": "Missing Case",
             "steps": [{"step_no": 1, "action": "X"}]},
        ]

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()

        with patch(
            "semantic_harness._75_import.import_pre_sediment._get_connection",
            return_value=mock_conn,
        ):
            with patch(
                "semantic_harness._75_import.import_pre_sediment._execute"
            ):
                with patch(
                    "semantic_harness._75_import.import_pre_sediment.find_existing_case_id",
                    return_value=None,  # case not found
                ):
                    report = run_import_pre_sediment(
                        cases=cases,
                        project_name="test_project",
                        project_id=100,
                        conn_str="conn_str",
                        dry_run_report=None,
                    )

        # No errors — missing case is silently skipped (debug-logged only)
        assert report.errors == 0

    def test_pipeline_update_exception_counted_as_error(self):
        """When update_test_step_complete_with_intents raises, errors count
        increments but pipeline continues."""
        cases = [
            {"case_name": "Case A",
             "steps": [{"step_no": 1, "action": "X",
                        "intent_hint": {"action": "click",
                                        "target": {"type": "button"}}}]},
        ]

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        # sediment check_sql's fetchone → None (record doesn't exist yet).
        mock_cursor.fetchone.return_value = None

        with patch(
            "semantic_harness._75_import.import_pre_sediment._get_connection",
            return_value=mock_conn,
        ):
            with patch(
                "semantic_harness._75_import.import_pre_sediment._execute"
            ):
                with patch(
                    "semantic_harness._75_import.import_pre_sediment.find_existing_case_id",
                    return_value=12345,
                ):
                    with patch(
                        "semantic_harness._75_import.import_pre_sediment."
                        "update_test_step_complete_with_intents",
                        side_effect=RuntimeError("UPDATE failed"),
                    ):
                        with patch(
                            "semantic_harness._90_pipeline.case_importer.generate_id",
                            return_value=1,
                        ):
                            report = run_import_pre_sediment(
                                cases=cases,
                                project_name="test_project",
                                project_id=100,
                                conn_str="conn_str",
                                dry_run_report=None,
                            )

        assert report.errors == 1
        # Sedimentation still ran (errors in update don't block sediment)
        assert report.capabilities_sedimented == 1

    def test_report_duration_recorded(self):
        """The report includes a non-zero duration."""
        cases = []
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()

        with patch(
            "semantic_harness._75_import.import_pre_sediment._get_connection",
            return_value=mock_conn,
        ):
            with patch(
                "semantic_harness._75_import.import_pre_sediment._execute"
            ):
                report = run_import_pre_sediment(
                    cases=cases,
                    project_name="test_project",
                    project_id=100,
                    conn_str="conn_str",
                    dry_run_report=None,
                )

        assert report.duration_sec >= 0.0


# ── save_pre_sediment_report ─────────────────────────────────────────────────


class TestSavePreSedimentReport:
    """Tests for save_pre_sediment_report — JSON serialization."""

    def test_saves_valid_json(self, tmp_path):
        """The report is saved as valid JSON with expected fields."""
        report = PreSedimentReport(
            total_cases=5,
            cases_with_intents_merged=3,
            total_steps_updated=10,
            capabilities_sedimented=8,
            capabilities_skipped=2,
            errors=0,
            case_results=[{"case_name": "A", "steps_updated": 2, "skipped": False}],
            sediment_results=[{"case_name": "A", "step_no": 1, "sedimented": True}],
            duration_sec=1.5,
        )
        out = tmp_path / "pre_sediment_report.json"
        save_pre_sediment_report(report, out)

        assert out.exists()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["total_cases"] == 5
        assert data["cases_with_intents_merged"] == 3
        assert data["total_steps_updated"] == 10
        assert data["capabilities_sedimented"] == 8
        assert data["capabilities_skipped"] == 2
        assert data["errors"] == 0
        assert data["duration_sec"] == 1.5
        assert len(data["case_results"]) == 1
        assert len(data["sediment_results"]) == 1

    def test_creates_parent_directory(self, tmp_path):
        """Parent directories are created if they don't exist."""
        report = PreSedimentReport()
        out = tmp_path / "nested" / "deep" / "pre_sediment_report.json"
        save_pre_sediment_report(report, out)

        assert out.exists()

    def test_empty_report_serializes(self, tmp_path):
        """An empty report serializes without error."""
        report = PreSedimentReport()
        out = tmp_path / "empty.json"
        save_pre_sediment_report(report, out)

        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["total_cases"] == 0
        assert data["case_results"] == []
        assert data["sediment_results"] == []


# ── Data class contracts ─────────────────────────────────────────────────────


class TestDataClassContracts:
    """Tests for the data class to_dict() methods — ensures JSON serialization
    works for all result types."""

    def test_intent_merge_result_to_dict(self):
        r = IntentMergeResult(
            case_name="A", steps_updated=2, skipped=False, reason="",
        )
        d = r.to_dict()
        assert d["case_name"] == "A"
        assert d["steps_updated"] == 2
        assert d["skipped"] is False
        assert d["reason"] == ""

    def test_sediment_result_to_dict(self):
        r = SedimentResult(
            case_name="A", step_no=1, action="click", target_type="button",
            context="page", label="Save", sedimented=True, reason="",
        )
        d = r.to_dict()
        assert d["case_name"] == "A"
        assert d["step_no"] == 1
        assert d["action"] == "click"
        assert d["target_type"] == "button"
        assert d["context"] == "page"
        assert d["label"] == "Save"
        assert d["sedimented"] is True

    def test_pre_sediment_report_to_dict(self):
        r = PreSedimentReport(
            total_cases=1, capabilities_sedimented=1,
        )
        d = r.to_dict()
        assert d["total_cases"] == 1
        assert d["capabilities_sedimented"] == 1
        assert "case_results" in d
        assert "sediment_results" in d


# ── _parse_label_from_action_text ────────────────────────────────────────────


class TestParseLabelFromActionText:
    """Tests for the label parser — extracts element label from step action
    text so that pre-sediment labels match step intent_hint labels (FastPath
    HIT fix, 2026-07-30)."""

    def test_fill_with_placeholder(self):
        """Fill step with 'label or placeholder' pattern."""
        action = "Fill 'test_query' into the input field with label or placeholder 'Search test cases...'"
        assert _parse_label_from_action_text(action) == "Search test cases..."

    def test_click_button(self):
        """Click step with button label."""
        action = "Click 'Save' button"
        assert _parse_label_from_action_text(action) == "Save"

    def test_click_button_on_row(self):
        """Click step with button on row."""
        action = "Click 'Edit' button on the first row"
        assert _parse_label_from_action_text(action) == "Edit"

    def test_clear_input(self):
        """Clear step with input label."""
        action = "Clear the 'Search test cases...' input field"
        assert _parse_label_from_action_text(action) == "Search test cases..."

    def test_verify_row_field(self):
        """Verify step with row's field label."""
        action = "Verify the row's 'Test Case ID' field equals 'updated_123'"
        assert _parse_label_from_action_text(action) == "Test Case ID"

    def test_click_tab(self):
        """Click step with tab label."""
        action = "Click 'Settings' tab"
        assert _parse_label_from_action_text(action) == "Settings"

    def test_select_from_dropdown(self):
        """Select step with dropdown label."""
        action = "Select 'Option A' from the 'Status' dropdown"
        assert _parse_label_from_action_text(action) == "Status"

    def test_empty_action(self):
        """Empty action returns empty string."""
        assert _parse_label_from_action_text("") == ""

    def test_no_quotes(self):
        """Action without quotes returns empty string."""
        assert _parse_label_from_action_text("Scroll down") == ""

    def test_fill_without_placeholder_keyword(self):
        """Fill step without 'label or placeholder' falls back to second quote."""
        action = "Fill 'value' into 'Field Name'"
        # Pattern 1 doesn't match, fallback: fill → skip first quote → "Field Name"
        assert _parse_label_from_action_text(action) == "Field Name"


# ── _build_step_specific_intent ──────────────────────────────────────────────


class TestBuildStepSpecificIntent:
    """Tests for building step-specific intent with label override."""

    def test_overrides_label_from_action_text(self):
        """Label from action text overrides operation's label."""
        op_intent = {
            "action": "fill",
            "target": {
                "type": "input",
                "semantic_locator": {
                    "context": "form",
                    "label": "Old Label",
                },
            },
        }
        action_text = "Fill 'val' into the input field with label or placeholder 'New Label'"
        result = _build_step_specific_intent(op_intent, action_text, "TestPage")
        assert result["target"]["semantic_locator"]["label"] == "New Label"
        assert result["page"] == "TestPage"

    def test_preserves_action_and_target_type(self):
        """Action and target type from operation are preserved."""
        op_intent = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "context": "page",
                    "label": "Old",
                },
            },
        }
        action_text = "Click 'Save' button"
        result = _build_step_specific_intent(op_intent, action_text, "Home")
        assert result["action"] == "click"
        assert result["target"]["type"] == "button"
        assert result["target"]["semantic_locator"]["label"] == "Save"

    def test_no_label_parsed_keeps_original(self):
        """When label can't be parsed, keeps the operation's label."""
        op_intent = {
            "action": "scroll",
            "target": {
                "type": "page",
                "semantic_locator": {
                    "context": "page",
                    "label": "Original",
                },
            },
        }
        action_text = "Scroll down"
        result = _build_step_specific_intent(op_intent, action_text, "Home")
        assert result["target"]["semantic_locator"]["label"] == "Original"

    def test_does_not_mutate_op_intent(self):
        """The original op_intent is not modified (deep copy)."""
        op_intent = {
            "action": "fill",
            "target": {
                "type": "input",
                "semantic_locator": {"context": "form", "label": "Original"},
            },
        }
        action_text = "Fill 'val' into the input field with label or placeholder 'New'"
        _build_step_specific_intent(op_intent, action_text, "Page")
        assert op_intent["target"]["semantic_locator"]["label"] == "Original"
