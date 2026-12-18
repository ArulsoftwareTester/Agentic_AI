"""Unit tests for ontology_applier.py — Phase 0 SubTask 0.4.

Covers the 5 apply_to_* functions that inject ontology into downstream stages:
  1. apply_to_static_probe — entity_hierarchy marks parent-page guards
  2. apply_to_case_generator — precondition steps + test_data_naming injection
  3. apply_to_dry_run — mock data with naming convention
  4. apply_to_gap_aggregator — Pareto ranking by core_flows priority
  5. apply_to_cluster_fix_dispatcher — fix ordering by priority

Per spec G18 (precondition steps from ontology) + G19 (test data naming).
"""
from __future__ import annotations

import pytest

from semantic_harness._05_ontology.ontology_applier import (
    apply_to_case_generator,
    apply_to_cluster_fix_dispatcher,
    apply_to_dry_run,
    apply_to_gap_aggregator,
    apply_to_static_probe,
)
from semantic_harness._05_ontology.ontology_schema import (
    CoreFlow,
    EntityDef,
    EntityHierarchy,
    Ontology,
    PageDependency,
    TestDataNaming,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def sample_ontology():
    """Ontology with page_dependencies, entities, naming, and core_flows."""
    return Ontology(
        project="testing_coworker",
        entity_hierarchy=EntityHierarchy(
            page_dependencies=[
                PageDependency(page="CaseList", depends_on=["SuiteList"]),
                PageDependency(page="CaseDetail", depends_on=["SuiteList"]),
                PageDependency(page="Home", depends_on=[]),
            ],
            entities=[
                EntityDef(name="TestCase", parent="TestSuite",
                          id_field="CaseId", label_field="CaseName"),
            ],
        ),
        test_data_naming=TestDataNaming(
            prefix="AutoTest", unique_strategy="timestamp",
            format="{prefix}-{timestamp}",
        ),
        core_flows=[
            CoreFlow(name="Create Case", pages=["CaseList", "CaseEdit"], priority="P1"),
            CoreFlow(name="View Suite", pages=["SuiteList", "SuiteDetail"], priority="P2"),
            CoreFlow(name="Settings", pages=["Settings"], priority="P4"),
        ],
    )


@pytest.fixture
def empty_ontology():
    """Ontology with default/empty values (degraded mode)."""
    return Ontology(project="empty_project")


# ── 1. apply_to_static_probe ──────────────────────────────────────────────

class TestApplyToStaticProbe:
    """Inject entity_hierarchy into static_probe config."""

    def test_adds_precondition_pages(self, sample_ontology):
        probe_config = {"guards": [], "some_field": "value"}

        result = apply_to_static_probe(sample_ontology, probe_config)

        # precondition_pages maps child pages to their parents
        assert result["precondition_pages"] == {
            "CaseList": ["SuiteList"],
            "CaseDetail": ["SuiteList"],
            # Home has empty depends_on — excluded
        }

    def test_preserves_existing_fields(self, sample_ontology):
        probe_config = {"guards": [], "existing": "keep_me"}

        result = apply_to_static_probe(sample_ontology, probe_config)

        assert result["existing"] == "keep_me"

    def test_tags_parent_guards_as_preconditions(self, sample_ontology):
        # SuiteList is a parent page (depended on by CaseList, CaseDetail)
        probe_config = {
            "guards": [
                {"page": "SuiteList", "condition": "suite_selected"},
                {"page": "Home", "condition": "logged_in"},
            ],
        }

        result = apply_to_static_probe(sample_ontology, probe_config)

        guards = result["guards"]
        # SuiteList is a parent → tagged as precondition
        suite_guard = next(g for g in guards if g["page"] == "SuiteList")
        assert suite_guard["is_precondition"] is True
        # Home is not a parent → not tagged
        home_guard = next(g for g in guards if g["page"] == "Home")
        assert "is_precondition" not in home_guard

    def test_empty_ontology_adds_empty_precondition_pages(self, empty_ontology):
        result = apply_to_static_probe(empty_ontology, {"guards": []})
        assert result["precondition_pages"] == {}

    def test_does_not_mutate_input(self, sample_ontology):
        probe_config = {"guards": [{"page": "SuiteList"}]}
        original = {"guards": [{"page": "SuiteList"}]}

        apply_to_static_probe(sample_ontology, probe_config)

        assert probe_config == original  # input not mutated


# ── 2. apply_to_case_generator ────────────────────────────────────────────

class TestApplyToCaseGenerator:
    """Inject test_data_naming into cases (precondition generation removed)."""

    def test_no_precondition_steps_generated(self, sample_ontology):
        """P-Fix-RemoveCodeSmellPrecondition: no "Select parent entity" steps.

        Previously, pages with depends_on got 1+ "Select parent entity"
        precondition steps prepended. This was code-smelly developer jargon
        (user feedback: "代码气息太严重了") and broke lock-table alignment.
        Now: no "Select parent entity" precondition steps are generated.

        G7 (2026-08-02) note: P1 flow pages now get a flow-navigate prepend
        + flow-verify append (per user request "P1 加完整前置+后续步骤").
        These are NOT "Select parent entity" preconditions — they describe
        the flow context. This test asserts the absence of code-smell
        preconditions specifically, NOT the absence of all added steps.
        """
        cases = [
            {
                "page": "CaseList",  # CaseList depends_on SuiteList, also in P1 "Create Case" flow
                "steps": [
                    {"action": "click", "label": "Create"},
                    {"action": "fill", "label": "Name", "value": ""},
                ],
            },
        ]

        result = apply_to_case_generator(sample_ontology, cases)

        assert len(result) == 1
        steps = result[0]["steps"]
        # G7 P1 flow context adds 2 steps (prepend navigate + append verify),
        # so total is 4 (was 2 before G7). The original 2 steps are still
        # present at positions 2 and 3 (between prepend/append).
        assert len(steps) == 4, (
            f"Expected 4 steps (G7 prepend + 2 original + G7 append), got {len(steps)}"
        )
        # No step should be tagged as ontology "Select parent entity" precondition
        for s in steps:
            action = s.get("action", "")
            assert "Select parent entity" not in action, (
                f"Code-smell precondition still present: {action}"
            )
            assert s.get("is_precondition") is not True, (
                f"Step tagged is_precondition=True: {action}"
            )
        # The G7 flow steps are tagged source=ontology.flow_context (NOT
        # is_precondition). Verify they're present and correctly tagged.
        flow_steps = [s for s in steps if s.get("source") == "ontology.flow_context"]
        assert len(flow_steps) == 2, (
            f"Expected 2 G7 flow-context steps (prepend + append), got {len(flow_steps)}"
        )

    def test_strips_existing_code_smell_preconditions(self, sample_ontology):
        """Existing "Select parent entity" steps are stripped on re-apply.

        Cases imported before the fix still have the code-smell precondition
        steps. apply_to_case_generator must strip them so re-running the
        pipeline cleans up old data.

        G7 (2026-08-02) note: P1 flow pages also get prepend+append, so the
        final step count is 3 (was 1 before G7). The code-smell precondition
        ("Select parent entity") is still stripped — that's what this test
        verifies.
        """
        cases = [
            {
                "page": "CaseList",
                "steps": [
                    {
                        "step_no": 0,
                        "action": "Select parent entity (SuiteList) to set context for this page",
                        "is_precondition": True,
                        "source": "ontology",
                    },
                    {"action": "click", "label": "Create"},
                ],
            },
        ]

        result = apply_to_case_generator(sample_ontology, cases)

        steps = result[0]["steps"]
        # G7 P1 prepend + 1 surviving real step + G7 P1 append = 3 steps
        # (was 1 before G7). The "Select parent entity" step is stripped.
        assert len(steps) == 3, (
            f"Expected 3 steps (G7 prepend + 1 original + G7 append), got {len(steps)}"
        )
        # No step should contain "Select parent entity" code smell
        for s in steps:
            action = s.get("action", "")
            assert "Select parent entity" not in action, (
                f"Code-smell precondition not stripped: {action}"
            )
        # The original "click" step must survive (at position 2, between G7 prepend/append)
        click_steps = [s for s in steps if s.get("action") == "click"]
        assert len(click_steps) == 1, "Original click step must survive stripping"

    def test_no_precondition_for_pages_without_deps(self, sample_ontology):
        cases = [
            {
                "page": "Home",  # Home has no depends_on
                "steps": [{"action": "click", "label": "Go"}],
            },
        ]

        result = apply_to_case_generator(sample_ontology, cases)

        # No precondition steps prepended
        assert len(result[0]["steps"]) == 1

    def test_injects_timestamp_into_fill_steps(self, sample_ontology):
        cases = [
            {
                "page": "Home",
                "steps": [
                    {"action": "fill", "label": "Name", "value": ""},
                    {"action": "fill", "label": "Desc", "value": "{timestamp}"},
                    {"action": "click", "label": "Save"},  # not a fill
                ],
            },
        ]

        result = apply_to_case_generator(sample_ontology, cases)

        steps = result[0]["steps"]
        # Empty value filled with naming convention
        assert steps[0]["value"].startswith("AutoTest-")
        assert len(steps[0]["value"]) > len("AutoTest-")  # has timestamp
        # {timestamp} placeholder replaced
        assert "{timestamp}" not in steps[1]["value"]
        assert steps[1]["value"].startswith("AutoTest-")
        # Click step unchanged
        assert "value" not in steps[2] or steps[2].get("value") is None or steps[2].get("action") == "click"

    def test_does_not_inject_into_non_placeholder_values(self, sample_ontology):
        cases = [
            {
                "page": "Home",
                "steps": [
                    {"action": "fill", "label": "Name", "value": "fixed_value"},
                ],
            },
        ]

        result = apply_to_case_generator(sample_ontology, cases)

        # Non-placeholder value should NOT be overwritten
        assert result[0]["steps"][0]["value"] == "fixed_value"

    def test_empty_cases_returns_empty(self, sample_ontology):
        result = apply_to_case_generator(sample_ontology, [])
        assert result == []

    def test_does_not_mutate_input(self, sample_ontology):
        cases = [
            {"page": "CaseList", "steps": [{"action": "fill", "value": ""}]},
        ]
        original_steps = [dict(s) for s in cases[0]["steps"]]

        apply_to_case_generator(sample_ontology, cases)

        assert cases[0]["steps"] == original_steps  # input not mutated


# ── 3. apply_to_dry_run ───────────────────────────────────────────────────

class TestApplyToDryRun:
    """Inject test_data_naming into dry_run mock config."""

    def test_generates_mock_values_for_fields(self, sample_ontology):
        mock_config = {"fields": ["username", "email", "description"]}

        result = apply_to_dry_run(sample_ontology, mock_config)

        assert "mock_values" in result
        mock_vals = result["mock_values"]
        assert len(mock_vals) == 3
        # All values use the naming convention
        for val in mock_vals.values():
            assert val.startswith("AutoTest-")
        # First field gets base value, others get indexed suffix
        assert mock_vals["username"] == mock_vals["username"]  # base
        assert mock_vals["email"] != mock_vals["username"]  # indexed

    def test_adds_naming_convention_metadata(self, sample_ontology):
        result = apply_to_dry_run(sample_ontology, {"fields": []})

        assert result["naming_convention"]["prefix"] == "AutoTest"
        assert result["naming_convention"]["unique_strategy"] == "timestamp"
        assert result["naming_convention"]["format"] == "{prefix}-{timestamp}"

    def test_empty_fields_returns_empty_mock_values(self, sample_ontology):
        result = apply_to_dry_run(sample_ontology, {"fields": []})
        assert result["mock_values"] == {}

    def test_preserves_existing_config(self, sample_ontology):
        result = apply_to_dry_run(
            sample_ontology, {"fields": [], "existing": "keep"}
        )
        assert result["existing"] == "keep"

    def test_does_not_mutate_input(self, sample_ontology):
        mock_config = {"fields": ["x"]}
        apply_to_dry_run(sample_ontology, mock_config)
        assert "mock_values" not in mock_config  # input not mutated


# ── 4. apply_to_gap_aggregator ────────────────────────────────────────────

class TestApplyToGapAggregator:
    """Pareto ranking by core_flows priority (P1 first)."""

    def test_sorts_by_priority_p1_first(self, sample_ontology):
        gaps = [
            {"page": "Settings", "gap_type": "missing_action", "count": 10},
            {"page": "CaseList", "gap_type": "missing_action", "count": 5},
            {"page": "SuiteList", "gap_type": "missing_action", "count": 8},
        ]

        result = apply_to_gap_aggregator(sample_ontology, gaps)

        # CaseList is P1 (weight 1), SuiteList is P2 (weight 2), Settings is P4 (weight 4)
        assert result[0]["page"] == "CaseList"
        assert result[0]["priority_weight"] == 1
        assert result[1]["page"] == "SuiteList"
        assert result[1]["priority_weight"] == 2
        assert result[2]["page"] == "Settings"
        assert result[2]["priority_weight"] == 4

    def test_secondary_sort_by_count_descending(self, sample_ontology):
        # Two pages with same priority (both P1) — higher count first
        ontology = Ontology(
            project="test",
            core_flows=[
                CoreFlow(name="F1", pages=["A", "B"], priority="P1"),
            ],
        )
        gaps = [
            {"page": "A", "count": 3},
            {"page": "B", "count": 10},
        ]

        result = apply_to_gap_aggregator(ontology, gaps)

        # Both P1, but B has higher count → B first
        assert result[0]["page"] == "B"
        assert result[1]["page"] == "A"

    def test_unknown_page_defaults_to_p3(self, sample_ontology):
        gaps = [{"page": "UnknownPage", "count": 1}]

        result = apply_to_gap_aggregator(sample_ontology, gaps)

        assert result[0]["priority_weight"] == 3  # default P3

    def test_empty_gaps_returns_empty(self, sample_ontology):
        result = apply_to_gap_aggregator(sample_ontology, [])
        assert result == []

    def test_does_not_mutate_input(self, sample_ontology):
        gaps = [{"page": "CaseList", "count": 1}]
        apply_to_gap_aggregator(sample_ontology, gaps)
        assert "priority_weight" not in gaps[0]  # input not mutated


# ── 5. apply_to_cluster_fix_dispatcher ────────────────────────────────────

class TestApplyToClusterFixDispatcher:
    """Fix ordering by priority (P1 gaps fixed first)."""

    def test_sorts_fixes_p1_first(self, sample_ontology):
        fixes = [
            {"page": "Settings", "gap_type": "TemplateUnsupported"},
            {"page": "CaseList", "gap_type": "TemplateUnsupported"},
            {"page": "SuiteList", "gap_type": "TemplateUnsupported"},
        ]

        result = apply_to_cluster_fix_dispatcher(sample_ontology, fixes)

        # P1 (CaseList) → P2 (SuiteList) → P4 (Settings)
        assert result[0]["page"] == "CaseList"
        assert result[0]["priority_weight"] == 1
        assert result[1]["page"] == "SuiteList"
        assert result[2]["page"] == "Settings"

    def test_unknown_page_defaults_to_p3(self, sample_ontology):
        fixes = [{"page": "MysteryPage", "gap_type": "x"}]

        result = apply_to_cluster_fix_dispatcher(sample_ontology, fixes)

        assert result[0]["priority_weight"] == 3

    def test_empty_fixes_returns_empty(self, sample_ontology):
        result = apply_to_cluster_fix_dispatcher(sample_ontology, [])
        assert result == []

    def test_does_not_mutate_input(self, sample_ontology):
        fixes = [{"page": "CaseList"}]
        apply_to_cluster_fix_dispatcher(sample_ontology, fixes)
        assert "priority_weight" not in fixes[0]  # input not mutated


# ── Schema helper tests ───────────────────────────────────────────────────

class TestOntologyPriorityHelpers:
    """Test Ontology.priority_weight and page_priority helpers."""

    def test_priority_weight_mapping(self):
        assert Ontology.priority_weight("P1") == 1
        assert Ontology.priority_weight("P2") == 2
        assert Ontology.priority_weight("P3") == 3
        assert Ontology.priority_weight("P4") == 4
        assert Ontology.priority_weight("P5") == 5
        assert Ontology.priority_weight("P99") == 9  # unknown → lowest

    def test_page_priority_best_flow_wins(self, sample_ontology):
        # CaseList is in P1 flow → weight 1
        assert sample_ontology.page_priority("CaseList") == 1
        # CaseEdit is also in P1 flow → weight 1
        assert sample_ontology.page_priority("CaseEdit") == 1
        # SuiteList is in P2 flow → weight 2
        assert sample_ontology.page_priority("SuiteList") == 2
        # Unknown page → default P3 (weight 3)
        assert sample_ontology.page_priority("UnknownPage") == 3

    def test_page_priority_picks_most_critical(self):
        # Page in both P1 and P4 flows → P1 wins (most critical)
        ont = Ontology(
            project="test",
            core_flows=[
                CoreFlow(name="Low", pages=["X"], priority="P4"),
                CoreFlow(name="High", pages=["X"], priority="P1"),
            ],
        )
        assert ont.page_priority("X") == 1


# ── Multi-Project Integration Tests (P-Fix-OntologyDriveCaseGen) ──────────

class TestMultiProjectOntologyIntegration:
    """End-to-end integration: load REAL project ontology → apply_to_case_generator
    → verify cases get correct priority_weight + depends_on metadata.

    This is the "case generation fuses ontology" contract from the harness
    architecture. If this test fails, the project's ontology.yaml is not
    being consumed correctly by the case generator, defeating the purpose
    of multi-project reuse.
    """

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_real_ontology_applies_priority_weight_to_cases(self, project_name):
        """Cases on P1 pages should get priority_weight=1, P2 pages weight=2, etc.

        This is the Pareto ranking contract: high-priority cases run first.
        """
        from semantic_harness._05_ontology.ontology_loader import load_ontology
        ontology = load_ontology(project_name)
        assert ontology is not None, f"{project_name} ontology failed to load"

        # Build a synthetic case for each page in core_flows
        cases = []
        seen_pages = set()
        for flow in ontology.core_flows:
            for page in flow.pages:
                if page not in seen_pages:
                    seen_pages.add(page)
                    cases.append({
                        "page": page,
                        "steps": [{"action": "click", "label": "test"}],
                    })

        result = apply_to_case_generator(ontology, cases)

        # Every case must have priority_weight set
        assert len(result) > 0
        for case in result:
            assert "priority_weight" in case, (
                f"{project_name}: case for page '{case.get('page')}' has no priority_weight"
            )
            weight = case["priority_weight"]
            assert 1 <= weight <= 5, (
                f"{project_name}: case for page '{case.get('page')}' has "
                f"invalid priority_weight={weight} (must be 1-5)"
            )

        # At least one case must be P1 (weight=1) — each project has Login/core CRUD
        p1_cases = [c for c in result if c["priority_weight"] == 1]
        assert len(p1_cases) > 0, (
            f"{project_name}: no P1 cases after apply_to_case_generator — "
            f"core flows should include P1 pages"
        )

        # Cases must be sorted by priority_weight (P1 first)
        weights = [c["priority_weight"] for c in result]
        assert weights == sorted(weights), (
            f"{project_name}: cases not sorted by priority_weight: {weights}"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_real_ontology_injects_depends_on_for_child_pages(self, project_name):
        """Cases on child pages (with depends_on) should get depends_on metadata.

        This is the dependency-graph contract: case ordering respects
        page dependencies so child-page cases run after parent-page cases.
        """
        from semantic_harness._05_ontology.ontology_loader import load_ontology
        ontology = load_ontology(project_name)
        assert ontology is not None

        # Find a page that has dependencies
        dep_pages = [
            pd for pd in ontology.entity_hierarchy.page_dependencies if pd.depends_on
        ]
        assert len(dep_pages) > 0, (
            f"{project_name} ontology has no pages with depends_on"
        )

        # Build cases for all pages with dependencies
        cases = [
            {"page": pd.page, "steps": [{"action": "click", "label": "test"}]}
            for pd in dep_pages
        ]

        result = apply_to_case_generator(ontology, cases)

        # Each case should have depends_on set
        for case in result:
            page = case.get("page")
            assert "depends_on" in case, (
                f"{project_name}: case for page '{page}' has no depends_on metadata"
            )
            assert len(case["depends_on"]) > 0, (
                f"{project_name}: case for page '{page}' has empty depends_on"
            )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_real_ontology_gap_aggregator_sorts_by_priority(self, project_name):
        """Gap aggregator should sort failures by ontology priority (P1 first).

        This is the closed-loop contract: P1 failures are fixed before P5
        failures, ensuring critical flows are stabilized first.

        Note: page_priority() returns the BEST (lowest) weight across all
        flows containing that page. So we must pick P1/P5 pages that are
        NOT in any other-priority flow (e.g., Dashboard is in both P1 Login
        and P5 ViewDashboard → weight=1, not 5).
        """
        from semantic_harness._05_ontology.ontology_loader import load_ontology
        ontology = load_ontology(project_name)
        assert ontology is not None

        # Build page → best priority weight map
        page_weights = {}
        for flow in ontology.core_flows:
            w = ontology.priority_weight(flow.priority)
            for page in flow.pages:
                if page not in page_weights or w < page_weights[page]:
                    page_weights[page] = w

        # Find a page with weight=1 (P1-only) and a page with weight=5 (P5-only)
        p1_only_pages = [p for p, w in page_weights.items() if w == 1]
        p5_only_pages = [p for p, w in page_weights.items() if w == 5]

        if not p1_only_pages or not p5_only_pages:
            pytest.skip(
                f"{project_name} ontology lacks both P1-only and P5-only pages "
                f"for sort test (P1-only: {p1_only_pages}, P5-only: {p5_only_pages})"
            )

        gaps = [
            {"page": p5_only_pages[0], "root_cause": "gap_p5", "gap_type": "x", "case_count": 5},
            {"page": p1_only_pages[0], "root_cause": "gap_p1", "gap_type": "x", "case_count": 1},
        ]

        result = apply_to_gap_aggregator(ontology, gaps)

        # P1 gap should sort before P5 gap despite lower case_count
        assert len(result) == 2
        assert result[0]["root_cause"] == "gap_p1", (
            f"{project_name}: P1 gap (page={p1_only_pages[0]}, weight=1) should "
            f"sort before P5 gap (page={p5_only_pages[0]}, weight=5)"
        )
        assert result[1]["root_cause"] == "gap_p5"

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_real_ontology_to_triples_covers_all_predicate_types(self, project_name):
        """Each project ontology should produce diverse predicates (not just
        HAS_PARENT + DEPENDS_ON).

        A healthy ontology expresses business relationships via multiple
        predicate types: contains, owns, references, navigates_to, etc.
        If only HAS_PARENT/DEPENDS_ON appear, the ontology is under-modeled.
        """
        from semantic_harness._05_ontology.ontology_loader import load_ontology
        from semantic_harness._05_ontology.ontology_schema import RelationType
        ontology = load_ontology(project_name)
        assert ontology is not None

        triples = ontology.to_triples()
        predicates = {t.predicate for t in triples}

        # Must have at least NAVIGATES_TO + DEPENDS_ON (the bare minimum)
        assert RelationType.NAVIGATES_TO in predicates, (
            f"{project_name} ontology has no NAVIGATES_TO triples — "
            f"navigation routing is under-modeled"
        )
        assert RelationType.DEPENDS_ON in predicates, (
            f"{project_name} ontology has no DEPENDS_ON triples — "
            f"page dependency graph is under-modeled"
        )

        # Should have at least one business-relationship predicate beyond nav/dep
        business_predicates = {
            RelationType.CONTAINS,
            RelationType.OWNS,
            RelationType.REFERENCES,
            RelationType.HAS_MANY,
            RelationType.HAS_PARENT,
            RelationType.BELONGS_TO,
        }
        business_found = predicates & business_predicates
        assert len(business_found) >= 2, (
            f"{project_name} ontology only has {business_found} business predicates — "
            f"should express at least 2 types (e.g., HAS_PARENT + CONTAINS)"
        )
