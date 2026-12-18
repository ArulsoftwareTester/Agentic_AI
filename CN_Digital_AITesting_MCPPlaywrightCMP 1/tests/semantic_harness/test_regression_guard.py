"""Unit tests for regression_guard_generators.py — Phase 4 D9.

Validates that RegressionGuardGenerator produces exactly 30 guard cases
(3 per B1-B10) with the required guard metadata fields. Tests cover:

  1. Generator metadata (domain_id, domain_name, sub_domains)
  2. Total case count = 30 (3 per B1-B10)
  3. Case ID uniqueness + format (RG-B{n}-{001|002|003})
  4. Each case has standard fields + guard fields
  5. Each case has >= 3 steps with Navigate + Verify
  6. Variant distribution (001/002/003 each = 10 cases)
  7. Per-breakpoint coverage (B1-B10 each = 3 cases)
  8. Guard metadata fields populated (guard_for, guard_assertion, rollback_symptom)
  9. Module-level registry + convenience function
  10. Optional register() helper (idempotent, does not auto-register on import)
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from semantic_harness._60_generator.regression_guard_generators import (
    REGRESSION_GUARD_GENERATORS,
    RegressionGuardGenerator,
    generate_all_regression_guard_cases,
    _BREAKPOINT_META,
)


# ── Test 1: Generator metadata ─────────────────────────────────────────────


class TestGeneratorMetadata:
    """RegressionGuardGenerator must expose correct domain metadata."""

    def test_domain_id_is_RG(self):
        gen = RegressionGuardGenerator()
        assert gen.domain_id == "RG"

    def test_domain_name_is_RegressionGuard(self):
        gen = RegressionGuardGenerator()
        assert gen.domain_name == "RegressionGuard"

    def test_sub_domains_cover_B1_through_B10(self):
        gen = RegressionGuardGenerator()
        assert gen.sub_domains == [f"B{n}" for n in range(1, 11)]

    def test_is_DomainGenerator_subclass(self):
        from semantic_harness._60_generator.case_matrix_generators import (
            DomainGenerator,
        )
        assert issubclass(RegressionGuardGenerator, DomainGenerator)


# ── Test 2: Total case count = 30 ──────────────────────────────────────────


class TestCaseCount:
    """Generator must produce exactly 30 cases (3 per B1-B10)."""

    def test_generates_exactly_30_cases(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        assert len(cases) == 30, (
            f"Expected 30 guard cases (3 per B1-B10), got {len(cases)}"
        )

    def test_generate_all_convenience_returns_30(self):
        cases = generate_all_regression_guard_cases()
        assert len(cases) == 30


# ── Test 3: Case ID uniqueness + format ────────────────────────────────────


class TestCaseIdFormat:
    """Case IDs must be unique and follow RG-B{n}-{001|002|003} format."""

    def test_case_ids_unique(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        case_ids = [c["case_id"] for c in cases]
        assert len(case_ids) == len(set(case_ids)), (
            f"Case IDs not unique: duplicates={set([c for c in case_ids if case_ids.count(c) > 1])}"
        )

    def test_case_id_format(self):
        """Each case_id must match RG-B{1-10}-{001|002|003}."""
        import re
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        pattern = re.compile(r"^RG-B([1-9]|10)-(001|002|003)$")
        for case in cases:
            cid = case["case_id"]
            assert pattern.match(cid), (
                f"Case ID {cid!r} does not match RG-B{{n}}-{{001|002|003}} format"
            )


# ── Test 4: Required case fields ───────────────────────────────────────────


class TestRequiredCaseFields:
    """Each case must have standard fields + guard metadata fields."""

    STANDARD_FIELDS = {
        "case_id", "case_name", "page_name", "template_type",
        "domain_id", "domain_name", "sub_domain",
        "description", "steps",
    }
    GUARD_FIELDS = {
        "guard_for", "guard_assertion", "rollback_symptom",
        "fix_location", "variant",
    }

    def test_each_case_has_standard_fields(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            missing = self.STANDARD_FIELDS - set(case.keys())
            assert not missing, (
                f"Case {case.get('case_id')} missing standard fields: {missing}"
            )

    def test_each_case_has_guard_fields(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            missing = self.GUARD_FIELDS - set(case.keys())
            assert not missing, (
                f"Case {case.get('case_id')} missing guard fields: {missing}"
            )

    def test_domain_id_is_RG_for_all_cases(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            assert case["domain_id"] == "RG", (
                f"Case {case['case_id']} domain_id={case['domain_id']!r}, expected 'RG'"
            )

    def test_domain_name_is_RegressionGuard_for_all_cases(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            assert case["domain_name"] == "RegressionGuard"

    def test_template_type_is_verify(self):
        """All guard cases use template_type='verify' (verify-heavy by design)."""
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            assert case["template_type"] == "verify", (
                f"Case {case['case_id']} template_type={case['template_type']!r}, "
                f"expected 'verify'"
            )


# ── Test 5: Steps have valid structure ─────────────────────────────────────


class TestStepStructure:
    """Each case must have >= 3 sequentially numbered steps with required fields."""

    REQUIRED_STEP_FIELDS = {"step_no", "action", "expectation", "intent_hint"}

    def test_each_case_has_at_least_3_steps(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            assert len(case["steps"]) >= 3, (
                f"Case {case['case_id']} has {len(case['steps'])} steps, expected >= 3"
            )

    def test_steps_sequentially_numbered(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            step_nos = [s["step_no"] for s in case["steps"]]
            assert step_nos == list(range(1, len(step_nos) + 1)), (
                f"Case {case['case_id']} step_nos not sequential: {step_nos}"
            )

    def test_steps_have_required_fields(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            for step in case["steps"]:
                missing = self.REQUIRED_STEP_FIELDS - set(step.keys())
                assert not missing, (
                    f"Case {case['case_id']} step {step.get('step_no')} "
                    f"missing fields: {missing}"
                )

    def test_each_case_has_navigate_step(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            actions = [s["action"] for s in case["steps"]]
            has_navigate = any(
                "header menu" in a or a.startswith("Navigate to")
                or a.startswith("Access page url")
                for a in actions
            )
            assert has_navigate, (
                f"Case {case['case_id']} missing a Navigate step. Actions: {actions}"
            )

    def test_each_case_has_verify_step(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            actions = [s["action"] for s in case["steps"]]
            has_verify = any(a.startswith("Verify") for a in actions)
            assert has_verify, (
                f"Case {case['case_id']} missing a Verify step. Actions: {actions}"
            )


# ── Test 6: Variant distribution (001/002/003 = 10 each) ───────────────────


class TestVariantDistribution:
    """Variants must be balanced: 10 main path + 10 boundary + 10 rollback."""

    def test_variant_count_001_main_path(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        main_path = [c for c in cases if c["case_id"].endswith("-001")]
        assert len(main_path) == 10, (
            f"Expected 10 main-path (001) cases, got {len(main_path)}"
        )

    def test_variant_count_002_boundary(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        boundary = [c for c in cases if c["case_id"].endswith("-002")]
        assert len(boundary) == 10, (
            f"Expected 10 boundary (002) cases, got {len(boundary)}"
        )

    def test_variant_count_003_rollback(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        rollback = [c for c in cases if c["case_id"].endswith("-003")]
        assert len(rollback) == 10, (
            f"Expected 10 rollback-detection (003) cases, got {len(rollback)}"
        )

    def test_variant_label_matches_case_id_suffix(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        suffix_to_label = {"001": "Main path", "002": "Boundary", "003": "Rollback detection"}
        for case in cases:
            suffix = case["case_id"].rsplit("-", 1)[-1]
            assert case["variant"] == suffix_to_label[suffix], (
                f"Case {case['case_id']} variant={case['variant']!r}, "
                f"expected {suffix_to_label[suffix]!r}"
            )


# ── Test 7: Per-breakpoint coverage (B1-B10 = 3 each) ─────────────────────


class TestBreakpointCoverage:
    """Each breakpoint B1-B10 must have exactly 3 guard cases."""

    def test_each_breakpoint_has_3_cases(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for n in range(1, 11):
            bid = f"B{n}"
            matching = [c for c in cases if c["guard_for"] == bid]
            assert len(matching) == 3, (
                f"Breakpoint {bid} has {len(matching)} cases, expected 3"
            )

    def test_each_breakpoint_has_3_variants(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for n in range(1, 11):
            bid = f"B{n}"
            suffixes = sorted(
                c["case_id"].rsplit("-", 1)[-1]
                for c in cases if c["guard_for"] == bid
            )
            assert suffixes == ["001", "002", "003"], (
                f"Breakpoint {bid} variants {suffixes}, expected ['001','002','003']"
            )

    def test_breakpoint_meta_complete(self):
        """_BREAKPOINT_META must have entries for all B1-B10."""
        for n in range(1, 11):
            bid = f"B{n}"
            assert bid in _BREAKPOINT_META, f"Missing meta for {bid}"
            meta = _BREAKPOINT_META[bid]
            assert "title" in meta
            assert "fix_location" in meta
            assert "page" in meta


# ── Test 8: Guard metadata fields populated ────────────────────────────────


class TestGuardMetadata:
    """guard_for, guard_assertion, rollback_symptom must be non-empty strings."""

    def test_guard_for_is_B1_through_B10(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        valid = {f"B{n}" for n in range(1, 11)}
        for case in cases:
            assert case["guard_for"] in valid, (
                f"Case {case['case_id']} guard_for={case['guard_for']!r}, "
                f"expected one of {sorted(valid)}"
            )

    def test_guard_assertion_non_empty(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            assert isinstance(case["guard_assertion"], str)
            assert len(case["guard_assertion"]) > 20, (
                f"Case {case['case_id']} guard_assertion too short "
                f"({len(case['guard_assertion'])} chars), expected >= 20"
            )

    def test_rollback_symptom_non_empty(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            assert isinstance(case["rollback_symptom"], str)
            assert len(case["rollback_symptom"]) > 20, (
                f"Case {case['case_id']} rollback_symptom too short "
                f"({len(case['rollback_symptom'])} chars), expected >= 20"
            )

    def test_rollback_symptom_mentions_rollback(self):
        """Each rollback_symptom should reference 'roll' (rollback/reverted/rolled)."""
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            symptom = case["rollback_symptom"].lower()
            assert "roll" in symptom or "revert" in symptom, (
                f"Case {case['case_id']} rollback_symptom does not mention "
                f"rollback/revert: {case['rollback_symptom'][:80]!r}"
            )

    def test_guard_assertion_mentions_grep_or_db_or_source(self):
        """Each guard_assertion should specify HOW to verify (grep/DB/source/code)."""
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        verification_keywords = ("grep", "select", "source", "code", "log", "verify")
        for case in cases:
            assertion = case["guard_assertion"].lower()
            assert any(kw in assertion for kw in verification_keywords), (
                f"Case {case['case_id']} guard_assertion lacks verification keyword "
                f"({verification_keywords}): {case['guard_assertion'][:80]!r}"
            )

    def test_fix_location_non_empty(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            assert isinstance(case["fix_location"], str)
            assert len(case["fix_location"]) > 10


# ── Test 9: Page assignment sanity ─────────────────────────────────────────


class TestPageAssignment:
    """Each case's page_name must match the breakpoint's expected page."""

    EXPECTED_PAGES = {
        "B1": "CapabilityInsights",
        "B2": "RunPass",
        "B3": "RunPass",
        "B4": "RunPass",
        "B5": "RunPass",
        "B6": "RunPass",
        "B7": "RunPass",
        "B8": "RunPass",
        "B9": "RunPass",
        "B10": "RunPass",
    }

    def test_page_name_matches_breakpoint(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        for case in cases:
            bid = case["guard_for"]
            expected_page = self.EXPECTED_PAGES[bid]
            assert case["page_name"] == expected_page, (
                f"Case {case['case_id']} page_name={case['page_name']!r}, "
                f"expected {expected_page!r} for {bid}"
            )

    def test_meta_page_matches_expected_page(self):
        """_BREAKPOINT_META page field must match EXPECTED_PAGES."""
        for bid, expected_page in self.EXPECTED_PAGES.items():
            assert _BREAKPOINT_META[bid]["page"] == expected_page, (
                f"{bid} meta page={_BREAKPOINT_META[bid]['page']!r}, "
                f"expected {expected_page!r}"
            )


# ── Test 10: Registry + register() helper ──────────────────────────────────


class TestRegistry:
    """Module-level registry + register() helper (idempotent, no auto-register)."""

    def test_regression_guard_generators_list_contains_class(self):
        assert RegressionGuardGenerator in REGRESSION_GUARD_GENERATORS

    def test_register_appends_to_DOMAIN_GENERATORS(self):
        """register() should append RegressionGuardGenerator to the main list."""
        from semantic_harness._60_generator.case_matrix_generators import (
            DOMAIN_GENERATORS,
        )
        original_len = len(DOMAIN_GENERATORS)
        try:
            RegressionGuardGenerator.register()
            assert RegressionGuardGenerator in DOMAIN_GENERATORS
            assert len(DOMAIN_GENERATORS) == original_len + 1
        finally:
            # Cleanup: remove if we added it
            if RegressionGuardGenerator in DOMAIN_GENERATORS:
                DOMAIN_GENERATORS.remove(RegressionGuardGenerator)
        assert len(DOMAIN_GENERATORS) == original_len, (
            "Cleanup failed: DOMAIN_GENERATORS length not restored"
        )

    def test_register_is_idempotent(self):
        """Calling register() twice should not add the class twice."""
        from semantic_harness._60_generator.case_matrix_generators import (
            DOMAIN_GENERATORS,
        )
        original_len = len(DOMAIN_GENERATORS)
        try:
            RegressionGuardGenerator.register()
            RegressionGuardGenerator.register()  # second call should be no-op
            assert DOMAIN_GENERATORS.count(RegressionGuardGenerator) == 1, (
                "register() should be idempotent (class added only once)"
            )
        finally:
            while RegressionGuardGenerator in DOMAIN_GENERATORS:
                DOMAIN_GENERATORS.remove(RegressionGuardGenerator)
        assert len(DOMAIN_GENERATORS) == original_len

    def test_no_auto_register_on_import(self):
        """Importing the module should NOT auto-register into DOMAIN_GENERATORS.

        This protects the existing test_domain_generator_registry_has_14 test.
        """
        from semantic_harness._60_generator.case_matrix_generators import (
            DOMAIN_GENERATORS,
        )
        # If auto-registration happened at import time, RegressionGuardGenerator
        # would already be in the list. We re-import to verify.
        import importlib
        import semantic_harness._60_generator.regression_guard_generators as rgg
        importlib.reload(rgg)
        # Note: importlib.reload may have side effects; we only assert absence
        # in the main list (not the new class identity after reload).
        for cls in DOMAIN_GENERATORS:
            assert cls.__name__ != "RegressionGuardGenerator", (
                "RegressionGuardGenerator auto-registered into DOMAIN_GENERATORS; "
                "this breaks test_domain_generator_registry_has_14"
            )


# ── Test 11: Sample case inspection (smoke test) ───────────────────────────


class TestSampleCases:
    """Spot-check that specific high-value cases have expected structure."""

    def test_B1_001_main_path_asserts_oneforma(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        b1_001 = next(c for c in cases if c["case_id"] == "RG-B1-001")
        assert "oneforma" in b1_001["guard_assertion"].lower()
        assert "pid_" in b1_001["rollback_symptom"].lower()

    def test_B5_001_main_path_asserts_Recording_status(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        b5_001 = next(c for c in cases if c["case_id"] == "RG-B5-001")
        assert "Recording" in b5_001["guard_assertion"]

    def test_B7_001_main_path_asserts_l1IsRealFailure(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        b7_001 = next(c for c in cases if c["case_id"] == "RG-B7-001")
        assert "l1IsRealFailure" in b7_001["guard_assertion"]

    def test_B8_001_main_path_asserts_modal_stays_open(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        b8_001 = next(c for c in cases if c["case_id"] == "RG-B8-001")
        # Either guard_assertion or rollback_symptom should mention modal dismissal
        combined = (b8_001["guard_assertion"] + b8_001["rollback_symptom"]).lower()
        assert "modal" in combined or "setshowmodal" in combined

    def test_B9_001_main_path_asserts_select_change(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        b9_001 = next(c for c in cases if c["case_id"] == "RG-B9-001")
        combined = (b9_001["guard_assertion"] + b9_001["rollback_symptom"]).lower()
        assert "select" in combined
        assert "istrusted" in combined

    def test_B10_001_main_path_asserts_search_exclusion(self):
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        b10_001 = next(c for c in cases if c["case_id"] == "RG-B10-001")
        assert "search" in b10_001["guard_assertion"].lower()

    def test_B10_002_boundary_mentions_two_layers(self):
        """B10 boundary must mention both C# + Python layers (2-layer fix)."""
        gen = RegressionGuardGenerator()
        cases = gen.generate()
        b10_002 = next(c for c in cases if c["case_id"] == "RG-B10-002")
        combined = (b10_002["guard_assertion"] + b10_002["rollback_symptom"]).lower()
        assert "c#" in combined or "csharp" in combined or "c#" in combined.replace("c#", "c#")
        assert "python" in combined


# ── Test 12: Determinism ───────────────────────────────────────────────────


class TestDeterminism:
    """Generator output must be deterministic across invocations."""

    def test_two_invocations_produce_identical_case_ids(self):
        gen1 = RegressionGuardGenerator()
        gen2 = RegressionGuardGenerator()
        ids1 = [c["case_id"] for c in gen1.generate()]
        ids2 = [c["case_id"] for c in gen2.generate()]
        assert ids1 == ids2, "Case IDs differ between invocations (non-deterministic)"

    def test_two_invocations_produce_identical_guard_assertions(self):
        gen1 = RegressionGuardGenerator()
        gen2 = RegressionGuardGenerator()
        assertions1 = [c["guard_assertion"] for c in gen1.generate()]
        assertions2 = [c["guard_assertion"] for c in gen2.generate()]
        assert assertions1 == assertions2
