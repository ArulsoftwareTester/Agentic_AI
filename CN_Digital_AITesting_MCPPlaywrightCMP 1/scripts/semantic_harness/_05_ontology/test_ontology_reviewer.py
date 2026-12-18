"""Unit tests for ontology_reviewer — spec `ontology-llm-augmentation-and-
scale` Phase 1 SubTask 1.3.

Verifies the human review gate contract:

  1. ``list_proposals`` loads pending proposals from
     ``ontology_updates_pending.yaml`` (entity_properties / scenarios /
     runtime_states / navigation_preconditions).
  2. ``apply_decisions`` approves a proposal → merged into ontology.yaml.
  3. ``apply_decisions`` rejects a proposal → stays in pending, not merged.
  4. ``apply_decisions`` modifies a proposal → modified value merged.
  5. Manual entries (``llm_inferred: false``) are preserved when a
     conflicting LLM proposal is approved (manual priority).
  6. ``ontology.yaml.bak`` is created before every merge.
  7. All canonical-file writes are atomic (temp + ``os.replace``).
  8. Approved/modified proposals are cleared from the pending file;
     rejected/deferred proposals remain.
  9. Audit log records every approve/reject/modify decision with timestamp.

Per the cached-MockLocator guidance: a SINGLE OntologyReviewer instance is
reused across assertions within each test method (avoid new instances per
call so internal state stays consistent).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_05_ontology/test_ontology_reviewer.py -v

Or::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._05_ontology.test_ontology_reviewer -v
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

import yaml  # noqa: E402

from semantic_harness._05_ontology.ontology_reviewer import (  # noqa: E402
    MergeResult,
    OntologyReviewer,
    Proposal,
    _atomic_write_text,
    _entry_key,
    _load_proposals_from_pending,
    _should_skip_for_manual_priority,
    audit_log_path,
    backup_path,
    ontology_yaml_path,
    pending_proposals_path,
)


# ── Test fixtures (synthetic pending + ontology YAML) ─────────────────────


def _pending_yaml(
    *,
    project: str = "test_project",
    source: str = "llm",
    entity_properties: list | None = None,
    scenarios: list | None = None,
    runtime_states: list | None = None,
    navigation_preconditions: list | None = None,
) -> dict:
    """Build a pending-proposals dict matching ``write_pending_proposals``."""
    return {
        "project": project,
        "generated_at": "2026-08-26T10:00:00+00:00",
        "source": source,
        "entity_properties": entity_properties or [],
        "scenarios": scenarios or [],
        "runtime_states": runtime_states or [],
        "navigation_preconditions": navigation_preconditions or [],
    }


def _onto_yaml(
    *,
    project: str = "test_project",
    entity_properties: list | None = None,
    scenarios: list | None = None,
    runtime_states: list | None = None,
    navigation_preconditions: list | None = None,
    navigation: list | None = None,
) -> dict:
    """Build a minimal ontology.yaml dict with the merge-target sections.

    The real testing_coworker.ontology.yaml carries many more sections
    (entity_hierarchy, core_flows, triples, ...). The reviewer only touches
    the four proposal-target sections + the audit log; the others are
    preserved untouched (deep dict merge).
    """
    data = {"project": project, "industry": ""}
    if entity_properties is not None:
        data["entity_properties"] = entity_properties
    if scenarios is not None:
        data["scenarios"] = scenarios
    if runtime_states is not None:
        data["runtime_states"] = runtime_states
    if navigation_preconditions is not None:
        data["navigation_preconditions"] = navigation_preconditions
    if navigation is not None:
        data["navigation"] = navigation
    return data


def _write_yaml(path: Path, data: dict) -> Path:
    """Write a dict as YAML to path, returning the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    path.write_text(text, encoding="utf-8")
    return path


def _read_yaml(path: Path) -> dict:
    """Read a YAML file as a dict (empty dict when absent)."""
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


# ── Sample proposal entries (mirroring ontology_llm_filler output) ────────


_LLM_ENTITY_PROP = {
    "entity": "Account",
    "name": "accountName",
    "dom_label": "Account Name (LLM)",
    "dom_selector_hint": "form item[label='Account Name (LLM)']",
    "source_file": "AccountForm.tsx",
    "line_no": 42,
    "llm_inferred": True,
}

_LLM_SCENARIO = {
    "target_url": "/account",
    "page_name": "Account",
    "navigation_preconditions": [
        {
            "type": "project_context_ready",
            "wait_for": "project loaded",
            "timeout_ms": 7000,
            "detect": ".anticon-appstore-add",
        }
    ],
    "llm_inferred": True,
}

_LLM_RUNTIME_STATE = {
    "page": "CasePage",
    "name": "modal_open",
    "detect": ".ant-modal-content",
    "affects": ["modal_submit", "modal_cancel"],
    "source_file": "CasePage.tsx",
    "line_no": 7,
    "llm_inferred": True,
}

_LLM_NAV_PRECONDITION = {
    "target_url": "/library",
    "navigation_preconditions": [
        {
            "type": "project_context_ready",
            "wait_for": "ProjectSelector renders",
            "timeout_ms": 5000,
            "detect": ".anticon-appstore-add",
        }
    ],
    "llm_inferred": True,
}

_MANUAL_ENTITY_PROP = {
    "entity": "Account",
    "name": "accountName",
    "dom_label": "Manual Account Name",
    "dom_selector_hint": "form item[label='Manual Account Name']",
    "llm_inferred": False,
}


# ── Part 1: list_proposals ────────────────────────────────────────────────


class TestListProposals(unittest.TestCase):
    """list_proposals loads pending proposals from the pending YAML."""

    def test_returns_empty_when_pending_file_absent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reviewer = OntologyReviewer("p", config_dir=Path(tmpdir))
            self.assertEqual(reviewer.list_proposals(), [])

    def test_loads_all_four_sections(self):
        pending = _pending_yaml(
            entity_properties=[_LLM_ENTITY_PROP],
            scenarios=[_LLM_SCENARIO],
            runtime_states=[_LLM_RUNTIME_STATE],
            navigation_preconditions=[_LLM_NAV_PRECONDITION],
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            proposals = reviewer.list_proposals()
        # Four proposals — one per section.
        self.assertEqual(len(proposals), 4)
        sections = {p.section for p in proposals}
        self.assertEqual(
            sections,
            {"entity_properties", "scenarios", "runtime_states",
             "navigation_preconditions"},
        )

    def test_derives_decision_key_per_section(self):
        pending = _pending_yaml(
            entity_properties=[_LLM_ENTITY_PROP],
            scenarios=[_LLM_SCENARIO],
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            proposals = reviewer.list_proposals()
        by_section = {p.section: p for p in proposals}
        # entity_properties key = "<entity>/<name>".
        self.assertEqual(
            by_section["entity_properties"].key, "Account/accountName",
        )
        self.assertEqual(
            by_section["entity_properties"].decision_key,
            "entity_properties:Account/accountName",
        )
        # scenarios key = "<target_url>".
        self.assertEqual(by_section["scenarios"].key, "/account")
        self.assertEqual(
            by_section["scenarios"].decision_key, "scenarios:/account",
        )

    def test_carries_llm_inferred_flag_and_source_evidence(self):
        pending = _pending_yaml(
            runtime_states=[_LLM_RUNTIME_STATE],
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            proposals = reviewer.list_proposals()
        state = proposals[0]
        self.assertTrue(state.llm_inferred)
        # Source evidence derived from source_file:line_no.
        self.assertEqual(state.source_evidence, "CasePage.tsx:L7")

    def test_skips_unkeyable_entries(self):
        # Entry missing the name (entity_properties) has no key → skipped.
        pending = _pending_yaml(
            entity_properties=[
                {"entity": "X", "dom_label": "no name", "llm_inferred": True},
                _LLM_ENTITY_PROP,
            ],
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            proposals = reviewer.list_proposals()
        # Only the keyable entry survives.
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0].key, "Account/accountName")

    def test_malformed_yaml_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pending = pending_proposals_path("p", tmp)
            pending.parent.mkdir(parents=True, exist_ok=True)
            pending.write_text(
                "project: p\nentity_properties: [this is not, valid yaml\n",
                encoding="utf-8",
            )
            reviewer = OntologyReviewer("p", config_dir=tmp)
            # Malformed YAML is logged at WARNING and returns an empty list
            # (the reviewer never raises on bad pending input).
            self.assertEqual(reviewer.list_proposals(), [])


# ── Part 2: approve a proposal → merged into ontology.yaml ────────────────


class TestApproveProposal(unittest.TestCase):
    """Approving a proposal merges it into ontology.yaml."""

    def test_approve_entity_property_merges_into_ontology_yaml(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            onto = _read_yaml(ontology_yaml_path("p", tmp))
        # Merge succeeded: one proposal approved + merged.
        self.assertEqual(result.approved_count, 1)
        self.assertEqual(result.rejected_count, 0)
        self.assertEqual(result.modified_count, 0)
        self.assertEqual(result.skipped_count, 0)
        self.assertIsNotNone(result.merged_path)
        # The ontology.yaml now carries the entity_property with the LLM
        # label and the llm_inferred flag.
        props = onto.get("entity_properties", [])
        self.assertEqual(len(props), 1)
        self.assertEqual(props[0]["dom_label"], "Account Name (LLM)")
        self.assertTrue(props[0]["llm_inferred"])

    def test_approve_runtime_state_merges_grouped_by_page(self):
        pending = _pending_yaml(runtime_states=[_LLM_RUNTIME_STATE])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions(
                {"runtime_states:CasePage/modal_open": "approve"},
            )
            onto = _read_yaml(ontology_yaml_path("p", tmp))
        states = onto.get("runtime_states", [])
        self.assertEqual(len(states), 1)
        self.assertEqual(states[0]["page"], "CasePage")
        self.assertEqual(states[0]["name"], "modal_open")
        self.assertIn("modal_submit", states[0]["affects"])

    def test_approve_scenario_merges_navigation_preconditions(self):
        pending = _pending_yaml(scenarios=[_LLM_SCENARIO])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions({"scenarios:/account": "approve"})
            onto = _read_yaml(ontology_yaml_path("p", tmp))
        sc = onto.get("scenarios", [])
        self.assertEqual(len(sc), 1)
        self.assertEqual(sc[0]["target_url"], "/account")
        self.assertEqual(len(sc[0]["navigation_preconditions"]), 1)
        self.assertEqual(
            sc[0]["navigation_preconditions"][0]["detect"],
            ".anticon-appstore-add",
        )

    def test_approve_creates_ontology_yaml_when_absent(self):
        # No ontology.yaml yet — merge should create it.
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            self.assertFalse(ontology_yaml_path("p", tmp).exists())
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            self.assertTrue(ontology_yaml_path("p", tmp).exists())


# ── Part 3: reject a proposal → stays in pending, not merged ───────────────


class TestRejectProposal(unittest.TestCase):
    """Rejecting a proposal keeps it in pending, does not touch ontology."""

    def test_reject_keeps_proposal_in_pending(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "reject"},
            )
            onto = _read_yaml(ontology_yaml_path("p", tmp))
            pending_after = _read_yaml(pending_proposals_path("p", tmp))
        # Rejected proposal is NOT merged.
        self.assertEqual(result.rejected_count, 1)
        self.assertEqual(result.approved_count, 0)
        self.assertIsNone(result.merged_path)
        self.assertEqual(onto.get("entity_properties", []), [])
        # The proposal remains in the pending file for a later review pass.
        self.assertEqual(len(pending_after.get("entity_properties", [])), 1)
        self.assertEqual(
            pending_after["entity_properties"][0]["dom_label"],
            "Account Name (LLM)",
        )

    def test_ontology_yaml_unchanged_when_all_rejected(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        onto = _onto_yaml(entity_properties=[_MANUAL_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            onto_path = ontology_yaml_path("p", tmp)
            _write_yaml(onto_path, onto)
            before = onto_path.read_text(encoding="utf-8")
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "reject"},
            )
            after = onto_path.read_text(encoding="utf-8")
        # No backup created, no merge — ontology.yaml byte-for-byte unchanged.
        self.assertEqual(before, after)
        self.assertFalse(backup_path("p", tmp).exists())


# ── Part 4: modify a proposal → modified value merged ────────────────────


class TestModifyProposal(unittest.TestCase):
    """Modifying a proposal merges the modified value into ontology.yaml."""

    def test_modify_replaces_value_in_ontology(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        modified_value = {
            "entity": "Account",
            "name": "accountName",
            "dom_label": "Reviewer-Corrected Label",
            "dom_selector_hint": "form item[label='Reviewer-Corrected Label']",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName":
                 f"modify:{json.dumps(modified_value)}"},
            )
            onto = _read_yaml(ontology_yaml_path("p", tmp))
        self.assertEqual(result.modified_count, 1)
        self.assertEqual(result.approved_count, 0)
        self.assertIsNotNone(result.merged_path)
        props = onto.get("entity_properties", [])
        self.assertEqual(len(props), 1)
        # The modified dom_label is merged (not the original LLM one).
        self.assertEqual(
            props[0]["dom_label"], "Reviewer-Corrected Label",
        )
        # The llm_inferred flag is preserved from the proposal (the human
        # edit does not change the source provenance).
        self.assertTrue(props[0]["llm_inferred"])

    def test_modify_with_invalid_json_defers(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName":
                 "modify:not valid json"},
            )
            onto = _read_yaml(ontology_yaml_path("p", tmp))
            pending_after = _read_yaml(pending_proposals_path("p", tmp))
        # Bad JSON → treated as deferred: no merge, proposal kept in pending.
        self.assertEqual(result.modified_count, 0)
        self.assertIsNone(result.merged_path)
        self.assertEqual(onto.get("entity_properties", []), [])
        self.assertEqual(len(pending_after.get("entity_properties", [])), 1)


# ── Part 5: manual entry preserved on conflict (manual priority) ──────────


class TestManualEntryPreserved(unittest.TestCase):
    """llm_inferred: false takes priority over llm_inferred: true on conflict."""

    def test_manual_entry_not_overwritten_by_llm_proposal(self):
        # ontology.yaml already has a manual entry at the same key.
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        onto = _onto_yaml(entity_properties=[_MANUAL_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), onto)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            onto_after = _read_yaml(ontology_yaml_path("p", tmp))
        # The manual entry won: skipped, not merged.
        self.assertEqual(result.approved_count, 0)
        self.assertEqual(result.skipped_count, 1)
        self.assertIsNone(result.merged_path)
        props = onto_after.get("entity_properties", [])
        self.assertEqual(len(props), 1)
        # Manual label preserved — the LLM label did NOT overwrite it.
        self.assertEqual(props[0]["dom_label"], "Manual Account Name")
        self.assertFalse(props[0]["llm_inferred"])

    def test_llm_entry_replaced_by_newer_llm_proposal(self):
        # Existing LLM entry CAN be updated by a newer approved LLM proposal
        # (manual priority only blocks LLM→manual overwrite, not LLM→LLM).
        existing_llm = {
            "entity": "Account", "name": "accountName",
            "dom_label": "Old LLM Label", "llm_inferred": True,
        }
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        onto = _onto_yaml(entity_properties=[existing_llm])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), onto)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            onto_after = _read_yaml(ontology_yaml_path("p", tmp))
        self.assertEqual(result.approved_count, 1)
        self.assertEqual(result.skipped_count, 0)
        props = onto_after.get("entity_properties", [])
        self.assertEqual(len(props), 1)
        self.assertEqual(props[0]["dom_label"], "Account Name (LLM)")

    def test_modify_on_manual_entry_preserves_manual(self):
        # A human "modify" decision on a proposal that carries
        # llm_inferred=True still triggers the manual-priority skip when the
        # existing entry is manual. The guard protects manual entries from
        # LLM proposals (including modified LLM proposals). The human would
        # need to author the proposal with llm_inferred=False to override a
        # manual entry.
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        onto = _onto_yaml(entity_properties=[_MANUAL_ENTITY_PROP])
        modified_value = {
            "entity": "Account", "name": "accountName",
            "dom_label": "Human Override",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), onto)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName":
                 f"modify:{json.dumps(modified_value)}"},
            )
            onto_after = _read_yaml(ontology_yaml_path("p", tmp))
        # Modify on a manual entry with an LLM-sourced proposal: skipped.
        self.assertEqual(result.modified_count, 0)
        self.assertEqual(result.skipped_count, 1)
        props = onto_after.get("entity_properties", [])
        self.assertEqual(props[0]["dom_label"], "Manual Account Name")
        self.assertFalse(props[0]["llm_inferred"])

    def test_unit_should_skip_for_manual_priority(self):
        # Direct unit check of the priority predicate.
        manual_existing = {"llm_inferred": False}
        llm_proposal = Proposal(
            section="x", key="k", value={}, llm_inferred=True,
        )
        rule_proposal = Proposal(
            section="x", key="k", value={}, llm_inferred=False,
        )
        self.assertTrue(
            _should_skip_for_manual_priority(manual_existing, llm_proposal)
        )
        # Rule-based proposal (llm_inferred=False) does NOT trigger the
        # manual-priority skip — both are non-LLM, the merge proceeds.
        self.assertFalse(
            _should_skip_for_manual_priority(manual_existing, rule_proposal)
        )
        # LLM existing entry does NOT trigger the skip (only manual existing).
        llm_existing = {"llm_inferred": True}
        self.assertFalse(
            _should_skip_for_manual_priority(llm_existing, llm_proposal)
        )


# ── Part 6: backup created before merge ──────────────────────────────────


class TestBackupCreated(unittest.TestCase):
    """ontology.yaml is backed up to .bak before any merge."""

    def test_backup_created_when_ontology_exists(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        onto = _onto_yaml()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            onto_path = ontology_yaml_path("p", tmp)
            _write_yaml(onto_path, onto)
            onto_text_before = onto_path.read_text(encoding="utf-8")
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            bak = backup_path("p", tmp)
            self.assertTrue(bak.exists())
            # The .bak matches the pre-merge ontology.yaml content.
            self.assertEqual(
                bak.read_text(encoding="utf-8"), onto_text_before,
            )
            self.assertIsNotNone(result.backup_path)
            self.assertEqual(result.backup_path, bak)

    def test_no_backup_when_ontology_absent(self):
        # No prior ontology.yaml → nothing to back up. Merge still proceeds
        # (creates ontology.yaml from scratch).
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            self.assertFalse(backup_path("p", tmp).exists())
            self.assertIsNone(result.backup_path)
            self.assertTrue(ontology_yaml_path("p", tmp).exists())

    def test_backup_preserved_across_multiple_merges(self):
        # Each merge overwrites the prior .bak — the backup always reflects
        # the immediately-preceding ontology.yaml state.
        pending1 = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending1)
            onto_path = ontology_yaml_path("p", tmp)
            _write_yaml(onto_path, _onto_yaml(entity_properties=[
                {"entity": "Account", "name": "old",
                 "dom_label": "v1", "llm_inferred": True}
            ]))
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            bak1_text = backup_path("p", tmp).read_text(encoding="utf-8")
            # The .bak holds the v1 state.
            self.assertIn("v1", bak1_text)


# ── Part 7: atomic write (temp + os.replace) ──────────────────────────────


class TestAtomicWrite(unittest.TestCase):
    """All canonical-file writes use temp + os.replace (atomic semantics)."""

    def test_atomic_write_text_uses_temp_then_rename(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            target = tmp / "out.yaml"
            replace_calls = []
            original_replace = os.replace

            def spy_replace(src, dst):
                replace_calls.append((Path(src), Path(dst)))
                return original_replace(src, dst)

            with patch(
                "semantic_harness._05_ontology.ontology_reviewer.os.replace",
                side_effect=spy_replace,
            ):
                _atomic_write_text(target, "hello: world\n")
            self.assertTrue(target.exists())
            self.assertEqual(
                target.read_text(encoding="utf-8"), "hello: world\n",
            )
            # os.replace was called once with the final target as dst.
            self.assertTrue(any(
                call[1] == target for call in replace_calls
            ))
            # No leftover temp files in the directory.
            leftover = [f for f in tmp.iterdir() if f.name.startswith(".out.yaml.")]
            self.assertEqual(leftover, [])

    def test_atomic_write_cleans_up_temp_on_failure(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            target = tmp / "out.yaml"
            # Make os.replace raise — simulates a cross-filesystem or
            # permission error. The temp file must be cleaned up and the
            # target must NOT exist.
            with patch(
                "semantic_harness._05_ontology.ontology_reviewer.os.replace",
                side_effect=OSError("simulated replace failure"),
            ):
                with self.assertRaises(OSError):
                    _atomic_write_text(target, "content")
            self.assertFalse(target.exists())
            # No leftover temp files.
            leftover = [f for f in tmp.iterdir() if f.name.startswith(".out.yaml.")]
            self.assertEqual(leftover, [])

    def test_apply_decisions_uses_atomic_write_for_ontology(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            onto_path = ontology_yaml_path("p", tmp)
            reviewer = OntologyReviewer("p", config_dir=tmp)

            replace_targets: list[Path] = []
            original_replace = os.replace

            def spy_replace(src, dst):
                replace_targets.append(Path(dst))
                return original_replace(src, dst)

            with patch(
                "semantic_harness._05_ontology.ontology_reviewer.os.replace",
                side_effect=spy_replace,
            ):
                reviewer.apply_decisions(
                    {"entity_properties:Account/accountName": "approve"},
                )
            # ontology.yaml was the final target of at least one
            # os.replace call (the merged write). The backup and pending
            # rewrite also go through atomic write, so all three paths
            # appear among the targets.
            self.assertIn(onto_path, replace_targets)
            self.assertIn(backup_path("p", tmp), replace_targets)
            self.assertIn(pending_proposals_path("p", tmp), replace_targets)


# ── Part 8: clears merged proposals from pending; keeps rejected/deferred ─


class TestClearsMergedFromPending(unittest.TestCase):
    """Approved/modified proposals are removed from pending; others stay."""

    def test_approved_removed_rejected_kept_in_pending(self):
        # Two proposals: one approved, one rejected. After apply_decisions,
        # the pending file keeps only the rejected one.
        approved_prop = _LLM_ENTITY_PROP
        rejected_prop = {
            "entity": "Role", "name": "roleId",
            "dom_label": "Role", "dom_selector_hint": "form item[label='Role']",
            "llm_inferred": True,
        }
        pending = _pending_yaml(entity_properties=[approved_prop, rejected_prop])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            result = reviewer.apply_decisions({
                "entity_properties:Account/accountName": "approve",
                "entity_properties:Role/roleId": "reject",
            })
            pending_after = _read_yaml(pending_proposals_path("p", tmp))
        self.assertEqual(result.approved_count, 1)
        self.assertEqual(result.rejected_count, 1)
        # Only the rejected proposal remains in pending.
        props_after = pending_after.get("entity_properties", [])
        self.assertEqual(len(props_after), 1)
        self.assertEqual(props_after[0]["name"], "roleId")

    def test_undecided_proposals_deferred_in_pending(self):
        # A proposal with no decision in the dict is deferred — kept in
        # pending for a later review pass.
        decided_prop = _LLM_ENTITY_PROP
        deferred_prop = {
            "entity": "Role", "name": "roleId",
            "dom_label": "Role", "llm_inferred": True,
        }
        pending = _pending_yaml(
            entity_properties=[decided_prop, deferred_prop],
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            # Only one decision provided — the other proposal is deferred.
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            pending_after = _read_yaml(pending_proposals_path("p", tmp))
        props_after = pending_after.get("entity_properties", [])
        self.assertEqual(len(props_after), 1)
        self.assertEqual(props_after[0]["name"], "roleId")

    def test_pending_header_preserved_after_rewrite(self):
        # The project / generated_at / source header fields are preserved
        # when the pending file is rewritten (only the section lists change).
        pending = _pending_yaml(
            project="my_proj", source="llm",
            entity_properties=[_LLM_ENTITY_PROP],
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            pending_after = _read_yaml(pending_proposals_path("p", tmp))
        self.assertEqual(pending_after["project"], "my_proj")
        self.assertEqual(pending_after["source"], "llm")
        self.assertIn("generated_at", pending_after)


# ── Part 9: audit log records decisions with timestamp ────────────────────


class TestAuditLog(unittest.TestCase):
    """The audit log records every approve/reject/modify with a timestamp."""

    def test_audit_log_records_approve_and_reject(self):
        approved = _LLM_ENTITY_PROP
        rejected = {
            "entity": "Role", "name": "roleId",
            "dom_label": "Role", "llm_inferred": True,
        }
        pending = _pending_yaml(entity_properties=[approved, rejected])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions({
                "entity_properties:Account/accountName": "approve",
                "entity_properties:Role/roleId": "reject",
            })
            log_text = audit_log_path("p", tmp).read_text(encoding="utf-8")
        lines = [ln for ln in log_text.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 2)
        # Each line carries the ISO-8601 timestamp prefix.
        for ln in lines:
            self.assertRegex(ln, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
        # The approve + reject decisions are both recorded.
        approve_line = next(ln for ln in lines if "decision=approve" in ln)
        reject_line = next(ln for ln in lines if "decision=reject" in ln)
        self.assertIn("section=entity_properties", approve_line)
        self.assertIn("key=Account/accountName", approve_line)
        self.assertIn("outcome=merged", approve_line)
        self.assertIn("outcome=kept_pending", reject_line)
        self.assertIn("key=Role/roleId", reject_line)

    def test_audit_log_records_modify_with_modified_value(self):
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        modified_value = {
            "entity": "Account", "name": "accountName",
            "dom_label": "Modified Label",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions({
                "entity_properties:Account/accountName":
                f"modify:{json.dumps(modified_value)}",
            })
            log_text = audit_log_path("p", tmp).read_text(encoding="utf-8")
        lines = [ln for ln in log_text.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1)
        modify_line = lines[0]
        self.assertIn("decision=modify", modify_line)
        # The audit value field carries the MODIFIED value, not the original.
        self.assertIn("Modified Label", modify_line)
        self.assertNotIn("Account Name (LLM)", modify_line)

    def test_audit_log_appends_across_calls(self):
        # Two sequential apply_decisions calls both append to the same log.
        pending1 = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        pending2 = _pending_yaml(entity_properties=[{
            "entity": "Role", "name": "roleId",
            "dom_label": "Role", "llm_inferred": True,
        }])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(ontology_yaml_path("p", tmp), _onto_yaml())
            reviewer = OntologyReviewer("p", config_dir=tmp)
            # First review pass.
            _write_yaml(pending_proposals_path("p", tmp), pending1)
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            # Second review pass.
            _write_yaml(pending_proposals_path("p", tmp), pending2)
            reviewer.apply_decisions(
                {"entity_properties:Role/roleId": "approve"},
            )
            log_text = audit_log_path("p", tmp).read_text(encoding="utf-8")
        lines = [ln for ln in log_text.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 2)


# ── Part 10: deep-merge preserves unrelated ontology sections ────────────


class TestDeepMergePreservesSections(unittest.TestCase):
    """The merge preserves existing ontology.yaml sections it doesn't touch."""

    def test_unrelated_sections_preserved(self):
        # ontology.yaml carries a `navigation` section (the real
        # testing_coworker file does). The reviewer must NOT drop it when
        # merging an entity_property proposal.
        nav = [{
            "action": "click menu Home", "target_url": "/home",
            "preconditions": [{
                "type": "project_context_ready",
                "detect": ".anticon-appstore-add",
            }],
        }]
        onto = _onto_yaml(navigation=nav)
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), onto)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            onto_after = _read_yaml(ontology_yaml_path("p", tmp))
        # The unrelated `navigation` section is preserved verbatim.
        self.assertEqual(onto_after.get("navigation"), nav)
        # The merged `entity_properties` section was added.
        self.assertIn("entity_properties", onto_after)
        self.assertEqual(len(onto_after["entity_properties"]), 1)

    def test_existing_merged_section_appended_not_replaced(self):
        # ontology.yaml already has an entity_property at a different key.
        # The merge must APPEND the new proposal, not replace the section.
        existing_prop = {
            "entity": "Role", "name": "roleId",
            "dom_label": "Role", "llm_inferred": False,
        }
        onto = _onto_yaml(entity_properties=[existing_prop])
        pending = _pending_yaml(entity_properties=[_LLM_ENTITY_PROP])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            _write_yaml(pending_proposals_path("p", tmp), pending)
            _write_yaml(ontology_yaml_path("p", tmp), onto)
            reviewer = OntologyReviewer("p", config_dir=tmp)
            reviewer.apply_decisions(
                {"entity_properties:Account/accountName": "approve"},
            )
            onto_after = _read_yaml(ontology_yaml_path("p", tmp))
        props = onto_after.get("entity_properties", [])
        self.assertEqual(len(props), 2)
        names = {p["name"] for p in props}
        self.assertEqual(names, {"roleId", "accountName"})


# ── Part 11: helper functions ─────────────────────────────────────────────


class TestHelpers(unittest.TestCase):
    """Direct unit tests for the module-level helper functions."""

    def test_entry_key_per_section(self):
        self.assertEqual(
            _entry_key("entity_properties",
                       {"entity": "Account", "name": "accountName"}),
            "Account/accountName",
        )
        # Missing entity → just the name.
        self.assertEqual(
            _entry_key("entity_properties", {"name": "x"}), "x",
        )
        # Missing name → empty (unkeyable).
        self.assertEqual(
            _entry_key("entity_properties", {"entity": "X"}), "",
        )
        self.assertEqual(
            _entry_key("scenarios", {"target_url": "/account"}),
            "/account",
        )
        self.assertEqual(
            _entry_key("navigation_preconditions",
                       {"target_url": "/library"}),
            "/library",
        )
        self.assertEqual(
            _entry_key("runtime_states",
                       {"page": "CasePage", "name": "modal_open"}),
            "CasePage/modal_open",
        )
        # Missing page → just the name.
        self.assertEqual(
            _entry_key("runtime_states", {"name": "modal_open"}),
            "modal_open",
        )

    def test_load_proposals_from_pending(self):
        pending = _pending_yaml(
            entity_properties=[_LLM_ENTITY_PROP],
            scenarios=[_LLM_SCENARIO],
            runtime_states=[_LLM_RUNTIME_STATE],
            navigation_preconditions=[_LLM_NAV_PRECONDITION],
        )
        proposals = _load_proposals_from_pending(pending)
        self.assertEqual(len(proposals), 4)
        # Every proposal has the required fields populated.
        for p in proposals:
            self.assertTrue(p.section)
            self.assertTrue(p.key)
            self.assertIsInstance(p.value, dict)
            self.assertIn("llm_inferred", p.value)

    def test_path_helpers(self):
        # Path helpers compose the expected filenames.
        self.assertEqual(
            ontology_yaml_path("Testing Coworker", Path("/cfg")).name,
            "testing_coworker.ontology.yaml",
        )
        self.assertEqual(
            pending_proposals_path("testing_coworker", Path("/cfg")).name,
            "testing_coworker.ontology_updates_pending.yaml",
        )
        self.assertEqual(
            backup_path("p", Path("/cfg")).name,
            "p.ontology.yaml.bak",
        )
        self.assertEqual(
            audit_log_path("p", Path("/cfg")).name,
            "p.ontology_review_audit.log",
        )


# ── Part 12: MergeResult + Proposal dataclasses ──────────────────────────


class TestDataclasses(unittest.TestCase):
    """Smoke tests for the public dataclass shapes."""

    def test_proposal_decision_key_format(self):
        p = Proposal(
            section="scenarios", key="/account",
            value={"target_url": "/account"}, llm_inferred=True,
        )
        self.assertEqual(p.decision_key, "scenarios:/account")

    def test_merge_result_defaults(self):
        r = MergeResult()
        self.assertIsNone(r.merged_path)
        self.assertIsNone(r.backup_path)
        self.assertIsNone(r.audit_log_path)
        self.assertEqual(r.approved_count, 0)
        self.assertEqual(r.rejected_count, 0)
        self.assertEqual(r.modified_count, 0)
        self.assertEqual(r.skipped_count, 0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
