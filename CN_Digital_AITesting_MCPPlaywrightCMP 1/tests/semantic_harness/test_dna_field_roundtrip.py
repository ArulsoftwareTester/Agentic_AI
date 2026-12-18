"""Unit tests for the DNA field DB round-trip simulation.

DNA fields (``dna_id``, ``dna_suggested_id``, ``dna_params``) flow through a
long pipeline:
  case_importer → Base64 encode → DB storage → backend decode →
  JSON parse → MCP args transfer (``InjectDnaFromHint``)

Fields can be lost at any stage. ``simulate_dna_field_roundtrip`` simulates the
full round-trip locally and verifies field integrity. These tests cover:

  1. ``dna_id`` survives the round-trip
  2. ``dna_params`` survives the round-trip
  3. ``dna_suggested_id`` survives the round-trip
  4. Multiple DNA steps (project_selector, header_menu_button,
     table_action_button) all survive
  5. Non-DNA steps are unchanged (no dna_id injected)
  6. Empty ``dna_params`` ({}) is handled without crash
  7. Base64 encode → decode produces identical JSON

Note: ``simulate_dna_field_roundtrip`` always calls
``build_test_step_complete(case_dict, project_id=1)``, which prepends a project
switch step (``dna_id="project_selector"``) and renumbers subsequent steps by
+1. Tests account for this prepended step.
"""
from __future__ import annotations

import base64
import json

import pytest

from semantic_harness._65_dryrun.mock_runner import (
    _build_mcp_args_from_intent_hint,
    simulate_dna_field_roundtrip,
)
from semantic_harness._90_pipeline.case_importer import build_test_step_complete


# ── Helpers ──────────────────────────────────────────────────────────────────

def _decode_b64_json(b64_str: str) -> dict:
    """Decode a Base64-encoded JSON string (as produced by
    ``build_test_step_complete``) into a Python dict."""
    raw = base64.b64decode(b64_str).decode("utf-8")
    return json.loads(raw)


def _make_step(
    step_no: int = 1,
    action: str = "Click 'Save' button",
    intent_hint: dict | None = None,
) -> dict:
    """Build a single case step dict with the standard fields."""
    step: dict = {
        "step_no": step_no,
        "action": action,
        "expectation": "",
        "parameter": "",
        "contractType": 0,
        "originalValue": "",
        "lockedStepScript": None,
    }
    if intent_hint is not None:
        step["intent_hint"] = intent_hint
    return step


# ── 1. dna_id survives round-trip ────────────────────────────────────────────

class TestDnaIdSurvivesRoundtrip:

    def test_dna_id_survives_roundtrip(self):
        """A case with ``intent_hint.dna_id='project_selector'`` must preserve
        ``dna_id`` in the MCP args after the full round-trip."""
        case = {
            "case_name": "dna_id_roundtrip",
            "steps": [
                _make_step(
                    step_no=1,
                    action="Select 'Testing Coworker' in project navigator",
                    intent_hint={"action": "select", "dna_id": "project_selector"},
                ),
            ],
        }
        report = simulate_dna_field_roundtrip(case)

        # The round-trip must pass with no mismatches.
        assert report["passed"] is True, f"Unexpected mismatches: {report['mismatches']}"
        assert report["steps_checked"] >= 1
        assert report["mismatches"] == []

        # At least one step's MCP args must contain dna_id='project_selector'.
        # (With project_id=1, the prepended project switch step also has
        # dna_id='project_selector', so at least one match is guaranteed.)
        dna_ids = [
            s["mcp_args"].get("dna_id")
            for s in report["steps"]
            if s.get("mcp_args")
        ]
        assert "project_selector" in dna_ids, (
            f"Expected 'project_selector' in MCP args dna_ids, got {dna_ids}"
        )


# ── 2. dna_params survive round-trip ─────────────────────────────────────────

class TestDnaParamsSurviveRoundtrip:

    def test_dna_params_survive_roundtrip(self):
        """A case with ``intent_hint.dna_params`` must preserve the params dict
        in the MCP args after the full round-trip."""
        params = {"project_name": "Testing Coworker"}
        case = {
            "case_name": "dna_params_roundtrip",
            "steps": [
                _make_step(
                    step_no=1,
                    action="Select project",
                    intent_hint={
                        "action": "select",
                        "dna_id": "custom_dna",
                        "dna_params": params,
                    },
                ),
            ],
        }
        report = simulate_dna_field_roundtrip(case)

        assert report["passed"] is True, f"Unexpected mismatches: {report['mismatches']}"
        assert report["mismatches"] == []

        # Find the step with dna_id='custom_dna' (the original step, renumbered
        # to step_no=2 because project_id=1 prepends a project switch step).
        custom_steps = [
            s for s in report["steps"]
            if s.get("mcp_args", {}).get("dna_id") == "custom_dna"
        ]
        assert len(custom_steps) == 1, (
            f"Expected exactly one step with dna_id='custom_dna', got {custom_steps}"
        )
        assert custom_steps[0]["mcp_args"]["dna_params"] == params, (
            f"Expected dna_params={params}, "
            f"got {custom_steps[0]['mcp_args']['dna_params']}"
        )


# ── 3. dna_suggested_id survives round-trip ──────────────────────────────────

class TestDnaSuggestedIdSurvivesRoundtrip:

    def test_dna_suggested_id_survives_roundtrip(self):
        """A case with ``intent_hint.dna_suggested_id`` must preserve the
        suggested id in the MCP args after the full round-trip."""
        case = {
            "case_name": "dna_suggested_id_roundtrip",
            "steps": [
                _make_step(
                    step_no=1,
                    action="Click 'Save' button",
                    intent_hint={
                        "action": "click",
                        "dna_suggested_id": "draft_locator_v2",
                    },
                ),
            ],
        }
        report = simulate_dna_field_roundtrip(case)

        assert report["passed"] is True, f"Unexpected mismatches: {report['mismatches']}"
        assert report["mismatches"] == []

        # Find the step with dna_suggested_id (the original step, renumbered
        # to step_no=2). The prepended project switch step has dna_id but no
        # dna_suggested_id.
        suggested_steps = [
            s for s in report["steps"]
            if s.get("mcp_args", {}).get("dna_suggested_id")
        ]
        assert len(suggested_steps) == 1, (
            f"Expected one step with dna_suggested_id, got {suggested_steps}"
        )
        assert suggested_steps[0]["mcp_args"]["dna_suggested_id"] == "draft_locator_v2"


# ── 4. Multiple DNA steps survive round-trip ─────────────────────────────────

class TestMultipleDnaStepsSurviveRoundtrip:

    def test_multiple_dna_steps_survive_roundtrip(self):
        """A case with 3 DNA steps (project_selector, header_menu_button,
        table_action_button) must preserve all 3 dna_ids in the MCP args."""
        case = {
            "case_name": "multi_dna_roundtrip",
            "steps": [
                _make_step(
                    step_no=1,
                    action="Select project",
                    intent_hint={
                        "action": "select",
                        "dna_id": "project_selector",
                        "dna_params": {"project_name": "MyProject"},
                    },
                ),
                _make_step(
                    step_no=2,
                    action="Click header menu 'Home'",
                    intent_hint={
                        "action": "navigate",
                        "dna_id": "header_menu_button",
                        "dna_params": {"menu_label": "Home"},
                    },
                ),
                _make_step(
                    step_no=3,
                    action="Click 'Remove' button",
                    intent_hint={
                        "action": "click",
                        "dna_id": "table_action_button",
                        "dna_params": {"button_label": "Remove"},
                    },
                ),
            ],
        }
        report = simulate_dna_field_roundtrip(case)

        assert report["passed"] is True, f"Unexpected mismatches: {report['mismatches']}"
        assert report["mismatches"] == []

        # Collect all dna_ids from MCP args. With project_id=1, the prepended
        # project switch step adds an extra 'project_selector', so we expect
        # at least 4 entries (1 prepended + 3 original) with 3 unique ids.
        all_dna_ids = [
            s["mcp_args"].get("dna_id")
            for s in report["steps"]
            if s.get("mcp_args", {}).get("dna_id")
        ]
        unique_dna_ids = set(all_dna_ids)
        expected_ids = {"project_selector", "header_menu_button", "table_action_button"}
        assert expected_ids.issubset(unique_dna_ids), (
            f"Expected all 3 DNA ids present, got {unique_dna_ids}. "
            f"Missing: {expected_ids - unique_dna_ids}"
        )

        # Verify each original step's dna_params survived.
        params_by_dna_id = {
            s["mcp_args"].get("dna_id"): s["mcp_args"].get("dna_params")
            for s in report["steps"]
            if s.get("mcp_args", {}).get("dna_id")
        }
        assert params_by_dna_id["header_menu_button"] == {"menu_label": "Home"}
        assert params_by_dna_id["table_action_button"] == {"button_label": "Remove"}


# ── 5. Non-DNA step unchanged ────────────────────────────────────────────────

class TestNonDnaStepUnchanged:

    def test_non_dna_step_unchanged(self):
        """A step without ``dna_id`` must NOT have ``dna_id`` injected into its
        MCP args (the ``InjectDnaFromHint`` simulation skips it).

        Note: ``simulate_dna_field_roundtrip`` uses ``project_id=1``, which
        prepends a project switch step WITH ``dna_id``. The original step
        (renumbered to step_no=2) has no DNA fields and must remain clean.
        """
        case = {
            "case_name": "non_dna_step",
            "steps": [
                _make_step(
                    step_no=1,
                    action="Click 'Save' button",
                    intent_hint={"action": "click", "label": "Save"},
                ),
            ],
        }
        report = simulate_dna_field_roundtrip(case)

        assert report["passed"] is True, f"Unexpected mismatches: {report['mismatches']}"

        # The original step (step_no=2 after renumbering) must have empty
        # mcp_args (no DNA fields injected).
        non_dna_steps = [
            s for s in report["steps"]
            if s.get("step_no") == 2
        ]
        assert len(non_dna_steps) == 1, (
            f"Expected step_no=2 (original step renumbered), got steps: "
            f"{[s.get('step_no') for s in report['steps']]}"
        )
        mcp_args = non_dna_steps[0]["mcp_args"]
        assert mcp_args == {}, (
            f"Non-DNA step must have empty mcp_args, got {mcp_args}"
        )
        assert "dna_id" not in mcp_args
        assert "dna_suggested_id" not in mcp_args
        assert "dna_params" not in mcp_args


# ── 6. Empty dna_params handled ──────────────────────────────────────────────

class TestEmptyDnaParamsHandled:

    def test_empty_dna_params_handled(self):
        """A step with ``dna_id`` but empty ``dna_params`` ({}) must not crash,
        and ``dna_id`` must still be present in the MCP args.

        Mirrors the C# ``InjectDnaFromHint`` guard: ``hint.DnaParams != null``
        means an empty dict IS injected (it is not null). The round-trip must
        preserve this without error.
        """
        case = {
            "case_name": "empty_dna_params",
            "steps": [
                _make_step(
                    step_no=1,
                    action="Click 'Custom' button",
                    intent_hint={
                        "action": "click",
                        "dna_id": "custom_control",
                        "dna_params": {},
                    },
                ),
            ],
        }
        report = simulate_dna_field_roundtrip(case)

        # Must not crash — passed with no mismatches.
        assert report["passed"] is True, f"Unexpected mismatches: {report['mismatches']}"
        assert report["mismatches"] == []

        # The custom_control step (step_no=2 after renumbering) must have
        # dna_id present and dna_params={} preserved.
        custom_steps = [
            s for s in report["steps"]
            if s.get("mcp_args", {}).get("dna_id") == "custom_control"
        ]
        assert len(custom_steps) == 1, (
            f"Expected one step with dna_id='custom_control', got {custom_steps}"
        )
        mcp_args = custom_steps[0]["mcp_args"]
        assert mcp_args["dna_id"] == "custom_control"
        assert mcp_args["dna_params"] == {}, (
            f"Expected empty dna_params dict, got {mcp_args.get('dna_params')}"
        )


# ── 7. Base64 encoding/decoding integrity ────────────────────────────────────

class TestBase64EncodingDecodingIntegrity:

    def test_base64_encoding_decoding_integrity(self):
        """Explicitly verify that Base64 encode → decode produces identical JSON.

        ``build_test_step_complete`` encodes the TestStepComplete as
        Base64(JSON). The backend decodes it via ``Base64Decoded`` +
        ``JObject.Parse``. This test verifies the encoding round-trip is
        lossless: the decoded JSON matches the structure that was encoded.
        """
        case = {
            "case_name": "b64_integrity",
            "steps": [
                _make_step(
                    step_no=1,
                    action="Click header menu 'Home'",
                    intent_hint={
                        "action": "navigate",
                        "dna_id": "header_menu_button",
                        "dna_params": {"menu_label": "Home"},
                        "fallback_ead_alias": "header_menu",
                    },
                ),
                _make_step(
                    step_no=2,
                    action="Verify 'Dashboard' page is displayed",
                    intent_hint={
                        "action": "verify",
                        "dna_suggested_id": "dashboard_verify",
                    },
                ),
            ],
        }

        # Stage 1: encode (case_importer)
        encoded_b64 = build_test_step_complete(case, project_id=1)
        assert isinstance(encoded_b64, str)
        assert len(encoded_b64) > 0

        # Verify it is valid Base64 (decodable without error)
        raw_json = base64.b64decode(encoded_b64).decode("utf-8")
        assert len(raw_json) > 0

        # Stage 2: decode (backend simulation)
        decoded = json.loads(raw_json)
        assert "steps" in decoded
        assert isinstance(decoded["steps"], list)

        # With project_id=1, the project switch step is prepended → 3 steps total
        assert len(decoded["steps"]) == 3

        # Step 1: prepended project switch step
        step1 = decoded["steps"][0]
        assert step1["step_no"] == 1
        assert step1["intent_hint"]["dna_id"] == "project_selector"

        # Step 2: original step 1 (renumbered to 2)
        step2 = decoded["steps"][1]
        assert step2["step_no"] == 2
        assert step2["intent_hint"]["dna_id"] == "header_menu_button"
        assert step2["intent_hint"]["dna_params"] == {"menu_label": "Home"}

        # Step 3: original step 2 (renumbered to 3)
        step3 = decoded["steps"][2]
        assert step3["step_no"] == 3
        assert step3["intent_hint"]["dna_suggested_id"] == "dashboard_verify"

        # Re-encode the decoded JSON and verify it produces the same Base64
        # (confirms the encoding is deterministic and lossless).
        re_encoded = base64.b64encode(
            json.dumps(decoded, ensure_ascii=False).encode("utf-8")
        ).decode("ascii")
        # The re-encoding should match the original (same key order is not
        # guaranteed, but re-decoding must produce the same dict).
        re_decoded = json.loads(base64.b64decode(re_encoded).decode("utf-8"))
        assert re_decoded == decoded, (
            "Re-encoded → re-decoded JSON must match the original decoded JSON"
        )


# ── _build_mcp_args_from_intent_hint unit tests ──────────────────────────────

class TestBuildMcpArgsFromIntentHint:
    """Direct unit tests for the ``InjectDnaFromHint`` simulation helper."""

    def test_all_dna_fields_injected(self):
        hint = {
            "dna_id": "project_selector",
            "dna_suggested_id": "draft_v1",
            "dna_params": {"project_name": "Test"},
        }
        args = _build_mcp_args_from_intent_hint(hint)
        assert args == {
            "dna_id": "project_selector",
            "dna_suggested_id": "draft_v1",
            "dna_params": {"project_name": "Test"},
        }

    def test_empty_dna_id_not_injected(self):
        hint = {"dna_id": "", "dna_suggested_id": "draft_v1"}
        args = _build_mcp_args_from_intent_hint(hint)
        assert "dna_id" not in args
        assert args["dna_suggested_id"] == "draft_v1"

    def test_none_dna_params_not_injected(self):
        hint = {"dna_id": "custom", "dna_params": None}
        args = _build_mcp_args_from_intent_hint(hint)
        assert args["dna_id"] == "custom"
        assert "dna_params" not in args

    def test_empty_dict_dna_params_injected(self):
        hint = {"dna_id": "custom", "dna_params": {}}
        args = _build_mcp_args_from_intent_hint(hint)
        assert args["dna_id"] == "custom"
        assert args["dna_params"] == {}

    def test_no_dna_fields_returns_empty(self):
        hint = {"action": "click", "label": "Save"}
        args = _build_mcp_args_from_intent_hint(hint)
        assert args == {}
