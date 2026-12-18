"""Task 5 verification tests for apply_to_case_generator test_data injection.

Per spec `ontology-doc-relation-discovery-and-harness-tsc` §"Intent-Driven
Case Generation from Imported Data" + SubTask 5.5:

    "given ontology with test_data {Project: 'Testing Coworker'}, verify
     generated cases reference 'Testing Coworker' (not placeholder
     'test_project_1')"

    fill step: value = "Testing Coworker"  (from Excel row, NOT placeholder)
    NOT: fill step: value = "test_project_1"  (generic placeholder)

The Ontology schema does NOT declare a `test_data` field (adding it would
be a breaking schema change). apply_to_case_generator infers actual values
from existing ontology fields (test_data list attached via setattr,
EntityDef.data_instances, scenario_templates.required_data) and from a
per-case `test_data` dict override.

These tests verify all four inference paths work and that the spec's
"Testing Coworker" / "test_project_1" example is satisfied.
"""
from __future__ import annotations

from semantic_harness._05_ontology.ontology_applier import (
    apply_to_case_generator,
)
from semantic_harness._05_ontology.ontology_schema import (
    AssertionType,
    CoreFlow,
    EntityDef,
    EntityHierarchy,
    ExpectedOutcome,
    Ontology,
    PageDependency,
    RequiredData,
    ScenarioTemplate,
    ScenarioVariation,
    TestDataNaming,
)


def _base_ontology() -> Ontology:
    """Ontology with naming convention but no test_data sources."""
    return Ontology(
        project="testing_coworker",
        test_data_naming=TestDataNaming(
            prefix="AutoTest",
            unique_strategy="timestamp",
            format="{prefix}-{timestamp}",
        ),
    )


# ── Source 4: per-case test_data dict (cases are plain dicts) ────────────

class TestCaseLevelTestDataOverride:
    """Per-case `test_data` dict overrides fill step values (Task 5)."""

    def test_exact_label_match_uses_actual_value(self):
        """Case test_data keyed by exact field name resolves to actual value."""
        ontology = _base_ontology()
        cases = [{
            "page": "ProjectList",
            "test_data": {"project_name": "Testing Coworker"},
            "steps": [
                {"action": "fill", "label": "project_name", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        assert result[0]["steps"][0]["value"] == "Testing Coworker"

    def test_label_with_spaces_matches_underscored_field(self):
        """Step label "Project Name" matches case_test_data["project_name"]
        via the space↔underscore normalization variant."""
        ontology = _base_ontology()
        cases = [{
            "page": "ProjectList",
            "test_data": {"project_name": "Testing Coworker"},
            "steps": [
                # Step label is a UI display string with a space
                {"action": "fill", "label": "Project Name", "value": "{timestamp}"},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        assert result[0]["steps"][0]["value"] == "Testing Coworker", (
            "Step label 'Project Name' should match case_test_data key "
            "'project_name' via space↔underscore normalization"
        )

    def test_unmatched_label_falls_back_to_naming_fill_value(self):
        """When no test_data matches the step's label, fall back to the
        naming-convention fill_value (AutoTest-{timestamp}), NOT a generic
        placeholder like 'test_project_1'."""
        ontology = _base_ontology()
        cases = [{
            "page": "ProjectList",
            "test_data": {"project_name": "Testing Coworker"},
            "steps": [
                # Label "Description" doesn't match any test_data key
                {"action": "fill", "label": "Description", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        value = result[0]["steps"][0]["value"]
        assert value.startswith("AutoTest-"), (
            f"Unmatched label should fall back to naming fill_value, got {value!r}"
        )
        assert value != "test_project_1", (
            "Fallback must NOT be a generic placeholder like 'test_project_1'"
        )

    def test_non_placeholder_value_preserved(self):
        """Non-placeholder value (e.g., 'fixed_value') is NOT overwritten
        even when test_data is available."""
        ontology = _base_ontology()
        cases = [{
            "page": "ProjectList",
            "test_data": {"project_name": "Testing Coworker"},
            "steps": [
                {"action": "fill", "label": "project_name", "value": "fixed_value"},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        assert result[0]["steps"][0]["value"] == "fixed_value"


# ── Source 3: scenario_templates.required_data (literal values) ──────────

class TestScenarioTemplatesRequiredData:
    """scenario_templates.required_data literal values are injected."""

    def test_literal_required_data_value_injected(self):
        ontology = Ontology(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            scenario_templates=[
                ScenarioTemplate(
                    flow="CreateProject",
                    variation=ScenarioVariation.HAPPY_PATH,
                    required_data=[
                        RequiredData(
                            field="project_name",
                            value="Testing Coworker",
                        ),
                    ],
                    expected_outcome=ExpectedOutcome(
                        assertion=AssertionType.STATE_CHANGED,
                    ),
                ),
            ],
        )
        cases = [{
            "page": "ProjectList",
            "steps": [
                {"action": "fill", "label": "project_name", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        assert result[0]["steps"][0]["value"] == "Testing Coworker"

    def test_template_variable_required_data_skipped(self):
        """{prefix}-{timestamp} required_data is a template variable, NOT a
        literal — it must be skipped (fall back to naming fill_value)."""
        ontology = Ontology(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            scenario_templates=[
                ScenarioTemplate(
                    flow="CreateProject",
                    variation=ScenarioVariation.HAPPY_PATH,
                    required_data=[
                        RequiredData(
                            field="ts_field",
                            value="{prefix}-{timestamp}",  # template — skip
                        ),
                    ],
                    expected_outcome=ExpectedOutcome(
                        assertion=AssertionType.STATE_CHANGED,
                    ),
                ),
            ],
        )
        cases = [{
            "page": "ProjectList",
            "steps": [
                {"action": "fill", "label": "ts_field", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        value = result[0]["steps"][0]["value"]
        assert value.startswith("AutoTest-"), (
            f"Template required_data should be skipped → fall back to fill_value, "
            f"got {value!r}"
        )

    def test_reference_required_data_skipped(self):
        """@entity.field required_data is a cross-reference, NOT a literal —
        it must be skipped."""
        ontology = Ontology(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            scenario_templates=[
                ScenarioTemplate(
                    flow="CreateProject",
                    variation=ScenarioVariation.HAPPY_PATH,
                    required_data=[
                        RequiredData(
                            field="ref_field",
                            value="@existing_user.UserName",  # reference — skip
                        ),
                    ],
                    expected_outcome=ExpectedOutcome(
                        assertion=AssertionType.STATE_CHANGED,
                    ),
                ),
            ],
        )
        cases = [{
            "page": "ProjectList",
            "steps": [
                {"action": "fill", "label": "ref_field", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        value = result[0]["steps"][0]["value"]
        assert value.startswith("AutoTest-"), (
            f"Reference required_data should be skipped → fall back to fill_value, "
            f"got {value!r}"
        )


# ── Source 1: ontology.test_data list (relationship_miner format) ─────────

class TestOntologyTestDataList:
    """ontology.test_data list (attached via setattr or subclass) is the
    bulk-import data source used by relationship_miner (L521-534)."""

    def test_name_value_resolves_via_label_field(self):
        """test_data[].name_value is keyed by the entity's label_field."""
        # Use a subclass so we can attach the test_data list via object.__setattr__
        # (the Ontology schema doesn't declare test_data — adding it would be a
        # breaking change per the user's instruction "不要修改 ontology_schema.py")
        class OntologyWithTestData(Ontology):
            pass

        ontology = OntologyWithTestData(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            entity_hierarchy=EntityHierarchy(entities=[
                EntityDef(
                    name="Project",
                    id_field="ProjectId",
                    label_field="ProjectName",
                ),
            ]),
        )
        object.__setattr__(ontology, "test_data", [{
            "entity": "Project",
            "id_value": "1001",
            "name_value": "Testing Coworker",
            "row_data": {},
            "source": "test_fixture",
        }])
        cases = [{
            "page": "ProjectList",
            "steps": [
                {"action": "fill", "label": "ProjectName", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        assert result[0]["steps"][0]["value"] == "Testing Coworker", (
            "name_value should resolve via the entity's label_field"
        )

    def test_id_value_resolves_via_id_field(self):
        class OntologyWithTestData(Ontology):
            pass

        ontology = OntologyWithTestData(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            entity_hierarchy=EntityHierarchy(entities=[
                EntityDef(
                    name="Project",
                    id_field="ProjectId",
                    label_field="ProjectName",
                ),
            ]),
        )
        object.__setattr__(ontology, "test_data", [{
            "entity": "Project",
            "id_value": "1001",
            "name_value": "Testing Coworker",
            "row_data": {},
        }])
        cases = [{
            "page": "ProjectList",
            "steps": [
                {"action": "fill", "label": "ProjectId", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        assert result[0]["steps"][0]["value"] == "1001", (
            "id_value should resolve via the entity's id_field"
        )

    def test_row_data_fields_resolve_directly(self):
        """row_data carries all imported field→value pairs and resolves by
        exact field name."""
        class OntologyWithTestData(Ontology):
            pass

        ontology = OntologyWithTestData(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            entity_hierarchy=EntityHierarchy(entities=[
                EntityDef(name="Project", id_field="Id", label_field="Name"),
            ]),
        )
        object.__setattr__(ontology, "test_data", [{
            "entity": "Project",
            "id_value": "1",
            "name_value": "Project 1",
            "row_data": {
                "project_name": "Testing Coworker",
                "status": "Active",
                "owner": "alice",
            },
        }])
        cases = [{
            "page": "ProjectList",
            "steps": [
                {"action": "fill", "label": "project_name", "value": ""},
                {"action": "fill", "label": "status", "value": ""},
                {"action": "fill", "label": "owner", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)
        steps = result[0]["steps"]

        assert steps[0]["value"] == "Testing Coworker"
        assert steps[1]["value"] == "Active"
        assert steps[2]["value"] == "alice"


# ── Source 2: EntityDef.data_instances fallback ──────────────────────────

class TestEntityDataInstancesFallback:
    """EntityDef.data_instances is the per-entity fallback when
    ontology.test_data is absent (relationship_miner L535-576)."""

    def test_data_instances_attached_to_entity_def(self):
        """Each EntityDef can carry a data_instances list (when
        ontology.test_data is absent)."""
        class EntityDefWithDataInstances(EntityDef):
            pass

        ent = EntityDefWithDataInstances(
            name="Project", id_field="ProjectId", label_field="ProjectName",
        )
        object.__setattr__(ent, "data_instances", [{
            "id_value": "2002",
            "name_value": "Testing Coworker",
            "row_data": {"project_name": "Testing Coworker"},
        }])
        ontology = Ontology(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            entity_hierarchy=EntityHierarchy(entities=[ent]),
        )
        cases = [{
            "page": "ProjectList",
            "steps": [
                {"action": "fill", "label": "ProjectName", "value": ""},
                {"action": "fill", "label": "ProjectId", "value": ""},
                {"action": "fill", "label": "project_name", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)
        steps = result[0]["steps"]

        assert steps[0]["value"] == "Testing Coworker", (
            "name_value should resolve via EntityDef.label_field"
        )
        assert steps[1]["value"] == "2002", (
            "id_value should resolve via EntityDef.id_field"
        )
        assert steps[2]["value"] == "Testing Coworker", (
            "row_data project_name should resolve directly"
        )


# ── Priority: case_test_data overrides ontology field_values ──────────────

class TestCaseOverrideBeatsOntologyFieldValues:
    """Per-case test_data overrides ontology-level field_values."""

    def test_case_test_data_wins_over_scenario_templates(self):
        """Case test_data takes precedence over scenario_templates.required_data."""
        ontology = Ontology(
            project="testing_coworker",
            test_data_naming=TestDataNaming(
                prefix="AutoTest", format="{prefix}-{timestamp}",
            ),
            scenario_templates=[
                ScenarioTemplate(
                    flow="CreateProject",
                    variation=ScenarioVariation.HAPPY_PATH,
                    required_data=[
                        RequiredData(
                            field="project_name",
                            value="Scenario Value",  # ontology-level
                        ),
                    ],
                    expected_outcome=ExpectedOutcome(
                        assertion=AssertionType.STATE_CHANGED,
                    ),
                ),
            ],
        )
        cases = [{
            "page": "ProjectList",
            "test_data": {"project_name": "Case Override Value"},  # per-case
            "steps": [
                {"action": "fill", "label": "project_name", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)

        assert result[0]["steps"][0]["value"] == "Case Override Value", (
            "Per-case test_data should override ontology-level field_values"
        )


# ── Spec contract: "Testing Coworker" NOT "test_project_1" ──────────────

class TestSpecContractTestingCoworkerNotPlaceholder:
    """Spec contract: fill steps use 'Testing Coworker', NOT 'test_project_1'."""

    def test_spec_example_testing_coworker_not_test_project_1(self):
        """SubTask 5.5: given ontology with test_data {Project: 'Testing
        Coworker'}, verify generated cases reference 'Testing Coworker'
        (not placeholder 'test_project_1').

        This is the spec's exact contract:
            - generated fill steps use actual values:
              fill(project_name, "Testing Coworker")
            - NOT generic placeholders:
              fill(project_name, "test_project_1")
        """
        ontology = _base_ontology()
        cases = [{
            "page": "ProjectList",
            # The spec example uses {Project: "Testing Coworker"} — we attach
            # this as a per-case test_data dict keyed by the fill step's label
            "test_data": {"project_name": "Testing Coworker"},
            "steps": [
                {"action": "fill", "label": "project_name", "value": ""},
            ],
        }]

        result = apply_to_case_generator(ontology, cases)
        value = result[0]["steps"][0]["value"]

        # Positive: actual value injected
        assert value == "Testing Coworker", (
            f"Expected 'Testing Coworker' (actual value from test_data), got {value!r}"
        )
        # Negative: NOT a generic placeholder
        assert value != "test_project_1", (
            "Fill value must NOT be a generic placeholder like 'test_project_1'"
        )
        assert value != "", "Fill value must NOT be empty"
