"""Phase B TSC compliance tests for the Python harness.

Context:
  Phase A migrated TSC storage from RunHistory → TestCaseEntity.
  Phase B stripped variable contracts (``parameter``, ``contractType``) out
  of the TSC JSON and into the suite-specific ``TestCaseVariableEntity``
  table. The Python harness writes TSC to ``TestCaseEntity`` via two paths:

    1. ``case_importer.build_test_step_complete`` (import-time TSC): emits
       the full step dict INCLUDING ``parameter``/``contractType`` so the
       backend can render steps with variable columns in the Library UI
       (variable contracts are extracted into TestCaseVariable rows by
       ``upsert_test_case_variables``).
    2. ``batch_standardizer._build_tsc_from_intent_hints`` (harness
       standardize stage): rebuilds TSC as an EXECUTION SKELETON only
       (``step_no`` + ``action`` + empty ``expectation``). After Phase B,
       this skeleton must NOT contain ``parameter`` or ``contractType``
       fields — variable contracts live in TestCaseVariable, not TSC.

  ``_strip_intent_hint_from_tsc`` is the P-Fix-TscPreserveFields path:
  loads the existing TestCaseEntity.TestStepComplete, removes only the
  ``intent_hint`` field (now promoted to a dedicated column), and
  preserves all other fields (including legacy ``parameter``/``contractType``
  if the case was imported before Phase B). This is the backward-compat
  safety net.

This file verifies:
  - ``_build_tsc_from_intent_hints`` output TSC has NO ``parameter``/``contractType`` (Phase B compliant).
  - ``_strip_intent_hint_from_tsc`` preserves legacy ``parameter``/``contractType`` (backward compat with pre-Phase B rows).
  - ``_strip_intent_hint_from_tsc`` handles TSC that already lacks ``parameter`` (new Phase B rows).
  - ``case_importer`` import flow targets ``TestCaseEntity`` (Phase A single source of truth) — source-contract assertion.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from semantic_harness._65_dryrun import batch_standardizer
from semantic_harness._90_pipeline import case_importer


# ── Helpers ────────────────────────────────────────────────────────────────


def _decode_tsc(tsc_b64: str) -> dict:
    """Decode Base64-encoded TSC JSON."""
    raw = base64.b64decode(tsc_b64).decode("utf-8")
    return json.loads(raw)


def _encode_tsc(payload: dict) -> str:
    """Encode a dict to Base64-encoded TSC JSON (mirror of build_test_step_complete)."""
    raw_json = json.dumps(payload, ensure_ascii=False)
    return base64.b64encode(raw_json.encode("utf-8")).decode("ascii")


def _make_entry(step_no, action="click", target_type="button", label="Test"):
    """Build a mock IntentHint entry for _build_tsc_from_intent_hints tests."""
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


def _make_legacy_tsc_b64(steps: list) -> str:
    """Build a legacy (pre-Phase B) TSC payload as Base64.

    Legacy TSC steps carry parameter/contractType inline.
    """
    payload = {"steps": steps, "source": "import_prebuild"}
    return _encode_tsc(payload)


def _repo_root() -> Path:
    """Return the project root (parent of tests/)."""
    return Path(__file__).resolve().parent.parent.parent


def _read_source(rel_path: str) -> str:
    """Read a source file under scripts/ by relative path."""
    full = _repo_root() / rel_path
    assert full.exists(), f"expected source file to exist: {full}"
    return full.read_text(encoding="utf-8")


# ── Tests: _build_tsc_from_intent_hints Phase B compliance ─────────────────


class TestBuildTscFromIntentHintsPhaseB:
    """``_build_tsc_from_intent_hints`` output TSC must be Phase B compliant.

    After Phase B, the harness-rebuilt TSC skeleton must NOT carry
    ``parameter`` or ``contractType`` fields — variable contracts live in
    the ``TestCaseVariableEntity`` table, not TSC.
    """

    def test_output_tsc_has_no_parameter_field(self):
        # The rebuilt TSC skeleton must NOT carry a `parameter` field on any
        # step — Phase B stripped variable contracts out of TSC.
        entries = [_make_entry(step_no=1, label="Username")]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        for step in payload["steps"]:
            assert "parameter" not in step, (
                "Phase B: rebuilt TSC step must NOT carry `parameter` field "
                "(variable contracts live in TestCaseVariableEntity)"
            )

    def test_output_tsc_has_no_contract_type_field(self):
        # The rebuilt TSC skeleton must NOT carry a `contractType` field on
        # any step — Phase B stripped variable contracts out of TSC.
        entries = [_make_entry(step_no=1, label="Username")]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        for step in payload["steps"]:
            assert "contractType" not in step, (
                "Phase B: rebuilt TSC step must NOT carry `contractType` "
                "field (variable contracts live in TestCaseVariableEntity)"
            )

    def test_output_tsc_step_keys_exactly_match_phase_b_contract(self):
        # Phase B contract: rebuilt TSC step carries EXACTLY {step_no, action,
        # expectation} — no variable fields, no intent_hint (Task 4).
        entries = [
            _make_entry(step_no=1, action="click", label="Submit"),
            _make_entry(step_no=2, action="verify", label="Result"),
        ]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=7, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        for step in payload["steps"]:
            assert set(step.keys()) == {"step_no", "action", "expectation"}, (
                f"Phase B: rebuilt TSC step keys must be exactly "
                f"{{step_no, action, expectation}} — got {set(step.keys())}"
            )

    def test_output_tsc_has_no_original_value_field(self):
        # Phase B also stripped `originalValue` (the variable value field).
        entries = [_make_entry(step_no=1, label="Username")]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        for step in payload["steps"]:
            assert "originalValue" not in step, (
                "Phase B: rebuilt TSC step must NOT carry `originalValue` "
                "field (variable contracts live in TestCaseVariableEntity)"
            )

    def test_output_tsc_source_marker_is_harness_standardize(self):
        # The harness-rebuilt TSC must tag itself with source=harness_standardize
        # so the backend can distinguish it from import_prebuild TSC (which
        # still carries parameter/contractType for backward compat).
        entries = [_make_entry(step_no=1)]
        tsc_b64 = batch_standardizer._build_tsc_from_intent_hints(
            case_id=1, intent_hints_entries=entries,
        )
        payload = _decode_tsc(tsc_b64)
        assert payload["source"] == "harness_standardize", (
            "rebuilt TSC must be tagged source=harness_standardize so "
            "downstream consumers know it is Phase B compliant (no variable fields)"
        )


# ── Tests: _strip_intent_hint_from_tsc backward compatibility ───────────────


class TestStripIntentHintFromTscBackwardCompat:
    """``_strip_intent_hint_from_tsc`` must preserve legacy TSC fields.

    Per P-Fix-TscPreserveFields (2026-08-21): this function loads the existing
    TestCaseEntity.TestStepComplete and removes ONLY the ``intent_hint``
    field (now promoted to a dedicated column). It must preserve all other
    fields, INCLUDING legacy ``parameter``/``contractType`` if the case was
    imported before Phase B. This is the backward-compat safety net.
    """

    def test_strip_preserves_legacy_parameter_and_contract_type(self):
        # Legacy TSC (pre-Phase B) carries parameter/contractType inline.
        # _strip_intent_hint_from_tsc must PRESERVE these fields (only
        # intent_hint is removed) so legacy cases continue to render
        # variable columns in the Library UI.
        legacy_steps = [
            {
                "step_no": 1, "action": "Click Login", "expectation": "",
                "parameter": "btnLogin", "contractType": 1,
                "originalValue": "", "intent_hint": {"action": "click"},
            },
            {
                "step_no": 2, "action": "Verify dashboard", "expectation": "Welcome {user}",
                "parameter": "user", "contractType": 2,
                "originalValue": "", "intent_hint": {"action": "verify"},
            },
        ]
        legacy_tsc = _make_legacy_tsc_b64(legacy_steps)

        # Mock the DB query: _strip_intent_hint_from_tsc imports
        # _get_connection locally inside its body
        # (``from semantic_harness._90_pipeline.case_importer import _get_connection``),
        # so we monkey-patch the source module's symbol directly (the import
        # resolves to the patched object at runtime).
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (legacy_tsc,)
        mock_conn.close = MagicMock()

        orig_get_connection = case_importer._get_connection
        case_importer._get_connection = lambda conn_str: mock_conn  # type: ignore
        try:
            result = batch_standardizer._strip_intent_hint_from_tsc(
                case_id=1, conn_str="Server=fake;",
            )
        finally:
            case_importer._get_connection = orig_get_connection  # type: ignore

        assert result is not None, "must return re-encoded TSC (not None)"
        payload = _decode_tsc(result)

        # All steps preserved
        assert len(payload["steps"]) == 2

        # parameter / contractType / originalValue PRESERVED (legacy fields)
        assert payload["steps"][0]["parameter"] == "btnLogin"
        assert payload["steps"][0]["contractType"] == 1
        assert payload["steps"][1]["parameter"] == "user"
        assert payload["steps"][1]["contractType"] == 2

        # intent_hint REMOVED from all steps (Phase 5E + Task 4)
        for step in payload["steps"]:
            assert "intent_hint" not in step, (
                "intent_hint must be stripped (now lives in TestCaseEntity.IntentHints column)"
            )

        # source must be tagged harness_standardize
        assert payload["source"] == "harness_standardize"

    def test_strip_handles_tsc_without_parameter_field(self):
        # New (Phase B compliant) TSC has NO parameter/contractType.
        # _strip_intent_hint_from_tsc must still process it correctly
        # (removing intent_hint only, leaving the lean Phase B skeleton intact).
        new_steps = [
            {
                "step_no": 1, "action": "Click Login", "expectation": "",
                "intent_hint": {"action": "click"},
            },
            {
                "step_no": 2, "action": "Verify dashboard", "expectation": "Welcome {user}",
                "intent_hint": {"action": "verify"},
            },
        ]
        new_tsc = _encode_tsc({"steps": new_steps, "source": "harness_standardize"})

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (new_tsc,)
        mock_conn.close = MagicMock()

        orig_get_connection = case_importer._get_connection
        case_importer._get_connection = lambda conn_str: mock_conn  # type: ignore
        try:
            result = batch_standardizer._strip_intent_hint_from_tsc(
                case_id=2, conn_str="Server=fake;",
            )
        finally:
            case_importer._get_connection = orig_get_connection  # type: ignore

        assert result is not None
        payload = _decode_tsc(result)

        assert len(payload["steps"]) == 2
        # Phase B skeleton intact: no parameter/contractType were present,
        # and they should NOT have been added back.
        for step in payload["steps"]:
            assert "parameter" not in step
            assert "contractType" not in step
            assert "intent_hint" not in step

    def test_strip_returns_none_when_conn_str_empty(self):
        # Per spec: when conn_str is empty (e.g., tests that don't have DB
        # access), the function returns None so the caller falls back to
        # _build_tsc_from_intent_hints.
        result = batch_standardizer._strip_intent_hint_from_tsc(
            case_id=1, conn_str="",
        )
        assert result is None, (
            "must return None when conn_str is empty (signals fallback to "
            "_build_tsc_from_intent_hints)"
        )

    def test_strip_returns_none_when_db_query_fails(self):
        # Per spec: DB connection failures are non-fatal — function logs a
        # warning and returns None so the caller can fall back.
        mock_conn = MagicMock()
        mock_conn.cursor.side_effect = Exception("DB connection failed")

        orig_get_connection = case_importer._get_connection
        case_importer._get_connection = lambda conn_str: mock_conn  # type: ignore
        try:
            result = batch_standardizer._strip_intent_hint_from_tsc(
                case_id=3, conn_str="Server=fake;",
            )
        finally:
            case_importer._get_connection = orig_get_connection  # type: ignore

        assert result is None, (
            "must return None on DB failure (non-fatal — caller falls back to _build_tsc_from_intent_hints)"
        )


# ── Tests: case_importer import flow targets TestCaseEntity (Phase A) ──────


class TestCaseImporterFlowPhaseA:
    """``case_importer.upsert_case`` + ``build_test_step_complete`` must write
    TSC to ``TestCaseEntity`` (Phase A single source of truth).

    Source-contract assertions — full integration requires a live DB.
    """

    def test_build_test_step_complete_emits_base64_tsc(self):
        # Sanity: build_test_step_complete produces a Base64-encoded TSC
        # that can be decoded back to a JSON payload.
        case = {
            "steps": [
                {"step_no": 1, "action": "Click Login", "expectation": "",
                 "parameter": "", "contractType": 0, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = case_importer.build_test_step_complete(case)
        assert isinstance(result, str)
        decoded = _decode_tsc(result)
        assert "steps" in decoded
        assert len(decoded["steps"]) == 1
        # Phase A: import-time TSC tags source=import_prebuild so the
        # orchestrator knows it must be re-standardized before execution.
        assert decoded["source"] == "import_prebuild", (
            "import-time TSC must tag source=import_prebuild so the "
            "orchestrator's FRESH-case check knows to re-standardize"
        )

    def test_upsert_case_targets_test_case_entity_table(self):
        # Source-contract: upsert_case writes TSC to TestCaseEntity
        # (NOT TestCaseRunHistoryEntity). This is the Phase A single-source-
        # of-truth contract.
        source = _read_source("scripts/semantic_harness/_90_pipeline/case_importer.py")

        # INSERT path must target TestCaseEntity
        assert "INSERT INTO TestCaseEntity" in source, (
            "Phase A: upsert_case INSERT must target TestCaseEntity "
            "(TSC single source of truth)"
        )
        # UPDATE path must target TestCaseEntity
        assert "UPDATE TestCaseEntity SET TestStepComplete" in source, (
            "Phase A: upsert_case UPDATE must target TestCaseEntity.TestStepComplete "
            "(NOT RunHistory.TestStepComplete)"
        )

        # Must NOT write TSC to RunHistory (Phase A regression guard)
        # case_importer should never touch TestCaseRunHistoryEntity for TSC.
        assert "INSERT INTO TestCaseRunHistoryEntity" not in source, (
            "Phase A regression guard: case_importer must NOT insert TSC "
            "into TestCaseRunHistoryEntity (TSC lives on TestCaseEntity only)"
        )

    def test_upsert_case_invokes_build_test_step_complete(self):
        # Source-contract: upsert_case builds TSC via build_test_step_complete
        # (the single TSC builder function for the import flow).
        source = _read_source("scripts/semantic_harness/_90_pipeline/case_importer.py")

        # Locate the upsert_case function body
        upsert_start = source.find("def upsert_case(")
        assert upsert_start > 0, "upsert_case function must exist"

        # Find the next function def to bound the body
        next_def = source.find("\ndef ", upsert_start + 1)
        if next_def < 0:
            next_def = len(source)
        upsert_body = source[upsert_start:next_def]

        assert "build_test_step_complete(case, project_id=project_id)" in upsert_body, (
            "upsert_case must build TSC via build_test_step_complete(case, project_id=project_id) "
            "— the single TSC builder for the import flow"
        )
        # TSC variable is used in both INSERT and UPDATE statements
        assert "test_step_complete" in upsert_body, (
            "upsert_case must assign build_test_step_complete output to "
            "the test_step_complete variable used in INSERT/UPDATE statements"
        )

    def test_upsert_case_upserts_test_case_variables_separately(self):
        # Phase B: variable contracts are persisted to TestCaseVariableEntity
        # SEPARATELY from TSC. upsert_case must call upsert_test_case_variables
        # so builtin variables like {timestamp} land in TestCaseVariable rows,
        # not embedded in TSC step.parameter.
        source = _read_source("scripts/semantic_harness/_90_pipeline/case_importer.py")

        upsert_start = source.find("def upsert_case(")
        assert upsert_start > 0
        next_def = source.find("\ndef ", upsert_start + 1)
        if next_def < 0:
            next_def = len(source)
        upsert_body = source[upsert_start:next_def]

        # Phase B: upsert_case must call upsert_test_case_variables
        # (variable contracts go to TestCaseVariableEntity, not TSC step.parameter)
        assert "upsert_test_case_variables(" in upsert_body, (
            "Phase B: upsert_case must call upsert_test_case_variables to "
            "persist variable contracts to TestCaseVariableEntity (NOT embed in TSC)"
        )

    def test_build_test_step_complete_carries_parameter_for_legacy_compat(self):
        # case_importer.build_test_step_complete intentionally INCLUDES
        # parameter/contractType in TSC. This is by design — the importer
        # writes initial TSC with these fields so the Library UI can render
        # variable columns. The harness standardize stage (batch_standardizer)
        # then strips them via _build_tsc_from_intent_hints.
        #
        # This is NOT a Phase B regression — it's the import-time contract.
        case = {
            "steps": [
                {"step_no": 1, "action": "Click Login", "expectation": "",
                 "parameter": "btnLogin", "contractType": 1, "originalValue": "",
                 "lockedStepScript": None},
            ]
        }
        result = case_importer.build_test_step_complete(case)
        decoded = _decode_tsc(result)
        step = decoded["steps"][0]
        # Import-time TSC carries parameter/contractType (legacy compat for Library UI)
        assert step["parameter"] == "btnLogin", (
            "import-time TSC must carry parameter field for Library UI rendering"
        )
        assert step["contractType"] == 1, (
            "import-time TSC must carry contractType field for Library UI rendering"
        )
