"""Unit tests for ontology_llm_filler — spec `ontology-llm-augmentation-and-scale`
Phase 1 SubTask 1.1.

Verifies the spec §横切原则 (cross-cutting fallback) contract:

  1. Rule-based entity_properties extraction from ``<Form.Item>`` scans
     (the LLM-free fallback path).
  2. Rule-based scenarios extraction (target_url + navigation_preconditions)
     from ``routes.config.tsx``.
  3. LLM path: when ``AzureOpenAIClient.is_configured()`` is True and the
     call succeeds, LLM output is used and entries are marked
     ``llm_inferred: true``.
  4. Fallback when the LLM API key is missing (``is_configured()`` False):
     returns rule-based proposals marked ``llm_inferred: false`` — NEVER
     raises (spec 横切原则 + §4 Principle 6).
  5. Fallback on rate-limit exceeded / empty LLM response / unparseable
     JSON — returns rule-based proposals marked ``llm_inferred: false``.
  6. ``write_pending_proposals`` writes ``ontology_updates_pending.yaml``
     (NEVER ``ontology.yaml``).
  7. Smoke test against the real testing_coworker frontend source
     (CN_Digital_AITesting_MCPPlaywrightWeb/src) — skipped when absent.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_ontology_llm_filler.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_ontology_llm_filler -v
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

# Repo root (parents[4] = codenew) for locating the real frontend source.
_REPO_ROOT = Path(__file__).resolve().parents[4]
_REAL_FE_SRC = _REPO_ROOT / "CN_Digital_AITesting_MCPPlaywrightWeb" / "src"
_REAL_ROUTE_CFG = _REAL_FE_SRC / "routes" / "routes.config.tsx"

from semantic_harness._05_ontology.ontology_llm_filler import (  # noqa: E402
    LLMConfigError,
    _camel_to_kebab,
    _derive_state_name,
    _extract_conditional_renders,
    _extract_form_items,
    _extract_loading_states,
    _extract_page_ready_selectors,
    _extract_routes,
    _extract_state_hooks,
    _icon_to_detect_expr,
    _infer_detect_hints,
    _rule_based_precondition,
    _rule_based_runtime_states,
    _rule_based_scenarios,
    generate_proposals,
    infer_entity_properties,
    infer_navigation_preconditions,
    infer_runtime_states,
    infer_scenarios,
    pending_proposals_path,
    write_pending_proposals,
)
from semantic_harness._00_common.llm_rate_limiter import (  # noqa: E402
    RateLimitExceeded,
)


# ── Test doubles ──────────────────────────────────────────────────────────


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls (per the cached-MockLocator
    guidance: avoid returning new instances so call counts persist on the
    same object). ``is_configured()`` and ``__call__`` are controlled by
    the test via constructor flags.
    """

    def __init__(self, configured=True, responses=None, raise_on_call=None):
        self._configured = configured
        # responses: list of strings returned on successive __call__s.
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


# ── Test fixtures (synthetic .tsx + routes) ────────────────────────────────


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

# Synthetic component tree exercising the SubTask 1.2 extractors:
# useState hooks (modal/loading/selected/drawer/plain), conditional
# renders (short-circuit + ternary), loading flags (isLoading/Spin/
# Skeleton), and the ProjectSelector + AppstoreAddOutlined page-ready
# signal that renders to ``.anticon-appstore-add``.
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
    """Write a synthetic FE source tree under tmp and return its root.

    Includes the AccountForm (Form.Item fixture) AND a CasePage component
    exercising useState / conditional renders / loading flags / the
    ProjectSelector page-ready signal (SubTask 1.2).
    """
    fe_root = tmp / "src"
    account_pages = fe_root / "pages" / "Account"
    account_pages.mkdir(parents=True, exist_ok=True)
    (account_pages / "AccountForm.tsx").write_text(_FORM_TSX, encoding="utf-8")
    case_pages = fe_root / "pages" / "CasePage"
    case_pages.mkdir(parents=True, exist_ok=True)
    (case_pages / "CasePage.tsx").write_text(_COMPONENT_TSX, encoding="utf-8")
    return fe_root


def _write_synthetic_routes(tmp: Path) -> Path:
    """Write a synthetic routes.config.tsx under tmp and return its path."""
    routes_path = tmp / "routes" / "routes.config.tsx"
    routes_path.parent.mkdir(parents=True, exist_ok=True)
    routes_path.write_text(_ROUTES_TSX, encoding="utf-8")
    return routes_path


# ── Part 1: rule-based extractors (no LLM) ─────────────────────────────────


class TestRuleBasedExtractors(unittest.TestCase):
    """Rule-based Form.Item + route extraction (the LLM-free fallback)."""

    def test_extract_form_items_finds_label_and_name(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            items = _extract_form_items(fe_root)
        # Three non-commented Form.Items expected.
        self.assertEqual(len(items), 3)
        names = {it["name"] for it in items}
        self.assertEqual(names, {"accountName", "roleId", "serviceAccountId"})
        labels = {it["dom_label"] for it in items}
        self.assertIn("Account Name", labels)
        self.assertIn("Role", labels)
        self.assertIn("Service Account ID", labels)
        # Selector hint derived from the DOM label.
        for it in items:
            self.assertEqual(
                it["dom_selector_hint"],
                f"form item[label='{it['dom_label']}']",
            )
        # Commented-out Form.Item is skipped.
        self.assertFalse(any(it["name"] == "ignored" for it in items))

    def test_extract_form_items_derives_entity_hint_from_id_suffix(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            items = _extract_form_items(fe_root)
        by_name = {it["name"]: it for it in items}
        # roleId → Role (Id stripped + capitalised).
        self.assertEqual(by_name["roleId"]["entity"], "Role")
        # serviceAccountId → ServiceAccount.
        self.assertEqual(by_name["serviceAccountId"]["entity"], "ServiceAccount")

    def test_extract_form_items_missing_dir_returns_empty(self):
        self.assertEqual(_extract_form_items(Path("/nonexistent/path")), [])

    def test_extract_routes_finds_path_element_pairs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            routes_path = _write_synthetic_routes(tmp)
            routes = _extract_routes(routes_path)
        targets = {r["target_url"] for r in routes}
        self.assertEqual(targets, {"/", "/account", "/suite/Detail/:id", "/login"})
        by_url = {r["target_url"]: r for r in routes}
        self.assertEqual(by_url["/account"]["page_name"], "Account")
        self.assertEqual(by_url["/suite/Detail/:id"]["page_name"], "Detail")

    def test_extract_routes_missing_file_returns_empty(self):
        self.assertEqual(_extract_routes(Path("/nonexistent/routes.tsx")), [])

    def test_rule_based_precondition_for_app_page(self):
        pre = _rule_based_precondition("/account")
        self.assertEqual(pre["type"], "project_context_ready")
        self.assertEqual(pre["detect"], ".anticon-appstore-add")
        self.assertEqual(pre["timeout_ms"], 5000)

    def test_rule_based_precondition_login_and_catchall_empty(self):
        self.assertEqual(_rule_based_precondition("/login"), {})
        self.assertEqual(_rule_based_precondition("*"), {})
        self.assertEqual(_rule_based_precondition(""), {})

    def test_rule_based_scenarios_assembles_preconditions(self):
        routes = [{"target_url": "/account", "page_name": "Account"},
                  {"target_url": "/login", "page_name": "Login"}]
        scenarios = _rule_based_scenarios(routes)
        self.assertEqual(len(scenarios), 2)
        by_url = {s["target_url"]: s for s in scenarios}
        self.assertEqual(len(by_url["/account"]["navigation_preconditions"]), 1)
        self.assertEqual(
            by_url["/account"]["navigation_preconditions"][0]["type"],
            "project_context_ready",
        )
        self.assertEqual(by_url["/login"]["navigation_preconditions"], [])


# ── Part 2: fallback when LLM API key missing ──────────────────────────────


class TestFallbackWhenUnconfigured(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → rule-based fallback, no raise."""

    def setUp(self):
        # Force Azure env vars unset so a default AzureOpenAIClient is
        # treated as unconfigured.
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        # Remove any LLM env vars.
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_infer_entity_properties_falls_back_when_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            props = infer_entity_properties(fe_root)
        # Rule-based fallback returned, all marked llm_inferred=False.
        self.assertEqual(len(props), 3)
        self.assertTrue(all(p["llm_inferred"] is False for p in props))

    def test_infer_scenarios_falls_back_when_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            routes_path = _write_synthetic_routes(tmp)
            scenarios = infer_scenarios(routes_path)
        self.assertTrue(len(scenarios) >= 4)  # 4 routes in fixture
        self.assertTrue(all(s["llm_inferred"] is False for s in scenarios))

    def test_ensure_llm_configured_raises_llm_config_error(self):
        from semantic_harness._05_ontology.ontology_llm_filler import (
            _ensure_llm_configured,
        )
        # No Azure env vars set (setUp cleared them).
        with self.assertRaises(LLMConfigError):
            _ensure_llm_configured(None)

    def test_generate_proposals_source_is_rule_fallback_when_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            routes_path = _write_synthetic_routes(tmp)
            proposal = generate_proposals(
                "test_project",
                {"fe_src_path": fe_root, "route_config_path": routes_path},
            )
        self.assertEqual(proposal["source"], "rule_fallback")
        self.assertTrue(len(proposal["entity_properties"]) == 3)
        self.assertTrue(len(proposal["scenarios"]) >= 4)


# ── Part 3: LLM success path ───────────────────────────────────────────────


class TestLLMSuccessPath(unittest.TestCase):
    """LLM configured + call succeeds → LLM output used, marked inferred."""

    def test_infer_entity_properties_uses_llm_output(self):
        llm_response = json.dumps([
            {"entity": "Account", "name": "accountName",
             "dom_label": "Account Name",
             "dom_selector_hint": "form item[label='Account Name']"},
            {"entity": "Role", "name": "roleId", "dom_label": "Role"},
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            props = infer_entity_properties(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        # LLM was called once + rate limiter acquired once.
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        # LLM entries used, marked llm_inferred=True.
        self.assertEqual(len(props), 2)
        self.assertTrue(all(p["llm_inferred"] is True for p in props))
        by_name = {p["name"]: p for p in props}
        self.assertEqual(by_name["accountName"]["entity"], "Account")
        # Missing selector_hint auto-filled from dom_label.
        self.assertEqual(
            by_name["roleId"]["dom_selector_hint"],
            "form item[label='Role']",
        )
        # Prompt embedded the rule-based evidence (Form.Item evidence).
        self.assertIn("Form.Item evidence", client.last_prompt)

    def test_infer_scenarios_uses_llm_output(self):
        llm_response = json.dumps([
            {"target_url": "/account", "page_name": "Account",
             "navigation_preconditions": [
                 {"type": "project_context_ready",
                  "wait_for": "project loaded",
                  "timeout_ms": 7000,
                  "detect": ".anticon-appstore-add"}
             ]},
            {"target_url": "/login", "page_name": "Login",
             "navigation_preconditions": []},
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            routes_path = _write_synthetic_routes(tmp)
            scenarios = infer_scenarios(
                routes_path, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(len(scenarios), 2)
        by_url = {s["target_url"]: s for s in scenarios}
        self.assertTrue(by_url["/account"]["llm_inferred"])
        self.assertEqual(
            by_url["/account"]["navigation_preconditions"][0]["timeout_ms"],
            7000,
        )
        self.assertEqual(
            by_url["/login"]["navigation_preconditions"], [])

    def test_generate_proposals_source_is_llm_when_any_call_succeeds(self):
        ep_response = json.dumps([
            {"entity": "Account", "name": "accountName",
             "dom_label": "Account Name"}
        ])
        sc_response = json.dumps([
            {"target_url": "/account", "page_name": "Account",
             "navigation_preconditions": []}
        ])
        # SubTask 1.2: generate_proposals now also calls infer_runtime_states
        # → a third LLM response is consumed. SubTask 3.3 added a fourth
        # call for action_preconditions (empty array → rule-based fallback).
        rs_response = json.dumps([
            {"page": "CasePage", "name": "modal_open",
             "detect": ".ant-modal-content", "affects": ["modal_submit"]},
        ])
        client = _FakeLLMClient(
            configured=True,
            responses=[ep_response, sc_response, rs_response, "[]"],
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            routes_path = _write_synthetic_routes(tmp)
            proposal = generate_proposals(
                "test_project",
                {"fe_src_path": fe_root, "route_config_path": routes_path},
                llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(proposal["source"], "llm")
        # One LLM call per inference: entity_properties + scenarios +
        # runtime_states + action_preconditions (SubTask 3.3).
        self.assertEqual(client.call_count, 4)
        self.assertTrue(proposal["entity_properties"][0]["llm_inferred"])
        self.assertTrue(proposal["scenarios"][0]["llm_inferred"])


# ── Part 4: LLM failure fallbacks (rate limit / empty / bad JSON) ──────────


class TestLLMFailureFallbacks(unittest.TestCase):
    """Per spec §4 Principle 6: LLM failures never block the pipeline."""

    def test_rate_limit_exceeded_falls_back_to_rules(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter(raise_on_acquire=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            props = infer_entity_properties(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        # Rate limiter raised → LLM NOT called → rule-based fallback.
        self.assertEqual(client.call_count, 0)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(len(props), 3)
        self.assertTrue(all(p["llm_inferred"] is False for p in props))

    def test_empty_llm_response_falls_back_to_rules(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            props = infer_entity_properties(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(len(props), 3)
        self.assertTrue(all(p["llm_inferred"] is False for p in props))

    def test_unparseable_json_falls_back_to_rules(self):
        client = _FakeLLMClient(
            configured=True, responses=["not json at all"],
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            props = infer_entity_properties(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(len(props), 3)
        self.assertTrue(all(p["llm_inferred"] is False for p in props))

    def test_llm_call_raises_falls_back_to_rules(self):
        # _call_llm must swallow client exceptions (defensive).
        client = _FakeLLMClient(
            configured=True, raise_on_call=RuntimeError("boom"),
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            routes_path = _write_synthetic_routes(tmp)
            scenarios = infer_scenarios(
                routes_path, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertTrue(len(scenarios) >= 4)
        self.assertTrue(all(s["llm_inferred"] is False for s in scenarios))

    def test_llm_returns_empty_array_falls_back_to_rules(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            props = infer_entity_properties(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        # Empty array → no parseable entries → rule-based fallback.
        self.assertEqual(len(props), 3)
        self.assertTrue(all(p["llm_inferred"] is False for p in props))

    def test_llm_json_in_code_fence_is_parsed(self):
        # LLM often wraps JSON in ```json fences — must still parse.
        llm_response = (
            "Here are the properties:\n```json\n"
            + json.dumps([
                {"entity": "Account", "name": "accountName",
                 "dom_label": "Account Name"}
            ])
            + "\n```"
        )
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            props = infer_entity_properties(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(len(props), 1)
        self.assertTrue(props[0]["llm_inferred"])


# ── Part 5: pending proposals file output ──────────────────────────────────


class TestWritePendingProposals(unittest.TestCase):
    """Proposals write to ontology_updates_pending.yaml (NOT ontology.yaml)."""

    def test_pending_path_is_sibling_of_ontology_yaml(self):
        path = pending_proposals_path("testing_coworker", config_dir="/tmp/x")
        self.assertEqual(path.name, "testing_coworker.ontology_updates_pending.yaml")
        self.assertNotIn("ontology.yaml", path.name)

    def test_write_pending_proposals_writes_yaml_with_marks(self):
        proposal = {
            "project": "test_project",
            "generated_at": "2026-08-26T10:00:00+00:00",
            "source": "llm",
            "entity_properties": [
                {"entity": "Account", "name": "accountName",
                 "dom_label": "Account Name",
                 "dom_selector_hint": "form item[label='Account Name']",
                 "llm_inferred": True},
            ],
            "scenarios": [
                {"target_url": "/account", "page_name": "Account",
                 "navigation_preconditions": [], "llm_inferred": True},
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            out = write_pending_proposals(proposal, "test_project", config_dir=tmpdir)
            self.assertTrue(out.exists())
            self.assertEqual(
                out.name, "test_project.ontology_updates_pending.yaml",
            )
            import yaml
            loaded = yaml.safe_load(out.read_text(encoding="utf-8"))
        self.assertEqual(loaded["project"], "test_project")
        self.assertEqual(loaded["source"], "llm")
        self.assertEqual(len(loaded["entity_properties"]), 1)
        self.assertTrue(loaded["entity_properties"][0]["llm_inferred"])
        self.assertEqual(len(loaded["scenarios"]), 1)

    def test_write_pending_does_not_touch_ontology_yaml(self):
        proposal = {"project": "p", "entity_properties": [], "scenarios": []}
        with tempfile.TemporaryDirectory() as tmpdir:
            ontology_yaml = Path(tmpdir) / "p.ontology.yaml"
            ontology_yaml.write_text("project: p\n", encoding="utf-8")
            before = ontology_yaml.read_text(encoding="utf-8")
            write_pending_proposals(proposal, "p", config_dir=tmpdir)
            after = ontology_yaml.read_text(encoding="utf-8")
        self.assertEqual(before, after, "ontology.yaml must not be modified")


# ── Part 6: real testing_coworker source smoke test ────────────────────────


class TestRealSourceSmoke(unittest.TestCase):
    """Smoke test against the real frontend source (skipped when absent)."""

    def test_extract_form_items_on_real_source(self):
        if not _REAL_FE_SRC.exists():
            self.skipTest(f"real FE source not present: {_REAL_FE_SRC}")
        items = _extract_form_items(_REAL_FE_SRC)
        self.assertGreater(len(items), 0, "expected Form.Item evidence")
        # Every entry has the required keys.
        for it in items:
            self.assertIn("name", it)
            self.assertIn("dom_label", it)
            self.assertIn("dom_selector_hint", it)
            self.assertTrue(it["dom_label"])

    def test_extract_routes_on_real_source(self):
        if not _REAL_ROUTE_CFG.exists():
            self.skipTest(f"real route config not present: {_REAL_ROUTE_CFG}")
        routes = _extract_routes(_REAL_ROUTE_CFG)
        self.assertGreater(len(routes), 0, "expected route evidence")
        targets = {r["target_url"] for r in routes}
        # Known routes from the real routes.config.tsx.
        self.assertIn("/account", targets)
        self.assertIn("/library", targets)
        self.assertIn("/login", targets)

    def test_infer_entity_properties_falls_back_on_real_source(self):
        # No LLM env vars → must still produce rule-based proposals.
        if not _REAL_FE_SRC.exists():
            self.skipTest(f"real FE source not present: {_REAL_FE_SRC}")
        with patch.dict(os.environ, {}, clear=False):
            for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                      "OPENAI_API_KEY"):
                os.environ.pop(k, None)
            props = infer_entity_properties(_REAL_FE_SRC)
        self.assertGreater(len(props), 0)
        self.assertTrue(all(p["llm_inferred"] is False for p in props))


# ── Part 7: rule-based runtime_states + page-ready selectors (SubTask 1.2) ──


class TestRuleBasedRuntimeStatesExtractors(unittest.TestCase):
    """Rule-based state-hook / conditional-render / loading-flag extraction."""

    def test_extract_state_hooks_finds_usestate_vars(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            hooks = _extract_state_hooks(fe_root)
        vars_found = {h["variable"] for h in hooks}
        # Five useState declarations in CasePage.tsx.
        self.assertIn("isModalVisible", vars_found)
        self.assertIn("isLoading", vars_found)
        self.assertIn("selectedProjectId", vars_found)
        self.assertIn("isDrawerVisible", vars_found)
        self.assertIn("searchKeyword", vars_found)
        # Page hint derived from pages/CasePage dir.
        for h in hooks:
            if h["variable"] == "isModalVisible":
                self.assertEqual(h["page"], "CasePage")
            self.assertIn("source_file", h)
            self.assertIn("line_no", h)

    def test_extract_state_hooks_missing_dir_returns_empty(self):
        self.assertEqual(_extract_state_hooks(Path("/nonexistent/path")), [])

    def test_extract_conditional_renders_finds_short_circuit_and_ternary(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            renders = _extract_conditional_renders(fe_root)
        conds = {r["condition"] for r in renders}
        self.assertIn("isLoading", conds)
        self.assertIn("isModalVisible", conds)
        kinds = {r["kind"] for r in renders}
        self.assertIn("&&", kinds)
        self.assertIn("ternary", kinds)

    def test_extract_loading_states_finds_isloading_spin_skeleton(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            loads = _extract_loading_states(fe_root)
        signals = {l["signal"] for l in loads}
        self.assertIn("isLoading", signals)
        self.assertIn("<Spin>", signals)
        self.assertIn("<Skeleton>", signals)

    def test_derive_state_name_maps_keywords(self):
        self.assertEqual(_derive_state_name("isModalVisible"), "modal_open")
        self.assertEqual(_derive_state_name("isLoading"), "data_loaded")
        self.assertEqual(_derive_state_name("selectedProjectId"),
                         "project_selected")
        self.assertEqual(_derive_state_name("isDrawerVisible"), "drawer_open")
        # Unknown signal → snake_cased fallback.
        self.assertEqual(_derive_state_name("searchKeyword"), "searchkeyword")

    def test_rule_based_runtime_states_dedupes_and_maps(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            states = _rule_based_runtime_states(fe_root)
        # Four unique canonical states (searchKeyword filtered — no
        # detect/affects mapping).
        names = {(s["page"], s["name"]) for s in states}
        self.assertIn(("CasePage", "modal_open"), names)
        self.assertIn(("CasePage", "data_loaded"), names)
        self.assertIn(("CasePage", "project_selected"), names)
        self.assertIn(("CasePage", "drawer_open"), names)
        # No duplicates per (page, name).
        self.assertEqual(len(names), len(states))
        # Verify detect + affects mapping for modal_open.
        modal = next(s for s in states if s["name"] == "modal_open")
        self.assertEqual(modal["detect"], ".ant-modal-content")
        self.assertIn("modal_submit", modal["affects"])
        # project_selected gates the ProjectSelector signal.
        proj = next(s for s in states if s["name"] == "project_selected")
        self.assertEqual(proj["detect"], ".anticon-appstore-add")

    def test_rule_based_runtime_states_missing_dir_returns_empty(self):
        self.assertEqual(
            _rule_based_runtime_states(Path("/nonexistent/path")), [],
        )


class TestPageReadySelectorExtractors(unittest.TestCase):
    """Rule-based antd icon → detect expression conversion (SubTask 1.2)."""

    def test_camel_to_kebab(self):
        self.assertEqual(_camel_to_kebab("AppstoreAdd"), "appstore-add")
        self.assertEqual(_camel_to_kebab("CheckCircle"), "check-circle")
        self.assertEqual(_camel_to_kebab("Setting"), "setting")

    def test_icon_to_detect_expr(self):
        self.assertEqual(
            _icon_to_detect_expr("AppstoreAddOutlined"),
            ".anticon-appstore-add",
        )
        self.assertEqual(
            _icon_to_detect_expr("SettingOutlined"),
            ".anticon-setting",
        )
        self.assertEqual(
            _icon_to_detect_expr("CheckCircleFilled"),
            ".anticon-check-circle",
        )

    def test_extract_page_ready_selectors_finds_project_selector(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            selectors = _extract_page_ready_selectors(fe_root)
        detects = {s["detect"] for s in selectors}
        # ProjectSelector + AppstoreAddOutlined both render to appstore-add.
        self.assertIn(".anticon-appstore-add", detects)
        sources = {s["source"] for s in selectors}
        self.assertIn("ProjectSelector", sources)
        self.assertIn("AppstoreAddOutlined", sources)

    def test_infer_detect_hints_returns_appstore_when_present(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            hints = _infer_detect_hints(fe_root)
        self.assertTrue(hints)
        # The canonical appstore-add signal is present.
        self.assertIn(".anticon-appstore-add", hints.values())

    def test_infer_detect_hints_missing_dir_returns_empty(self):
        self.assertEqual(_infer_detect_hints(Path("/nonexistent/path")), {})


# ── Part 8: enhanced navigation_preconditions detect inference ───────────


class TestEnhancedNavigationPreconditions(unittest.TestCase):
    """_rule_based_precondition + _rule_based_scenarios detect enrichment."""

    def test_rule_based_precondition_accepts_detect_hint(self):
        pre = _rule_based_precondition("/account", detect_hint=".my-selector")
        self.assertEqual(pre["detect"], ".my-selector")
        self.assertEqual(pre["type"], "project_context_ready")

    def test_rule_based_precondition_detect_hint_none_keeps_default(self):
        # Backward compatible: None → canonical .anticon-appstore-add.
        pre = _rule_based_precondition("/account")
        self.assertEqual(pre["detect"], ".anticon-appstore-add")

    def test_rule_based_precondition_login_ignores_detect_hint(self):
        # /login never gets a precondition, even with a hint.
        self.assertEqual(
            _rule_based_precondition("/login", detect_hint=".x"), {},
        )

    def test_rule_based_scenarios_uses_detect_hints_by_target_url(self):
        routes = [{"target_url": "/account", "page_name": "Account"}]
        scenarios = _rule_based_scenarios(
            routes, detect_hints={"/account": ".custom-detect"},
        )
        self.assertEqual(
            scenarios[0]["navigation_preconditions"][0]["detect"],
            ".custom-detect",
        )

    def test_rule_based_scenarios_uses_detect_hints_by_page_name(self):
        # page_name lookup fallback (component-tree hints are keyed by page).
        routes = [{"target_url": "/account", "page_name": "Account"}]
        scenarios = _rule_based_scenarios(
            routes, detect_hints={"Account": ".page-name-detect"},
        )
        self.assertEqual(
            scenarios[0]["navigation_preconditions"][0]["detect"],
            ".page-name-detect",
        )

    def test_rule_based_scenarios_no_hints_keeps_default(self):
        routes = [{"target_url": "/account", "page_name": "Account"}]
        scenarios = _rule_based_scenarios(routes)
        self.assertEqual(
            scenarios[0]["navigation_preconditions"][0]["detect"],
            ".anticon-appstore-add",
        )

    def test_infer_scenarios_enriches_detect_from_fe_source(self):
        # With fe_source_dir, the rule-based fallback still produces the
        # canonical appstore-add (grounded in component-tree evidence).
        client = _FakeLLMClient(configured=False)
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            routes_path = _write_synthetic_routes(tmp)
            scenarios = infer_scenarios(
                routes_path, llm_client=client, rate_limiter=rl,
                fe_source_dir=fe_root,
            )
        # Unconfigured → rule-based fallback; app pages get appstore-add.
        by_url = {s["target_url"]: s for s in scenarios}
        self.assertEqual(
            by_url["/account"]["navigation_preconditions"][0]["detect"],
            ".anticon-appstore-add",
        )
        self.assertTrue(all(s["llm_inferred"] is False for s in scenarios))


# ── Part 9: infer_runtime_states + infer_navigation_preconditions ─────────


class TestInferRuntimeStatesFallback(unittest.TestCase):
    """Per spec 横切原则: LLM unconfigured → rule-based fallback, no raise."""

    def setUp(self):
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_infer_runtime_states_falls_back_when_unconfigured(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            states = infer_runtime_states(fe_root)
        self.assertGreaterEqual(len(states), 4)  # 4 canonical states
        self.assertTrue(all(s["llm_inferred"] is False for s in states))
        names = {s["name"] for s in states}
        self.assertIn("modal_open", names)
        self.assertIn("project_selected", names)

    def test_infer_runtime_states_missing_dir_returns_empty(self):
        states = infer_runtime_states(Path("/nonexistent/path"))
        self.assertEqual(states, [])


class TestInferRuntimeStatesLLMSuccess(unittest.TestCase):
    """LLM configured + call succeeds → LLM output used, marked inferred."""

    def test_infer_runtime_states_uses_llm_output(self):
        llm_response = json.dumps([
            {"page": "CasePage", "name": "modal_open",
             "detect": ".ant-modal-content",
             "affects": ["modal_submit", "modal_cancel"]},
            {"page": "CasePage", "name": "table_has_data",
             "detect": "table tbody tr",
             "affects": ["delete_row"]},
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            states = infer_runtime_states(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertEqual(rl.acquire_count, 1)
        self.assertEqual(len(states), 2)
        self.assertTrue(all(s["llm_inferred"] is True for s in states))
        by_name = {s["name"]: s for s in states}
        self.assertEqual(by_name["modal_open"]["detect"], ".ant-modal-content")
        self.assertIn("delete_row", by_name["table_has_data"]["affects"])
        # Prompt embedded the rule-based evidence.
        self.assertIn("Component-tree evidence", client.last_prompt)

    def test_infer_runtime_states_empty_llm_response_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=[""])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            states = infer_runtime_states(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertGreaterEqual(len(states), 4)
        self.assertTrue(all(s["llm_inferred"] is False for s in states))

    def test_infer_runtime_states_bad_json_falls_back(self):
        client = _FakeLLMClient(
            configured=True, responses=["not json at all"],
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            states = infer_runtime_states(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        self.assertGreaterEqual(len(states), 4)
        self.assertTrue(all(s["llm_inferred"] is False for s in states))

    def test_infer_runtime_states_rate_limit_falls_back(self):
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter(raise_on_acquire=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            states = infer_runtime_states(
                fe_root, llm_client=client, rate_limiter=rl,
            )
        # Rate limiter raised → LLM NOT called → rule-based fallback.
        self.assertEqual(client.call_count, 0)
        self.assertGreaterEqual(len(states), 4)
        self.assertTrue(all(s["llm_inferred"] is False for s in states))


class TestInferNavigationPreconditions(unittest.TestCase):
    """infer_navigation_preconditions: focused detect-expression API."""

    def test_falls_back_when_unconfigured(self):
        with patch.dict(os.environ, {}, clear=False):
            for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                      "OPENAI_API_KEY"):
                os.environ.pop(k, None)
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp = Path(tmpdir)
                routes_path = _write_synthetic_routes(tmp)
                pre = infer_navigation_preconditions(routes_path)
        # Rule-based fallback: app pages get appstore-add, /login empty.
        self.assertTrue(len(pre) >= 4)
        self.assertTrue(all(p["llm_inferred"] is False for p in pre))
        by_url = {p["target_url"]: p for p in pre}
        self.assertEqual(
            by_url["/account"]["navigation_preconditions"][0]["detect"],
            ".anticon-appstore-add",
        )
        self.assertEqual(by_url["/login"]["navigation_preconditions"], [])
        # No page_name key (focused API contract).
        self.assertNotIn("page_name", by_url["/account"])

    def test_uses_llm_output_when_configured(self):
        llm_response = json.dumps([
            {"target_url": "/account",
             "navigation_preconditions": [
                 {"type": "project_context_ready",
                  "wait_for": "project loaded", "timeout_ms": 8000,
                  "detect": ".llm-inferred-selector"}
             ]},
            {"target_url": "/login", "navigation_preconditions": []},
        ])
        client = _FakeLLMClient(configured=True, responses=[llm_response])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            routes_path = _write_synthetic_routes(tmp)
            pre = infer_navigation_preconditions(
                routes_path, llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(client.call_count, 1)
        by_url = {p["target_url"]: p for p in pre}
        self.assertTrue(by_url["/account"]["llm_inferred"])
        self.assertEqual(
            by_url["/account"]["navigation_preconditions"][0]["detect"],
            ".llm-inferred-selector",
        )
        self.assertEqual(
            by_url["/account"]["navigation_preconditions"][0]["timeout_ms"],
            8000,
        )
        self.assertEqual(by_url["/login"]["navigation_preconditions"], [])

    def test_fe_source_dir_enriches_rule_based_detect(self):
        # With fe_source_dir, the prompt embeds detect evidence.
        client = _FakeLLMClient(configured=True, responses=["[]"])
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            routes_path = _write_synthetic_routes(tmp)
            infer_navigation_preconditions(
                routes_path, fe_source_dir=fe_root,
                llm_client=client, rate_limiter=rl,
            )
        # Prompt included component-tree detect evidence.
        self.assertIn("Component-tree detect evidence", client.last_prompt)


# ── Part 10: generate_proposals + write_pending with runtime_states ────────


class TestGenerateProposalsRuntimeStates(unittest.TestCase):
    """generate_proposals now includes runtime_states (SubTask 1.2)."""

    def test_generate_proposals_includes_runtime_states_key(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            routes_path = _write_synthetic_routes(tmp)
            proposal = generate_proposals(
                "test_project",
                {"fe_src_path": fe_root, "route_config_path": routes_path},
            )
        self.assertIn("runtime_states", proposal)
        self.assertGreater(len(proposal["runtime_states"]), 0)
        # All rule-based (no LLM configured by default).
        self.assertTrue(all(
            r["llm_inferred"] is False for r in proposal["runtime_states"]
        ))

    def test_generate_proposals_source_llm_when_runtime_states_inferred(self):
        rs_response = json.dumps([
            {"page": "CasePage", "name": "modal_open",
             "detect": ".ant-modal-content", "affects": ["modal_submit"]},
        ])
        ep_response = json.dumps([
            {"entity": "Account", "name": "accountName",
             "dom_label": "Account Name"},
        ])
        sc_response = json.dumps([
            {"target_url": "/account", "page_name": "Account",
             "navigation_preconditions": []},
        ])
        # 4 LLM calls: entity_properties, scenarios, runtime_states,
        # action_preconditions (SubTask 3.3; empty array → rule-based).
        client = _FakeLLMClient(
            configured=True,
            responses=[ep_response, sc_response, rs_response, "[]"],
        )
        rl = _FakeRateLimiter()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root = _write_synthetic_fe(tmp)
            routes_path = _write_synthetic_routes(tmp)
            proposal = generate_proposals(
                "test_project",
                {"fe_src_path": fe_root, "route_config_path": routes_path},
                llm_client=client, rate_limiter=rl,
            )
        self.assertEqual(proposal["source"], "llm")
        self.assertTrue(proposal["runtime_states"][0]["llm_inferred"])
        self.assertEqual(client.call_count, 4)


class TestWritePendingRuntimeStates(unittest.TestCase):
    """write_pending_proposals now persists runtime_states."""

    def test_write_pending_includes_runtime_states(self):
        proposal = {
            "project": "test_project",
            "generated_at": "2026-08-26T10:00:00+00:00",
            "source": "llm",
            "entity_properties": [],
            "scenarios": [],
            "runtime_states": [
                {"page": "CasePage", "name": "modal_open",
                 "detect": ".ant-modal-content",
                 "affects": ["modal_submit"], "llm_inferred": True},
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            out = write_pending_proposals(proposal, "test_project", config_dir=tmpdir)
            import yaml
            loaded = yaml.safe_load(out.read_text(encoding="utf-8"))
        self.assertIn("runtime_states", loaded)
        self.assertEqual(len(loaded["runtime_states"]), 1)
        self.assertTrue(loaded["runtime_states"][0]["llm_inferred"])

    def test_write_pending_runtime_states_defaults_empty(self):
        # Proposals without runtime_states key → empty list in YAML.
        proposal = {"project": "p", "entity_properties": [], "scenarios": []}
        with tempfile.TemporaryDirectory() as tmpdir:
            out = write_pending_proposals(proposal, "p", config_dir=tmpdir)
            import yaml
            loaded = yaml.safe_load(out.read_text(encoding="utf-8"))
        self.assertEqual(loaded["runtime_states"], [])


# ── Part 11: real source smoke for SubTask 1.2 ────────────────────────────


class TestRealSourceRuntimeStatesSmoke(unittest.TestCase):
    """Smoke test runtime_states + page-ready selectors on real FE source."""

    def test_extract_state_hooks_on_real_source(self):
        if not _REAL_FE_SRC.exists():
            self.skipTest(f"real FE source not present: {_REAL_FE_SRC}")
        hooks = _extract_state_hooks(_REAL_FE_SRC)
        self.assertGreater(len(hooks), 0, "expected useState evidence")
        for h in hooks:
            self.assertIn("variable", h)
            self.assertTrue(h["variable"])

    def test_extract_conditional_renders_on_real_source(self):
        if not _REAL_FE_SRC.exists():
            self.skipTest(f"real FE source not present: {_REAL_FE_SRC}")
        renders = _extract_conditional_renders(_REAL_FE_SRC)
        self.assertGreater(len(renders), 0, "expected conditional render evidence")

    def test_extract_page_ready_selectors_on_real_source(self):
        if not _REAL_FE_SRC.exists():
            self.skipTest(f"real FE source not present: {_REAL_FE_SRC}")
        selectors = _extract_page_ready_selectors(_REAL_FE_SRC)
        detects = {s["detect"] for s in selectors}
        # The real ProjectSelector renders AppstoreAddOutlined → appstore-add.
        self.assertIn(".anticon-appstore-add", detects)

    def test_infer_runtime_states_falls_back_on_real_source(self):
        if not _REAL_FE_SRC.exists():
            self.skipTest(f"real FE source not present: {_REAL_FE_SRC}")
        with patch.dict(os.environ, {}, clear=False):
            for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                      "OPENAI_API_KEY"):
                os.environ.pop(k, None)
            states = infer_runtime_states(_REAL_FE_SRC)
        self.assertGreater(len(states), 0)
        self.assertTrue(all(s["llm_inferred"] is False for s in states))

    def test_infer_runtime_states_real_source_schema_keys(self):
        if not _REAL_FE_SRC.exists():
            self.skipTest(f"real FE source not present: {_REAL_FE_SRC}")
        with patch.dict(os.environ, {}, clear=False):
            for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                      "OPENAI_API_KEY"):
                os.environ.pop(k, None)
            states = infer_runtime_states(_REAL_FE_SRC)
        # Every proposal has the RuntimeState schema keys.
        for s in states:
            self.assertIn("page", s)
            self.assertIn("name", s)
            self.assertIn("detect", s)
            self.assertIn("affects", s)
            self.assertIsInstance(s["affects"], list)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
