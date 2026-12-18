"""Unit tests for ontology_inference.py — Phase 0 SubTask 0.3 + 0.3a.

Covers the 4 inference rules (degradation strategy) + document-assisted inference:
  - Rule 1: page_dependencies from useParams<{suiteId}>() calls
  - Rule 2: entities from BLL entity classes (TS + C#)
  - Rule 3: test_data_naming defaults
  - Rule 4: core_flows defaults (all P3)
  - Document-assisted: .md, .yaml, .json, .csv parsing + doc-wins merge
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._05_ontology.ontology_inference import (
    _classify_action,
    _collect_page_names,
    _default_core_flows,
    _default_test_data_naming,
    _detect_core_flows_from_buttons,
    _detect_foreign_key_relationships,
    _detect_navigation_chain_relationships,
    _detect_route_param_relationships,
    _infer_entities,
    _infer_page_dependencies,
    _merge_entities,
    _merge_flows,
    _merge_page_deps,
    _parse_csv_doc,
    _parse_markdown_doc,
    _parse_openapi_json_doc,
    _parse_openapi_yaml_doc,
    _pick_id_label_fields,
    infer_ontology,
    infer_ontology_with_documents,
    merge_cross_object_flows,
)
from semantic_harness._05_ontology.ontology_schema import (
    CoreFlow,
    CrossObjectFlow,
    EntityDef,
    Ontology,
    PageDependency,
)


# ── Rule 1: page_dependencies from useParams ──────────────────────────────

class TestInferPageDependencies:
    """Rule 1: parse useParams<{suiteId}>() calls → infer parent-child."""

    def test_detects_use_params_with_suite_id(self, tmp_path):
        # A page that reads suiteId from URL params → depends on SuiteList
        page_file = tmp_path / "CaseDetail.tsx"
        page_file.write_text(
            "import { useParams } from 'react-router';\n"
            "export default function CaseDetail() {\n"
            "  const { suiteId } = useParams<{ suiteId: string }>();\n"
            "  return <div>{suiteId}</div>;\n"
            "}\n",
            encoding="utf-8",
        )

        deps = _infer_page_dependencies(tmp_path)

        assert len(deps) == 1
        assert deps[0].page == "CaseDetail"
        assert deps[0].depends_on == ["SuiteList"]

    def test_detects_multiple_params(self, tmp_path):
        page_file = tmp_path / "EditView.tsx"
        page_file.write_text(
            "const { suiteId, caseId } = useParams<{ suiteId: string; caseId: string }>();\n",
            encoding="utf-8",
        )

        deps = _infer_page_dependencies(tmp_path)

        assert len(deps) == 1
        assert deps[0].page == "EditView"
        # Both parents inferred (sorted alphabetically)
        assert deps[0].depends_on == ["CaseList", "SuiteList"]

    def test_returns_empty_when_no_use_params(self, tmp_path):
        page_file = tmp_path / "Home.tsx"
        page_file.write_text(
            "export default function Home() { return <div>Home</div>; }\n",
            encoding="utf-8",
        )

        deps = _infer_page_dependencies(tmp_path)
        assert deps == []

    def test_returns_empty_when_dir_absent(self, tmp_path):
        deps = _infer_page_dependencies(tmp_path / "no_such_dir")
        assert deps == []

    def test_skips_node_modules_and_test_files(self, tmp_path):
        # node_modules should be skipped
        nm_dir = tmp_path / "node_modules" / "lib"
        nm_dir.mkdir(parents=True)
        (nm_dir / "Bad.tsx").write_text(
            "const { xId } = useParams<{ xId: string }>();\n", encoding="utf-8"
        )
        # Test files should be skipped
        (tmp_path / "Page.test.tsx").write_text(
            "const { suiteId } = useParams<{ suiteId: string }>();\n", encoding="utf-8"
        )

        deps = _infer_page_dependencies(tmp_path)
        assert deps == []

    def test_uses_parent_dir_name_for_index_file(self, tmp_path):
        page_dir = tmp_path / "SuiteDetail"
        page_dir.mkdir()
        (page_dir / "index.tsx").write_text(
            "const { suiteId } = useParams<{ suiteId: string }>();\n", encoding="utf-8"
        )

        deps = _infer_page_dependencies(tmp_path)

        assert len(deps) == 1
        assert deps[0].page == "SuiteDetail"


# ── Rule 2: entities from BLL entity classes ──────────────────────────────

class TestInferEntities:
    """Rule 2: parse BLL entity classes (BaseEntity + Field)."""

    def test_parses_ts_entity_class(self, tmp_path):
        ent_file = tmp_path / "TestCase.ts"
        ent_file.write_text(
            "import { BaseEntity, Field } from 'base';\n"
            "export class TestCase extends BaseEntity {\n"
            "  @Field()\n"
            "  caseId: string = '';\n"
            "  @Field()\n"
            "  caseName: string = '';\n"
            "  @Field()\n"
            "  description: string = '';\n"
            "}\n",
            encoding="utf-8",
        )

        entities = _infer_entities(tmp_path)

        assert len(entities) == 1
        assert entities[0].name == "TestCase"
        assert entities[0].id_field == "Id"  # Always "Id" (inherited from BaseEntity)
        assert entities[0].label_field == "caseName"

    def test_parses_cs_entity_class(self, tmp_path):
        ent_file = tmp_path / "TestSuite.cs"
        ent_file.write_text(
            "public class TestSuite : BaseEntity\n"
            "{\n"
            "  [Field]\n"
            "  public int SuiteId { get; set; }\n"
            "  [Field]\n"
            "  public string SuiteName { get; set; }\n"
            "}\n",
            encoding="utf-8",
        )

        entities = _infer_entities(tmp_path)

        assert len(entities) == 1
        assert entities[0].name == "TestSuite"
        assert entities[0].id_field == "Id"  # Always "Id" (inherited from BaseEntity)
        assert entities[0].label_field == "SuiteName"

    def test_defaults_id_label_when_no_matching_fields(self, tmp_path):
        ent_file = tmp_path / "Misc.ts"
        ent_file.write_text(
            "export class Misc extends BaseEntity {\n"
            "  @Field()\n"
            "  foo: string = '';\n"
            "  @Field()\n"
            "  bar: string = '';\n"
            "}\n",
            encoding="utf-8",
        )

        entities = _infer_entities(tmp_path)

        assert len(entities) == 1
        assert entities[0].id_field == "Id"      # default
        assert entities[0].label_field == "Name"  # default

    def test_returns_empty_when_dir_absent(self, tmp_path):
        entities = _infer_entities(tmp_path / "no_such_dir")
        assert entities == []

    def test_returns_empty_when_none(self):
        entities = _infer_entities(None)
        assert entities == []

    def test_dedup_entities_by_name(self, tmp_path):
        # Same class name in two files — should dedup to one
        (tmp_path / "A.ts").write_text(
            "export class Dup extends BaseEntity {\n"
            "  @Field() dupId: string = '';\n"
            "}\n",
            encoding="utf-8",
        )
        (tmp_path / "B.ts").write_text(
            "export class Dup extends BaseEntity {\n"
            "  @Field() dupId: string = '';\n"
            "}\n",
            encoding="utf-8",
        )

        entities = _infer_entities(tmp_path)

        assert len(entities) == 1
        assert entities[0].name == "Dup"


class TestPickIdLabelFields:
    """_pick_id_label_fields heuristic."""

    def test_picks_id_and_name_fields(self):
        # id_field is ALWAYS "Id" (inherited from BaseEntity, never a FK field).
        # FK fields like "barId" are NOT primary keys — only exact "Id" counts.
        id_f, label_f = _pick_id_label_fields(["foo", "barId", "bazName", "qux"])
        assert id_f == "Id"
        assert label_f == "bazName"

    def test_picks_exact_Id_and_Name(self):
        id_f, label_f = _pick_id_label_fields(["Id", "Name", "other"])
        assert id_f == "Id"
        assert label_f == "Name"

    def test_defaults_when_no_match(self):
        id_f, label_f = _pick_id_label_fields(["foo", "bar", "baz"])
        assert id_f == "Id"
        assert label_f == "Name"

    def test_empty_list_returns_defaults(self):
        id_f, label_f = _pick_id_label_fields([])
        assert id_f == "Id"
        assert label_f == "Name"


# ── Rules 3 & 4: defaults ──────────────────────────────────────────────────

class TestDefaults:
    """Rule 3: test_data_naming defaults. Rule 4: core_flows defaults."""

    def test_default_test_data_naming(self):
        naming = _default_test_data_naming()
        assert naming.prefix == "AutoTest"
        assert naming.unique_strategy == "timestamp"
        assert naming.format == "{prefix}-{timestamp}"

    def test_default_core_flows_all_p3(self):
        pages = ["Home", "SuiteList", "CaseDetail"]
        flows = _default_core_flows(pages)

        assert len(flows) == 3
        for flow in flows:
            assert flow.priority == "P3"
        assert {f.name for f in flows} == {"Home flow", "SuiteList flow", "CaseDetail flow"}
        assert flows[0].pages == ["Home"]

    def test_default_core_flows_empty_pages(self):
        flows = _default_core_flows([])
        assert flows == []


class TestCollectPageNames:
    """_collect_page_names scans FE source for page directories."""

    def test_collects_pages_from_pages_dir(self, tmp_path):
        pages_dir = tmp_path / "pages"
        pages_dir.mkdir()
        (pages_dir / "Home").mkdir()
        (pages_dir / "SuiteList").mkdir()
        # Should skip directories starting with underscore
        (pages_dir / "_internal").mkdir()

        pages = _collect_page_names(tmp_path)

        assert "Home" in pages
        assert "SuiteList" in pages
        assert "_internal" not in pages

    def test_returns_empty_when_dir_absent(self, tmp_path):
        pages = _collect_page_names(tmp_path / "no_such_dir")
        assert pages == []


# ── infer_ontology end-to-end ──────────────────────────────────────────────

class TestInferOntology:
    """infer_ontology end-to-end — always returns valid Ontology."""

    def test_returns_valid_ontology_with_warning(self, tmp_path, caplog):
        fe_dir = tmp_path / "fe"
        fe_dir.mkdir()
        pages_dir = fe_dir / "pages"
        pages_dir.mkdir()
        (pages_dir / "Home").mkdir()
        # Add a page with useParams
        (pages_dir / "CaseDetail").mkdir()
        (pages_dir / "CaseDetail" / "index.tsx").write_text(
            "const { suiteId } = useParams<{ suiteId: string }>();\n", encoding="utf-8"
        )

        be_dir = tmp_path / "be"
        be_dir.mkdir()
        (be_dir / "TestCase.ts").write_text(
            "export class TestCase extends BaseEntity {\n"
            "  @Field() caseId: string = '';\n"
            "  @Field() caseName: string = '';\n"
            "}\n",
            encoding="utf-8",
        )

        import logging
        with caplog.at_level(logging.WARNING):
            result = infer_ontology("my_project", str(fe_dir), str(be_dir))

        assert isinstance(result, Ontology)
        assert result.project == "my_project"
        # page_dependencies inferred
        assert any(d.page == "CaseDetail" for d in result.entity_hierarchy.page_dependencies)
        # entities inferred
        assert any(e.name == "TestCase" for e in result.entity_hierarchy.entities)
        # defaults applied
        assert result.test_data_naming.prefix == "AutoTest"
        # core_flows default P3
        assert all(f.priority == "P3" for f in result.core_flows)
        # WARNING logged
        assert any("ontology recommended" in rec.message.lower() for rec in caplog.records)

    def test_returns_valid_ontology_when_dirs_absent(self, tmp_path):
        # Even with no source dirs, should return a valid (empty) Ontology
        result = infer_ontology(
            "empty_project",
            str(tmp_path / "no_fe"),
            str(tmp_path / "no_be"),
        )

        assert isinstance(result, Ontology)
        assert result.project == "empty_project"
        assert result.entity_hierarchy.page_dependencies == []
        assert result.entity_hierarchy.entities == []
        assert result.test_data_naming.prefix == "AutoTest"
        assert result.core_flows == []

    def test_works_without_be_source(self, tmp_path):
        fe_dir = tmp_path / "fe"
        fe_dir.mkdir()
        (fe_dir / "pages").mkdir()

        result = infer_ontology("no_be_project", str(fe_dir), None)

        assert isinstance(result, Ontology)
        assert result.entity_hierarchy.entities == []


# ── Document-Assisted Inference (SubTask 0.3a) ────────────────────────────

class TestParseMarkdownDoc:
    """Parse .md/.txt PRD/spec documents."""

    def test_extracts_entities_and_flows(self, tmp_path):
        doc = tmp_path / "prd.md"
        doc.write_text(
            "# Project PRD\n\n"
            "## Entity: TestCase\n"
            "TestCase contains Step\n\n"
            "## Entity: TestSuite\n"
            "TestCase belongs to TestSuite\n\n"
            "## Flow: Create Case\n"
            "## Flow: Edit Suite\n",
            encoding="utf-8",
        )

        entities, flows = _parse_markdown_doc(doc)

        assert len(entities) == 2
        names = {e.name for e in entities}
        assert "TestCase" in names
        assert "TestSuite" in names
        # Parent relationship: TestCase contains Step → Step.parent = TestCase
        # But we only register entities named "Entity: X", so TestCase and TestSuite
        # are registered. TestCase belongs to TestSuite → TestCase.parent = TestSuite
        tc = next(e for e in entities if e.name == "TestCase")
        assert tc.parent == "TestSuite"

        assert len(flows) == 2
        flow_names = {f.name for f in flows}
        assert "Create Case" in flow_names
        assert "Edit Suite" in flow_names
        assert all(f.priority == "P3" for f in flows)

    def test_returns_empty_on_no_matches(self, tmp_path):
        doc = tmp_path / "empty.md"
        doc.write_text("Just some text without entities or flows.\n", encoding="utf-8")

        entities, flows = _parse_markdown_doc(doc)
        assert entities == []
        assert flows == []


class TestParseOpenApiYamlDoc:
    """Parse .yaml OpenAPI schema documents."""

    def test_extracts_entities_from_components_schemas(self, tmp_path):
        doc = tmp_path / "api.yaml"
        doc.write_text(
            "openapi: 3.0.0\n"
            "components:\n"
            "  schemas:\n"
            "    TestCase:\n"
            "      type: object\n"
            "      properties:\n"
            "        caseId:\n"
            "          type: string\n"
            "        caseName:\n"
            "          type: string\n"
            "    NonEntity:\n"
            "      type: string\n",
            encoding="utf-8",
        )

        entities = _parse_openapi_yaml_doc(doc)

        assert len(entities) == 1  # NonEntity (type: string) skipped
        assert entities[0].name == "TestCase"
        assert entities[0].id_field == "Id"  # Always "Id" (inherited from BaseEntity)
        assert entities[0].label_field == "caseName"

    def test_returns_empty_on_invalid_yaml(self, tmp_path):
        doc = tmp_path / "bad.yaml"
        doc.write_text("project: [unclosed\n", encoding="utf-8")

        entities = _parse_openapi_yaml_doc(doc)
        assert entities == []


class TestParseOpenApiJsonDoc:
    """Parse .json OpenAPI schema documents."""

    def test_extracts_entities_from_components_schemas(self, tmp_path):
        doc = tmp_path / "api.json"
        doc.write_text(json.dumps({
            "openapi": "3.0.0",
            "components": {
                "schemas": {
                    "Project": {
                        "type": "object",
                        "properties": {
                            "projectId": {"type": "string"},
                            "projectName": {"type": "string"},
                        },
                    },
                },
            },
        }), encoding="utf-8")

        entities = _parse_openapi_json_doc(doc)

        assert len(entities) == 1
        assert entities[0].name == "Project"
        assert entities[0].id_field == "Id"  # Always "Id" (inherited from BaseEntity)
        assert entities[0].label_field == "projectName"

    def test_extracts_from_swagger2_definitions(self, tmp_path):
        doc = tmp_path / "swagger.json"
        doc.write_text(json.dumps({
            "swagger": "2.0",
            "definitions": {
                "Suite": {
                    "type": "object",
                    "properties": {
                        "suiteId": {"type": "string"},
                        "suiteName": {"type": "string"},
                    },
                },
            },
        }), encoding="utf-8")

        entities = _parse_openapi_json_doc(doc)

        assert len(entities) == 1
        assert entities[0].name == "Suite"

    def test_returns_empty_on_invalid_json(self, tmp_path):
        doc = tmp_path / "bad.json"
        doc.write_text("{not valid json", encoding="utf-8")

        entities = _parse_openapi_json_doc(doc)
        assert entities == []


class TestParseCsvDoc:
    """Parse .csv test case documents."""

    def test_extracts_naming_prefix(self, tmp_path):
        doc = tmp_path / "tests.csv"
        doc.write_text(
            "name,flow,description\n"
            "AutoTest-20260730143022,Create Case,first test\n"
            "AutoTest-20260730143025,Create Case,second test\n",
            encoding="utf-8",
        )

        naming, flows = _parse_csv_doc(doc)

        assert naming is not None
        assert naming.prefix == "AutoTest"
        assert naming.unique_strategy == "timestamp"

    def test_extracts_flows_from_column(self, tmp_path):
        doc = tmp_path / "tests.csv"
        doc.write_text(
            "name,flow\n"
            "Test1,Create Case\n"
            "Test2,Edit Suite\n"
            "Test3,Create Case\n",
            encoding="utf-8",
        )

        naming, flows = _parse_csv_doc(doc)

        # Flows deduped
        flow_names = {f.name for f in flows}
        assert "Create Case" in flow_names
        assert "Edit Suite" in flow_names
        assert len(flows) == 2

    def test_returns_none_naming_when_no_prefix_pattern(self, tmp_path):
        doc = tmp_path / "tests.csv"
        doc.write_text(
            "name,flow\n"
            "test1,Create Case\n",
            encoding="utf-8",
        )

        naming, flows = _parse_csv_doc(doc)

        assert naming is None  # no "Word-123456" pattern found
        assert len(flows) == 1


# ── Merge helpers (doc wins) ───────────────────────────────────────────────

class TestMergeHelpers:
    """Doc-derived info wins on conflict."""

    def test_merge_entities_doc_wins(self):
        base = [EntityDef(name="X", id_field="old_id")]
        doc = [EntityDef(name="X", id_field="new_id")]
        merged = _merge_entities(base, doc)

        assert len(merged) == 1
        assert merged[0].id_field == "new_id"

    def test_merge_entities_no_conflict(self):
        base = [EntityDef(name="A")]
        doc = [EntityDef(name="B")]
        merged = _merge_entities(base, doc)

        assert len(merged) == 2
        assert {e.name for e in merged} == {"A", "B"}

    def test_merge_page_deps_doc_wins(self):
        base = [PageDependency(page="X", depends_on=["A"])]
        doc = [PageDependency(page="X", depends_on=["B", "C"])]
        merged = _merge_page_deps(base, doc)

        assert len(merged) == 1
        assert merged[0].depends_on == ["B", "C"]

    def test_merge_flows_doc_wins(self):
        base = [CoreFlow(name="F", priority="P3")]
        doc = [CoreFlow(name="F", priority="P1")]
        merged = _merge_flows(base, doc)

        assert len(merged) == 1
        assert merged[0].priority == "P1"


# ── infer_ontology_with_documents end-to-end ──────────────────────────────

class TestInferOntologyWithDocuments:
    """Document-assisted inference — doc info merges over source baseline."""

    def test_merges_doc_entities_over_source(self, tmp_path):
        # FE source: empty
        fe_dir = tmp_path / "fe"
        fe_dir.mkdir()
        # BE source: has one entity
        be_dir = tmp_path / "be"
        be_dir.mkdir()
        (be_dir / "TestCase.ts").write_text(
            "export class TestCase extends BaseEntity {\n"
            "  @Field() caseId: string = '';\n"
            "  @Field() caseName: string = '';\n"
            "}\n",
            encoding="utf-8",
        )
        # Document: defines a different entity
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        (docs_dir / "prd.md").write_text(
            "## Entity: ProjectPlan\n"
            "ProjectPlan contains Task\n",
            encoding="utf-8",
        )

        result = infer_ontology_with_documents(
            "my_project", str(fe_dir), str(be_dir), str(docs_dir)
        )

        # Both source-derived and doc-derived entities present
        names = {e.name for e in result.entity_hierarchy.entities}
        assert "TestCase" in names  # from source
        assert "ProjectPlan" in names  # from doc

    def test_doc_naming_overrides_default(self, tmp_path):
        fe_dir = tmp_path / "fe"
        fe_dir.mkdir()
        be_dir = tmp_path / "be"
        be_dir.mkdir()
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        # CSV doc with a different prefix
        (docs_dir / "tests.csv").write_text(
            "name\nCustomPrefix-20260730143022\n", encoding="utf-8"
        )

        result = infer_ontology_with_documents(
            "proj", str(fe_dir), str(be_dir), str(docs_dir)
        )

        assert result.test_data_naming.prefix == "CustomPrefix"

    def test_returns_baseline_when_docs_dir_absent(self, tmp_path):
        fe_dir = tmp_path / "fe"
        fe_dir.mkdir()
        be_dir = tmp_path / "be"
        be_dir.mkdir()

        result = infer_ontology_with_documents(
            "proj", str(fe_dir), str(be_dir),
            str(tmp_path / "no_docs"),
        )

        # Should still return a valid ontology (baseline inference)
        assert isinstance(result, Ontology)
        assert result.test_data_naming.prefix == "AutoTest"  # default

    def test_skips_unsupported_doc_formats(self, tmp_path, caplog):
        fe_dir = tmp_path / "fe"
        fe_dir.mkdir()
        be_dir = tmp_path / "be"
        be_dir.mkdir()
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        # Binary/visual formats — should be skipped with info log
        (docs_dir / "diagram.png").write_bytes(b"\x89PNG fake")
        (docs_dir / "spec.docx").write_bytes(b"fake docx")

        import logging
        with caplog.at_level(logging.INFO):
            result = infer_ontology_with_documents(
                "proj", str(fe_dir), str(be_dir), str(docs_dir)
            )

        assert isinstance(result, Ontology)
        # Should log skip messages
        assert any("skipped" in rec.message.lower() for rec in caplog.records)


# ── Phase 1 Task 1: Core Flow Detection from Action Buttons ──────────────

class TestClassifyAction:
    """_classify_action maps button labels to action verbs."""

    def test_create_keywords(self):
        assert _classify_action("New") == "create"
        assert _classify_action("Add Project") == "create"
        assert _classify_action("Create User") == "create"

    def test_edit_keywords(self):
        assert _classify_action("Edit") == "edit"
        assert _classify_action("Modify Record") == "edit"
        assert _classify_action("Update Profile") == "edit"

    def test_delete_keywords(self):
        assert _classify_action("Delete Row") == "delete"
        assert _classify_action("Remove") == "delete"

    def test_search_keywords(self):
        assert _classify_action("Search") == "search"
        assert _classify_action("Find") == "search"

    def test_filter_keywords(self):
        assert _classify_action("Filter Results") == "filter"
        assert _classify_action("Refine") == "filter"

    def test_export_keywords(self):
        assert _classify_action("Export CSV") == "export"
        assert _classify_action("Download") == "export"

    def test_non_action_labels_return_none(self):
        """Cancel/Save/Submit/OK are not CRUD action triggers."""
        assert _classify_action("Cancel") is None
        assert _classify_action("Save") is None
        assert _classify_action("Submit") is None
        assert _classify_action("OK") is None
        assert _classify_action("Close") is None

    def test_empty_and_none_return_none(self):
        assert _classify_action("") is None
        assert _classify_action(None) is None


class TestDetectCoreFlowsFromButtons:
    """_detect_core_flows_from_buttons scans .tsx for action buttons."""

    def test_detects_create_button(self, tmp_path):
        page_file = tmp_path / "ProjectList.tsx"
        page_file.write_text(
            "export default function ProjectList() {\n"
            "  return <div><Button>New</Button></div>;\n"
            "}\n",
            encoding="utf-8",
        )
        flows = _detect_core_flows_from_buttons(tmp_path)

        assert len(flows) == 1
        flow = flows[0]
        assert flow.action == "create"
        assert flow.entity == "Project"  # ProjectList → strip "List"
        assert flow.ui_selector == "New"
        assert flow.pages == ["ProjectList"]
        assert flow.priority == "P3"
        assert flow.name == "Create Project"

    def test_detects_multiple_action_buttons(self, tmp_path):
        page_file = tmp_path / "TestCaseList.tsx"
        page_file.write_text(
            "<Button>New</Button>"
            "<Button>Edit</Button>"
            "<Button>Delete</Button>"
            "<Button>Search</Button>",
            encoding="utf-8",
        )
        flows = _detect_core_flows_from_buttons(tmp_path)

        actions = {f.action for f in flows}
        assert actions == {"create", "edit", "delete", "search"}
        for f in flows:
            assert f.entity == "TestCase"  # TestCaseList → strip "List"
            assert f.pages == ["TestCaseList"]

    def test_dedups_same_entity_action_page(self, tmp_path):
        """Two create-class buttons on the same page → one core_flow."""
        page_file = tmp_path / "UserList.tsx"
        page_file.write_text(
            "<Button>Add User</Button>"
            "<Button>New User</Button>",
            encoding="utf-8",
        )
        flows = _detect_core_flows_from_buttons(tmp_path)

        create_flows = [f for f in flows if f.action == "create"]
        assert len(create_flows) == 1  # deduped by (entity, action, page)

    def test_returns_empty_when_dir_absent(self, tmp_path):
        flows = _detect_core_flows_from_buttons(tmp_path / "no_such_dir")
        assert flows == []

    def test_skips_node_modules_and_test_files(self, tmp_path):
        nm_dir = tmp_path / "node_modules" / "lib"
        nm_dir.mkdir(parents=True)
        (nm_dir / "Bad.tsx").write_text("<Button>New</Button>", encoding="utf-8")
        (tmp_path / "Page.test.tsx").write_text("<Button>New</Button>", encoding="utf-8")

        flows = _detect_core_flows_from_buttons(tmp_path)
        assert flows == []

    def test_skips_non_ascii_labels(self, tmp_path):
        page_file = tmp_path / "ProjectList.tsx"
        page_file.write_text("<Button>新建</Button>", encoding="utf-8")

        flows = _detect_core_flows_from_buttons(tmp_path)
        assert flows == []

    def test_skips_non_action_buttons(self, tmp_path):
        """Cancel/Save/OK are not CRUD triggers → no core_flows."""
        page_file = tmp_path / "ProjectList.tsx"
        page_file.write_text(
            "<Button>Cancel</Button><Button>Save</Button><Button>OK</Button>",
            encoding="utf-8",
        )
        flows = _detect_core_flows_from_buttons(tmp_path)
        assert flows == []

    def test_uses_parent_dir_for_index_file(self, tmp_path):
        page_dir = tmp_path / "SuiteDetail"
        page_dir.mkdir()
        (page_dir / "index.tsx").write_text("<Button>Add</Button>", encoding="utf-8")

        flows = _detect_core_flows_from_buttons(tmp_path)
        assert len(flows) == 1
        assert flows[0].entity == "Suite"  # SuiteDetail → strip "Detail"
        assert flows[0].pages == ["SuiteDetail"]


# ── Phase 1 Task 2: Cross-Object Flow Detection ──────────────────────────

class TestDetectRouteParamRelationships:
    """_detect_route_param_relationships detects useParams/searchParams."""

    def test_detects_use_params_suite_id(self, tmp_path):
        page_file = tmp_path / "CaseDetail.tsx"
        page_file.write_text(
            "const { suiteId } = useParams<{ suiteId: string }>();\n",
            encoding="utf-8",
        )
        flows = _detect_route_param_relationships(tmp_path)

        assert len(flows) == 1
        assert flows[0].parent_entity == "Suite"
        assert flows[0].child_entity == "Case"  # CaseDetail → strip "Detail"
        assert flows[0].detection_source == "route_param"
        assert flows[0].id == "suite_to_case"
        assert flows[0].parent_page == "SuiteList"
        assert flows[0].child_page == "CaseDetail"

    def test_detects_search_params_get(self, tmp_path):
        page_file = tmp_path / "TaskDetail.tsx"
        page_file.write_text(
            "const caseId = searchParams.get('caseId');\n",
            encoding="utf-8",
        )
        flows = _detect_route_param_relationships(tmp_path)

        assert len(flows) == 1
        assert flows[0].parent_entity == "Case"
        assert flows[0].child_entity == "Task"  # TaskDetail → strip "Detail"
        assert flows[0].detection_source == "route_param"

    def test_skips_self_reference(self, tmp_path):
        """SuiteList reads suiteId → parent=Suite, child=Suite → self-ref skipped."""
        page_file = tmp_path / "SuiteList.tsx"
        page_file.write_text(
            "const { suiteId } = useParams<{ suiteId: string }>();\n",
            encoding="utf-8",
        )
        flows = _detect_route_param_relationships(tmp_path)
        assert flows == []

    def test_returns_empty_when_dir_absent(self, tmp_path):
        flows = _detect_route_param_relationships(tmp_path / "no_such_dir")
        assert flows == []


class TestDetectForeignKeyRelationships:
    """_detect_foreign_key_relationships detects C# entity FK properties."""

    def test_detects_fk_relationship(self, tmp_path):
        ent_file = tmp_path / "Entities.cs"
        ent_file.write_text(
            "public class TestCaseEntity : BaseExtensionEntity\n"
            "{\n"
            "  public int SuiteId { get; set; }\n"
            "  public string CaseName { get; set; }\n"
            "}\n"
            "public class SuiteEntity : BaseExtensionEntity\n"
            "{\n"
            "  public int SuiteId { get; set; }\n"
            "  public string SuiteName { get; set; }\n"
            "}\n",
            encoding="utf-8",
        )
        flows = _detect_foreign_key_relationships(tmp_path)

        # TestCaseEntity has FK SuiteId → parent=Suite, child=TestCase
        # SuiteEntity has SuiteId but it's a self-reference → skipped
        assert len(flows) == 1
        assert flows[0].parent_entity == "Suite"
        assert flows[0].child_entity == "TestCase"
        assert flows[0].detection_source == "foreign_key"
        assert flows[0].id == "suite_to_test_case"

    def test_returns_empty_when_dir_absent(self, tmp_path):
        flows = _detect_foreign_key_relationships(tmp_path / "no_such_dir")
        assert flows == []


class TestDetectNavigationChainRelationships:
    """_detect_navigation_chain_relationships detects navigate(path, {state})."""

    def test_detects_navigate_with_state(self, tmp_path):
        page_file = tmp_path / "SuiteList.tsx"
        page_file.write_text(
            "navigate('/cases', { state: { suiteId } });\n",
            encoding="utf-8",
        )
        flows = _detect_navigation_chain_relationships(tmp_path)

        assert len(flows) == 1
        assert flows[0].parent_entity == "Suite"
        assert flows[0].detection_source == "navigation_chain"
        assert flows[0].parent_page == "SuiteList"

    def test_returns_empty_when_dir_absent(self, tmp_path):
        flows = _detect_navigation_chain_relationships(tmp_path / "no_such_dir")
        assert flows == []


class TestMergeCrossObjectFlows:
    """merge_cross_object_flows deduplicates by parent-child pair."""

    def test_merges_same_pair_from_multiple_sources(self):
        flow1 = CrossObjectFlow(
            id="suite_to_testcase",
            parent_entity="Suite",
            child_entity="TestCase",
            detection_source="route_param",
            detection_detail="useParams<{suiteId}>() in CaseDetail.tsx",
            parent_page="SuiteList",
            child_page="CaseDetail",
        )
        flow2 = CrossObjectFlow(
            id="suite_to_testcase",
            parent_entity="Suite",
            child_entity="TestCase",
            detection_source="foreign_key",
            detection_detail="FK field 'SuiteId' in TestCaseEntity",
            parent_page="",
            child_page="",
        )
        merged = merge_cross_object_flows([flow1], [flow2])

        assert len(merged) == 1
        # Multiple sources → detection_source is a sorted list
        assert merged[0].detection_source == ["foreign_key", "route_param"]
        # detection_detail concatenated with " | "
        assert "useParams" in merged[0].detection_detail
        assert "FK field" in merged[0].detection_detail
        assert " | " in merged[0].detection_detail
        # parent_page/child_page prefer first non-empty
        assert merged[0].parent_page == "SuiteList"
        assert merged[0].child_page == "CaseDetail"

    def test_keeps_different_pairs_separate(self):
        flow1 = CrossObjectFlow(
            id="suite_to_testcase",
            parent_entity="Suite",
            child_entity="TestCase",
            detection_source="route_param",
        )
        flow2 = CrossObjectFlow(
            id="project_to_suite",
            parent_entity="Project",
            child_entity="Suite",
            detection_source="foreign_key",
        )
        merged = merge_cross_object_flows([flow1], [flow2])

        assert len(merged) == 2
        ids = {f.id for f in merged}
        assert ids == {"suite_to_testcase", "project_to_suite"}

    def test_single_source_stays_as_string(self):
        flow = CrossObjectFlow(
            id="suite_to_testcase",
            parent_entity="Suite",
            child_entity="TestCase",
            detection_source="route_param",
        )
        merged = merge_cross_object_flows([flow])

        assert len(merged) == 1
        assert merged[0].detection_source == "route_param"  # string, not list

    def test_empty_input_returns_empty(self):
        merged = merge_cross_object_flows([], [])
        assert merged == []

    def test_sorted_by_id_for_deterministic_output(self):
        flow_b = CrossObjectFlow(
            id="zeta_to_beta",
            parent_entity="Zeta",
            child_entity="Beta",
            detection_source="route_param",
        )
        flow_a = CrossObjectFlow(
            id="alpha_to_gamma",
            parent_entity="Alpha",
            child_entity="Gamma",
            detection_source="route_param",
        )
        merged = merge_cross_object_flows([flow_b, flow_a])
        assert [f.id for f in merged] == ["alpha_to_gamma", "zeta_to_beta"]
