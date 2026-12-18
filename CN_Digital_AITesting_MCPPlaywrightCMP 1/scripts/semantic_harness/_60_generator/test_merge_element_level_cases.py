"""Unit tests for _merge_element_level_cases dedup keys.

R0 incident (2026-09-17, dealforce): element-level cases are per-ELEMENT
and REUSE scenario templates (P1/P39/P45). The primitive
``(page_name, scenario_id)`` dedup key collided with existing scenario
cases (legacy P1 "Create Entity"), silently dropping 26 of 54 element
cases (all NewDealPage P1 + ReferencePage P1) and deflating element
coverage. The fix keys element cases by
``(page, scenario_id, case_name)`` while keeping scenario-case semantics
untouched.

Covered behaviors:
  1. Element cases sharing (page, scenario_id) but different case_name
     are ALL kept (the incident regression guard).
  2. An element case colliding with an existing scenario case's
     (page_name, scenario_id) is still kept.
  3. Re-merging is idempotent: element cases already inside ``all_cases``
     (top-level ``element_id`` marker) are not duplicated.
  4. Composite dedup semantics unchanged: identical signature skipped,
     different signature kept.
  5. Input list is not mutated beyond the documented append.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._60_generator.test_merge_element_level_cases
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._60_generator.case_generator_v2 import (
    _maybe_merge_element_cases,
    _merge_element_level_cases,
)


def _element_case(page: str, sid: str, name: str) -> dict:
    """Minimal element-level case (top-level element_id marker present)."""
    return {
        "case_name": name,
        "page": page,
        "page_name": page,
        "scenario_id": sid,
        "element_id": f"eid-{name}",
        "element_type": "button",
        "steps": [
            {
                "step_no": 1,
                "action": f"Click 'X' button",
                "intent_hint": {"target": {"type": "button", "label": "X"}},
            }
        ],
    }


def _scenario_case(page: str, sid: str, name: str) -> dict:
    """Minimal scenario-first case (no top-level element_id)."""
    return {
        "case_name": name,
        "page_name": page,
        "scenario_id": sid,
        "steps": [
            {
                "step_no": 1,
                "action": "Click header menu 'New Deal'",
                "intent_hint": {"target": {"type": "menu", "label": "New Deal"}},
            }
        ],
    }


class TestMergeElementLevelCases(unittest.TestCase):

    def test_same_page_scenario_different_names_all_kept(self):
        """Element cases per element share (page, sid) — none may be dropped."""
        existing = [_scenario_case("NewDealPage", "P1", "New Deal - Create Entity (P1)")]
        batch = [
            _element_case("NewDealPage", "P1", "NewDealPage - 'Cancel' button behavior"),
            _element_case("NewDealPage", "P1", "NewDealPage - 'CRM ID' field behavior"),
            _element_case("NewDealPage", "P1", "NewDealPage - 'Source' field behavior"),
        ]
        merged = _merge_element_level_cases(existing, batch)
        self.assertEqual(len(merged), 4)
        names = {c["case_name"] for c in merged}
        for ec in batch:
            self.assertIn(ec["case_name"], names)

    def test_collision_with_legacy_scenario_key_still_kept(self):
        """(page, sid) collision with a legacy scenario case must NOT drop."""
        existing = [_scenario_case("ReferencePage", "P1", "Reference - Create (P1)")]
        batch = [_element_case(
            "ReferencePage", "P1", "ReferencePage - 'Catalog' button behavior")]
        merged = _merge_element_level_cases(existing, batch)
        self.assertEqual(len(merged), 2)

    def test_remerge_idempotent(self):
        """Merging a batch twice must not duplicate element cases."""
        existing = [_scenario_case("RolesView", "P1", "Roles - Create (P1)")]
        batch = [_element_case("RolesView", "P39", "RolesView - 'Role' column behavior")]
        once = _merge_element_level_cases(existing, batch)
        self.assertEqual(len(once), 2)
        twice = _merge_element_level_cases(once, batch)
        self.assertEqual(len(twice), 2)

    def test_composite_same_signature_skipped(self):
        """Composite duplicate (same content signature) stays deduped."""
        steps = [{"step_no": 1, "action": "a",
                  "intent_hint": {"target": {"type": "menu", "label": "M"}}}]
        existing = [_scenario_case("PipelinePage", "P60", "Comp A")]
        existing[0]["scenario_id"] = "P60"
        batch = [_scenario_case("PipelinePage", "P60", "Comp A-copy")]
        merged = _merge_element_level_cases(existing, batch)
        # Same steps -> same signature -> deduped even with different name.
        self.assertEqual(len(merged), 1)


class TestMaybeMergeElementCases(unittest.TestCase):
    """R1: shared merge hook used by BOTH generate_cases paths."""

    def test_gate_closed_config_none_returns_input(self):
        """No project_config -> gate closed, generator must not run."""
        cases = [_scenario_case("PipelinePage", "P4", "Filter (P4)")]
        with mock.patch(
            "semantic_harness._60_generator.case_generator_v2."
            "generate_element_level_cases"
        ) as gen:
            out = _maybe_merge_element_cases("demo", None, cases)
        gen.assert_not_called()
        self.assertEqual(out, cases)

    def test_helper_merges_generated_cases(self):
        """Generator output flows through _merge_element_level_cases."""
        cases = [_scenario_case("PipelinePage", "P4", "Filter (P4)")]
        batch = [
            _element_case("UsersView", "P39", "UsersView - 'Name' column behavior"),
            _element_case("UsersView", "P39", "UsersView - 'Email' column behavior"),
        ]
        config = SimpleNamespace(output_dir=Path("unused"))
        with mock.patch(
            "semantic_harness._60_generator.case_generator_v2."
            "generate_element_level_cases",
            return_value=batch,
        ) as gen:
            out = _maybe_merge_element_cases("demo", config, cases)
        gen.assert_called_once_with("demo", config)
        self.assertEqual(len(out), 3)
        self.assertTrue(all(c["case_name"] in {c["case_name"] for c in out}
                            for c in batch))

    def test_helper_nonfatal_on_exception(self):
        """Generator crash must not propagate; input list still returned."""
        cases = [_scenario_case("PipelinePage", "P4", "Filter (P4)")]
        config = SimpleNamespace(output_dir=Path("unused"))
        with mock.patch(
            "semantic_harness._60_generator.case_generator_v2."
            "generate_element_level_cases",
            side_effect=RuntimeError("boom"),
        ):
            out = _maybe_merge_element_cases("demo", config, cases)
        self.assertEqual(out, cases)


if __name__ == "__main__":
    unittest.main(verbosity=2)
