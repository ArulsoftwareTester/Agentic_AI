"""Unit tests for the P72 Element Reachability zero-case rescue (2026-09-17).

Root cause being covered: a routable page whose census test points are all
plain runtime buttons (default verb "Create") routes to P1/P10/P9 — all
three self-skip (no create affordance / no form fields / no table) and the
fallback is rejected by Topic 9 (type gate), Topic 9b (label semantics) and
Fix F (registry-backed fields). The page then ends the generator loop with
ZERO cases and silently loses page coverage (live evidence: GovernancePage /
WinLossView / PipelineDashboardPage, page_coverage 10/15 before the fix).

Fix under test — three coordinated parts:

  1. ``scenario_templates.scenario_p72_element_reachability`` — a 4-step
     verify-only template (navigate + verify element 1 + verify element 2
     (or page content) + stability re-assert), registered as "P72" with
     MIN_STEPS=4 (satisfies the supervision blanket floor — no gate
     exemption needed).
  2. ``case_generator_v2._build_p72_rescue_case`` — fires ONLY on a
     non-guarded page that produced ZERO cases this iteration and has
     usable census labels; best-effort (never raises to the caller).
  3. ``supervision_gate.check_4_min_step_count`` — P71-Guard 3-step cases
     pass: the guard assert is 3 steps by design (MIN_STEPS["P71-Guard"]=3)
     and the blanket >= 4 rule previously rejected the ONLY honest case on
     guarded pages (DictionaryPage / TeamsView), dropping them from page
     coverage entirely.

These tests are project-independent (synthetic pages / labels only).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m unittest scripts.semantic_harness._60_generator.test_p72_reachability_rescue -v
"""
from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

# parents: [_60_generator, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._50_scenarios import (  # noqa: E402
    scenario_templates,
)
from semantic_harness._60_generator import case_generator_v2  # noqa: E402
from semantic_harness._70_supervision import supervision_gate  # noqa: E402


def _flat_text(steps) -> str:
    return " ".join(
        f"{s.get('action', '')} {s.get('expected', '')}" for s in steps
    )


# ── Part 1: P72 template shape ──────────────────────────────────────────────


class TestP72Template(unittest.TestCase):
    """scenario_p72_element_reachability compiles a verify-only 4-step case."""

    def test_registered(self):
        self.assertIn("P72", scenario_templates.SCENARIO_REGISTRY)
        self.assertEqual(
            scenario_templates.SCENARIO_NAMES.get("P72"),
            "Element Reachability",
        )
        self.assertEqual(scenario_templates.MIN_STEPS.get("P72"), 4)

    def test_four_steps_cite_runtime_labels(self):
        steps = scenario_templates.scenario_p72_element_reachability(
            "GovernancePage", [],
            params={"test_point_labels": ["Go back", "Export CSV"]},
        )
        self.assertEqual(len(steps), 4)
        flat = _flat_text(steps)
        self.assertIn("Go back", flat)
        self.assertIn("Export CSV", flat)

    def test_single_label_degrades_to_content_assert(self):
        steps = scenario_templates.scenario_p72_element_reachability(
            "PipelineDashboardPage", [],
            params={"test_point_labels": ["Go back"]},
        )
        self.assertEqual(len(steps), 4)
        flat = _flat_text(steps)
        self.assertIn("Go back", flat)
        # The second element slot degrades to a generic page-content assert.
        self.assertIn("no error banner", flat)

    def test_no_labels_still_four_steps(self):
        steps = scenario_templates.scenario_p72_element_reachability(
            "SomePage", [], params={},
        )
        self.assertEqual(len(steps), 4)

    def test_verify_only_no_interaction(self):
        # The rescue exists because interactions doom the case (clicking
        # 'Go back' leaves the page). The template must stay verify-only.
        steps = scenario_templates.scenario_p72_element_reachability(
            "GovernancePage", [],
            params={"test_point_labels": ["Go back", "Export CSV"]},
        )
        for s in steps:
            action = str(s.get("action", ""))
            for verb in ("Click ", "Fill ", "Select ", "Hover ", "Submit "):
                self.assertNotIn(verb, action)

    def test_each_step_has_verify(self):
        steps = scenario_templates.scenario_p72_element_reachability(
            "GovernancePage", [],
            params={"test_point_labels": ["Go back"]},
        )
        # Check 3 requires >= 1 verify step; P72 emits verify-dominant steps.
        verify_steps = [
            s for s in steps
            if str(s.get("action", "")).lower().startswith("verify")
        ]
        self.assertGreaterEqual(len(verify_steps), 3)


# ── Part 2: rescue gating ───────────────────────────────────────────────────


class TestBuildP72RescueCase(unittest.TestCase):
    """_build_p72_rescue_case fires only on a zero-case non-guarded page."""

    def _kwargs(self, **overrides):
        base = dict(
            menu_label="GovernancePage",
            page_tps=[{"label": "Go back"}, {"label": "Export CSV"}],
            page_intents=[],
            rules=[],
            page_locators=None,
            search_inventory=None,
            page_params={},
            cases_before_page=5,
            cases_now=5,
            guard_assignment=None,
        )
        base.update(overrides)
        return base

    def test_fires_on_zero_case_page(self):
        case = case_generator_v2._build_p72_rescue_case(**self._kwargs())
        self.assertIsNotNone(case)
        self.assertEqual(case.get("scenario_id"), "P72")
        self.assertIn("P72", case.get("case_name", ""))
        self.assertGreaterEqual(len(case.get("steps", [])), 4)

    def test_skips_page_that_produced_cases(self):
        case = case_generator_v2._build_p72_rescue_case(
            **self._kwargs(cases_now=7),
        )
        self.assertIsNone(case)

    def test_skips_guarded_page(self):
        # A guarded page's single honest case is P71-Guard — an element
        # assert over a dead page UI would be meaningless.
        case = case_generator_v2._build_p72_rescue_case(
            **self._kwargs(guard_assignment=object()),
        )
        self.assertIsNone(case)

    def test_skips_page_without_labeled_tps(self):
        case = case_generator_v2._build_p72_rescue_case(
            **self._kwargs(page_tps=[{"label": ""}, {}, {"label": None}]),
        )
        self.assertIsNone(case)

    def test_no_tps_no_rescue(self):
        case = case_generator_v2._build_p72_rescue_case(
            **self._kwargs(page_tps=[]),
        )
        self.assertIsNone(case)

    def test_template_exception_is_swallowed(self):
        # Best-effort rescue: a failure inside the template call must never
        # abort generation — the page simply stays uncovered.
        with unittest.mock.patch.object(
            case_generator_v2, "_call_scenario_function",
            side_effect=RuntimeError("boom"),
        ):
            case = case_generator_v2._build_p72_rescue_case(**self._kwargs())
        self.assertIsNone(case)

    def test_nav_override_rewrites_step1(self):
        # KNOT-D1-4 parity: without _apply_nav_override, P72 step 1 keeps the
        # template's "Navigate to '<page> page'" text with a target-less
        # intent hint — the precheck executor cannot resolve it
        # ("Navigation target not found", 2026-09-17 run).
        case = case_generator_v2._build_p72_rescue_case(
            **self._kwargs(nav_override_action="Click header menu '🔒 Audit Log'"),
        )
        self.assertIsNotNone(case)
        step1 = (case.get("steps") or [{}])[0]
        self.assertEqual(step1.get("action"), "Click header menu '🔒 Audit Log'")
        hint = step1.get("intent_hint") or {}
        target = hint.get("target") or {}
        self.assertEqual(hint.get("action"), "click")
        self.assertEqual(target.get("label"), "🔒 Audit Log")

    def test_no_nav_override_keeps_template_step1(self):
        case = case_generator_v2._build_p72_rescue_case(**self._kwargs())
        step1 = (case.get("steps") or [{}])[0]
        self.assertIn("Navigate", str(step1.get("action")))


# ── Part 3: supervision Check 4 — P71-Guard exemption ───────────────────────


class TestCheck4P71GuardExemption(unittest.TestCase):
    """check_4_min_step_count honors the P71-Guard 3-step design floor."""

    def _case(self, scenario_id, n_steps, case_id="TC-1"):
        return {
            "case_id": case_id,
            "case_name": f"Case {case_id}",
            "scenario_id": scenario_id,
            "steps": [
                {"step_no": i + 1, "action": f"Step {i + 1}", "expected": "ok"}
                for i in range(n_steps)
            ],
        }

    def test_p71_guard_three_steps_pass(self):
        result = supervision_gate.check_4_min_step_count(
            [self._case("P71-Guard", 3)],
        )
        self.assertTrue(result.passed, result.message)

    def test_p71_guard_two_steps_still_fail(self):
        # The exemption honors MIN_STEPS["P71-Guard"]=3, not a free pass.
        result = supervision_gate.check_4_min_step_count(
            [self._case("P71-Guard", 2)],
        )
        self.assertFalse(result.passed)

    def test_regular_case_three_steps_still_fail(self):
        result = supervision_gate.check_4_min_step_count(
            [self._case("P1", 3)],
        )
        self.assertFalse(result.passed)

    def test_regular_case_four_steps_pass(self):
        result = supervision_gate.check_4_min_step_count(
            [self._case("P1", 4)],
        )
        self.assertTrue(result.passed)

    def test_cq_case_four_steps_still_fail(self):
        result = supervision_gate.check_4_min_step_count(
            [self._case("CQ-1", 4, case_id="CQ-1")],
        )
        self.assertFalse(result.passed)

    def test_cq_case_five_steps_pass(self):
        result = supervision_gate.check_4_min_step_count(
            [self._case("CQ-1", 5, case_id="CQ-1")],
        )
        self.assertTrue(result.passed)


if __name__ == "__main__":
    unittest.main()
