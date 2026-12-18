"""Unit tests for auto_healer _heal_class_c routing_error sub-branch.

Verifies that when a Class C case has classification_id=9 (routing_error),
the healer returns a concrete fix suggestion sourced from
executor_routing_knowledge.py, NOT a generic locator_extender stub.

Added 2026-08-11 as part of P-Fix-SelectMenuItemRoute harness integration.

Coverage:
  1. _heal_class_c routing_error sub-branch returns:
     - classification="C"
     - healed=False (manual review required — routing fix needs human)
     - action_taken="routing_layer_fix"
     - detail contains a concrete fix suggestion from suggest_routing_fix
  2. _heal_class_c default path (button_not_found, timeout_waiting) returns:
     - healed=True (stub success)
     - action_taken="locator_extender"
  3. routing_error cases are added to review_queue.json (alongside Class E)
  4. routing_error detail includes the evidence + fix hint
  5. Import-failure fallback works (suggest_routing_fix optional)
"""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure the project root is on sys.path so semantic_harness imports work.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from semantic_harness._80_heal.auto_healer import (
    _heal_class_c,
    _heal_routing_error,
    auto_heal,
    HealResult,
)
from semantic_harness._80_heal.executor_routing_knowledge import (
    suggest_routing_fix,
    is_routing_error,
)


# ── Test fixtures ───────────────────────────────────────────────────────────


def _make_routing_error_case(
    evidence: str = "Select not found (label='project navigator')",
) -> dict:
    """Build a failed-case dict with classification_id=9 (routing_error)."""
    return {
        "case_name": "test_case_routing_error",
        "classifications": [
            {
                "classification_id": 9,
                "classification_letter": "C",
                "classification_name": "routing_error",
                "fix_target": "nl_tools_registry",
                "fix_layer": "Routing Layer",
                "evidence": evidence,
                "suggested_action": "Consult executor_routing_knowledge.py",
            }
        ],
    }


def _make_button_not_found_case() -> dict:
    """Build a failed-case dict with classification_id=1 (button_not_found)."""
    return {
        "case_name": "test_case_button_not_found",
        "classifications": [
            {
                "classification_id": 1,
                "classification_letter": "C",
                "classification_name": "button_not_found",
                "fix_target": "template",
                "fix_layer": "Layer 2-3",
                "evidence": "button 'Save' not found",
                "suggested_action": "Inspect *.py.tpl templates",
            }
        ],
    }


def _make_timeout_case() -> dict:
    """Build a failed-case dict with classification_id=7 (timeout_waiting)."""
    return {
        "case_name": "test_case_timeout",
        "classifications": [
            {
                "classification_id": 7,
                "classification_letter": "C",
                "classification_name": "timeout_waiting",
                "fix_target": "template",
                "fix_layer": "Layer 2-3",
                "evidence": "timeout waiting for selector",
                "suggested_action": "Increase timeout",
            }
        ],
    }


# ── _heal_class_c routing_error sub-branch ──────────────────────────────────


class TestHealClassCRoutingError:
    """Verify _heal_class_c routes classification 9 to routing_layer_fix."""

    def test_routing_error_returns_healed_false(self):
        case = _make_routing_error_case()
        result = _heal_class_c(case)
        assert result.healed is False

    def test_routing_error_returns_action_routing_layer_fix(self):
        case = _make_routing_error_case()
        result = _heal_class_c(case)
        assert result.action_taken == "routing_layer_fix"

    def test_routing_error_returns_classification_C(self):
        case = _make_routing_error_case()
        result = _heal_class_c(case)
        assert result.classification == "C"

    def test_routing_error_detail_contains_fix_hint(self):
        case = _make_routing_error_case()
        result = _heal_class_c(case)
        # The detail should contain a concrete fix hint pointing to
        # nl_tools_registry.py _is_form_action.
        assert "nl_tools_registry" in result.detail
        assert "_is_form_action" in result.detail

    def test_routing_error_detail_contains_evidence(self):
        evidence = "Select not found (label='project navigator')"
        case = _make_routing_error_case(evidence=evidence)
        result = _heal_class_c(case)
        assert "project navigator" in result.detail

    def test_routing_error_detail_contains_routing_tag(self):
        case = _make_routing_error_case()
        result = _heal_class_c(case)
        # The detail should be prefixed with [routing_error] so the
        # frontend/audit trail can identify routing cases at a glance.
        assert "[routing_error]" in result.detail

    def test_routing_error_uses_suggest_routing_fix(self):
        """Verify _heal_class_c uses executor_routing_knowledge.suggest_routing_fix."""
        case = _make_routing_error_case(
            evidence="Unsupported target type for select action: menu_item"
        )
        result = _heal_class_c(case)
        # suggest_routing_fix should return a hint mentioning menu_item
        # misroute. The hint should appear in the detail.
        expected_hint = suggest_routing_fix(
            "Unsupported target type for select action: menu_item"
        )
        assert expected_hint is not None
        # The hint's key phrase should be in the detail (loose match — the
        # detail also includes evidence prefix).
        assert "page_executor" in result.detail or "page_template" in result.detail


# ── _heal_class_c default path (non-routing Class C) ────────────────────────


class TestHealClassCDefault:
    """Verify _heal_class_c default path for non-routing Class C cases."""

    def test_button_not_found_returns_locator_extender(self):
        case = _make_button_not_found_case()
        result = _heal_class_c(case)
        assert result.action_taken == "locator_extender"
        assert result.healed is True
        assert result.classification == "C"

    def test_timeout_returns_locator_extender(self):
        case = _make_timeout_case()
        result = _heal_class_c(case)
        assert result.action_taken == "locator_extender"
        assert result.healed is True

    def test_no_classifications_falls_back_to_locator_extender(self):
        """When case has no classifications list, default to locator_extender."""
        case = {"case_name": "test_no_classifications"}
        result = _heal_class_c(case)
        assert result.action_taken == "locator_extender"
        assert result.healed is True


# ── _heal_routing_error standalone helper ───────────────────────────────────


class TestHealRoutingErrorHelper:
    """Verify _heal_routing_error produces correct HealResult."""

    def test_returns_healed_false(self):
        result = _heal_routing_error("case_x", "Select not found (label='X')")
        assert result.healed is False

    def test_returns_classification_C(self):
        result = _heal_routing_error("case_x", "error")
        assert result.classification == "C"

    def test_returns_action_routing_layer_fix(self):
        result = _heal_routing_error("case_x", "error")
        assert result.action_taken == "routing_layer_fix"

    def test_evidence_truncation(self):
        """Long evidence strings are truncated to 200 chars in detail."""
        long_evidence = "x" * 500
        result = _heal_routing_error("case_x", long_evidence)
        # Detail should not contain the full 500-char evidence.
        # Evidence is truncated to 200 chars in _heal_routing_error.
        assert "x" * 500 not in result.detail
        assert "x" * 200 in result.detail


# ── auto_heal integration: review_queue.json contains routing_error cases ──


class TestAutoHealReviewQueue:
    """Verify routing_error cases are queued for manual review."""

    def test_routing_error_case_added_to_review_queue(self, tmp_path):
        """Build a failure_classification_report.json with one routing_error
        case, run auto_heal, verify the case appears in review_queue.json.
        """
        report_data = [
            {
                "case_name": "test_case_routing",
                "classifications": [
                    {
                        "classification_id": 9,
                        "classification_letter": "C",
                        "classification_name": "routing_error",
                        "fix_target": "nl_tools_registry",
                        "fix_layer": "Routing Layer",
                        "evidence": "Select not found (label='project navigator')",
                        "suggested_action": "Consult executor_routing_knowledge.py",
                    }
                ],
            }
        ]
        report_path = tmp_path / "failure_classification_report.json"
        report_path.write_text(json.dumps(report_data), encoding="utf-8")

        result = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )

        # routing_error cases should be counted as "failed" in Class C stats
        # (healed=False), NOT as "healed".
        assert result.total_cases == 1
        assert result.healed == 0
        assert result.failed == 1

        # review_queue.json should contain the routing_error case
        review_queue_path = tmp_path / "review_queue.json"
        assert review_queue_path.exists()
        review_queue = json.loads(review_queue_path.read_text(encoding="utf-8"))
        assert review_queue["total_pending_review"] == 1
        case_entry = review_queue["cases"][0]
        assert case_entry["case_name"] == "test_case_routing"
        assert case_entry["classification"] == "C"
        assert "routing_error" in case_entry["reason"]
        assert "nl_tools_registry" in case_entry["reason"]

    def test_class_E_case_still_queued(self, tmp_path):
        """Verify Class E cases still go to review_queue (regression guard)."""
        report_data = [
            {
                "case_name": "test_case_unknown",
                "classifications": [
                    {
                        "classification_id": 4,
                        "classification_letter": "E",
                        "classification_name": "wrong_project_routing",
                        "fix_target": "mcp_config",
                        "fix_layer": "MCP",
                        "evidence": "project mismatch",
                        "suggested_action": "Fix MCP project routing config",
                    }
                ],
            }
        ]
        report_path = tmp_path / "failure_classification_report.json"
        report_path.write_text(json.dumps(report_data), encoding="utf-8")

        result = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )

        assert result.total_cases == 1
        review_queue_path = tmp_path / "review_queue.json"
        review_queue = json.loads(review_queue_path.read_text(encoding="utf-8"))
        assert review_queue["total_pending_review"] == 1
        case_entry = review_queue["cases"][0]
        assert case_entry["classification"] == "E"

    def test_mixed_cases_queued_correctly(self, tmp_path):
        """Verify routing_error + Class E + Class A cases all handled correctly."""
        report_data = [
            # Class A — healed=True (stub), not queued
            {
                "case_name": "case_A",
                "classifications": [
                    {
                        "classification_id": 3,
                        "classification_letter": "A",
                        "classification_name": "case_too_short",
                        "evidence": "only 2 steps",
                    }
                ],
            },
            # Class C routing_error — healed=False, queued
            {
                "case_name": "case_C_routing",
                "classifications": [
                    {
                        "classification_id": 9,
                        "classification_letter": "C",
                        "classification_name": "routing_error",
                        "evidence": "Select not found (label='X')",
                    }
                ],
            },
            # Class E — healed=False, queued
            {
                "case_name": "case_E",
                "classifications": [
                    {
                        "classification_id": 5,
                        "classification_letter": "E",
                        "classification_name": "page_didnt_load",
                        "evidence": "navigation timeout",
                    }
                ],
            },
        ]
        report_path = tmp_path / "failure_classification_report.json"
        report_path.write_text(json.dumps(report_data), encoding="utf-8")

        result = auto_heal(
            project="testing_coworker",
            report_path=report_path,
            output_dir=tmp_path,
        )

        # Class A healed; Class C routing + Class E failed.
        assert result.total_cases == 3
        assert result.healed == 1
        assert result.failed == 2

        review_queue_path = tmp_path / "review_queue.json"
        review_queue = json.loads(review_queue_path.read_text(encoding="utf-8"))
        assert review_queue["total_pending_review"] == 2
        classifications = {c["classification"] for c in review_queue["cases"]}
        assert "C" in classifications
        assert "E" in classifications
        assert "A" not in classifications


# ── Fallback: executor_routing_knowledge import failure ─────────────────────


class TestImportFallback:
    """Verify _heal_routing_error degrades gracefully when knowledge module is unavailable."""

    def test_fallback_hint_when_import_fails(self):
        """When executor_routing_knowledge is unavailable, _heal_routing_error
        should still return a HealResult with a generic fix hint pointing to
        nl_tools_registry.py (the fallback hint in _heal_routing_error).
        """
        # Patch the import inside _heal_routing_error to raise ImportError.
        # The function uses a try/except ImportError block — we verify the
        # fallback hint by checking that the result still contains the
        # generic nl_tools_registry.py message.
        with patch(
            "semantic_harness._80_heal.executor_routing_knowledge.suggest_routing_fix",
            side_effect=ImportError("simulated import failure"),
        ):
            result = _heal_routing_error("case_x", "Some unknown error")
        # The fallback hint should still be present.
        assert "nl_tools_registry" in result.detail
        assert "_is_form_action" in result.detail
        assert result.healed is False


# ── Source contract: executor_routing_knowledge is_routing_error ────────────


class TestRoutingKnowledgeContract:
    """Source-contract test: ensure executor_routing_knowledge provides
    the helpers that auto_healer._heal_routing_error depends on."""

    def test_is_routing_error_exists(self):
        assert callable(is_routing_error)

    def test_suggest_routing_fix_exists(self):
        assert callable(suggest_routing_fix)

    def test_is_routing_error_detects_select_not_found(self):
        assert is_routing_error("Select not found (label='X')") is True

    def test_is_routing_error_returns_false_for_non_routing(self):
        assert is_routing_error("button not found") is False

    def test_suggest_routing_fix_returns_hint_for_known_pattern(self):
        hint = suggest_routing_fix("Select not found (label='X')")
        assert hint is not None
        assert "nl_tools_registry" in hint or "form_executor" in hint

    def test_suggest_routing_fix_returns_none_for_unknown(self):
        hint = suggest_routing_fix("some unknown error message")
        assert hint is None
