"""Unit tests for merge_cases.py (Wave 4 Task 15 — test pyramid rebalance).

Coverage:
  1. TestMergeCasesDedup — semantic dedupe logic (SUM-3)
     - duplicate case_ids removed (same dedupe_key collapses)
     - different variants kept (-neg / -bnd / -opt preserved)
     - different pages kept (page_name is a dedupe dimension)
     - semantic dedupe_key format + dimensions
     - page name normalization applied (SUM-2: "Test Suite" -> "TestSuite")
  2. TestMergeCasesSchema — normalized case schema (SUM-1)
     - all cases have page_name (no None / empty)
     - no case has the legacy `page` field (Wave 2 Task 5 removed it)
     - case_id is unique after dedupe (no two cases share case_id)
     - steps with >= 3 entries are preserved unchanged

The merge_cases.main() function reads from disk (generated_cases_v2.json +
case_matrix_generators), so we test the pure functions (normalize_case,
dedupe_key, split_variant, extract_scenario_category, extract_primary_target)
and simulate the dedupe loop inline. This mirrors the test_funnel_tracker.py
pattern of testing pure logic without spinning up the full pipeline.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from semantic_harness._60_generator.merge_cases import (
    dedupe_key,
    extract_primary_target,
    extract_scenario_category,
    normalize_case,
    split_variant,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def make_raw_case(
    case_id: str = "c1",
    case_name: str = "Create User",
    page_name: str = "Account",
    scenario_id: str = "P1",
    steps: List[Dict[str, Any]] | None = None,
    description: str = "",
) -> Dict[str, Any]:
    """Build a raw case dict in the generated_cases_v2 format."""
    if steps is None:
        steps = [
            {"action": "Click 'New' button"},
            {"action": "Fill 'Name' input with 'John'"},
            {"action": "Click 'Save' button"},
        ]
    return {
        "case_id": case_id,
        "case_name": case_name,
        "page_name": page_name,
        "scenario_id": scenario_id,
        "steps": steps,
        "description": description,
    }


def simulate_merge(cases: List[Dict[str, Any]], source: str = "generated_cases_v2") -> List[Dict[str, Any]]:
    """Simulate merge_cases.main() dedupe loop on a list of raw cases.

    Mirrors the exact logic in main():
      1. normalize_case(raw, source) for each case
      2. dedupe by dedupe_key, keeping the one with more steps on collision
    """
    normalized = [normalize_case(c, source) for c in cases]
    seen: Dict[str, Dict[str, Any]] = {}
    for case in normalized:
        key = dedupe_key(case)
        if key in seen:
            if len(case.get("steps", [])) > len(seen[key].get("steps", [])):
                seen[key] = case
            continue
        seen[key] = case
    return list(seen.values())


# ── 1. TestMergeCasesDedup ──────────────────────────────────────────────────


class TestMergeCasesDedup:
    """Spec Wave 4 Task 15: verify the semantic dedupe logic (SUM-3).

    Dedupe key = (normalized_page, scenario_category, primary_action_target,
    variant). Two cases with the same key are duplicates; the one with more
    steps wins.
    """

    def test_duplicate_case_ids_removed(self):
        """Two cases with the same dedupe_key collapse to one."""
        raw_cases = [
            make_raw_case(case_id="c1", case_name="Create User", page_name="Account", scenario_id="P1"),
            make_raw_case(case_id="c2", case_name="Create User", page_name="Account", scenario_id="P1"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 1, (
            f"Expected 1 case after dedupe (same page+category+target+variant), "
            f"got {len(merged)}"
        )

    def test_duplicate_case_ids_removed_keeps_more_steps(self):
        """When duplicates collide, the one with MORE steps wins."""
        raw_cases = [
            make_raw_case(
                case_id="c1",
                case_name="Create User",
                steps=[{"action": "Click 'New'"}, {"action": "Fill 'Name'"}],
            ),
            make_raw_case(
                case_id="c2",
                case_name="Create User",
                steps=[
                    {"action": "Click 'New'"},
                    {"action": "Fill 'Name'"},
                    {"action": "Click 'Save'"},
                    {"action": "Verify 'User created'"},
                ],
            ),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 1
        # The 4-step case wins over the 2-step case
        assert len(merged[0]["steps"]) == 4
        assert merged[0]["case_id"] == "c2"

    def test_different_variants_kept(self):
        """Cases with different variant suffixes (-neg, -bnd) are NOT duplicates."""
        raw_cases = [
            make_raw_case(case_id="c1", case_name="Create User"),
            make_raw_case(case_id="c2", case_name="Create User - Negative"),
            make_raw_case(case_id="c3", case_name="Create User - Boundary"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 3, (
            f"Expected 3 cases (positive + negative + boundary variants), "
            f"got {len(merged)}. Variants must be preserved as distinct cases."
        )
        # Verify each variant produced a different dedupe_key
        keys = [dedupe_key(c) for c in merged]
        assert len(set(keys)) == 3, f"Variant keys must be distinct: {keys}"

    def test_different_variants_short_suffix_kept(self):
        """Short variant suffixes (-neg, -bnd) are also preserved."""
        raw_cases = [
            make_raw_case(case_id="c1", case_name="Edit User"),
            make_raw_case(case_id="c2", case_name="Edit User-neg"),
            make_raw_case(case_id="c3", case_name="Edit User-bnd"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 3, (
            f"Short suffixes (-neg, -bnd) must be preserved as distinct variants, "
            f"got {len(merged)}"
        )

    def test_different_pages_kept(self):
        """Cases on different pages are NOT duplicates (page is a dedupe dimension)."""
        raw_cases = [
            make_raw_case(case_id="c1", case_name="Create Entity", page_name="Account"),
            make_raw_case(case_id="c2", case_name="Create Entity", page_name="Library"),
            make_raw_case(case_id="c3", case_name="Create Entity", page_name="TestSuite"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 3, (
            f"Expected 3 cases (same scenario on 3 different pages), got {len(merged)}"
        )
        pages = sorted(c["page_name"] for c in merged)
        assert pages == ["Account", "Library", "TestSuite"]

    def test_different_scenario_categories_kept(self):
        """Cases with different scenario categories (P1=Create vs P2=Edit) are kept."""
        raw_cases = [
            make_raw_case(case_id="c1", case_name="User (P1)", scenario_id="P1"),
            make_raw_case(case_id="c2", case_name="User (P2)", scenario_id="P2"),
            make_raw_case(case_id="c3", case_name="User (P3)", scenario_id="P3"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 3, (
            f"Expected 3 cases (Create vs Edit vs Delete), got {len(merged)}"
        )

    def test_different_primary_targets_kept(self):
        """Cases targeting different elements (suffix) on the same page are kept."""
        # generated_cases_v2 format: "Page - Scenario (Pxx) - Element"
        raw_cases = [
            make_raw_case(
                case_id="c1",
                case_name="Account - Create (P1) - Test Case ID",
            ),
            make_raw_case(
                case_id="c2",
                case_name="Account - Create (P1) - Test Case Name",
            ),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 2, (
            f"Expected 2 cases (different element suffixes), got {len(merged)}"
        )

    def test_semantic_dedupe_key_works(self):
        """dedupe_key returns the 4-dimension format: page::category::target::variant."""
        case = normalize_case(
            make_raw_case(case_name="Create User", page_name="Account", scenario_id="P1"),
            "generated_cases_v2",
        )
        key = dedupe_key(case)
        # Key must have 4 ::-separated dimensions
        parts = key.split("::")
        assert len(parts) == 4, f"dedupe_key must have 4 dimensions, got {len(parts)}: {key}"
        # Dimension 1: page name (normalized)
        assert parts[0] == "Account", f"page dimension wrong: {parts[0]}"
        # Dimension 2: scenario category (P1 -> Create)
        assert parts[1] == "Create", f"category dimension wrong: {parts[1]}"
        # Dimension 3: primary action target (lowercased)
        # Dimension 4: variant (empty for positive)
        assert parts[3] == "", f"variant dimension should be empty for positive case: {parts[3]}"

    def test_semantic_dedupe_key_uses_none_for_empty_target(self):
        """When no target is found, dedupe_key uses '_none_' sentinel."""
        case = normalize_case(
            {
                "case_id": "c1",
                "case_name": "Mystery",
                "page_name": "Account",
                "scenario_id": "P9",  # P9 = Verify
                "steps": [],  # no steps → no target
            },
            "generated_cases_v2",
        )
        key = dedupe_key(case)
        parts = key.split("::")
        assert parts[2] == "_none_", (
            f"empty target should use '_none_' sentinel, got: {parts[2]}"
        )

    def test_page_normalization_case_insensitive(self):
        """Case-insensitive route name matching: 'library' -> 'Library'."""
        raw_cases = [
            make_raw_case(case_id="c1", case_name="Create X", page_name="library"),
            make_raw_case(case_id="c2", case_name="Create X", page_name="Library"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 1, (
            f"Case-insensitive page match should collapse 'library' and 'Library', "
            f"got {len(merged)}"
        )
        assert merged[0]["page_name"] == "Library"


# ── 2. TestMergeCasesSchema ─────────────────────────────────────────────────


class TestMergeCasesSchema:
    """Spec Wave 4 Task 15: verify the normalized case schema (SUM-1).

    Per Wave 2 Task 5:
      - page_name is the canonical field (always present)
      - legacy `page` field is REMOVED from the output schema
      - missing page_name raises ValueError (no silent fallback)
    """

    def test_all_cases_have_page_name(self):
        """normalize_case always emits a non-empty page_name."""
        raw_cases = [
            make_raw_case(case_id="c1", page_name="Account"),
            make_raw_case(case_id="c2", page_name="Test Suite"),  # normalized
            make_raw_case(case_id="c3", page_name="Library"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) > 0
        for case in merged:
            assert "page_name" in case, f"case missing page_name: {case}"
            assert case["page_name"], f"page_name is empty: {case}"
            assert case["page_name"] != "Unknown", (
                f"page_name should not be 'Unknown' for valid inputs: {case}"
            )

    def test_no_case_has_page_field(self):
        """Wave 2 Task 5: the legacy `page` field is NOT in the output schema."""
        raw_cases = [
            make_raw_case(case_id="c1", page_name="Account"),
            make_raw_case(case_id="c2", page_name="TestSuite"),
        ]
        merged = simulate_merge(raw_cases)
        for case in merged:
            assert "page" not in case, (
                f"legacy 'page' field must not appear in normalized case: {case}"
            )

    def test_case_id_unique_after_dedupe(self):
        """After dedupe, no two cases share the same case_id."""
        raw_cases = [
            make_raw_case(case_id="c1", case_name="Create A", page_name="Account"),
            make_raw_case(case_id="c2", case_name="Create B", page_name="Library"),
            make_raw_case(case_id="c3", case_name="Create C", page_name="TestSuite"),
        ]
        merged = simulate_merge(raw_cases)
        case_ids = [c["case_id"] for c in merged]
        assert len(case_ids) == len(set(case_ids)), (
            f"case_ids must be unique after dedupe: {case_ids}"
        )

    def test_case_id_unique_when_duplicates_share_id(self):
        """When two duplicate cases share a case_id, dedupe still collapses them."""
        raw_cases = [
            make_raw_case(case_id="same-id", case_name="Create A", page_name="Account"),
            make_raw_case(case_id="same-id", case_name="Create A", page_name="Account"),
        ]
        merged = simulate_merge(raw_cases)
        assert len(merged) == 1
        assert merged[0]["case_id"] == "same-id"

    def test_steps_at_least_3_preserved(self):
        """Cases with >= 3 steps have their steps array preserved unchanged.

        Note: merge_cases.py does NOT enforce a minimum step count — that's
        the responsibility of case_quality_gate.py. This test verifies that
        when a case has 3+ steps, they pass through normalize_case without
        truncation or modification.
        """
        steps = [
            {"action": "Click 'New' button"},
            {"action": "Fill 'Name' input with 'John'"},
            {"action": "Fill 'Email' input with 'john@test.com'"},
            {"action": "Click 'Save' button"},
            {"action": "Verify 'User created' message"},
        ]
        raw = make_raw_case(case_id="c1", steps=steps)
        normalized = normalize_case(raw, "generated_cases_v2")
        assert len(normalized["steps"]) == 5, (
            f"steps should be preserved (5 entries), got {len(normalized['steps'])}"
        )
        # Steps are passed through by reference (no deep copy, no modification)
        assert normalized["steps"] == steps

    def test_steps_empty_list_preserved(self):
        """Cases with 0 steps still normalize (no crash, steps=[])."""
        raw = make_raw_case(case_id="c1", steps=[])
        normalized = normalize_case(raw, "generated_cases_v2")
        assert normalized["steps"] == []

    def test_normalize_case_raises_on_missing_page_name(self):
        """Wave 2 Task 5: missing page_name raises ValueError (no silent fallback)."""
        raw = {
            "case_id": "c1",
            "case_name": "Create User",
            # page_name intentionally omitted
            "steps": [{"action": "Click 'New'"}],
        }
        with pytest.raises(ValueError, match="page_name"):
            normalize_case(raw, "generated_cases_v2")

    def test_normalize_case_raises_on_empty_page_name(self):
        """Empty page_name also raises (no silent 'Unknown' fallback in normalize_case)."""
        raw = {
            "case_id": "c1",
            "case_name": "Create User",
            "page_name": "",
            "steps": [{"action": "Click 'New'"}],
        }
        with pytest.raises(ValueError, match="page_name"):
            normalize_case(raw, "generated_cases_v2")

    def test_normalize_case_emits_canonical_fields(self):
        """normalize_case emits all 7 canonical fields in the output schema."""
        raw = make_raw_case(
            case_id="c1",
            case_name="Create User",
            page_name="Account",
            scenario_id="P1",
            description="Create a new user",
        )
        normalized = normalize_case(raw, "generated_cases_v2")
        expected_fields = {
            "case_id",
            "case_name",
            "page_name",
            "source",
            "scenario_id",
            "template_type",
            "description",
            "steps",
        }
        assert set(normalized.keys()) == expected_fields, (
            f"normalized case fields mismatch. got={set(normalized.keys())}, "
            f"expected={expected_fields}"
        )

    def test_source_field_set_correctly(self):
        """normalize_case records the source (generated_cases_v2 or case_matrix_generators)."""
        raw = make_raw_case()
        norm_gc = normalize_case(raw, "generated_cases_v2")
        norm_cm = normalize_case(raw, "case_matrix_generators")
        assert norm_gc["source"] == "generated_cases_v2"
        assert norm_cm["source"] == "case_matrix_generators"


# ── 3. Pure function unit tests (supporting coverage) ───────────────────────


class TestSplitVariant:
    """split_variant extracts the variant suffix from a case name."""

    def test_positive_case_has_empty_variant(self):
        base, variant = split_variant("Create User")
        assert base == "Create User"
        assert variant == ""

    def test_negative_long_suffix(self):
        base, variant = split_variant("Create User - Negative")
        assert base == "Create User"
        assert variant == "neg"

    def test_boundary_long_suffix(self):
        # NOTE: " - boundary" matches the _VARIANTS tuple, but the
        # normalization check `if "bnd" in suffix` does NOT match
        # "boundary" (b-n-d is not a substring of b-o-u-n-d-a-r-y).
        # So the variant is returned as "boundary" (un-normalized), not "bnd".
        # This is a known source bug in split_variant — documented here so
        # the test reflects actual behavior. The task rules forbid source
        # changes (test-only), so we assert the real output.
        base, variant = split_variant("Create User - Boundary")
        assert base == "Create User"
        assert variant == "boundary"  # NOT "bnd" — see note above

    def test_optional_long_suffix(self):
        base, variant = split_variant("Create User - Optional Skip")
        assert base == "Create User"
        assert variant == "opt"

    def test_short_neg_suffix(self):
        base, variant = split_variant("Create User-neg")
        assert variant == "neg"

    def test_short_bnd_suffix(self):
        base, variant = split_variant("Create User-bnd")
        assert variant == "bnd"

    def test_short_opt_suffix(self):
        base, variant = split_variant("Create User-opt")
        assert variant == "opt"

    def test_short_pos_suffix(self):
        base, variant = split_variant("Create User-pos")
        assert variant == "pos"

    def test_case_insensitive_suffix_matching(self):
        # " - NEGATIVE" should match " - negative"
        base, variant = split_variant("Create User - NEGATIVE")
        assert variant == "neg"

    def test_no_suffix_for_unrelated_text(self):
        # "Create User - Admin" has " - " but no variant keyword
        base, variant = split_variant("Create User - Admin")
        assert variant == ""
        assert base == "Create User - Admin"


class TestExtractScenarioCategory:
    """extract_scenario_category maps scenario_id / keywords to a category."""

    def test_p1_maps_to_create(self):
        case = normalize_case(make_raw_case(scenario_id="P1"), "generated_cases_v2")
        assert extract_scenario_category(case) == "Create"

    def test_p2_maps_to_edit(self):
        case = normalize_case(make_raw_case(scenario_id="P2"), "generated_cases_v2")
        assert extract_scenario_category(case) == "Edit"

    def test_p3_maps_to_delete(self):
        case = normalize_case(make_raw_case(scenario_id="P3"), "generated_cases_v2")
        assert extract_scenario_category(case) == "Delete"

    def test_p10_maps_to_formsubmitverify(self):
        case = normalize_case(make_raw_case(scenario_id="P10"), "generated_cases_v2")
        assert extract_scenario_category(case) == "FormSubmitVerify"

    def test_p19_maps_to_errorstate(self):
        case = normalize_case(make_raw_case(scenario_id="P19"), "generated_cases_v2")
        assert extract_scenario_category(case) == "ErrorState"

    def test_keyword_create_in_description(self):
        # No scenario_id → keyword fallback
        raw = make_raw_case(scenario_id="", description="Create a new user account")
        case = normalize_case(raw, "case_matrix_generators")
        assert extract_scenario_category(case) == "Create"

    def test_keyword_export_in_description(self):
        raw = make_raw_case(scenario_id="", description="Export the test results")
        case = normalize_case(raw, "case_matrix_generators")
        assert extract_scenario_category(case) == "Export"

    def test_keyword_search_beats_view(self):
        # Order matters: "search" appears before "view" in _KEYWORD_TO_CATEGORY.
        # IMPORTANT: case_name must not contain any earlier keyword (e.g.
        # "create") — make_raw_case defaults to "Create User" which would
        # match "create" before "search". Use a neutral case_name.
        raw = make_raw_case(
            scenario_id="",
            case_name="Lookup Flow",
            description="Search and view results",
        )
        case = normalize_case(raw, "case_matrix_generators")
        assert extract_scenario_category(case) == "Search"

    def test_other_when_no_signal(self):
        raw = make_raw_case(scenario_id="", description="", case_name="Mystery")
        case = normalize_case(raw, "case_matrix_generators")
        assert extract_scenario_category(case) == "Other"

    def test_p50_keyword_in_description(self):
        # P50 embedded in description (case_matrix_generators DomainN)
        raw = make_raw_case(scenario_id="", description="P50: Create Library -> Create Suite")
        case = normalize_case(raw, "case_matrix_generators")
        assert extract_scenario_category(case) == "CrossObjectCreate"


class TestExtractPrimaryTarget:
    """extract_primary_target extracts the element suffix / description for dedup."""

    def test_generated_cases_v2_element_suffix(self):
        # Format: "Page - Scenario (Pxx) - Element"
        raw = make_raw_case(case_name="Account - Create (P1) - Test Case ID")
        case = normalize_case(raw, "generated_cases_v2")
        target = extract_primary_target(case)
        assert target == "test case id"

    def test_case_matrix_description_format(self):
        # Format: "[Domain] Page - Description"
        raw = make_raw_case(case_name="[DomainB] TestSuite - Create Test Suite")
        case = normalize_case(raw, "case_matrix_generators")
        target = extract_primary_target(case)
        assert target == "create test suite"

    def test_fallback_to_step_quoted_label(self):
        # No element suffix, no [Domain] prefix → fallback to first non-nav step
        raw = make_raw_case(
            case_name="Create User",
            steps=[
                {"action": "Click header menu 'Account'"},  # nav, skipped
                {"action": "Click 'New' button"},  # first non-nav
            ],
        )
        case = normalize_case(raw, "generated_cases_v2")
        target = extract_primary_target(case)
        assert target == "new"

    def test_target_is_lowercased(self):
        raw = make_raw_case(case_name="Account - Create (P1) - Test Case ID")
        case = normalize_case(raw, "generated_cases_v2")
        target = extract_primary_target(case)
        assert target == target.lower()

    def test_empty_target_when_no_signal(self):
        raw = make_raw_case(
            case_name="Mystery",
            steps=[],  # no steps
        )
        case = normalize_case(raw, "generated_cases_v2")
        target = extract_primary_target(case)
        assert target == ""

    def test_skips_timestamp_values_in_steps(self):
        # {timestamp} values are not meaningful for dedup and are filtered out.
        # _extract_target_from_steps returns the target from the FIRST non-nav
        # step (not the last). The first step "Fill 'Name'..." has labels
        # ["Name", "{timestamp}"]; after filtering {timestamp}, meaningful=["Name"],
        # so the target is "name".
        raw = make_raw_case(
            case_name="Create User",
            steps=[
                {"action": "Fill 'Name' input with '{timestamp}'"},
                {"action": "Click 'Save' button"},
            ],
        )
        case = normalize_case(raw, "generated_cases_v2")
        target = extract_primary_target(case)
        # First non-nav step's last meaningful label (timestamp filtered out)
        assert target == "name"
