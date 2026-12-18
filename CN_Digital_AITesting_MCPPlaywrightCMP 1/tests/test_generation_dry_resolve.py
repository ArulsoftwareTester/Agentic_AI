"""Unit tests for generation-time dry-resolve blocking (P-GenDryResolve).

"Generate with executor's eyes" — the case_generator save_cases funnel
dry-resolves every case about to be written to disk with the SAME resolver
the executor-side precheck gate uses, so doomed cases are never born.

Covers:

  1. Generation-time case shape: fill labels nested at
     ``intent_hint.target.label`` (flat ``intent_hint.label`` still
     accepted for standardized cases).
  2. Two-tier label resolution (``resolve_label_entries``): exact
     normalized hit → alnum-normalized containment (>= 4 chars, either
     direction) → miss. Short (< 4 alnum) labels never fuzzy-match.
  3. display_only blocking: blocked only when ALL matched entries are
     EXPLICITLY ``display_only=True``; partial evidence stays conservative.
  4. Case-level P19 validator rule: the validation expectation may live on
     ANY step (generation-time fill steps read "invalid value" while the
     verify step carries "Validation error appears"). At the FUNNEL the
     resulting flag is ADVISORY (live E2E 2026-09-05: 27/36 flagged cases
     had PASSED the browser precheck — registry validators=[] is sampled
     data), so the case is still born; ``dry_resolve_case`` itself keeps
     returning the detail for the precheck gate's own policy.
  5. ``classify_reason`` shared vocabulary.
  6. save_cases funnel integration: unknown-fill / display-only cases are
     NOT written to ``generated_cases_v2.json``; details land in
     ``generation_dry_resolve.json`` (reasons + blocked case list +
     advisory flags).
  7. Fail-open everywhere: missing/empty/corrupt registry, empty index,
     or a gate error → every case passes through (no report written).

Run::

    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/test_generation_dry_resolve.py -q
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))
# semantic_harness lives under scripts/
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from semantic_harness._90_pipeline.precheck_dry_resolve import (  # noqa: E402
    build_registry_index,
    classify_reason,
    dry_resolve_case,
    resolve_label_entries,
)
from semantic_harness._60_generator.case_generator_v2 import save_cases  # noqa: E402


# ── Fixtures ────────────────────────────────────────────────────────────────

FIELD_VALID = {
    "element_id": "e1",
    "page": "PipelinePage",
    "element_type": "form_field",
    "label": "Opp Name",
    "validators": ["required"],
    "error_messages": ["Opportunity name is required"],
}

FIELD_LESS = {
    "element_id": "e2",
    "page": "PipelinePage",
    "element_type": "form_field",
    "label": "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
    "validators": [],
    "error_messages": [],
}

# Longer registry label variant — exact match misses, fuzzy tier must hit
# (the measured ~79 false blocks came from exact-only matching).
FIELD_LONGER_LABEL = {
    "element_id": "e3",
    "page": "HistoricalPage",
    "element_type": "form_field",
    "label": "Account, project or client (multi-select)",
    "validators": [],
    "error_messages": [],
}

# Shorter registry label variant — the case label carries the star/extra.
FIELD_SHORTER_LABEL = {
    "element_id": "e4",
    "page": "IntelligenceHubPage",
    "element_type": "form_field",
    "label": "Strategic Context",
    "validators": [],
    "error_messages": [],
}

# Display-only field with a UNIQUE label — all matched entries are
# explicitly display_only → blocked.
DISPLAY_ONLY = {
    "element_id": "e5",
    "page": "IntelligenceHubPage",
    "element_type": "computed_field",
    "label": "Computed ACV",
    "display_only": True,
    "validators": [],
    "error_messages": [],
}

# Shared-label pair: one display-only twin + one editable twin → partial
# display_only evidence must stay conservative (pass).
DISPLAY_ONLY_TWIN = {
    "element_id": "e6",
    "page": "HubPage",
    "element_type": "computed_field",
    "label": "Computed ACV Panel",
    "display_only": True,
    "validators": [],
    "error_messages": [],
}

EDITABLE_TWIN = {
    "element_id": "e7",
    "page": "DealEditPage",
    "element_type": "form_field",
    "label": "Computed ACV Panel",
    "validators": ["required"],
    "error_messages": ["Computed ACV Panel is required"],
}

REGISTRY = [
    FIELD_VALID, FIELD_LESS, FIELD_LONGER_LABEL, FIELD_SHORTER_LABEL,
    DISPLAY_ONLY, DISPLAY_ONLY_TWIN, EDITABLE_TWIN,
]


def _gen_fill_step(label, expected="", step_no=1, value="x"):
    """Generation-time fill step: label nested at intent_hint.target.label."""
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
            "target": {"type": "input", "label": label},
            "value": value,
        },
    }


def _flat_fill_step(label, expected="", step_no=1, value="x"):
    """Standardized fill step: label flat at intent_hint.label."""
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
        },
    }


def _verify_step(expected, step_no=99):
    """Description-only verify step — no intent_hint (never blocked)."""
    return {
        "step_no": step_no,
        "action": "Verify the outcome",
        "expected": expected,
    }


def _case(steps, scenario_id="P19", scenario_name="Error State", name="P19-C1",
          page_name="PipelinePage"):
    """Generation-time shaped case dict."""
    return {
        "case_name": name,
        "case_type": "negative",
        "scenario_id": scenario_id,
        "scenario_name": scenario_name,
        "steps": list(steps),
        "start_url": "?view=pipeline",
        "page_name": page_name,
        "covers_rules": [],
        "module": "Pipeline",
        "project": "dealforce",
    }


INDEX = build_registry_index(REGISTRY)


# ── generation-time shape (intent_hint.target.label) ───────────────────────

class TestGenerationShape(unittest.TestCase):

    def test_nested_target_label_resolves(self):
        case = _case([_gen_fill_step("Opp Name", expected="filled")])

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    def test_nested_target_label_unknown_is_blocked(self):
        case = _case([_gen_fill_step("Ghost Field Alpha")])

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertFalse(resolvable)
        self.assertIn("not found in element registry", details[0])

    def test_flat_label_still_supported(self):
        case = _case([_flat_fill_step("Opp Name", expected="filled")])

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    def test_flat_label_takes_precedence_when_both_present(self):
        step = _gen_fill_step("Opp Name")
        step["intent_hint"]["label"] = "Ghost Field Alpha"

        resolvable, details = dry_resolve_case(_case([step]), INDEX)

        # Flat label wins — the unknown flat label blocks.
        self.assertFalse(resolvable)
        self.assertIn("Ghost Field Alpha", details[0])


# ── two-tier label resolution ───────────────────────────────────────────────

class TestTwoTierLabelResolution(unittest.TestCase):

    def test_tier1_exact_normalized_hit(self):
        self.assertEqual(
            resolve_label_entries(INDEX, "Opp Name"), [FIELD_VALID],
        )

    def test_tier2_fuzzy_registry_label_longer(self):
        # 'Account, project or client' vs registry 'Account, project or
        # client (multi-select)' — exact misses, alnum containment hits.
        self.assertEqual(
            resolve_label_entries(INDEX, "Account, project or client"),
            [FIELD_LONGER_LABEL],
        )

    def test_tier2_fuzzy_registry_label_shorter(self):
        # 'Strategic Context *' vs registry 'Strategic Context'.
        self.assertEqual(
            resolve_label_entries(INDEX, "Strategic Context *"),
            [FIELD_SHORTER_LABEL],
        )

    def test_short_alnum_labels_never_fuzzy_match(self):
        # A <4-alnum label must not match longer keys ('ab' in everything).
        self.assertEqual(resolve_label_entries(INDEX, "ab"), [])

    def test_empty_label_returns_empty(self):
        self.assertEqual(resolve_label_entries(INDEX, ""), [])
        self.assertEqual(resolve_label_entries(INDEX, "   "), [])

    def test_no_match_returns_empty_not_none(self):
        self.assertEqual(resolve_label_entries(INDEX, "Zebra Quantum IX"), [])

    def test_fuzzy_rescue_in_dry_resolve_case(self):
        # End-to-end: a fill on the shorter label variant must NOT be
        # blocked (the measured false-block family).
        case = _case([_gen_fill_step("Account, project or client")])

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])


# ── display-only blocking ───────────────────────────────────────────────────

class TestDisplayOnlyBlocking(unittest.TestCase):

    def test_all_entries_display_only_is_blocked(self):
        case = _case([_gen_fill_step("Computed ACV")], page_name="Hub")

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertFalse(resolvable)
        self.assertIn("display-only", details[0])
        self.assertIn("Computed ACV", details[0])

    def test_partial_display_only_is_conservative_pass(self):
        # 'Computed ACV Panel' matches a display-only twin AND an editable
        # twin → partial evidence must NOT block.
        case = _case([_gen_fill_step("Computed ACV Panel")], name="MIX-1")

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    def test_display_only_not_explicit_is_resolvable(self):
        # display_only absent (sampled data) → never blocked.
        case = _case([_gen_fill_step("Opp Name")])

        resolvable, _ = dry_resolve_case(case, INDEX)

        self.assertTrue(resolvable)


# ── case-level P19 validator rule ───────────────────────────────────────────

class TestCaseLevelP19(unittest.TestCase):

    def test_validation_on_verify_step_blocks_validator_less_fill(self):
        # Generation-time shape: the fill step reads "invalid value" while
        # the validation expectation lives on the (hint-less) verify step.
        case = _case([
            _gen_fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Field is filled with invalid value",
            ),
            _verify_step("Validation error message appears"),
        ])

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertFalse(resolvable)
        self.assertIn(
            "validation expected but registry records no validators", details[0],
        )

    def test_fill_target_with_validators_passes(self):
        case = _case([
            _gen_fill_step("Opp Name", expected="Validation error is shown"),
            _verify_step("Validation error message appears"),
        ])

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertTrue(resolvable)
        self.assertEqual(details, [])

    def test_display_only_block_still_fires_with_validation(self):
        # display-only + validation expectation → display detail; the P19
        # rule is skipped (no resolvable fill targets) but case is blocked.
        case = _case([
            _gen_fill_step("Computed ACV", expected="Validation error shown"),
            _verify_step("Validation error message appears"),
        ])

        resolvable, details = dry_resolve_case(case, INDEX)

        self.assertFalse(resolvable)
        self.assertEqual(len(details), 1)
        self.assertIn("display-only", details[0])


# ── classify_reason ─────────────────────────────────────────────────────────

class TestClassifyReason(unittest.TestCase):

    def test_unknown_fill_label(self):
        self.assertEqual(
            classify_reason(["fill target 'x' not found in element registry"]),
            "unknown_fill_label",
        )

    def test_display_only(self):
        self.assertEqual(
            classify_reason(["fill target 'x' is display-only in registry"]),
            "display_only",
        )

    def test_validator_less_p19(self):
        self.assertEqual(
            classify_reason(
                ["validation expected but registry records no validators"],
            ),
            "validator_less_p19",
        )

    def test_empty_details_defaults_to_validator_less(self):
        self.assertEqual(classify_reason([]), "validator_less_p19")


# ── save_cases funnel integration ───────────────────────────────────────────

class TestSaveCasesFunnel(unittest.TestCase):

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.out_dir = Path(self._tmp.name)
        (self.out_dir / "element_registry.json").write_text(
            json.dumps(REGISTRY), encoding="utf-8",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _save(self, cases):
        output_path = self.out_dir / "generated_cases_v2.json"
        save_cases(cases, output_path, project="dealforce")
        written = json.loads(output_path.read_text(encoding="utf-8"))
        report_path = self.out_dir / "generation_dry_resolve.json"
        report = (
            json.loads(report_path.read_text(encoding="utf-8"))
            if report_path.exists() else None
        )
        return written, report

    def test_unresolvable_cases_flagged_but_still_written(self):
        # P-GenDryResolveAdvisory (2026-09-05 directive): a failed gate is a
        # DIAGNOSIS, not a deletion — unresolvable cases are annotated with
        # generation_flags and STILL written; runtime evidence decides.
        good = _case(
            [_flat_fill_step("Opp Name", expected="filled")], name="GOOD-1",
        )
        ghost = _case([_gen_fill_step("Ghost Field Alpha")], name="GHOST-1")
        display = _case(
            [_gen_fill_step("Computed ACV")], name="DISPLAY-1",
            page_name="IntelligenceHubPage",
        )

        written, report = self._save([good, ghost, display])

        self.assertEqual(written["case_count"], 3)
        names = [c["case_name"] for c in written["cases"]]
        self.assertEqual(names, ["GOOD-1", "GHOST-1", "DISPLAY-1"])
        by_name = {c["case_name"]: c for c in written["cases"]}
        self.assertNotIn("generation_flags", by_name["GOOD-1"])
        self.assertEqual(by_name["GHOST-1"]["generation_flags"],
                         ["unknown_fill_label"])
        self.assertEqual(by_name["DISPLAY-1"]["generation_flags"],
                         ["display_only"])
        self.assertIsNotNone(report)
        self.assertEqual(report["total"], 3)
        self.assertEqual(report["flagged"], 2)
        self.assertEqual(
            report["reasons"],
            {
                "unknown_fill_label": 1, "display_only": 1,
                "validator_less_p19": 0,
            },
        )
        flagged_names = {b["case_name"] for b in report["flagged_cases"]}
        self.assertEqual(flagged_names, {"GHOST-1", "DISPLAY-1"})
        for entry in report["flagged_cases"]:
            self.assertEqual(entry["scenario_id"], "P19")
            self.assertTrue(entry["page_name"])
            self.assertIn(entry["reason_category"],
                          ("unknown_fill_label", "display_only"))
            self.assertTrue(entry["details"])

    def test_validator_less_p19_is_advisory_flag_but_still_born(self):
        # Measured evidence (2026-09-05 E2E): 27/36 such flags had PASSED
        # the live browser precheck — the rule flags but NEVER blocks.
        good = _case([_gen_fill_step("Opp Name")], name="GOOD-1")
        doomed_looking = _case([
            _gen_fill_step(
                "Filter by Opp ID, Opp Name, Deal ID, Deal Name",
                expected="Field is filled with invalid value",
            ),
            _verify_step("Validation error message appears"),
        ], name="P19-ADV-1")

        written, report = self._save([good, doomed_looking])

        # The P19 case is STILL BORN.
        self.assertEqual(written["case_count"], 2)
        self.assertEqual(
            [c["case_name"] for c in written["cases"]], ["GOOD-1", "P19-ADV-1"],
        )
        self.assertIsNotNone(report)
        self.assertEqual(report["flagged"], 1)
        flag = report["flagged_cases"][0]
        self.assertEqual(flag["case_name"], "P19-ADV-1")
        self.assertEqual(flag["reason_category"], "validator_less_p19")
        self.assertEqual(
            flag["fill_targets"],
            ["Filter by Opp ID, Opp Name, Deal ID, Deal Name"],
        )
        # The advisory annotation rides on the written case dict.
        p19 = next(c for c in written["cases"] if c["case_name"] == "P19-ADV-1")
        self.assertEqual(p19["generation_flags"], ["validator_less_p19"])
        self.assertEqual(
            report["reasons"],
            {
                "unknown_fill_label": 0, "display_only": 0,
                "validator_less_p19": 1,
            },
        )

    def test_clean_generation_writes_zero_flag_report(self):
        good = _case([_gen_fill_step("Opp Name")], name="GOOD-1")

        written, report = self._save([good])

        self.assertEqual(written["case_count"], 1)
        self.assertIsNotNone(report)
        self.assertEqual(report["flagged"], 0)
        self.assertEqual(report["flagged_cases"], [])

    def test_fail_open_when_registry_file_missing(self):
        (self.out_dir / "element_registry.json").unlink()
        c1 = _case([_gen_fill_step("Ghost Field Alpha")], name="GHOST-1")

        written, report = self._save([c1])

        # Everything passes through; no report is written.
        self.assertEqual(written["case_count"], 1)
        self.assertIsNone(report)

    def test_fail_open_when_registry_corrupt(self):
        (self.out_dir / "element_registry.json").write_text(
            '{"not": "a list"}', encoding="utf-8",
        )
        c1 = _case([_gen_fill_step("Ghost Field Alpha")], name="GHOST-1")

        written, report = self._save([c1])

        self.assertEqual(written["case_count"], 1)
        self.assertIsNone(report)

    def test_fail_open_when_registry_empty(self):
        (self.out_dir / "element_registry.json").write_text("[]",
                                                            encoding="utf-8")
        c1 = _case([_gen_fill_step("Ghost Field Alpha")], name="GHOST-1")

        written, report = self._save([c1])

        self.assertEqual(written["case_count"], 1)
        self.assertIsNone(report)

    def test_fail_open_when_index_empty(self):
        # Registry exists but no entry carries a usable label.
        (self.out_dir / "element_registry.json").write_text(
            json.dumps([{"element_id": "x"}]), encoding="utf-8",
        )
        c1 = _case([_gen_fill_step("Ghost Field Alpha")], name="GHOST-1")

        written, report = self._save([c1])

        self.assertEqual(written["case_count"], 1)
        self.assertIsNone(report)

    def test_fail_open_on_gate_error(self):
        c1 = _case([_gen_fill_step("Ghost Field Alpha")], name="GHOST-1")

        with patch(
            "semantic_harness._90_pipeline.precheck_dry_resolve."
            "dry_resolve_case",
            side_effect=RuntimeError("boom"),
        ):
            written, report = self._save([c1])

        self.assertEqual(written["case_count"], 1)
        self.assertIsNone(report)


if __name__ == "__main__":
    unittest.main()
