"""Unit tests for ontology_drift_detector — spec `ontology-llm-augmentation-
and-scale` Phase 1 SubTask 1.4.

Verifies the drift detection contract:

  1. ``capture_baseline`` writes a manifest with sha256 hashes per ontology
     entry (one entry per (section, key) discovered by the rule-based
     extractors).
  2. No source changes → ``detect_drift`` returns an empty list.
  3. A source file's content changes → ``drifted`` report for the entries
     backed by that file.
  4. A source file is deleted → ``source_missing`` report.
  5. A new source file contributes evidence to an existing entry →
     ``new_source`` report.
  6. Manifest absent → every current entry flagged ``baseline_missing``
     (first-run behavior).
  7. ``get_entries_needing_update`` returns only the drifted decision keys.
  8. ``reinfer_drifted_entries`` (integration hook) re-infers ONLY the
     drifted sections — verified via a cached fake LLM client whose
     ``call_count`` reflects only the drifted section's call.

Per the cached-MockLocator guidance: a SINGLE fake LLM client instance is
reused across the ``reinfer_drifted_entries`` call so call counts persist on
the same object.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_ontology_drift_detector.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_ontology_drift_detector -v
"""
from __future__ import annotations

import json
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

import yaml  # noqa: E402

from semantic_harness._05_ontology.ontology_drift_detector import (  # noqa: E402
    DRIFT_BASELINE_MISSING,
    DRIFT_CHANGED,
    DRIFT_NEW_SOURCE,
    DRIFT_SOURCE_MISSING,
    OntologyDriftDetector,
    DriftReport,
    source_manifest_path,
)


# ── Synthetic FE source fixtures ─────────────────────────────────────────
# Mirrors the test_ontology_llm_filler fixtures: a Form.Item page, a
# component-tree page (state hooks + ProjectSelector page-ready signal), and
# a routes.config.tsx route table. Kept inline (not imported from the filler
# test module) so this test stays standalone.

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
import { Spin } from 'antd';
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
      {isModalVisible && <span>modal</span>}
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

_SECOND_FORM_TSX = """\
import { Form } from 'antd';

export const SecondAccountForm = () => (
  <Form>
    <Form.Item label="Account Name 2" name="accountName">
      <input />
    </Form.Item>
  </Form>
);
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


def _make_detector(tmp: Path, project: str = "test_project") -> tuple:
    """Build a detector + synthetic source rooted at tmp.

    Returns ``(detector, fe_root, route_config_path)``.
    """
    fe_root, routes_path = _write_synthetic_fe(tmp)
    detector = OntologyDriftDetector(
        project_name=project,
        config_dir=tmp,
        source_root=fe_root,
        route_config_path=routes_path,
    )
    return detector, fe_root, routes_path


# ── Part 1: capture_baseline ─────────────────────────────────────────────


class TestCaptureBaseline(unittest.TestCase):
    """capture_baseline writes a manifest with sha256 hashes per entry."""

    def test_creates_manifest_file_sibling_to_ontology_yaml(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            self.assertFalse(detector.manifest_path.exists())
            detector.capture_baseline()
            self.assertTrue(detector.manifest_path.exists())
            # Manifest is sibling to <project>.ontology.yaml (same dir).
            self.assertEqual(detector.manifest_path.parent, tmp)
            self.assertEqual(
                detector.manifest_path.name,
                "test_project.ontology_source_manifest.yaml",
            )

    def test_manifest_records_hashes_and_timestamps(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, routes_path = _make_detector(tmp)
            manifest = detector.capture_baseline()

        self.assertEqual(manifest["project"], "test_project")
        self.assertIn("captured_at", manifest)
        self.assertEqual(manifest["source_root"], str(fe_root))
        self.assertEqual(manifest["route_config_path"], str(routes_path))
        # At least entity_properties + scenarios + runtime_states +
        # navigation_preconditions entries captured.
        sections = {e["section"] for e in manifest["entries"]}
        self.assertEqual(sections, {
            "entity_properties", "scenarios",
            "runtime_states", "navigation_preconditions",
        })
        # Each entry has a non-empty sha256 hash per source file.
        for entry in manifest["entries"]:
            self.assertTrue(entry["key"])
            self.assertTrue(entry["source_files"])
            self.assertTrue(entry["last_scanned"])
            for sf in entry["source_files"]:
                self.assertTrue(sf["path"])
                self.assertEqual(len(sf["hash"]), 64)  # sha256 hex
        # Spot-check: Account/accountName entry backed by AccountForm.tsx.
        acct = next(
            e for e in manifest["entries"]
            if e["section"] == "entity_properties"
            and e["key"] == "Account/accountName"
        )
        self.assertEqual(
            [sf["path"] for sf in acct["source_files"]],
            ["pages/Account/AccountForm.tsx"],
        )

    def test_capture_baseline_on_missing_source_writes_empty_manifest(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector = OntologyDriftDetector(
                project_name="p",
                config_dir=tmp,
                source_root=tmp / "nonexistent",
                route_config_path=tmp / "no_routes.tsx",
            )
            manifest = detector.capture_baseline()
            self.assertEqual(manifest["entries"], [])
            self.assertTrue(detector.manifest_path.exists())


# ── Part 2: detect_drift — no changes ────────────────────────────────────


class TestNoDrift(unittest.TestCase):
    """detect_drift returns an empty list when source is unchanged."""

    def test_no_changes_returns_empty_list(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            detector.capture_baseline()
            reports = detector.detect_drift()
        self.assertEqual(reports, [])

    def test_get_entries_needing_update_empty_when_no_drift(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            detector.capture_baseline()
            keys = detector.get_entries_needing_update()
        self.assertEqual(keys, [])


# ── Part 3: source file modified → drifted ───────────────────────────────


class TestSourceModified(unittest.TestCase):
    """A source file's content change → drifted report."""

    def test_modified_form_file_flags_entity_property_drifted(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, _ = _make_detector(tmp)
            detector.capture_baseline()
            # Modify AccountForm.tsx content (change the label text).
            form_file = fe_root / "pages" / "Account" / "AccountForm.tsx"
            form_file.write_text(
                _FORM_TSX.replace("Account Name", "Account Name Edit"),
                encoding="utf-8",
            )
            reports = detector.detect_drift()

        drifted = [r for r in reports if r.drift_type == DRIFT_CHANGED]
        self.assertTrue(drifted)
        # The Account/accountName entity_property entry drifted.
        acct_drift = [
            r for r in drifted
            if r.section == "entity_properties"
            and r.ontology_key == "Account/accountName"
        ]
        self.assertTrue(acct_drift)
        self.assertEqual(
            acct_drift[0].changed_files, ["pages/Account/AccountForm.tsx"],
        )

    def test_modified_route_config_flags_scenarios_drifted(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, routes_path = _make_detector(tmp)
            detector.capture_baseline()
            # Modify the route config content.
            routes_path.write_text(
                _ROUTES_TSX.replace("/login", "/signin"),
                encoding="utf-8",
            )
            reports = detector.detect_drift()

        drifted = [r for r in reports if r.drift_type == DRIFT_CHANGED]
        # Scenarios AND navigation_preconditions are backed by the route
        # config — both must report drifted.
        scenario_drift = [
            r for r in drifted if r.section == "scenarios"
        ]
        nav_drift = [
            r for r in drifted if r.section == "navigation_preconditions"
        ]
        self.assertTrue(scenario_drift)
        self.assertTrue(nav_drift)


# ── Part 4: source file deleted → source_missing ─────────────────────────


class TestSourceMissing(unittest.TestCase):
    """A deleted source file → source_missing report."""

    def test_deleted_form_file_flags_entity_property_source_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, _ = _make_detector(tmp)
            detector.capture_baseline()
            # Delete AccountForm.tsx → entity_properties:Account/accountName
            # loses its only source file.
            (fe_root / "pages" / "Account" / "AccountForm.tsx").unlink()
            reports = detector.detect_drift()

        missing = [r for r in reports if r.drift_type == DRIFT_SOURCE_MISSING]
        self.assertTrue(missing)
        acct_missing = [
            r for r in missing
            if r.section == "entity_properties"
            and r.ontology_key == "Account/accountName"
        ]
        self.assertTrue(acct_missing)
        self.assertEqual(
            acct_missing[0].changed_files, ["pages/Account/AccountForm.tsx"],
        )

    def test_deleted_route_config_flags_scenarios_source_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, routes_path = _make_detector(tmp)
            detector.capture_baseline()
            routes_path.unlink()
            reports = detector.detect_drift()

        missing = [r for r in reports if r.drift_type == DRIFT_SOURCE_MISSING]
        scenario_missing = [r for r in missing if r.section == "scenarios"]
        self.assertTrue(scenario_missing)


# ── Part 5: new source file → new_source ─────────────────────────────────


class TestNewSource(unittest.TestCase):
    """A new source file contributing to an existing entry → new_source."""

    def test_new_form_file_same_key_adds_new_source(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, _ = _make_detector(tmp)
            detector.capture_baseline()
            # Add a second FE file in pages/Account/ with the SAME Form.Item
            # name (accountName) → the Account/accountName entry now has a
            # second source file.
            second = fe_root / "pages" / "Account" / "SecondForm.tsx"
            second.write_text(_SECOND_FORM_TSX, encoding="utf-8")
            reports = detector.detect_drift()

        new_src = [r for r in reports if r.drift_type == DRIFT_NEW_SOURCE]
        acct_new = [
            r for r in new_src
            if r.section == "entity_properties"
            and r.ontology_key == "Account/accountName"
        ]
        self.assertTrue(acct_new)
        self.assertIn("pages/Account/SecondForm.tsx",
                      acct_new[0].changed_files)

    def test_new_file_creating_new_entry_flagged_new_source(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, _ = _make_detector(tmp)
            detector.capture_baseline()
            # Add a NEW page with a Form.Item for a different property →
            # creates a brand-new entity_property entry (absent from
            # baseline) → flagged new_source.
            env_dir = fe_root / "pages" / "Environment"
            env_dir.mkdir(parents=True, exist_ok=True)
            (env_dir / "EnvForm.tsx").write_text(
                '<Form><Form.Item label="Env Name" name="envId">'
                "<input /></Form.Item></Form>",
                encoding="utf-8",
            )
            reports = detector.detect_drift()

        new_src = [r for r in reports if r.drift_type == DRIFT_NEW_SOURCE]
        env_new = [
            r for r in new_src
            if r.section == "entity_properties"
            and r.ontology_key.endswith("/envId")
        ]
        self.assertTrue(env_new)


# ── Part 6: manifest missing → all entries flagged ───────────────────────


class TestManifestMissing(unittest.TestCase):
    """First-run behavior: manifest absent → all entries flagged."""

    def test_manifest_missing_flags_all_current_entries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            # No capture_baseline() → manifest absent.
            self.assertFalse(detector.manifest_path.exists())
            reports = detector.detect_drift()

        self.assertTrue(reports)
        # Every report is baseline_missing.
        self.assertTrue(
            all(r.drift_type == DRIFT_BASELINE_MISSING for r in reports)
        )
        # Every report carries its source files.
        for r in reports:
            self.assertTrue(r.changed_files, msg=f"{r} has no changed_files")

    def test_manifest_missing_get_entries_returns_all_keys(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            keys = detector.get_entries_needing_update()

        self.assertTrue(keys)
        # All four sections represented.
        sections = {k.split(":", 1)[0] for k in keys}
        self.assertEqual(sections, {
            "entity_properties", "scenarios",
            "runtime_states", "navigation_preconditions",
        })

    def test_malformed_manifest_treated_as_baseline_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            # Write a malformed manifest.
            detector.manifest_path.parent.mkdir(parents=True, exist_ok=True)
            detector.manifest_path.write_text(
                "project: p\nentries: [this is not, valid yaml\n",
                encoding="utf-8",
            )
            reports = detector.detect_drift()
        self.assertTrue(reports)
        self.assertTrue(
            all(r.drift_type == DRIFT_BASELINE_MISSING for r in reports)
        )


# ── Part 7: get_entries_needing_update ────────────────────────────────────


class TestGetEntriesNeedingUpdate(unittest.TestCase):
    """get_entries_needing_update returns only drifted decision keys."""

    def test_returns_only_drifted_keys(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, _ = _make_detector(tmp)
            detector.capture_baseline()
            # Modify ONLY AccountForm.tsx → only entity_properties:Account/
            # accountName (and roleId) drift; runtime_states / scenarios
            # remain stable.
            (fe_root / "pages" / "Account" / "AccountForm.tsx").write_text(
                _FORM_TSX.replace("Account Name", "Edited"),
                encoding="utf-8",
            )
            keys = detector.get_entries_needing_update()

        self.assertTrue(keys)
        # Every returned key is an entity_properties key (the only drifted
        # section). Format: "<section>:<ontology_key>".
        for k in keys:
            self.assertTrue(k.startswith("entity_properties:"))
        # The Account/accountName key is present.
        self.assertIn("entity_properties:Account/accountName", keys)
        # No runtime_states / scenarios keys leaked in.
        self.assertFalse(any(k.startswith("scenarios:") for k in keys))
        self.assertFalse(any(k.startswith("runtime_states:") for k in keys))

    def test_decision_key_format(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            reports = detector.detect_drift()
        # baseline_missing reports present; decision_key = "section:key".
        keys = {r.decision_key for r in reports}
        self.assertTrue(all(":" in k for k in keys))


# ── Part 8: integration hook ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─


class _FakeLLMClient:
    """Fake AzureOpenAIClient with scripted responses.

    A SINGLE instance is reused across the ``reinfer_drifted_entries`` call
    (per the cached-MockLocator guidance: avoid returning new instances so
    call counts persist on the same object). ``call_count`` records how
    many ``__call__`` invocations happened — used to assert only drifted
    sections were re-inferred.
    """

    def __init__(self, configured=True, response="[{}]"):
        self._configured = configured
        self._response = response
        self.call_count = 0

    def is_configured(self):
        return self._configured

    def __call__(self, prompt, context=""):
        self.call_count += 1
        return self._response


class TestReinferDriftedEntries(unittest.TestCase):
    """reinfer_drifted_entries re-infers ONLY drifted sections."""

    def test_only_drifted_sections_are_re_inferred(self):
        # A configured fake client returning a valid JSON array → the LLM
        # path is exercised once per drifted section.
        fake_client = _FakeLLMClient(
            configured=True,
            response=(
                '[{"entity":"Account","name":"accountName",'
                '"dom_label":"Edited","dom_selector_hint":"x"}]'
            ),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, _ = _make_detector(tmp)
            detector.capture_baseline()
            # Modify AccountForm.tsx → only entity_properties drifts.
            (fe_root / "pages" / "Account" / "AccountForm.tsx").write_text(
                _FORM_TSX.replace("Account Name", "Edited"),
                encoding="utf-8",
            )
            proposals = detector.reinfer_drifted_entries(
                llm_client=fake_client,
            )

        # Only entity_properties was re-inferred → exactly one LLM call.
        self.assertEqual(fake_client.call_count, 1)
        self.assertEqual(
            proposals["drifted_sections"], ["entity_properties"],
        )
        self.assertEqual(len(proposals["entity_properties"]), 1)
        # Non-drifted sections are empty (not re-inferred).
        self.assertEqual(proposals["scenarios"], [])
        self.assertEqual(proposals["runtime_states"], [])
        self.assertEqual(proposals["navigation_preconditions"], [])
        # LLM path succeeded → source is "llm".
        self.assertEqual(proposals["source"], "llm")

    def test_no_drift_returns_empty_proposals_no_llm_calls(self):
        fake_client = _FakeLLMClient(configured=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, _, _ = _make_detector(tmp)
            detector.capture_baseline()
            proposals = detector.reinfer_drifted_entries(
                llm_client=fake_client,
            )
        # Nothing drifted → no re-inference, no LLM calls.
        self.assertEqual(fake_client.call_count, 0)
        self.assertEqual(proposals["drifted_sections"], [])
        self.assertEqual(proposals["source"], "rule_fallback")

    def test_unconfigured_client_falls_back_to_rule_based(self):
        # Per spec 横切原则: no API key → rule-based fallback, never raises.
        fake_client = _FakeLLMClient(configured=False)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            detector, fe_root, _ = _make_detector(tmp)
            detector.capture_baseline()
            (fe_root / "pages" / "Account" / "AccountForm.tsx").write_text(
                _FORM_TSX.replace("Account Name", "Edited"),
                encoding="utf-8",
            )
            proposals = detector.reinfer_drifted_entries(
                llm_client=fake_client,
            )
        # Rule-based fallback proposals are non-empty for entity_properties
        # (Form.Item scan still runs) and marked llm_inferred=False.
        self.assertTrue(proposals["entity_properties"])
        self.assertTrue(
            all(not p.get("llm_inferred") for p in proposals["entity_properties"])
        )
        self.assertEqual(proposals["source"], "rule_fallback")


if __name__ == "__main__":
    unittest.main()
