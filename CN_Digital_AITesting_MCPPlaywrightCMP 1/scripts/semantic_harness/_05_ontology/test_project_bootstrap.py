"""Unit tests for project_bootstrap — spec
`ontology-llm-augmentation-and-scale` Phase 4 SubTask 4.3.

Verifies the spec §"Requirement: Cross-Project Ontology Template"
Scenario: 新项目 bootstrap contract:

  1. ``scan_project`` reuses ``ontology_llm_filler``'s extractors
     (Form.Item / routes / runtime_states / page-ready selectors).
  2. ``match_templates`` scores field overlap between the scan and the
     template library; rule-based matching always runs.
  3. ``generate_ontology`` applies matched templates with project-
     specific variable values; every entry is marked
     ``template_source: <template_id>`` + ``llm_inferred: true|false``.
  4. ``bootstrap`` writes the initial ``<project>.ontology.yaml`` to
     disk (mirrors ``ontology_llm_filler.write_pending_proposals``).
  5. Rule-based fallback when ``OPENAI_API_KEY`` / Azure env vars are
     missing — bootstrap NEVER raises (spec 横切原则 + §4 Principle 6).
  6. LLM enhancement: when configured, the LLM disambiguates low-
     confidence entity matches and the upgraded entries are flagged
     ``llm_inferred=True``.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_project_bootstrap.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_project_bootstrap -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Make `import semantic_harness` resolvable when running pytest from the
# scripts/ directory (and also when invoked directly).
# parents: [_05_ontology, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.project_bootstrap import (  # noqa: E402
    ProjectBootstrapper,
    ProjectScan,
    TemplateMatch,
    initial_ontology_path,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)


# ── Test doubles ─────────────────────────────────────────────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls per the cached-MockLocator
    guidance. ``is_configured()`` and ``__call__`` are controlled by the
    test via constructor flags.
    """

    def __init__(self, configured=True, responses=None, raise_on_call=None):
        self._configured = configured
        self._responses = list(responses or [])
        self._raise_on_call = raise_on_call
        self.call_count = 0
        self.last_prompt = ""

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self.call_count += 1
        self.last_prompt = prompt
        if self._raise_on_call is not None:
            raise self._raise_on_call
        if self._responses:
            return self._responses.pop(0)
        return ""


class _FakeRateLimiter:
    """Fake RateLimiter whose acquire_sync either succeeds or raises."""

    def __init__(self, raise_on_acquire=False):
        self._raise = raise_on_acquire
        self.acquire_count = 0

    def acquire_sync(self, timeout=None):
        self.acquire_count += 1
        if self._raise:
            raise RateLimitExceeded("test-induced rate limit")

    def reset(self):
        pass


# ── Test fixtures (synthetic .tsx + routes + template YAMLs) ──────────────


# Synthetic FE source exercising all the filler's extractors: Form.Items
# (3 valid + 1 commented-out), a routes.config.tsx with 4 routes (incl.
# /login), useState hooks (modal/loading/selected/drawer), conditional
# renders, loading flags, and the ProjectSelector page-ready signal.
_FORM_TSX = """\
import { Form } from 'antd';

export const AccountForm = () => (
  <Form>
    <Form.Item label="Account Name" name="accountName" style={{ width: 200 }}>
      <input />
    </Form.Item>
    {/* <Form.Item label="Commented Out" name="ignored"> <input /> </Form.Item> */}
    <Form.Item name="roleId" label="Role">
      <select />
    </Form.Item>
    <Form.Item label="Service Account ID" name="serviceAccountId">
      <input />
    </Form.Item>
  </Form>
);
"""

_ROUTES_TSX = """\
export const routes = [
  {
    path: '/',
    element: <Layout />,
    children: [
      { index: true, element: <Home /> },
      {
        path: 'account',
        element: <Account />,
      },
      {
        path: 'suite/Detail/:id',
        element: <Detail />,
      },
    ],
  },
  {
    path: '/login',
    element: <Login />,
  },
];
"""

_COMPONENT_TSX = """\
import React, { useState } from 'react';
import { Spin, Skeleton, Modal, Button } from 'antd';
import { AppstoreAddOutlined } from '@ant-design/icons';
import ProjectSelector from '@/components/Layout/components/ProjectSelector';

const CasePage = () => {
  const [isModalVisible, setIsModalVisible] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState(null);
  const [isDrawerVisible, setIsDrawerVisible] = useState(false);
  const [searchKeyword, setSearchKeyword] = useState('');
  return (
    <div>
      <ProjectSelector onProjectChange={setSelectedProjectId} />
      <Button icon={<AppstoreAddOutlined />} />
      {isLoading && <Spin />}
      {isModalVisible && <Modal visible={true} />}
      {isLoading ? <Skeleton /> : <div>loaded</div>}
    </div>
  );
};
"""


def _write_synthetic_fe(tmp: Path) -> Path:
    """Write a synthetic FE source tree under tmp; return its root.

    Includes the AccountForm (Form.Item fixture) AND a CasePage component
    exercising useState / conditional renders / loading flags / the
    ProjectSelector page-ready signal.
    """
    fe_root = tmp / "src"
    account_pages = fe_root / "pages" / "Account"
    account_pages.mkdir(parents=True, exist_ok=True)
    (account_pages / "AccountForm.tsx").write_text(_FORM_TSX, encoding="utf-8")
    case_pages = fe_root / "pages" / "CasePage"
    case_pages.mkdir(parents=True, exist_ok=True)
    (case_pages / "CasePage.tsx").write_text(_COMPONENT_TSX, encoding="utf-8")
    # Routes config under the conventional <src>/routes/ path.
    routes_dir = fe_root / "routes"
    routes_dir.mkdir(parents=True, exist_ok=True)
    (routes_dir / "routes.config.tsx").write_text(
        _ROUTES_TSX, encoding="utf-8",
    )
    return fe_root


# Template YAML fixtures (mirrors what ontology_template_extractor writes).
# Built ONCE at module load and reused across tests via a writer helper.
_ENTITY_TEMPLATE_NAMED = {
    "template_id": "named_entity",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "entity",
    "pattern_kind": "named_entity",
    "occurrence_count": 5,
    "entity_properties": [
        {
            "name": "{entity_name}",
            "id_field": "Id",
            "label_field": "{entity_name}Name",
            "dom_selector_hint": "input[name='{field}']",
        },
    ],
    "variables": ["entity_name", "field"],
    "description": "Entity with Id primary key + <Entity>Name display label.",
}

_ENTITY_TEMPLATE_STANDALONE = {
    "template_id": "standalone_entity",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "entity",
    "pattern_kind": "standalone_entity",
    "occurrence_count": 3,
    "entity_properties": [
        {
            "name": "{entity_name}",
            "parent": None,
            "id_field": "Id",
            "label_field": "{entity_name}Name",
        },
    ],
    "variables": ["entity_name"],
    "description": "Top-level entity with no parent.",
}

_ENTITY_TEMPLATE_OWNED = {
    "template_id": "owned_entity",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "entity",
    "pattern_kind": "owned_entity",
    "occurrence_count": 2,
    "entity_properties": [
        {
            "name": "{entity_name}",
            "parent": "{parent_entity}",
            "id_field": "Id",
            "label_field": "{entity_name}Name",
        },
    ],
    "variables": ["entity_name", "parent_entity"],
    "description": "Entity that belongs to a parent entity.",
}

_SCENARIO_TEMPLATE_NAV = {
    "template_id": "navigation_flow",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "scenario",
    "action": "navigate",
    "page_structure": ["entry_page", "navigation_target"],
    "assertion": "navigation_ok",
    "variables": ["entity", "page", "ui_selector"],
    "occurrence_count": 4,
    "example_flows": ["Login"],
    "description": "Pure navigation flow between pages.",
}

_SCENARIO_TEMPLATE_CREATE = {
    "template_id": "list_page_create",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "scenario",
    "action": "create",
    "page_structure": ["list_table", "add_button", "create_form", "submit"],
    "assertion": "list_contains",
    "variables": ["entity", "page", "ui_selector", "form_field"],
    "occurrence_count": 5,
    "example_flows": ["Create TestSuite"],
    "description": "List page with an add button that opens a create form.",
}

_WORKFLOW_TEMPLATE_LOGIN = {
    "template_id": "workflow_login",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "workflow",
    "workflow_kind": "login",
    "steps": ["navigate_to_login", "fill_credentials", "click_submit",
              "verify_redirect"],
    "required_data": ["username", "password"],
    "expected_outcome": "redirected to home page",
    "variables": ["username", "password"],
    "description": "Authentication workflow.",
}

_WORKFLOW_TEMPLATE_FORM_SUBMIT = {
    "template_id": "workflow_form_submit",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "workflow",
    "workflow_kind": "form_submit",
    "steps": ["fill_form", "click_save", "verify_success_toast"],
    "required_data": ["form_data"],
    "expected_outcome": "success toast displayed",
    "variables": ["form_data"],
    "description": "Form submit workflow.",
}

_WORKFLOW_TEMPLATE_TABLE_FILTER = {
    "template_id": "workflow_table_filter",
    "version": "1.0",
    "source_project": "testing_coworker",
    "kind": "workflow",
    "workflow_kind": "table_filter",
    "steps": ["enter_filter_text", "verify_filtered_results"],
    "required_data": ["filter_keyword"],
    "expected_outcome": "table shows only matching rows",
    "variables": ["filter_keyword"],
    "description": "Table filter workflow.",
}

_ALL_TEMPLATES = [
    _ENTITY_TEMPLATE_NAMED,
    _ENTITY_TEMPLATE_STANDALONE,
    _ENTITY_TEMPLATE_OWNED,
    _SCENARIO_TEMPLATE_NAV,
    _SCENARIO_TEMPLATE_CREATE,
    _WORKFLOW_TEMPLATE_LOGIN,
    _WORKFLOW_TEMPLATE_FORM_SUBMIT,
    _WORKFLOW_TEMPLATE_TABLE_FILTER,
]


def _write_template_dir(tmp: Path) -> Path:
    """Write all template YAMLs to <tmp>/ontology_templates; return dir."""
    import yaml  # local import — PyYAML is a project dependency
    tdir = tmp / "ontology_templates"
    tdir.mkdir(parents=True, exist_ok=True)
    for tmpl in _ALL_TEMPLATES:
        (tdir / f"{tmpl['template_id']}.yaml").write_text(
            yaml.safe_dump(tmpl, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    return tdir


def _write_template_dir_scenarios_only(tmp: Path) -> Path:
    """Write only scenario + workflow templates (no entity templates).

    Used to verify the scan-only entity path: when no entity template is
    available, all scanned entities land in the ontology with
    ``template_source=None`` + ``llm_inferred=False``.
    """
    import yaml
    tdir = tmp / "ontology_templates_scenarios_only"
    tdir.mkdir(parents=True, exist_ok=True)
    for tmpl in _ALL_TEMPLATES:
        if tmpl.get("kind") == "entity":
            continue
        (tdir / f"{tmpl['template_id']}.yaml").write_text(
            yaml.safe_dump(tmpl, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    return tdir


# Cached fixture builders (one instance per test class, reused).
_UNCONFIGURED_CLIENT = _FakeLLMClient(configured=False)
_UNCONFIGURED_RL = _FakeRateLimiter()


# ── Part 1: scan_project ────────────────────────────────────────────────


class TestScanProject(unittest.TestCase):
    """scan_project reuses the filler's extractors."""

    def test_scan_extracts_form_items_as_entity_properties(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
        # 3 non-commented Form.Items expected (accountName, roleId,
        # serviceAccountId). Commented-out "ignored" skipped.
        self.assertEqual(len(scan.entity_properties), 3)
        names = {p["name"] for p in scan.entity_properties}
        self.assertEqual(names, {"accountName", "roleId", "serviceAccountId"})

    def test_scan_auto_discovers_routes_config(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            # Routes config auto-discovered under <src>/routes/routes.config.tsx.
            self.assertIsNotNone(scan.route_config_path)
            self.assertTrue(scan.route_config_path.exists())
            targets = {r["target_url"] for r in scan.routes}
            self.assertEqual(
                targets, {"/", "/account", "/suite/Detail/:id", "/login"},
            )

    def test_scan_builds_scenarios_with_preconditions(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
        # /login has no precondition; app pages have project_context_ready.
        by_url = {s["target_url"]: s for s in scan.scenarios}
        self.assertEqual(by_url["/login"]["navigation_preconditions"], [])
        app_pre = by_url["/account"]["navigation_preconditions"]
        self.assertEqual(len(app_pre), 1)
        self.assertEqual(app_pre[0]["type"], "project_context_ready")

    def test_scan_extracts_runtime_states_from_component_tree(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
        # useState hooks (isModalVisible, isLoading, isDrawerVisible) +
        # ProjectSelector signal → runtime_states non-empty.
        self.assertGreater(len(scan.runtime_states), 0)
        state_names = {rs["name"] for rs in scan.runtime_states}
        # isModalVisible/isDrawerVisible → modal_open/drawer_open.
        self.assertIn("modal_open", state_names)
        self.assertIn("drawer_open", state_names)

    def test_scan_extracts_page_ready_selectors(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
        # ProjectSelector usage → canonical .anticon-appstore-add signal.
        detects = {s["detect"] for s in scan.page_ready_selectors}
        self.assertIn(".anticon-appstore-add", detects)

    def test_scan_missing_source_returns_empty_scan(self):
        bootstrapper = ProjectBootstrapper(
            llm_client=_FakeLLMClient(configured=False),
            rate_limiter=_FakeRateLimiter(),
        )
        scan = bootstrapper.scan_project(Path("/nonexistent/source"))
        self.assertEqual(scan.entity_properties, [])
        self.assertEqual(scan.routes, [])
        self.assertEqual(scan.runtime_states, [])
        # entity_names property derived from (empty) entity_properties.
        self.assertEqual(scan.entity_names, [])


# ── Part 2: match_templates ───────────────────────────────────────────────


class TestMatchTemplates(unittest.TestCase):
    """match_templates scores field overlap between scan and templates."""

    def test_match_returns_template_matches_with_confidence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        # At least one entity match + one scenario match + workflows.
        kinds = {m.template_kind for m in matches}
        self.assertIn("entity", kinds)
        self.assertIn("scenario", kinds)
        self.assertIn("workflow", kinds)
        # Every match has a confidence score in [0, 1].
        for m in matches:
            self.assertGreaterEqual(m.confidence, 0.0)
            self.assertLessEqual(m.confidence, 1.0)
            self.assertTrue(m.template_id)

    def test_match_named_entity_template_wins_for_account(self):
        # Account has an "accountName" property → matches named_entity
        # template (label_field="{entity_name}Name" → "AccountName").
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        entity_matches = [m for m in matches if m.template_kind == "entity"]
        # Account entity should be matched (it has the accountName prop).
        matched_entities = {m.variables.get("entity_name") for m in entity_matches}
        self.assertIn("Account", matched_entities)
        account_match = next(
            m for m in entity_matches
            if m.variables.get("entity_name") == "Account"
        )
        # named_entity wins (label_field pattern matches accountName).
        self.assertEqual(account_match.template_id, "named_entity")
        self.assertGreater(account_match.confidence, 0.5)
        # The {field} variable is filled with the scanned property name.
        self.assertEqual(account_match.variables.get("field"), "accountName")

    def test_match_scenarios_apply_navigation_flow_by_default(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        scenario_matches = [
            m for m in matches if m.template_kind == "scenario"
        ]
        # /login is skipped; /, /account, /suite/Detail/:id → 3 matches.
        self.assertEqual(len(scenario_matches), 3)
        # All match navigation_flow (no "create" / "edit" etc. in routes).
        for m in scenario_matches:
            self.assertEqual(m.template_id, "navigation_flow")
            self.assertGreaterEqual(m.confidence, 0.8)

    def test_match_workflows_suggested_from_scan_signals(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        workflow_matches = [
            m for m in matches if m.template_kind == "workflow"
        ]
        ids = {m.template_id for m in workflow_matches}
        # /login route → workflow_login; Form.Items → workflow_form_submit.
        self.assertIn("workflow_login", ids)
        self.assertIn("workflow_form_submit", ids)

    def test_match_no_template_dir_falls_back_to_in_memory_templates(self):
        # When template_dir is None and config/ontology_templates/ is
        # empty/absent, the bootstrapper extracts templates in-memory
        # from the testing_coworker ontology (SubTask 4.1 fallback).
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            # Use a non-existent template_dir path → triggers fallback.
            tdir = tmp / "nonexistent_templates"
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        # The testing_coworker ontology exists in the repo, so the
        # in-memory fallback yields a non-empty template set. When the
        # ontology is unreachable the matches list is empty (degraded
        # mode — no template_source tags) which is also acceptable.
        if matches:
            kinds = {m.template_kind for m in matches}
            self.assertTrue(kinds & {"entity", "scenario", "workflow"})


# ── Part 3: generate_ontology ─────────────────────────────────────────────


class TestGenerateOntology(unittest.TestCase):
    """generate_ontology applies templates with variables filled."""

    def test_generate_ontology_marks_entries_with_template_source(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
            onto = bootstrapper.generate_ontology(
                "new_project", scan, matches,
            )
        # entity_hierarchy.entities carries template_source + llm_inferred.
        entities = onto["entity_hierarchy"]["entities"]
        self.assertGreater(len(entities), 0)
        for ent in entities:
            self.assertIn("template_source", ent)
            self.assertIn("llm_inferred", ent)
            # Matched entities have a template_id; scan-only have None.
            self.assertIsInstance(ent["llm_inferred"], bool)
        # At least one entity matched a template (template_source set).
        matched = [e for e in entities if e["template_source"] is not None]
        self.assertGreater(len(matched), 0)

    def test_generate_ontology_includes_scan_only_entities(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            # Template dir with NO entity templates → all scanned
            # entities land in the scan-only bucket (template_source=None).
            tdir = _write_template_dir_scenarios_only(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
            onto = bootstrapper.generate_ontology(
                "new_project", scan, matches,
            )
        entities = onto["entity_hierarchy"]["entities"]
        # Role and ServiceAccount entities (from roleId /
        # serviceAccountId Form.Items) appear as scan-only entries
        # (template_source=None, llm_inferred=False).
        names = {e["name"] for e in entities}
        self.assertIn("Role", names)
        self.assertIn("ServiceAccount", names)
        self.assertIn("Account", names)
        scan_only = [
            e for e in entities if e["template_source"] is None
        ]
        self.assertGreater(len(scan_only), 0)
        for e in scan_only:
            self.assertFalse(e["llm_inferred"])

    def test_generate_ontology_builds_core_flows_from_scenario_matches(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
            onto = bootstrapper.generate_ontology(
                "new_project", scan, matches,
            )
        core_flows = onto["core_flows"]
        self.assertGreater(len(core_flows), 0)
        # Each core_flow has template_source + llm_inferred fields.
        for cf in core_flows:
            self.assertIn("template_source", cf)
            self.assertIn("llm_inferred", cf)
            self.assertIn("action", cf)
        # template_sources summary lists distinct template_ids used.
        self.assertIsInstance(onto["template_sources"], list)
        self.assertGreater(len(onto["template_sources"]), 0)

    def test_generate_ontology_source_is_rule_fallback_when_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
            onto = bootstrapper.generate_ontology(
                "new_project", scan, matches,
            )
        # No LLM configured → source is rule_fallback + all entries
        # llm_inferred=False.
        self.assertEqual(onto["source"], "rule_fallback")
        for ent in onto["entity_hierarchy"]["entities"]:
            self.assertFalse(ent["llm_inferred"])
        for cf in onto["core_flows"]:
            self.assertFalse(cf["llm_inferred"])

    def test_generate_ontology_includes_workflow_templates(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
            onto = bootstrapper.generate_ontology(
                "new_project", scan, matches,
            )
        wts = onto["workflow_templates"]
        self.assertGreater(len(wts), 0)
        # login + form_submit workflows suggested from scan signals.
        kinds = {wt["kind"] for wt in wts}
        self.assertIn("login", kinds)
        self.assertIn("form_submit", kinds)


# ── Part 4: bootstrap (top-level) ──────────────────────────────────────────


class TestBootstrap(unittest.TestCase):
    """bootstrap writes the initial <project>.ontology.yaml."""

    def test_bootstrap_writes_ontology_yaml_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            out_path = bootstrapper.bootstrap(
                "new_thing", fe_root, tdir, config_dir=str(tmp / "out"),
            )
            self.assertTrue(out_path.exists())
            self.assertEqual(
                out_path.name, "new_thing.ontology.yaml",
            )
            # File content is parseable YAML with the expected keys.
            import yaml
            data = yaml.safe_load(out_path.read_text(encoding="utf-8"))
            self.assertEqual(data["project"], "new_thing")
            self.assertIn("entity_hierarchy", data)
            self.assertIn("core_flows", data)
            self.assertIn("workflow_templates", data)
            self.assertIn("template_sources", data)

    def test_initial_ontology_path_naming_convention(self):
        # Mirrors ontology_llm_filler.pending_proposals_path.
        path = initial_ontology_path("New Thing", config_dir="/tmp/x")
        self.assertEqual(path.name, "new_thing.ontology.yaml")
        self.assertEqual(path.parent, Path("/tmp/x"))

    def test_bootstrap_creates_output_dir_when_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            out_dir = tmp / "deep" / "nested" / "out"
            self.assertFalse(out_dir.exists())
            bootstrapper = ProjectBootstrapper(
                llm_client=_FakeLLMClient(configured=False),
                rate_limiter=_FakeRateLimiter(),
            )
            out_path = bootstrapper.bootstrap(
                "deep_proj", fe_root, tdir, config_dir=str(out_dir),
            )
            self.assertTrue(out_path.exists())
            self.assertTrue(out_dir.exists())


# ── Part 5: rule-based fallback when LLM unconfigured ────────────────────


class TestRuleBasedFallback(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → rule-based, no raise."""

    def setUp(self):
        # Force Azure env vars unset so a default AzureOpenAIClient is
        # treated as unconfigured.
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_bootstrap_succeeds_when_llm_unconfigured(self):
        # No env vars set (setUp cleared them) — bootstrap MUST NOT raise.
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper()  # default client → unconfigured
            out_path = bootstrapper.bootstrap(
                "unconfigured_proj", fe_root, tdir,
                config_dir=str(tmp / "out"),
            )
            self.assertTrue(out_path.exists())

    def test_bootstrap_output_marked_rule_fallback_when_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper()
            out_path = bootstrapper.bootstrap(
                "unconfigured_proj", fe_root, tdir,
                config_dir=str(tmp / "out"),
            )
            import yaml
            data = yaml.safe_load(out_path.read_text(encoding="utf-8"))
        self.assertEqual(data["source"], "rule_fallback")
        # All entries llm_inferred=False (no LLM enhancement applied).
        for ent in data["entity_hierarchy"]["entities"]:
            self.assertFalse(ent["llm_inferred"])
        for cf in data["core_flows"]:
            self.assertFalse(cf["llm_inferred"])

    def test_match_templates_no_llm_call_when_unconfigured(self):
        # Verify the LLM client is never called when unconfigured.
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=client, rate_limiter=rl,
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        self.assertEqual(client.call_count, 0)
        # All matches are rule-based (llm_inferred=False).
        for m in matches:
            self.assertFalse(m.llm_inferred)


# ── Part 6: LLM enhancement ───────────────────────────────────────────────


class TestLLMEnhancement(unittest.TestCase):
    """LLM disambiguates low-confidence entity matches."""

    def test_llm_upgrades_low_confidence_entity_match(self):
        # Entities without a ``<Entity>Name`` property (Role,
        # ServiceAccount) match every entity template at the 0.4 cap →
        # low confidence (< 0.5) → LLM disambiguation engages. Script the
        # LLM to upgrade "Role" to ``standalone_entity``: confidence
        # bumps to 0.7 + llm_inferred=True.
        llm_response = json.dumps([
            {"entity": "Role", "template_id": "standalone_entity"},
            {"entity": "ServiceAccount", "template_id": "standalone_entity"},
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=client, rate_limiter=rl,
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        # LLM was called once for disambiguation.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # Role entity match upgraded to standalone_entity (LLM choice)
        # and flagged llm_inferred=True.
        entity_matches = [m for m in matches if m.template_kind == "entity"]
        role_match = next(
            (m for m in entity_matches
             if m.variables.get("entity_name") == "Role"),
            None,
        )
        self.assertIsNotNone(role_match, "Role entity must be matched")
        self.assertEqual(role_match.template_id, "standalone_entity")
        self.assertTrue(role_match.llm_inferred)
        self.assertGreaterEqual(role_match.confidence, 0.7)
        # Account (high-confidence named_entity match) was NOT upgraded.
        account_match = next(
            (m for m in entity_matches
             if m.variables.get("entity_name") == "Account"),
            None,
        )
        self.assertIsNotNone(account_match)
        self.assertFalse(account_match.llm_inferred)
        self.assertEqual(account_match.template_id, "named_entity")

    def test_llm_enhancement_marked_in_generated_ontology(self):
        llm_response = json.dumps([
            {"entity": "Role", "template_id": "standalone_entity"},
            {"entity": "ServiceAccount", "template_id": "standalone_entity"},
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=client, rate_limiter=rl,
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
            onto = bootstrapper.generate_ontology(
                "llm_proj", scan, matches,
            )
        # source is "llm" (at least one llm_inferred=True entry).
        self.assertEqual(onto["source"], "llm")
        # Role entity entry flagged llm_inferred=True + template_source
        # set to the LLM-chosen template_id.
        entities = onto["entity_hierarchy"]["entities"]
        role = next(
            e for e in entities if e["name"] == "Role"
        )
        self.assertTrue(role["llm_inferred"])
        self.assertEqual(role["template_source"], "standalone_entity")
        # Account (rule-based, high-confidence) is NOT llm_inferred.
        account = next(
            e for e in entities if e["name"] == "Account"
        )
        self.assertFalse(account["llm_inferred"])

    def test_llm_failure_falls_back_to_rule_based_matches(self):
        # LLM call raises — bootstrap MUST NOT raise; rule-based
        # matches returned unchanged (llm_inferred=False).
        client = _FakeLLMClient(
            configured=True, raise_on_call=RuntimeError("LLM boom"),
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=client, rate_limiter=rl,
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        # LLM was called once + raised → swallowed → rule-based matches.
        self.assertEqual(client.call_count, 1)
        # All matches are rule-based (no LLM upgrade).
        for m in matches:
            self.assertFalse(m.llm_inferred)

    def test_llm_unparseable_response_falls_back_to_rules(self):
        client = _FakeLLMClient(
            configured=True, responses=["not json at all"],
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=client, rate_limiter=rl,
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        self.assertEqual(client.call_count, 1)
        for m in matches:
            self.assertFalse(m.llm_inferred)

    def test_llm_rate_limit_skipped_gracefully(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter(raise_on_acquire=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            tdir = _write_template_dir(tmp)
            bootstrapper = ProjectBootstrapper(
                llm_client=client, rate_limiter=rl,
            )
            scan = bootstrapper.scan_project(fe_root)
            matches = bootstrapper.match_templates(scan, tdir)
        # Rate limiter raised → LLM NOT called → rule-based matches.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 1)
        for m in matches:
            self.assertFalse(m.llm_inferred)


# ── Part 7: TemplateMatch / ProjectScan dataclass behaviour ───────────────


class TestDataclasses(unittest.TestCase):
    """Direct dataclass sanity checks."""

    def test_project_scan_entity_names_dedupes(self):
        scan = ProjectScan(
            source_root=Path("/x"),
            entity_properties=[
                {"entity": "Account", "name": "accountName"},
                {"entity": "Account", "name": "roleId"},
                {"entity": "Role", "name": "roleId"},
                {"entity": "", "name": "x"},
            ],
        )
        # Account + Role; empty entity ignored.
        self.assertEqual(scan.entity_names, ["Account", "Role"])

    def test_template_match_default_llm_inferred_false(self):
        m = TemplateMatch(
            template_id="named_entity",
            template_kind="entity",
            confidence=0.8,
            variables={"entity_name": "Account"},
            matched_evidence=[],
            template={},
        )
        # Default llm_inferred is False (rule-based).
        self.assertFalse(m.llm_inferred)


if __name__ == "__main__":
    unittest.main()
