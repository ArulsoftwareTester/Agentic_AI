"""Integration tests for the ontology LLM augmentation pipeline — spec
`ontology-llm-augmentation-and-scale` Phase 1 SubTask 1.5.

Verifies the end-to-end flow of the three ontology modules working together:
  - ontology_llm_filler (SubTask 1.1/1.2): infers proposals from source AST
  - ontology_reviewer (SubTask 1.3): human review gate, merges approved
  - ontology_drift_detector (SubTask 1.4): detects source drift, re-infers

Four integration scenarios:
  1. Fill -> Review -> Merge: filler writes pending, reviewer merges approved.
  2. Drift -> Re-infer -> Review: detector flags drift, re-infers, reviewer merges.
  3. Full pipeline fallback (no LLM key): rule-based proposals still flow through.
  4. Manual entry preservation: manual fills survive LLM proposals at same key.

Per the cached-MockLocator guidance: a SINGLE fake LLM client instance is
reused across each integration flow so call counts persist on the same object.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_ontology_integration.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_ontology_integration -v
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
# parents: [_05_ontology, semantic_harness, scripts] -> parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import yaml  # noqa: E402

from semantic_harness._05_ontology.ontology_llm_filler import (  # noqa: E402
    generate_proposals,
    write_pending_proposals,
)
from semantic_harness._05_ontology.ontology_reviewer import (  # noqa: E402
    OntologyReviewer,
    ontology_yaml_path,
    pending_proposals_path as reviewer_pending_path,
)
from semantic_harness._05_ontology.ontology_drift_detector import (  # noqa: E402
    DRIFT_CHANGED,
    OntologyDriftDetector,
)


# -- Test doubles ---------------------------------------------------------


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across calls (per the cached-MockLocator
    guidance: avoid returning new instances so call counts persist on the
    same object). ``is_configured()`` and ``__call__`` are controlled by
    the test via constructor flags.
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
    """Fake RateLimiter whose acquire_sync always succeeds."""

    def __init__(self):
        self.acquire_count = 0

    def acquire_sync(self, timeout=None):
        self.acquire_count += 1

    def reset(self):
        pass


# -- Synthetic FE source fixtures ----------------------------------------
# Mirrors the fixtures in the unit test files: a Form.Item page, a
# component-tree page (state hooks + ProjectSelector page-ready signal), and
# a routes.config.tsx route table. Kept inline so this test stays standalone.


_FORM_TSX = """\
import { Form } from 'antd';

export const AccountForm = () => (
  <Form>
    <Form.Item label="Account Name" name="accountName" style={{ width: 200 }}>
      <input />
    </Form.Item>
    <Form.Item name="roleId" label="Role">
      <select />
    </Form.Item>
  </Form>
);
"""

_COMPONENT_TSX = """\
import React, { useState } from 'react';
import { Spin, Modal } from 'antd';
import { AppstoreAddOutlined } from '@ant-design/icons';
import ProjectSelector from '@/components/Layout/components/ProjectSelector';

const CasePage = () => {
  const [isModalVisible, setIsModalVisible] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  return (
    <div>
      <ProjectSelector onProjectChange={setIsModalVisible} />
      <button icon={<AppstoreAddOutlined />} />
      {isLoading && <Spin />}
      {isModalVisible && <Modal visible={true} />}
    </div>
  );
};
"""

_ROUTES_TSX = """\
export const routes = [
  {
    path: '/',
    element: <Layout />,
    children: [
      { index: true, element: <Home /> },
      { path: 'account', element: <Account /> },
    ],
  },
  { path: '/login', element: <Login /> },
];
"""


def _write_synthetic_fe(tmp: Path) -> tuple:
    """Write a synthetic FE source tree + route config under tmp.

    Returns ``(fe_root, route_config_path)``.
    """
    fe_root = tmp / "src"
    account_pages = fe_root / "pages" / "Account"
    account_pages.mkdir(parents=True, exist_ok=True)
    (account_pages / "AccountForm.tsx").write_text(_FORM_TSX, encoding="utf-8")
    case_pages = fe_root / "pages" / "CasePage"
    case_pages.mkdir(parents=True, exist_ok=True)
    (case_pages / "CasePage.tsx").write_text(_COMPONENT_TSX, encoding="utf-8")
    routes_path = fe_root / "routes" / "routes.config.tsx"
    routes_path.parent.mkdir(parents=True, exist_ok=True)
    routes_path.write_text(_ROUTES_TSX, encoding="utf-8")
    return fe_root, routes_path


def _read_yaml(path: Path) -> dict:
    """Read a YAML file as a dict (empty dict when absent)."""
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _write_yaml(path: Path, data: dict) -> Path:
    """Write a dict as YAML to path, returning the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    path.write_text(text, encoding="utf-8")
    return path


_PROJECT = "test_project"


# -- Integration Test 1: Fill -> Review -> Merge -------------------------


class TestFillReviewMergeFlow(unittest.TestCase):
    """Fill -> Review -> Merge end-to-end flow.

    Filler generates proposals -> writes to pending YAML -> reviewer loads,
    approves some, rejects others -> approved merged into ontology.yaml,
    rejected stay in pending.
    """

    def test_fill_review_merge_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root, routes_path = _write_synthetic_fe(tmp)

            # Script LLM responses for the 3 generate_proposals calls:
            # 1) entity_properties, 2) scenarios, 3) runtime_states.
            ep_response = json.dumps([
                {"entity": "Account", "name": "accountName",
                 "dom_label": "Account Name (LLM)",
                 "dom_selector_hint": "form item[label='Account Name (LLM)']"},
                {"entity": "Role", "name": "roleId",
                 "dom_label": "Role (LLM)",
                 "dom_selector_hint": "form item[label='Role (LLM)']"},
            ])
            sc_response = json.dumps([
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
            rs_response = json.dumps([
                {"page": "CasePage", "name": "modal_open",
                 "detect": ".ant-modal-content",
                 "affects": ["modal_submit", "modal_cancel"]},
            ])
            client = _FakeLLMClient(
                configured=True,
                responses=[ep_response, sc_response, rs_response],
            )
            rl = _FakeRateLimiter()

            # Step 1: Filler generates proposals.
            proposal = generate_proposals(
                _PROJECT,
                {"fe_src_path": fe_root, "route_config_path": routes_path},
                llm_client=client, rate_limiter=rl,
            )
            self.assertEqual(proposal["source"], "llm")
            self.assertEqual(client.call_count, 3)

            # Step 2: Write proposals to the pending YAML.
            pending_path = write_pending_proposals(
                proposal, _PROJECT, config_dir=str(tmp),
            )
            self.assertTrue(pending_path.exists())

            # Step 3: Reviewer loads pending proposals.
            reviewer = OntologyReviewer(_PROJECT, config_dir=tmp)
            proposals = reviewer.list_proposals()
            # 2 entity_properties + 2 scenarios + 1 runtime_state = 5.
            self.assertEqual(len(proposals), 5)

            # Step 4: Approve some, reject others.
            decisions = {
                "entity_properties:Account/accountName": "approve",
                "entity_properties:Role/roleId": "reject",
                "scenarios:/account": "approve",
                "scenarios:/login": "reject",
                "runtime_states:CasePage/modal_open": "approve",
            }
            result = reviewer.apply_decisions(decisions)

            # Step 5: Verify merge counts.
            self.assertEqual(result.approved_count, 3)
            self.assertEqual(result.rejected_count, 2)
            self.assertIsNotNone(result.merged_path)

            # Step 6: ontology.yaml contains approved entries with
            # llm_inferred: true.
            onto = _read_yaml(ontology_yaml_path(_PROJECT, tmp))
            ep = {p["name"]: p for p in onto.get("entity_properties", [])}
            self.assertIn("accountName", ep)
            self.assertTrue(ep["accountName"]["llm_inferred"])
            self.assertEqual(
                ep["accountName"]["dom_label"], "Account Name (LLM)",
            )
            self.assertNotIn("roleId", ep)

            sc = {s["target_url"]: s for s in onto.get("scenarios", [])}
            self.assertIn("/account", sc)
            self.assertTrue(sc["/account"]["llm_inferred"])
            self.assertNotIn("/login", sc)

            rs = {
                (s["page"], s["name"]): s
                for s in onto.get("runtime_states", [])
            }
            self.assertIn(("CasePage", "modal_open"), rs)
            self.assertTrue(rs[("CasePage", "modal_open")]["llm_inferred"])

            # Step 7: Pending file only contains rejected entries.
            pending_after = _read_yaml(reviewer_pending_path(_PROJECT, tmp))
            ep_pending = {
                p["name"]: p
                for p in pending_after.get("entity_properties", [])
            }
            self.assertNotIn("accountName", ep_pending)
            self.assertIn("roleId", ep_pending)
            sc_pending = {
                s["target_url"]: s
                for s in pending_after.get("scenarios", [])
            }
            self.assertNotIn("/account", sc_pending)
            self.assertIn("/login", sc_pending)
            self.assertEqual(pending_after.get("runtime_states", []), [])


# -- Integration Test 2: Drift -> Re-infer -> Review ---------------------


class TestDriftReinferReviewFlow(unittest.TestCase):
    """Drift -> Re-infer -> Review end-to-end flow.

    Capture baseline -> modify source -> detect drift -> re-infer drifted
    entries only -> reviewer merges re-inferred proposals.
    """

    def test_drift_reinfer_review_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root, routes_path = _write_synthetic_fe(tmp)

            # Step 1: Capture baseline manifest.
            detector = OntologyDriftDetector(
                project_name=_PROJECT,
                config_dir=tmp,
                source_root=fe_root,
                route_config_path=routes_path,
            )
            detector.capture_baseline()
            self.assertTrue(detector.manifest_path.exists())

            # Step 2: No drift immediately after baseline.
            self.assertEqual(detector.detect_drift(), [])

            # Step 3: Modify a source file (simulate drift).
            form_file = fe_root / "pages" / "Account" / "AccountForm.tsx"
            form_file.write_text(
                _FORM_TSX.replace("Account Name", "Account Name Edited"),
                encoding="utf-8",
            )

            # Step 4: detect_drift returns drifted entries.
            reports = detector.detect_drift()
            drifted = [r for r in reports if r.drift_type == DRIFT_CHANGED]
            self.assertTrue(drifted)
            acct_drift = [
                r for r in drifted
                if r.section == "entity_properties"
                and r.ontology_key == "Account/accountName"
            ]
            self.assertTrue(acct_drift)

            # Step 5: reinfer_drifted_entries -> new proposals for drifted
            # sections only (entity_properties re-inferred, scenarios /
            # runtime_states are NOT).
            ep_response = json.dumps([
                {"entity": "Account", "name": "accountName",
                 "dom_label": "Account Name Re-inferred",
                 "dom_selector_hint":
                     "form item[label='Account Name Re-inferred']"},
            ])
            client = _FakeLLMClient(
                configured=True, responses=[ep_response],
            )
            rl = _FakeRateLimiter()
            proposals = detector.reinfer_drifted_entries(
                llm_client=client, rate_limiter=rl,
            )

            # Only entity_properties was re-inferred -> 1 LLM call.
            self.assertEqual(client.call_count, 1)
            self.assertEqual(
                proposals["drifted_sections"], ["entity_properties"],
            )
            self.assertTrue(proposals["entity_properties"])
            self.assertTrue(proposals["entity_properties"][0]["llm_inferred"])
            self.assertEqual(proposals["scenarios"], [])
            self.assertEqual(proposals["runtime_states"], [])
            self.assertEqual(proposals["source"], "llm")

            # Step 6: Write re-inferred proposals to pending.
            write_pending_proposals(
                proposals, _PROJECT, config_dir=str(tmp),
            )

            # Step 7: Reviewer reviews + merges.
            reviewer = OntologyReviewer(_PROJECT, config_dir=tmp)
            loaded = reviewer.list_proposals()
            self.assertTrue(any(
                p.section == "entity_properties"
                and p.key == "Account/accountName"
                for p in loaded
            ))
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            self.assertEqual(result.approved_count, 1)
            self.assertIsNotNone(result.merged_path)

            # Step 8: ontology.yaml updated with re-inferred values.
            onto = _read_yaml(ontology_yaml_path(_PROJECT, tmp))
            ep = {p["name"]: p for p in onto.get("entity_properties", [])}
            self.assertIn("accountName", ep)
            self.assertEqual(
                ep["accountName"]["dom_label"],
                "Account Name Re-inferred",
            )
            self.assertTrue(ep["accountName"]["llm_inferred"])


# -- Integration Test 3: Full pipeline fallback (no LLM key) -------------


class TestFullPipelineFallback(unittest.TestCase):
    """Full pipeline with no LLM key -> rule-based fallback throughout.

    Filler falls back to rule-based (llm_inferred: false). Reviewer and
    drift detector still work. No exceptions raised.
    """

    def setUp(self):
        # Force LLM env vars unset so a default AzureOpenAIClient is
        # treated as unconfigured (spec 横切原则).
        self._env_patch = patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        for k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT",
                  "OPENAI_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self):
        self._env_patch.stop()

    def test_full_pipeline_fallback_no_llm_key(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root, routes_path = _write_synthetic_fe(tmp)

            # Step 1: Filler runs with no LLM key -> rule-based fallback.
            # No llm_client passed -> default AzureOpenAIClient (unconfigured).
            proposal = generate_proposals(
                _PROJECT,
                {"fe_src_path": fe_root, "route_config_path": routes_path},
            )
            self.assertEqual(proposal["source"], "rule_fallback")
            self.assertTrue(proposal["entity_properties"])
            self.assertTrue(all(
                p["llm_inferred"] is False
                for p in proposal["entity_properties"]
            ))

            # Step 2: Write to pending + reviewer merges (review/merge needs
            # no LLM).
            write_pending_proposals(
                proposal, _PROJECT, config_dir=str(tmp),
            )
            reviewer = OntologyReviewer(_PROJECT, config_dir=tmp)
            proposals = reviewer.list_proposals()
            self.assertTrue(proposals)

            # Approve the first entity_property proposal.
            ep_key = next(
                p.decision_key for p in proposals
                if p.section == "entity_properties"
            )
            result = reviewer.apply_decisions({ep_key: "approve"})
            self.assertEqual(result.approved_count, 1)

            # ontology.yaml has the rule-based entry (llm_inferred: false).
            onto = _read_yaml(ontology_yaml_path(_PROJECT, tmp))
            ep = onto.get("entity_properties", [])
            self.assertEqual(len(ep), 1)
            self.assertFalse(ep[0]["llm_inferred"])

            # Step 3: Drift detector still works (no LLM needed).
            detector = OntologyDriftDetector(
                project_name=_PROJECT,
                config_dir=tmp,
                source_root=fe_root,
                route_config_path=routes_path,
            )
            manifest = detector.capture_baseline()
            self.assertTrue(manifest["entries"])
            # No drift immediately after baseline.
            self.assertEqual(detector.detect_drift(), [])

            # Modify source -> drift detected.
            (fe_root / "pages" / "Account" / "AccountForm.tsx").write_text(
                _FORM_TSX.replace("Account Name", "Changed"),
                encoding="utf-8",
            )
            reports = detector.detect_drift()
            self.assertTrue(reports)

            # re-infer with no LLM key -> rule-based fallback, no exception.
            re_proposals = detector.reinfer_drifted_entries()
            self.assertEqual(re_proposals["source"], "rule_fallback")
            self.assertTrue(re_proposals["entity_properties"])
            self.assertTrue(all(
                not p.get("llm_inferred")
                for p in re_proposals["entity_properties"]
            ))


# -- Integration Test 4: Manual entry preservation across flows ----------


class TestManualEntryPreservationAcrossFlows(unittest.TestCase):
    """Manual entry preserved across the fill -> review flow.

    A manual entry (llm_inferred: false) in ontology.yaml is NOT overwritten
    when the filler proposes a conflicting LLM entry (llm_inferred: true)
    for the same key and the reviewer approves it. The LLM proposal is
    skipped (manual priority per spec 横切原则).
    """

    def test_manual_entry_preserved_when_llm_proposal_approved(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            fe_root, routes_path = _write_synthetic_fe(tmp)

            # Step 1: Pre-populate ontology.yaml with a manual entry at
            # key "Account/accountName" (llm_inferred: false).
            manual_entry = {
                "entity": "Account", "name": "accountName",
                "dom_label": "Manual Account Name",
                "dom_selector_hint":
                    "form item[label='Manual Account Name']",
                "llm_inferred": False,
            }
            _write_yaml(
                ontology_yaml_path(_PROJECT, tmp),
                {"project": _PROJECT, "entity_properties": [manual_entry]},
            )

            # Step 2: Filler proposes a conflicting LLM entry (same key,
            # llm_inferred: true). Scenarios + runtime_states responses are
            # empty arrays -> rule-based fallback for those sections (they
            # will be deferred by the reviewer, not relevant to this test).
            ep_response = json.dumps([
                {"entity": "Account", "name": "accountName",
                 "dom_label": "Account Name (LLM)",
                 "dom_selector_hint":
                     "form item[label='Account Name (LLM)']"},
            ])
            sc_response = json.dumps([])
            rs_response = json.dumps([])
            client = _FakeLLMClient(
                configured=True,
                responses=[ep_response, sc_response, rs_response],
            )
            rl = _FakeRateLimiter()
            proposal = generate_proposals(
                _PROJECT,
                {"fe_src_path": fe_root, "route_config_path": routes_path},
                llm_client=client, rate_limiter=rl,
            )
            self.assertEqual(proposal["source"], "llm")
            self.assertTrue(proposal["entity_properties"][0]["llm_inferred"])

            # Step 3: Write to pending.
            write_pending_proposals(
                proposal, _PROJECT, config_dir=str(tmp),
            )

            # Step 4: Reviewer approves the LLM proposal for the same key.
            reviewer = OntologyReviewer(_PROJECT, config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )

            # Step 5: Manual entry is PRESERVED (skipped, not overwritten).
            self.assertEqual(result.approved_count, 0)
            self.assertEqual(result.skipped_count, 1)
            self.assertIsNone(result.merged_path)

            onto = _read_yaml(ontology_yaml_path(_PROJECT, tmp))
            ep = onto.get("entity_properties", [])
            self.assertEqual(len(ep), 1)
            self.assertEqual(ep[0]["dom_label"], "Manual Account Name")
            self.assertFalse(ep[0]["llm_inferred"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
