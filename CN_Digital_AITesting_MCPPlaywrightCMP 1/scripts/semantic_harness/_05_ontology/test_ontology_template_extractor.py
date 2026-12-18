"""Unit tests for ontology_template_extractor — spec
`ontology-llm-augmentation-and-scale` Phase 4 SubTask 4.1.

Verifies the spec §"Requirement: Cross-Project Ontology Template" contract:
templates extracted from a mature project (testing_coworker) use
``{placeholder}`` variables so they generalise across projects.

Coverage:

  1. ``extract_entity_templates`` identifies the three recurring entity
     shapes (named_entity / owned_entity / standalone_entity) with
     variables for entity_name / parent_entity / label_field.
  2. ``extract_scenario_templates`` groups core_flows by action verb
     and emits one scenario template per action (list_page_create /
     list_page_delete / list_page_edit / list_page_search /
     list_page_export) with variables for entity / page / ui_selector.
  3. ``extract_workflow_templates`` generalises the ontology's
     workflow_templates (login / form_submit / table_filter) with the
     canonical variable set.
  4. Every template carries the required fields: template_id, version,
     source_project, variables list (generalisability check).
  5. Templates are NOT testing_coworker-specific (no hardcoded entity
     / page names — only ``{variables}``).
  6. ``write_template_library`` writes one YAML file per template +
     an ``index.yaml`` for discoverability.
  7. ``extract_all_templates`` orchestrator wires extraction + writing.
  8. Smoke test against the real testing_coworker ontology.yaml —
     verifies the rule-based extraction yields a non-trivial template
     library from real ontology data.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_ontology_template_extractor.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_ontology_template_extractor -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# CMP repo root (parents[3] = codenew/CN_Digital_AITesting_MCPPlaywrightCMP)
# for locating the real testing_coworker.ontology.yaml.
_CMP_ROOT = Path(__file__).resolve().parents[3]
_REAL_ONT = _CMP_ROOT / "config" / "scan_profiles" / "testing_coworker.ontology.yaml"

from semantic_harness._05_ontology.ontology_template_extractor import (  # noqa: E402
    _TEMPLATE_VERSION,
    extract_all_templates,
    extract_entity_templates,
    extract_scenario_templates,
    extract_workflow_templates,
    load_ontology,
    template_library_dir,
    write_template_library,
)
from semantic_harness._05_ontology.ontology_schema import (  # noqa: E402
    CoreFlow,
    EntityDef,
    EntityHierarchy,
    Ontology,
    WorkflowTemplate,
)


# ── Test fixtures (cached mock instances) ─────────────────────────────────
#
# Per the cached-MockLocator guidance: build ONCE at module load, reuse
# across tests so instance state persists. Each test reads from the same
# fixture objects (no per-test construction).


def _make_minimal_ontology() -> Ontology:
    """Build a minimal Ontology exercising all three template kinds.

    - 3 entities: 1 owned (parent set), 2 standalone (1 named pattern).
    - 5 core_flows: one per action verb (create/delete/edit/search/export).
    - 3 workflow_templates: login / form_submit / table_filter.
    """
    return Ontology(
        project="test_proj",
        entity_hierarchy=EntityHierarchy(
            entities=[
                # Named + owned (parent set, Id + <Name>Field pattern).
                EntityDef(
                    name="TestSuite", parent="ProjectHost",
                    id_field="Id", label_field="SuiteName",
                ),
                # Named + standalone.
                EntityDef(
                    name="Account", parent=None,
                    id_field="Id", label_field="AccountName",
                ),
                # Named + standalone.
                EntityDef(
                    name="Environment", parent=None,
                    id_field="Id", label_field="EnvironmentName",
                ),
            ],
        ),
        core_flows=[
            CoreFlow(
                name="Create TestSuite", pages=["TestSuite"],
                priority="P3", entity="TestSuite", action="create",
                ui_selector="New Test Case",
            ),
            CoreFlow(
                name="Delete Site", pages=["Site"], priority="P3",
                entity="Site", action="delete", ui_selector="Delete",
            ),
            CoreFlow(
                name="Edit Terminology", pages=["Terminology"],
                priority="P3", entity="Terminology", action="edit",
                ui_selector="Edit",
            ),
            CoreFlow(
                name="Search Terminology", pages=["Terminology"],
                priority="P3", entity="Terminology", action="search",
                ui_selector="Search",
            ),
            CoreFlow(
                name="Export Site", pages=["Site"], priority="P3",
                entity="Site", action="export", ui_selector="Export",
            ),
        ],
        workflow_templates=[
            WorkflowTemplate(
                id="login", name="User Login", kind="login",
                steps=["navigate_to_login", "fill_credentials",
                       "click_submit", "verify_redirect"],
                required_data=["username", "password"],
                expected_outcome="redirected to home page",
            ),
            WorkflowTemplate(
                id="form_submit", name="Form Submit", kind="form_submit",
                steps=["fill_form", "click_save", "verify_success_toast"],
                required_data=["form_data"],
                expected_outcome="success toast displayed",
            ),
            WorkflowTemplate(
                id="table_filter", name="Table Filter",
                kind="table_filter",
                steps=["enter_filter_text", "verify_filtered_results"],
                required_data=["filter_keyword"],
                expected_outcome="table shows only matching rows",
            ),
        ],
    )


def _make_empty_ontology() -> Ontology:
    """Ontology with no entities / flows / workflows (degraded path)."""
    return Ontology(project="empty_proj")


# Cached fixtures (built once, reused across tests).
_MINIMAL_ONT = _make_minimal_ontology()
_EMPTY_ONT = _make_empty_ontology()
_NONE_ONT = None


# ── Part 1: extract_entity_templates ─────────────────────────────────────


class TestExtractEntityTemplates(unittest.TestCase):
    """Entity template extraction from the ontology's entity_hierarchy."""

    def test_none_ontology_returns_empty(self):
        self.assertEqual(extract_entity_templates(_NONE_ONT), [])

    def test_empty_ontology_returns_empty(self):
        self.assertEqual(extract_entity_templates(_EMPTY_ONT), [])

    def test_extracts_named_entity_template(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        ids = {t["template_id"] for t in templates}
        self.assertIn("named_entity", ids)

    def test_extracts_owned_entity_template(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        ids = {t["template_id"] for t in templates}
        self.assertIn("owned_entity", ids)

    def test_extracts_standalone_entity_template(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        ids = {t["template_id"] for t in templates}
        self.assertIn("standalone_entity", ids)

    def test_entity_template_required_fields(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        for tmpl in templates:
            self.assertEqual(tmpl["version"], _TEMPLATE_VERSION)
            self.assertEqual(tmpl["source_project"], "testing_coworker")
            self.assertEqual(tmpl["kind"], "entity")
            self.assertIn("template_id", tmpl)
            self.assertIsInstance(tmpl["variables"], list)
            self.assertGreater(len(tmpl["variables"]), 0)
            self.assertIn("entity_properties", tmpl)
            self.assertIsInstance(tmpl["entity_properties"], list)
            self.assertGreater(len(tmpl["entity_properties"]), 0)

    def test_entity_templates_use_variables_not_literals(self):
        # Generalisability: entity_properties must use {placeholders},
        # not hardcoded testing_coworker entity names.
        templates = extract_entity_templates(_MINIMAL_ONT)
        for tmpl in templates:
            for prop in tmpl["entity_properties"]:
                # The name field should be a {variable}, not a literal.
                name = prop.get("name", "")
                self.assertIn("{", name,
                              f"{tmpl['template_id']} name must use "
                              f"a {{variable}}, got: {name}")

    def test_owned_entity_carries_parent_variable(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        owned = next(
            (t for t in templates if t["template_id"] == "owned_entity"),
            None,
        )
        self.assertIsNotNone(owned)
        self.assertIn("parent_entity", owned["variables"])
        # The parent property must be a {variable}, not a literal.
        prop = owned["entity_properties"][0]
        self.assertIn("{parent_entity}", prop.get("parent", ""))

    def test_occurrence_count_populated(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        for tmpl in templates:
            self.assertGreaterEqual(tmpl["occurrence_count"], 1)


# ── Part 2: extract_scenario_templates ────────────────────────────────────


class TestExtractScenarioTemplates(unittest.TestCase):
    """Scenario template extraction from the ontology's core_flows."""

    def test_none_ontology_returns_empty(self):
        self.assertEqual(extract_scenario_templates(_NONE_ONT), [])

    def test_empty_ontology_returns_empty(self):
        self.assertEqual(extract_scenario_templates(_EMPTY_ONT), [])

    def test_extracts_one_template_per_action_verb(self):
        templates = extract_scenario_templates(_MINIMAL_ONT)
        # 5 distinct actions in the fixture: create/delete/edit/search/export.
        self.assertEqual(len(templates), 5)
        ids = {t["template_id"] for t in templates}
        self.assertEqual(ids, {
            "list_page_create",
            "list_page_delete",
            "list_page_edit",
            "list_page_search",
            "list_page_export",
        })

    def test_scenario_template_required_fields(self):
        templates = extract_scenario_templates(_MINIMAL_ONT)
        for tmpl in templates:
            self.assertEqual(tmpl["version"], _TEMPLATE_VERSION)
            self.assertEqual(tmpl["source_project"], "testing_coworker")
            self.assertEqual(tmpl["kind"], "scenario")
            self.assertIn("template_id", tmpl)
            self.assertIn("action", tmpl)
            self.assertIsInstance(tmpl["page_structure"], list)
            self.assertGreater(len(tmpl["page_structure"]), 0)
            self.assertIn("assertion", tmpl)
            self.assertIsInstance(tmpl["variables"], list)
            self.assertGreater(len(tmpl["variables"]), 0)
            self.assertIn("occurrence_count", tmpl)
            self.assertGreaterEqual(tmpl["occurrence_count"], 1)

    def test_scenario_templates_use_variables_not_literals(self):
        # Generalisability: variables list must NOT contain hardcoded
        # testing_coworker entity/page names (entity / page / ui_selector
        # are the placeholders).
        templates = extract_scenario_templates(_MINIMAL_ONT)
        forbidden = {"TestSuite", "Site", "Terminology", "Account"}
        for tmpl in templates:
            self.assertIn("entity", tmpl["variables"])
            self.assertIn("page", tmpl["variables"])
            self.assertIn("ui_selector", tmpl["variables"])
            # No variable should match a hardcoded fixture entity name.
            self.assertFalse(
                forbidden & set(tmpl["variables"]),
                f"{tmpl['template_id']} variables must not include "
                f"hardcoded entity names: {tmpl['variables']}",
            )

    def test_create_action_has_form_field_variable(self):
        templates = extract_scenario_templates(_MINIMAL_ONT)
        create_tmpl = next(
            (t for t in templates if t["template_id"] == "list_page_create"),
            None,
        )
        self.assertIsNotNone(create_tmpl)
        self.assertIn("form_field", create_tmpl["variables"])

    def test_delete_action_has_confirm_label_variable(self):
        templates = extract_scenario_templates(_MINIMAL_ONT)
        delete_tmpl = next(
            (t for t in templates if t["template_id"] == "list_page_delete"),
            None,
        )
        self.assertIsNotNone(delete_tmpl)
        self.assertIn("confirm_label", delete_tmpl["variables"])

    def test_search_action_has_filter_keyword_variable(self):
        templates = extract_scenario_templates(_MINIMAL_ONT)
        search_tmpl = next(
            (t for t in templates if t["template_id"] == "list_page_search"),
            None,
        )
        self.assertIsNotNone(search_tmpl)
        self.assertIn("filter_keyword", search_tmpl["variables"])

    def test_export_action_has_export_format_variable(self):
        templates = extract_scenario_templates(_MINIMAL_ONT)
        export_tmpl = next(
            (t for t in templates if t["template_id"] == "list_page_export"),
            None,
        )
        self.assertIsNotNone(export_tmpl)
        self.assertIn("export_format", export_tmpl["variables"])

    def test_example_flows_capped(self):
        # example_flows is capped to 5 entries for brevity.
        templates = extract_scenario_templates(_MINIMAL_ONT)
        for tmpl in templates:
            self.assertLessEqual(len(tmpl["example_flows"]), 5)


# ── Part 3: extract_workflow_templates ───────────────────────────────────


class TestExtractWorkflowTemplates(unittest.TestCase):
    """Workflow template extraction from the ontology's workflow_templates."""

    def test_none_ontology_returns_empty(self):
        self.assertEqual(extract_workflow_templates(_NONE_ONT), [])

    def test_empty_ontology_returns_empty(self):
        self.assertEqual(extract_workflow_templates(_EMPTY_ONT), [])

    def test_extracts_one_template_per_workflow(self):
        templates = extract_workflow_templates(_MINIMAL_ONT)
        self.assertEqual(len(templates), 3)
        ids = {t["template_id"] for t in templates}
        self.assertEqual(ids, {
            "workflow_login",
            "workflow_form_submit",
            "workflow_table_filter",
        })

    def test_workflow_template_required_fields(self):
        templates = extract_workflow_templates(_MINIMAL_ONT)
        for tmpl in templates:
            self.assertEqual(tmpl["version"], _TEMPLATE_VERSION)
            self.assertEqual(tmpl["source_project"], "testing_coworker")
            self.assertEqual(tmpl["kind"], "workflow")
            self.assertIn("template_id", tmpl)
            self.assertIn("workflow_kind", tmpl)
            self.assertIsInstance(tmpl["steps"], list)
            self.assertGreater(len(tmpl["steps"]), 0)
            self.assertIsInstance(tmpl["required_data"], list)
            self.assertIn("expected_outcome", tmpl)
            self.assertIsInstance(tmpl["variables"], list)
            self.assertGreater(len(tmpl["variables"]), 0)

    def test_login_variables(self):
        templates = extract_workflow_templates(_MINIMAL_ONT)
        login = next(
            (t for t in templates if t["template_id"] == "workflow_login"),
            None,
        )
        self.assertIsNotNone(login)
        self.assertEqual(login["variables"], ["username", "password"])

    def test_form_submit_variables(self):
        templates = extract_workflow_templates(_MINIMAL_ONT)
        form = next(
            (t for t in templates
             if t["template_id"] == "workflow_form_submit"),
            None,
        )
        self.assertIsNotNone(form)
        self.assertEqual(form["variables"], ["form_data"])

    def test_table_filter_variables(self):
        templates = extract_workflow_templates(_MINIMAL_ONT)
        tbl = next(
            (t for t in templates
             if t["template_id"] == "workflow_table_filter"),
            None,
        )
        self.assertIsNotNone(tbl)
        self.assertEqual(tbl["variables"], ["filter_keyword"])

    def test_workflow_steps_preserved(self):
        # The step sequence is preserved verbatim (already generic).
        templates = extract_workflow_templates(_MINIMAL_ONT)
        login = next(
            (t for t in templates if t["template_id"] == "workflow_login"),
            None,
        )
        self.assertEqual(login["steps"], [
            "navigate_to_login", "fill_credentials",
            "click_submit", "verify_redirect",
        ])


# ── Part 4: write_template_library ────────────────────────────────────────


class TestWriteTemplateLibrary(unittest.TestCase):
    """Writing templates as versioned YAML files."""

    def test_writes_one_yaml_per_template_plus_index(self):
        templates = [
            *extract_entity_templates(_MINIMAL_ONT),
            *extract_scenario_templates(_MINIMAL_ONT),
            *extract_workflow_templates(_MINIMAL_ONT),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_template_library(templates, output_dir=tmp)
            # 11 templates (3 entity + 5 scenario + 3 workflow) + 1 index.
            self.assertEqual(len(paths), len(templates) + 1)
            for p in paths:
                self.assertTrue(p.exists())
                self.assertEqual(p.suffix, ".yaml")

    def test_writes_index_yaml(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_template_library(templates, output_dir=tmp)
            index_path = Path(tmp) / "index.yaml"
            self.assertIn(index_path, paths)
            self.assertTrue(index_path.exists())

    def test_index_yaml_lists_all_templates(self):
        templates = [
            *extract_entity_templates(_MINIMAL_ONT),
            *extract_scenario_templates(_MINIMAL_ONT),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            write_template_library(templates, output_dir=tmp)
            import yaml
            index_data = yaml.safe_load(
                (Path(tmp) / "index.yaml").read_text(encoding="utf-8")
            )
            self.assertEqual(index_data["total_templates"], len(templates))
            self.assertEqual(
                len(index_data["templates"]), len(templates)
            )
            self.assertIn("by_kind", index_data)

    def test_template_files_contain_extracted_at(self):
        templates = extract_entity_templates(_MINIMAL_ONT)
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_template_library(templates, output_dir=tmp)
            import yaml
            tmpl_path = paths[0]
            data = yaml.safe_load(tmpl_path.read_text(encoding="utf-8"))
            self.assertIn("extracted_at", data)
            self.assertIn("template_id", data)
            self.assertIn("variables", data)

    def test_template_library_dir_default_path(self):
        # Default dir is a sibling of scan_profiles: config/ontology_templates.
        out = template_library_dir()
        self.assertEqual(out.name, "ontology_templates")
        self.assertEqual(out.parent.name, "config")


# ── Part 5: extract_all_templates orchestrator ──────────────────────────


class TestExtractAllTemplates(unittest.TestCase):
    """Top-level orchestrator: load → extract → write."""

    def test_orchestrator_returns_all_three_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Write a fake ontology.yaml so load_ontology succeeds.
            ont_path = Path(tmp) / "fake_proj.ontology.yaml"
            ont_path.write_text(
                "project: fake_proj\n"
                "entity_hierarchy:\n"
                "  entities:\n"
                "    - name: Account\n"
                "      parent: null\n"
                "      id_field: Id\n"
                "      label_field: AccountName\n"
                "  page_dependencies: []\n"
                "test_data_naming:\n"
                "  prefix: AutoTest\n"
                "  unique_strategy: timestamp\n"
                "  format: '{prefix}-{timestamp}'\n"
                "core_flows:\n"
                "  - name: Create Account\n"
                "    pages: [AccountTable]\n"
                "    priority: P3\n"
                "    entity: Account\n"
                "    action: create\n"
                "    ui_selector: Add Account\n"
                "workflow_templates:\n"
                "  - id: login\n"
                "    name: User Login\n"
                "    kind: login\n"
                "    steps: [navigate, fill, submit, verify]\n"
                "    required_data: [username, password]\n"
                "    expected_outcome: redirected\n",
                encoding="utf-8",
            )
            out_dir = Path(tmp) / "templates"
            result = extract_all_templates(
                "fake_proj",
                config_dir=tmp,
                output_dir=str(out_dir),
                write_files=True,
            )

        self.assertEqual(result["project"], "fake_proj")
        self.assertEqual(result["source_project"], "fake_proj")
        self.assertIn("entity_templates", result)
        self.assertIn("scenario_templates", result)
        self.assertIn("workflow_templates", result)
        self.assertGreater(result["total_templates"], 0)
        self.assertIn("entity", result["by_kind"])
        self.assertIn("scenario", result["by_kind"])
        self.assertIn("workflow", result["by_kind"])
        # Files written: total templates + 1 index.
        self.assertEqual(
            len(result["written_files"]), result["total_templates"] + 1
        )

    def test_orchestrator_write_files_false_skips_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            ont_path = Path(tmp) / "fake_proj2.ontology.yaml"
            ont_path.write_text(
                "project: fake_proj2\n", encoding="utf-8",
            )
            result = extract_all_templates(
                "fake_proj2",
                config_dir=tmp,
                write_files=False,
            )
        self.assertEqual(result["written_files"], [])
        # total_templates may be 0 (no entities / flows) — that's fine;
        # the contract is "no files written when write_files=False".
        self.assertIsInstance(result["total_templates"], int)

    def test_orchestrator_missing_ontology_returns_empty(self):
        # Non-existent project → empty result (no crash).
        result = extract_all_templates(
            "definitely_not_a_project_xyz",
            write_files=False,
        )
        self.assertEqual(result["total_templates"], 0)
        self.assertEqual(result["entity_templates"], [])
        self.assertEqual(result["scenario_templates"], [])
        self.assertEqual(result["workflow_templates"], [])


# ── Part 6: smoke test against real testing_coworker ontology ─────────────


class TestRealTestingCoworkerOntology(unittest.TestCase):
    """Smoke test: extract templates from the real testing_coworker ontology.

    Verifies SubTask 4.1 yields a non-trivial template library from the
    real ontology.yaml — the spec's core requirement that the extractor
    "identifies common entity/scenario/workflow patterns that can be
    reused across projects".
    """

    @unittest.skipUnless(
        _REAL_ONT.exists(),
        f"testing_coworker.ontology.yaml not found at {_REAL_ONT}",
    )
    def test_real_ontology_extracts_all_three_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = extract_all_templates(
                "testing_coworker",
                config_dir=str(_REAL_ONT.parent),
                output_dir=tmp,
                write_files=True,
            )

        # All three template kinds must be present.
        self.assertGreater(len(result["entity_templates"]), 0)
        self.assertGreater(len(result["scenario_templates"]), 0)
        self.assertGreater(len(result["workflow_templates"]), 0)
        # testing_coworker workflow_templates has 3 entries (login /
        # form_submit / table_filter).
        self.assertEqual(len(result["workflow_templates"]), 3)
        # Entity templates: at least the named_entity pattern (most
        # testing_coworker entities match it).
        entity_ids = {
            t["template_id"] for t in result["entity_templates"]
        }
        self.assertIn("named_entity", entity_ids)
        # Scenario templates: testing_coworker has create/delete/edit/
        # search/export actions → ≥5 scenario templates.
        self.assertGreaterEqual(len(result["scenario_templates"]), 5)
        scenario_ids = {
            t["template_id"] for t in result["scenario_templates"]
        }
        self.assertIn("list_page_create", scenario_ids)
        self.assertIn("list_page_delete", scenario_ids)
        # Files written: total templates + 1 index.
        self.assertEqual(
            len(result["written_files"]), result["total_templates"] + 1
        )

    @unittest.skipUnless(
        _REAL_ONT.exists(),
        f"testing_coworker.ontology.yaml not found at {_REAL_ONT}",
    )
    def test_real_ontology_templates_use_variables(self):
        # Generalisability: NO template may contain hardcoded
        # testing_coworker-specific literals in its variable slots.
        with tempfile.TemporaryDirectory() as tmp:
            result = extract_all_templates(
                "testing_coworker",
                config_dir=str(_REAL_ONT.parent),
                output_dir=tmp,
                write_files=False,
            )

        all_templates = (
            result["entity_templates"]
            + result["scenario_templates"]
            + result["workflow_templates"]
        )
        # testing_coworker-specific literals that MUST NOT appear as a
        # variable value (they would mean the template is not reusable).
        forbidden_literals = {
            "ProjectHost", "TestSuite", "TestCase", "Account",
            "Environment", "ServiceAccount", "Terminology",
        }
        for tmpl in all_templates:
            # Each template must have a non-empty variables list.
            self.assertIsInstance(tmpl["variables"], list)
            self.assertGreater(
                len(tmpl["variables"]), 0,
                f"{tmpl['template_id']} has no variables — not reusable",
            )
            # Variables must not be hardcoded testing_coworker entity names.
            overlap = forbidden_literals & set(tmpl["variables"])
            self.assertFalse(
                overlap,
                f"{tmpl['template_id']} variables include hardcoded "
                f"testing_coworker literals: {overlap}",
            )


if __name__ == "__main__":
    unittest.main()
