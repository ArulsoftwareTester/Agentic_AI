"""Unit tests for ontology_loader.py — Phase 0 SubTask 0.2.

Covers (per spec §0 "Degradation when ontology absent"):
  - File absent → return None (triggers degradation)
  - File present + valid → return Ontology
  - Schema validation failure → log ERROR, return None (don't crash pipeline)
  - Empty file → return None
  - Non-dict YAML → return None
  - Missing project field → filled from filename
  - save_ontology round-trip (write → load → equal)
  - ontology_yaml_path resolution
"""
from __future__ import annotations

from pathlib import Path

import pytest

from semantic_harness._05_ontology.ontology_loader import (
    load_ontology,
    ontology_yaml_path,
    save_ontology,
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
def valid_ontology():
    """A complete, valid Ontology for round-trip tests."""
    return Ontology(
        project="testing_coworker",
        entity_hierarchy=EntityHierarchy(
            page_dependencies=[
                PageDependency(page="CaseList", depends_on=["SuiteList"]),
                PageDependency(page="SuiteDetail", depends_on=["SuiteList"]),
            ],
            entities=[
                EntityDef(name="TestCase", parent="TestSuite",
                          id_field="CaseId", label_field="CaseName"),
                EntityDef(name="TestSuite", parent=None,
                          id_field="SuiteId", label_field="SuiteName"),
            ],
        ),
        test_data_naming=TestDataNaming(
            prefix="AutoTest", unique_strategy="timestamp",
            format="{prefix}-{timestamp}",
        ),
        core_flows=[
            CoreFlow(name="Create Case", pages=["CaseList", "CaseEdit"],
                     priority="P1"),
            CoreFlow(name="View Suite", pages=["SuiteList", "SuiteDetail"],
                     priority="P2"),
        ],
    )


@pytest.fixture
def valid_yaml_content():
    """Valid YAML content matching the Ontology schema."""
    return """
project: testing_coworker
entity_hierarchy:
  page_dependencies:
    - page: CaseList
      depends_on:
        - SuiteList
  entities:
    - name: TestCase
      parent: TestSuite
      id_field: CaseId
      label_field: CaseName
test_data_naming:
  prefix: AutoTest
  unique_strategy: timestamp
  format: '{prefix}-{timestamp}'
core_flows:
  - name: Create Case
    pages:
      - CaseList
      - CaseEdit
    priority: P1
"""


# ── load_ontology tests ────────────────────────────────────────────────────

class TestLoadOntologyFileAbsent:
    """File absent → return None (degraded mode)."""

    def test_returns_none_when_file_absent(self, tmp_path):
        result = load_ontology("nonexistent_project", config_dir=str(tmp_path))
        assert result is None

    def test_returns_none_when_config_dir_absent(self, tmp_path):
        # Point to a directory that doesn't exist at all
        result = load_ontology(
            "any_project", config_dir=str(tmp_path / "no_such_dir")
        )
        assert result is None


class TestLoadOntologyValid:
    """File present + valid → return Ontology."""

    def test_loads_valid_ontology(self, tmp_path, valid_yaml_content):
        yaml_path = tmp_path / "testing_coworker.ontology.yaml"
        yaml_path.write_text(valid_yaml_content, encoding="utf-8")

        result = load_ontology("testing_coworker", config_dir=str(tmp_path))

        assert result is not None
        assert result.project == "testing_coworker"
        assert len(result.entity_hierarchy.page_dependencies) == 1
        assert result.entity_hierarchy.page_dependencies[0].page == "CaseList"
        assert result.entity_hierarchy.page_dependencies[0].depends_on == ["SuiteList"]
        assert len(result.entity_hierarchy.entities) == 1
        assert result.entity_hierarchy.entities[0].name == "TestCase"
        assert result.test_data_naming.prefix == "AutoTest"
        assert result.test_data_naming.unique_strategy == "timestamp"
        assert len(result.core_flows) == 1
        assert result.core_flows[0].priority == "P1"

    def test_fills_project_name_from_filename_when_missing(self, tmp_path):
        # YAML without "project" field — should default to project_name arg
        yaml_content = """
entity_hierarchy:
  entities:
    - name: Foo
test_data_naming:
  prefix: Test
"""
        yaml_path = tmp_path / "my_project.ontology.yaml"
        yaml_path.write_text(yaml_content, encoding="utf-8")

        result = load_ontology("my_project", config_dir=str(tmp_path))

        assert result is not None
        assert result.project == "my_project"

    def test_defaults_applied_for_missing_sections(self, tmp_path):
        # Minimal YAML — only project name, everything else defaults
        yaml_content = "project: minimal_project\n"
        yaml_path = tmp_path / "minimal_project.ontology.yaml"
        yaml_path.write_text(yaml_content, encoding="utf-8")

        result = load_ontology("minimal_project", config_dir=str(tmp_path))

        assert result is not None
        assert result.entity_hierarchy.page_dependencies == []
        assert result.entity_hierarchy.entities == []
        assert result.test_data_naming.prefix == "AutoTest"
        assert result.test_data_naming.unique_strategy == "timestamp"
        assert result.core_flows == []


class TestLoadOntologySchemaFailure:
    """Schema validation failure → log ERROR, return None."""

    def test_returns_none_on_invalid_unique_strategy(self, tmp_path):
        # unique_strategy must be timestamp/random/sequential
        yaml_content = """
project: bad_project
test_data_naming:
  unique_strategy: invalid_strategy
"""
        yaml_path = tmp_path / "bad_project.ontology.yaml"
        yaml_path.write_text(yaml_content, encoding="utf-8")

        result = load_ontology("bad_project", config_dir=str(tmp_path))

        assert result is None  # degraded mode, doesn't crash

    def test_returns_none_on_invalid_priority(self, tmp_path):
        # priority must be P1-P5
        yaml_content = """
project: bad_project
core_flows:
  - name: Bad Flow
    priority: P99
"""
        yaml_path = tmp_path / "bad_project.ontology.yaml"
        yaml_path.write_text(yaml_content, encoding="utf-8")

        result = load_ontology("bad_project", config_dir=str(tmp_path))

        assert result is None

    def test_returns_none_on_wrong_type(self, tmp_path):
        # entities should be a list, not a string
        yaml_content = """
project: bad_project
entity_hierarchy:
  entities: "not a list"
"""
        yaml_path = tmp_path / "bad_project.ontology.yaml"
        yaml_path.write_text(yaml_content, encoding="utf-8")

        result = load_ontology("bad_project", config_dir=str(tmp_path))

        assert result is None


class TestLoadOntologyMalformedYaml:
    """Malformed YAML / empty / non-dict → return None."""

    def test_returns_none_on_empty_file(self, tmp_path):
        yaml_path = tmp_path / "empty_project.ontology.yaml"
        yaml_path.write_text("", encoding="utf-8")

        result = load_ontology("empty_project", config_dir=str(tmp_path))

        assert result is None

    def test_returns_none_on_yaml_parse_error(self, tmp_path):
        # Invalid YAML: unclosed bracket
        yaml_content = "project: broken\n  entities: [unclosed\n"
        yaml_path = tmp_path / "broken_project.ontology.yaml"
        yaml_path.write_text(yaml_content, encoding="utf-8")

        result = load_ontology("broken_project", config_dir=str(tmp_path))

        assert result is None

    def test_returns_none_on_non_dict_top_level(self, tmp_path):
        # Top-level YAML is a list, not a mapping
        yaml_content = "- item1\n- item2\n"
        yaml_path = tmp_path / "list_project.ontology.yaml"
        yaml_path.write_text(yaml_content, encoding="utf-8")

        result = load_ontology("list_project", config_dir=str(tmp_path))

        assert result is None


# ── save_ontology tests ────────────────────────────────────────────────────

class TestSaveOntology:
    """save_ontology round-trip: write → load → equal."""

    def test_save_then_load_round_trip(self, tmp_path, valid_ontology):
        written_path = save_ontology(valid_ontology, config_dir=str(tmp_path))

        assert written_path.exists()
        assert written_path.name == "testing_coworker.ontology.yaml"

        loaded = load_ontology("testing_coworker", config_dir=str(tmp_path))

        assert loaded is not None
        assert loaded.project == valid_ontology.project
        assert (
            loaded.entity_hierarchy.page_dependencies
            == valid_ontology.entity_hierarchy.page_dependencies
        )
        assert loaded.test_data_naming.prefix == valid_ontology.test_data_naming.prefix
        assert loaded.core_flows == valid_ontology.core_flows

    def test_save_creates_parent_dir(self, tmp_path, valid_ontology):
        # config_dir doesn't exist yet — save_ontology should create it
        nested_dir = tmp_path / "nested" / "config"
        written_path = save_ontology(valid_ontology, config_dir=str(nested_dir))

        assert written_path.exists()
        assert nested_dir.exists()


# ── ontology_yaml_path tests ───────────────────────────────────────────────

class TestOntologyYamlPath:
    """ontology_yaml_path returns the expected file path."""

    def test_path_with_explicit_config_dir(self, tmp_path):
        path = ontology_yaml_path("my_project", config_dir=str(tmp_path))
        assert path == tmp_path / "my_project.ontology.yaml"

    def test_path_uses_filename_convention(self, tmp_path):
        path = ontology_yaml_path("testing_coworker", config_dir=str(tmp_path))
        assert path.name == "testing_coworker.ontology.yaml"
        assert path.parent == tmp_path


# ── Multi-Project Ontology Loading Tests (P-Fix-MultiProjectOntology) ────

class TestMultiProjectOntologyLoading:
    """Verify that all authored project ontology.yaml files load successfully
    against the Pydantic schema.

    This is the multi-project reuse contract: each project's ontology.yaml
    must be schema-valid and produce a non-empty Ontology with triples.
    If this test fails, the project's ontology.yaml has a schema mismatch
    (wrong field name, invalid enum value, wrong type, etc.) that would
    silently drop the project into degraded mode at runtime.

    Tests use the REAL config/scan_profiles directory (auto-detected by
    ontology_loader._default_config_dir) to catch authoring errors that
    synthetic fixtures would miss.
    """

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_loads_successfully(self, project_name):
        """Each project's ontology.yaml must load without returning None."""
        ontology = load_ontology(project_name)
        assert ontology is not None, (
            f"{project_name}.ontology.yaml failed to load — check schema validation"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_has_correct_project_name(self, project_name):
        """Loaded ontology.project must match the requested project name."""
        ontology = load_ontology(project_name)
        assert ontology is not None
        assert ontology.project == project_name

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_has_entities(self, project_name):
        """Each project must define at least one business entity."""
        ontology = load_ontology(project_name)
        assert ontology is not None
        assert len(ontology.entity_hierarchy.entities) > 0, (
            f"{project_name} ontology has no entities — multi-project reuse "
            f"requires entity definitions for FastPath + case generation"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_has_page_dependencies(self, project_name):
        """Each project must define page dependencies for navigation routing."""
        ontology = load_ontology(project_name)
        assert ontology is not None
        assert len(ontology.entity_hierarchy.page_dependencies) > 0, (
            f"{project_name} ontology has no page_dependencies — navigation "
            f"routing and case ordering require dependency graph"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_has_core_flows_with_priorities(self, project_name):
        """Each project must define core flows with P1-P5 priorities."""
        ontology = load_ontology(project_name)
        assert ontology is not None
        assert len(ontology.core_flows) > 0, (
            f"{project_name} ontology has no core_flows — Pareto ranking "
            f"requires flow priorities"
        )
        priorities = {flow.priority for flow in ontology.core_flows}
        assert priorities.issubset({"P1", "P2", "P3", "P4", "P5"}), (
            f"{project_name} has invalid priority values: {priorities}"
        )
        # Each project should have at least one P1 flow (most critical)
        assert "P1" in priorities, (
            f"{project_name} has no P1 flow — authentication/core CRUD "
            f"should be highest priority"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_to_triples_produces_non_empty_list(self, project_name):
        """Each project's ontology must produce triples via to_triples().

        This is the unified relationship API consumed by downstream stages
        (case_generator, gap_aggregator, cluster_fix_dispatcher).
        """
        ontology = load_ontology(project_name)
        assert ontology is not None
        triples = ontology.to_triples()
        assert len(triples) > 0, (
            f"{project_name} ontology produced 0 triples — downstream stages "
            f"have no relationship data to consume"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_triples_have_valid_predicates(self, project_name):
        """All triples must use predicates from the RelationType taxonomy."""
        from semantic_harness._05_ontology.ontology_schema import RelationType
        ontology = load_ontology(project_name)
        assert ontology is not None
        valid_predicates = {rt.value for rt in RelationType}
        triples = ontology.to_triples()
        for t in triples:
            assert t.predicate.value in valid_predicates, (
                f"{project_name} triple ({t.subject}, {t.predicate}, {t.object}) "
                f"has invalid predicate '{t.predicate}' — must be one of {valid_predicates}"
            )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_has_navigation_triples(self, project_name):
        """Each project should have at least one NAVIGATES_TO triple for routing."""
        from semantic_harness._05_ontology.ontology_schema import RelationType
        ontology = load_ontology(project_name)
        assert ontology is not None
        nav_triples = [t for t in ontology.to_triples() if t.predicate == RelationType.NAVIGATES_TO]
        assert len(nav_triples) > 0, (
            f"{project_name} ontology has no NAVIGATES_TO triples — "
            f"page-to-page navigation routing requires these"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_has_dependency_triples(self, project_name):
        """Each project should have at least one DEPENDS_ON triple for case ordering."""
        from semantic_harness._05_ontology.ontology_schema import RelationType
        ontology = load_ontology(project_name)
        assert ontology is not None
        dep_triples = [t for t in ontology.to_triples() if t.predicate == RelationType.DEPENDS_ON]
        assert len(dep_triples) > 0, (
            f"{project_name} ontology has no DEPENDS_ON triples — "
            f"case ordering requires page dependency graph"
        )

    @pytest.mark.parametrize("project_name", [
        "testing_coworker",
        "oneforma",
        "flow",
        "ups",
        "centrifuge_pricing",
        "intune",
    ])
    def test_project_ontology_test_data_naming_is_configured(self, project_name):
        """Each project must configure test data naming for unique value generation."""
        ontology = load_ontology(project_name)
        assert ontology is not None
        assert ontology.test_data_naming.prefix, (
            f"{project_name} ontology has empty test_data_naming.prefix"
        )
        assert ontology.test_data_naming.unique_strategy in ("timestamp", "random", "sequential")
        assert "{prefix}" in ontology.test_data_naming.format, (
            f"{project_name} test_data_naming.format must contain '{{prefix}}' placeholder"
        )

    def test_oneforma_ontology_has_5_modules_coverage(self):
        """OneForma ontology must cover all 5 business modules."""
        ontology = load_ontology("oneforma")
        assert ontology is not None
        # Collect all pages mentioned in core_flows
        all_pages = set()
        for flow in ontology.core_flows:
            all_pages.update(flow.pages)
        # Check that key pages from each of the 5 modules are present
        # PROJECT, RECRUITMENT, PAYMENTS, ADMINISTRATION, TASKS
        required_module_pages = {
            "Dashboard",       # PROJECT
            "Jobs",            # RECRUITMENT
            "Payments",        # PAYMENTS
            "Users",           # ADMINISTRATION
            "Tasks",           # TASKS
        }
        missing = required_module_pages - all_pages
        assert not missing, (
            f"oneforma ontology missing pages for modules: {missing}"
        )

    def test_flow_ontology_covers_translation_lifecycle(self):
        """Flow ontology must cover the translation task lifecycle."""
        ontology = load_ontology("flow")
        assert ontology is not None
        all_pages = set()
        for flow in ontology.core_flows:
            all_pages.update(flow.pages)
        # Translation lifecycle: list → create wizard → detail → grading
        required_lifecycle_pages = {
            "TranslationTaskList",
            "CreateTranslationTaskWizard",
            "TranslationTaskDetail",
        }
        missing = required_lifecycle_pages - all_pages
        assert not missing, (
            f"flow ontology missing translation lifecycle pages: {missing}"
        )
