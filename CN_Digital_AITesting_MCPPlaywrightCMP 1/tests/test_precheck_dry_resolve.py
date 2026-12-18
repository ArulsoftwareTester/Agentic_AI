"""Unit tests for the dry-resolve precheck gate (P-DryResolve-Gate).

Covers the pure helpers in
scripts/semantic_harness/_90_pipeline/precheck_dry_resolve.py used by the
pipeline's Stage 7.5 precheck to block semantically-invalid cases BEFORE the
browser stage:

  1. normalize_label: strip / collapse whitespace / lowercase.
  2. build_registry_index: normalized label → registry entries.
  3. dry_resolve_case: the two block rules (unknown fill label; validation
     expectation on a validator-less P19 field) + the conservatism rules
     (click/verify never blocked, description-only steps never blocked,
     empty index → resolvable).
  4. gate_cases: partition into (passed, blocked, stats), blocked-entry
     shape (precheck-result-shaped, verdict "skipped", gate_blocked=True,
     root_cause="semantic", steps_executed=0), stats classification.
     Default (no ``blocking`` arg) is ADVISORY: flagged cases stay in
     ``passed`` unchanged (zero blocked entries), stats mode='advisory',
     ``reasons`` still counts the flagged cases. Blocking behavior requires
     explicit ``blocking=True`` (live-run evidence: the registry is sampled
     data — validators incomplete, labels non-exhaustive — so blocking
     over-blocked 93/226 cases; see the module docstring).

Registry-missing pass-through is covered implicitly by gate_cases(None).

The helpers are dependency-free (stdlib only) so no heavy pipeline imports
happen here.

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_precheck_dry_resolve.py -q
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))
# semantic_harness lives under scripts/
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from semantic_harness._90_pipeline.precheck_dry_resolve import (
    build_registry_index,
    dry_resolve_case,
    gate_cases,
    normalize_label,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

# Registry entry: form field WITHOUT validators/error messages (the measured
# P19 blocker, e.g. PipelinePage filter field).
FIELD_LESS = {
    "element_id": "e1",
    "page": "PipelinePage",
    "element_type": "form_field",
    "label": "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
    "validators": [],
    "error_messages": [],
}

# Registry entry: form field WITH validators.
FIELD_VALID = {
    "element_id": "e2",
    "page": "PipelinePage",
    "element_type": "form_field",
    "label": "Opp Name",
    "validators": ["required"],
    "error_messages": ["Opportunity name is required"],
}

# Registry entry: button (never carries validators — must never be blocked).
BUTTON = {
    "element_id": "e3",
    "page": "PipelinePage",
    "element_type": "button",
    "label": "Save",
    "validators": [],
    "error_messages": [],
}

REGISTRY = [FIELD_LESS, FIELD_VALID, BUTTON]


def _fill_step(label, expected="", step_no=1, value=""):
    """Build a fill step with a full intent_hint (standardized shape)."""
    return {
        "step_no": step_no,
        "action": (
            f"Fill '{value}' into the input field with label or "
            f"placeholder '{label}'"
        ),
        "expected": expected,
        "intent_hint": {
            "context": "form",
            "action": "fill",
            "target_type": "input",
            "label": label,
            "value": value,
            "wait_navigation": False,
            "llm_fallback_eligible": False,
        },
    }


def _click_step(label, expected="", step_no=1):
    """Build a click step (target-bearing but NEVER blockable)."""
    return {
        "step_no": step_no,
        "action": f"Click the '{label}' button",
        "expected": expected,
        "intent_hint": {
            "context": "form",
            "action": "click",
            "target_type": "button",
            "label": label,
        },
    }


def _case(steps, scenario_id="P19", scenario_name="Error State", name="P19-C1"):
    """Build a standardized-shaped case dict."""
    return {
        "case_name": name,
        "case_type": "negative",
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "steps": list(steps),
        "start_url": "?view=pipeline",
        "page_name": "PipelinePage",
        "covers_rules": [],
        "module": "Pipeline",
        "project": "dealforce",
    }


# ── normalize_label ─────────────────────────────────────────────────────────

class TestNormalizeLabel(unittest.TestCase):

    def test_strips_collapses_and_lowercases(self):
        self.assertEqual(
            normalize_label("  Filter   by  Opp\tID \n Name "),
            "filter by opp id name",
        )
        self.assertEqual(normalize_label("Opp Name"), "opp name")

    def test_empty_and_none_inputs(self):
        self.assertEqual(normalize_label(""), "")
        self.assertEqual(normalize_label("   "), "")
        self.assertEqual(normalize_label(None), "")


# ── build_registry_index ────────────────────────────────────────────────────

class TestBuildRegistryIndex(unittest.TestCase):

    def test_groups_entries_by_normalized_label(self):
        index = build_registry_index(REGISTRY)

        self.assertIn("opp name", index)
        self.assertEqual(index["opp name"], [FIELD_VALID])
        self.assertIn("save", index)
        self.assertEqual(index["save"], [BUTTON])

    def test_same_label_different_case_merges_into_one_bucket(self):
        twin = dict(FIELD_VALID, element_id="e2b", label="  OPP   name ")
        index = build_registry_index([FIELD_VALID, twin])

        self.assertEqual(index["opp name"], [FIELD_VALID, twin])

    def test_skips_entries_without_usable_label(self):
        entries = [
            {"element_id": "x", "label": ""},
            {"element_id": "y", "label": "   "},
            {"element_id": "z"},            # no label key
            {"element_id": "w", "label": 7},  # non-string label
            "not-a-dict",
        ]
        self.assertEqual(build_registry_index(entries), {})

    def test_empty_registry_yields_empty_index(self):
        self.assertEqual(build_registry_index([]), {})
        self.assertEqual(build_registry_index(None), {})


# ── dry_resolve_case ────────────────────────────────────────────────────────

class TestDryResolveCase(unittest.TestCase):

    def setUp(self):
        self.index = build_registry_index(REGISTRY)

    # (a) known-label fill → resolvable
    def test_known_label_fill_is_resolvable(self):
        case = _case([_fill_step("Opp Name", expected="Name is filled")])

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    # (b) unknown-label fill → unresolvable with unknown_fill_label detail
    def test_unknown_label_fill_is_blocked(self):
        case = _case(
            [_fill_step("Account, project or client", expected="Filter applied")],
            name="P19-UNKNOWN",
        )

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertFalse(resolvable)
        self.assertEqual(len(details), 1)
        self.assertIn(
            "fill target 'Account, project or client' not found in element registry",
            details[0],
        )

    # (c) P19 + 'validation' in expected + validator-less field → blocked
    def test_p19_validation_on_validator_less_field_is_blocked(self):
        case = _case([
            _fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error message is displayed",
            ),
        ])

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertFalse(resolvable)
        self.assertEqual(len(details), 1)
        self.assertIn(
            "validation expected but registry records no validators", details[0],
        )
        self.assertIn("(page=PipelinePage)", details[0])

    # (c-variant) 'validation' in the ACTION text also triggers rule (b)
    def test_validation_keyword_in_action_text_is_blocked(self):
        case = _case([
            _fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="",
            ),
        ])
        case["steps"][0]["action"] = (
            "Fill '  ' into the filter field (validation check, intentionally empty)"
        )

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertFalse(resolvable)
        self.assertTrue(any("registry records no validators" in d for d in details))

    # (d) P19 + field WITH validators → resolvable
    def test_p19_validation_on_field_with_validators_is_resolvable(self):
        case = _case([
            _fill_step("Opp Name", expected="Validation error is shown"),
        ])

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    # (e) non-P19 case with the same validator-less field → resolvable
    def test_non_p19_case_with_validator_less_field_is_resolvable(self):
        case = _case(
            [_fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error message is displayed",
            )],
            scenario_id="P01",
            scenario_name="Happy Path",
        )

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    # error-state via scenario_name alone (no P19 id) also triggers rule (b)
    def test_error_state_scenario_name_triggers_rule_b(self):
        case = _case(
            [_fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error message is displayed",
            )],
            scenario_id="P99",
            scenario_name="Clear Error State Recovery",
        )

        resolvable, _ = dry_resolve_case(case, self.index)

        self.assertFalse(resolvable)

    # (f) description-only steps (no intent_hint / no label) → never blocked
    def test_description_only_steps_are_never_blocked(self):
        no_hint = {"step_no": 1, "action": "Fill something into the form", "expected": ""}
        hint_no_label = {
            "step_no": 2, "action": "Fill the filter", "expected": "",
            "intent_hint": {"context": "form", "action": "fill"},
        }
        hint_empty_label = {
            "step_no": 3, "action": "Fill the filter", "expected": "",
            "intent_hint": {"action": "fill", "label": "   "},
        }
        case = _case([no_hint, hint_no_label, hint_empty_label])

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    # conservatism: click/verify/navigation steps are NEVER blocked, even on
    # validator-less targets with a validation expectation.
    def test_click_step_is_never_blocked(self):
        case = _case([
            _fill_step("Opp Name"),
            _click_step("Save", expected="Validation error dialog appears"),
        ])

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    # conservatism: a P19 fill on a validator-less field WITHOUT a
    # 'validation' expectation is not blocked.
    def test_p19_fill_without_validation_keyword_is_resolvable(self):
        case = _case([
            _fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Filter input accepts the value",
            ),
        ])

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    # (g) empty index → resolvable, even for an unknown fill target
    def test_empty_index_is_resolvable(self):
        case = _case([_fill_step("Ghost Field", expected="Validation error")])

        resolvable, details = dry_resolve_case(case, {})

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    # multiple violations in one case → ALL details collected
    def test_collects_all_details(self):
        case = _case([
            _fill_step("Ghost Field", expected="some output"),
            _fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error message is displayed",
            ),
        ], name="P19-MULTI")

        resolvable, details = dry_resolve_case(case, self.index)

        self.assertFalse(resolvable)
        self.assertEqual(len(details), 2)
        self.assertIn("not found in element registry", details[0])
        self.assertIn("registry records no validators", details[1])

    # malformed shapes degrade to resolvable (conservative)
    def test_malformed_case_shapes_are_resolvable(self):
        self.assertEqual(dry_resolve_case(None, self.index), (True, []))
        self.assertEqual(dry_resolve_case({"steps": "nope"}, self.index), (True, []))
        self.assertEqual(
            dry_resolve_case({"steps": ["not-a-dict", 42]}, self.index), (True, []),
        )


# ── gate_cases ──────────────────────────────────────────────────────────────

class TestGateCases(unittest.TestCase):

    def setUp(self):
        self.ok_case = _case(
            [_fill_step("Opp Name", expected="filled")], name="OK-1",
        )
        self.unknown_fill = _case(
            [_fill_step("Account, project or client", expected="filtered")],
            name="UNK-1",
        )
        self.validator_less = _case(
            [_fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error is displayed",
            )],
            name="P19-LESS",
        )

    def test_partition_correctness_and_order(self):
        cases = [self.ok_case, self.unknown_fill, self.validator_less]

        passed, blocked, stats = gate_cases(cases, REGISTRY, blocking=True)

        self.assertEqual(passed, [self.ok_case])  # order + identity preserved
        self.assertEqual(
            [b["case_name"] for b in blocked], ["UNK-1", "P19-LESS"],
        )
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["blocked"], 2)
        self.assertEqual(stats["passed"], 1)
        self.assertEqual(stats["mode"], "blocking")
        self.assertEqual(
            stats["reasons"],
            {"validator_less_p19": 1, "unknown_fill_label": 1, "display_only": 0},
        )

    def test_blocked_entry_shape(self):
        _, blocked, _ = gate_cases(
            [self.validator_less], REGISTRY, blocking=True,
        )
        entry = blocked[0]

        self.assertEqual(entry["case_name"], "P19-LESS")
        self.assertEqual(entry["scenario_id"], "P19")
        self.assertEqual(entry["page_name"], "PipelinePage")
        self.assertEqual(entry["precheck_result"], "skipped")
        self.assertIsNone(entry["precheck_failed_step"])
        self.assertTrue(entry["precheck_failed_reason"].startswith(
            "dry_resolve: unresolvable — ",
        ))
        self.assertIn("registry records no validators", entry["precheck_failed_reason"])
        self.assertEqual(entry["dry_resolve"], "unresolvable")
        self.assertEqual(entry["root_cause"], "semantic")
        self.assertTrue(entry["gate_blocked"])
        self.assertEqual(entry["side_effects"], [])
        self.assertEqual(entry["steps_executed"], 0)
        self.assertEqual(entry["ui_drift_status"], "not_checked")
        self.assertIsNone(entry["ui_drift_detail"])

    def test_reason_string_joins_multiple_details(self):
        multi = _case([
            _fill_step("Ghost Field"),
            _fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error is displayed",
            ),
        ], name="P19-MULTI")

        _, blocked, _ = gate_cases([multi], REGISTRY, blocking=True)
        reason = blocked[0]["precheck_failed_reason"]

        self.assertIn("; ", reason)
        self.assertIn("not found in element registry", reason)
        self.assertIn("registry records no validators", reason)

    def test_classification_uses_first_detail(self):
        # First detail = unknown fill → classified unknown_fill_label.
        first_unknown = _case([
            _fill_step("Ghost Field"),
            _fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error is displayed",
            ),
        ], name="P19-FU")
        # The P19 validator detail is appended AFTER the per-step scan
        # (case-level rule), so it classifies the case when it is the
        # first/only detail.
        first_validator = _case([
            _fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Validation error is displayed",
            ),
        ], name="P19-FV")

        _, blocked, stats = gate_cases(
            [first_unknown, first_validator], REGISTRY, blocking=True,
        )

        self.assertEqual(len(blocked), 2)
        self.assertEqual(stats["reasons"]["unknown_fill_label"], 1)
        self.assertEqual(stats["reasons"]["validator_less_p19"], 1)

    def test_registry_none_passes_everything_through(self):
        cases = [self.unknown_fill, self.validator_less, self.ok_case]

        passed, blocked, stats = gate_cases(cases, None)

        self.assertEqual(passed, cases)
        self.assertEqual(blocked, [])
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["blocked"], 0)
        self.assertEqual(stats["passed"], 3)
        self.assertEqual(
            stats["reasons"],
            {"validator_less_p19": 0, "unknown_fill_label": 0, "display_only": 0},
        )

    def test_registry_empty_list_passes_everything_through(self):
        cases = [self.validator_less]

        passed, blocked, stats = gate_cases(cases, [])

        self.assertEqual(passed, cases)
        self.assertEqual(blocked, [])
        self.assertEqual(stats["passed"], 1)

    def test_registry_with_unlabeled_entries_blocks_nothing(self):
        # Registry exists but yields an empty index → resolvable (rule g).
        passed, blocked, stats = gate_cases([self.validator_less], [{"x": 1}])

        self.assertEqual(passed, [self.validator_less])
        self.assertEqual(blocked, [])
        self.assertEqual(stats["blocked"], 0)

    # ── advisory default (no blocking arg) ────────────────────────────────
    # Live-run evidence (2026-09-05): the registry is sampled data, so
    # flags are unreliable — the default mode is ADVISORY (log-only).

    def test_default_is_advisory_zero_blocked_entries(self):
        cases = [self.ok_case, self.unknown_fill, self.validator_less]

        passed, blocked, stats = gate_cases(cases, REGISTRY)  # no blocking arg

        # Zero blocked entries: flagged cases stay in `passed`, order kept.
        self.assertEqual(blocked, [])
        self.assertEqual(passed, cases)
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["blocked"], 0)
        self.assertEqual(stats["passed"], 3)
        self.assertEqual(stats["mode"], "advisory")

    def test_default_advisory_still_counts_reasons(self):
        cases = [self.unknown_fill, self.validator_less, self.ok_case]

        _, _, stats = gate_cases(cases, REGISTRY)

        # Flags are counted (for the advisory log) even though nothing blocks.
        self.assertEqual(
            stats["reasons"],
            {"validator_less_p19": 1, "unknown_fill_label": 1, "display_only": 0},
        )

    def test_blocking_false_kwarg_matches_default(self):
        cases = [self.unknown_fill, self.validator_less]

        passed, blocked, stats = gate_cases(cases, REGISTRY, blocking=False)

        self.assertEqual(blocked, [])
        self.assertEqual(passed, cases)
        self.assertEqual(stats["mode"], "advisory")
        self.assertEqual(stats["blocked"], 0)

    def test_empty_case_list(self):
        passed, blocked, stats = gate_cases([], REGISTRY)

        self.assertEqual((passed, blocked), ([], []))
        self.assertEqual(
            stats,
            {
                "total": 0, "blocked": 0, "passed": 0, "mode": "advisory",
                "reasons": {
                    "validator_less_p19": 0, "unknown_fill_label": 0,
                    "display_only": 0,
                },
            },
        )


if __name__ == "__main__":
    unittest.main()
