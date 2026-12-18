"""Ontology write_permissions payload tests (Phase P0 — Tasks 5.1/5.2 + 3.3).

Spec: build-permission-matrix-p0 — "Ontology 挂载引用（write_permissions_ref）"
and "Flow 级权限 verdict 派生" (payload-inline portion).

Covers:
    1. valid ref (temp ontology YAML pointing at the real bundled
       permission_matrix/data/dealforce.json seed) → payload carries
       write_permissions with correct page states, the "Create Reference"
       core flow derived to verdict "noop" (ReferencePage probed_write_noop),
       and the YAML file bytes are untouched by load/payload building.
    2. no ref → payload has no write_permissions section, no exception,
       no warning (projects without a matrix are the normal case).
    3. ref → corrupt matrix JSON → no section + EXACTLY ONE warning
       (emitted by permission_matrix.loader, not duplicated).
    4. save round-trip: load → save → write_permissions_ref preserved
       verbatim; no inline write_permissions content leaks into the YAML.
    5. real dealforce.ontology.yaml (with its write_permissions_ref line) →
       payload contains write_permissions (integration smoke, incl. the
       ontology_triples_cli --full end-to-end path used by C# LoadAsync).

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_ontology_write_permissions_payload.py -v --tb=short
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._05_ontology.ontology_loader import (  # noqa: E402
    build_write_permissions_section,
    load_ontology,
    ontology_full_payload,
    save_ontology,
)

_MANAGER_LOGGER = "semantic_harness._05_ontology.ontology_manager"
_LOADER_LOGGER = "semantic_harness._00_config.permission_matrix.loader"

# Real bundled seed matrix (read-only in every test).
_REAL_MATRIX_REF = "permission_matrix/data/dealforce.json"

# Minimal ontology fixture mirroring the real dealforce.ontology.yaml key
# structure: core_flows carry name/pages/entity/action; cross_object_flows
# carry id/parent_entity/child_entity (parent_page/child_page empty).
_FIXTURE_YAML = """\
project: dealforce
industry: ''
entity_hierarchy:
  page_dependencies: []
  entities: []
test_data_naming:
  prefix: AutoTest
  unique_strategy: timestamp
  format: '{prefix}-{timestamp}'
core_flows:
- name: Create Reference
  pages:
  - Reference
  priority: P3
  entity: Reference
  action: create
  ui_selector: + New Reference
- name: Search Reference
  pages:
  - Reference
  priority: P3
  entity: Reference
  action: search
cross_object_flows:
- id: team_view_to_create_teaminput
  parent_entity: TeamView
  child_entity: CreateTeamInput
  relationship_type: one_to_many
  detection_source: foreign_key
  detection_detail: FK field 'team_id' in CreateTeamInput
  parent_page: ''
  child_page: ''
triples: []
scenario_templates: []
write_permissions_ref: permission_matrix/data/dealforce.json
"""

_NO_REF_YAML = """\
project: proj_noref
core_flows: []
triples: []
scenario_templates: []
"""

_CORRUPT_REF_YAML = """\
project: proj_corrupt
core_flows: []
write_permissions_ref: broken_matrix.json
"""


def _write_fixture(tmp_path: Path, content: str, filename: str = "dealforce.ontology.yaml") -> Path:
    path = tmp_path / filename
    path.write_text(content, encoding="utf-8")
    return path


def _load_payload(tmp_path: Path) -> tuple:
    ontology = load_ontology("dealforce", config_dir=str(tmp_path))
    assert ontology is not None
    return ontology, ontology_full_payload(ontology)


# ── 1. Valid ref → inline write_permissions, YAML untouched ────────────────

class TestValidRefInlinesSection:

    def test_payload_contains_section_with_correct_states(self, tmp_path):
        yaml_path = _write_fixture(tmp_path, _FIXTURE_YAML)
        before = yaml_path.read_bytes()

        ontology, payload = _load_payload(tmp_path)

        # The YAML file itself is untouched by load + payload building.
        assert yaml_path.read_bytes() == before

        section = payload["write_permissions"]
        # Seed bumped to 2026-09-10.3 by the Task 7 runtime_confirmed
        # write-back — pin the floor, not the exact string.
        assert section["version"] >= "2026-09-10.3"
        assert section["generated_at"] == "2026-09-09"
        assert section["accounts"] == {"test_account_role": "read_only"}

        pages = {p["page"]: p for p in section["pages"]}
        assert pages["ReferencePage"]["state"] == "probed_write_noop"
        assert pages["ReferencePage"]["evidence"]["artifact"] == (
            "notes/dealforce/harness/_ref_row_destiny_probe_result.json"
        )
        assert pages["DictionaryPage"]["state"] == "probed_readonly_403"
        assert pages["TeamsView"]["state"] == "probed_readonly_403"
        assert pages["HistoricalPage"]["state"] == "unknown"
        assert pages["HistoricalPage"]["evidence"] is None

    def test_core_flow_reference_write_noop_derives_verdict_noop(self, tmp_path):
        _write_fixture(tmp_path, _FIXTURE_YAML)
        _ontology, payload = _load_payload(tmp_path)
        section = payload["write_permissions"]

        flows = {f["flow"]: f for f in section["flow_verdicts"]}
        create_ref = flows["Create Reference"]
        # Ontology page name "Reference" resolves to matrix page ReferencePage.
        assert create_ref["page"] == "ReferencePage"
        assert create_ref["action"] == "create"
        assert create_ref["capability"] == "probed_write_noop"
        assert create_ref["verdict"] == "noop"
        # Explicit action key → no derivation note.
        assert "notes" not in create_ref

    def test_non_write_action_is_na(self, tmp_path):
        _write_fixture(tmp_path, _FIXTURE_YAML)
        _ontology, payload = _load_payload(tmp_path)
        flows = {f["flow"]: f for f in payload["write_permissions"]["flow_verdicts"]}
        assert flows["Search Reference"]["action"] == "search"
        assert flows["Search Reference"]["verdict"] == "n/a"

    def test_cross_flow_with_write_step_is_aggregated(self, tmp_path):
        _write_fixture(tmp_path, _FIXTURE_YAML)
        _ontology, payload = _load_payload(tmp_path)
        cross = {c["flow"]: c for c in payload["write_permissions"]["cross_flow_verdicts"]}

        # CreateTeamInput derives action "create" → flow has write steps.
        entry = cross["team_view_to_create_teaminput"]
        assert entry["aggregate"] == "unknown"  # child page unlisted → unknown
        child_steps = [s for s in entry["steps"] if s["page"] == "CreateTeamInput"]
        assert child_steps and child_steps[0]["action"] == "create"
        assert child_steps[0]["verdict"] == "unknown"

    def test_payload_keeps_the_ref_string(self, tmp_path):
        _write_fixture(tmp_path, _FIXTURE_YAML)
        _ontology, payload = _load_payload(tmp_path)
        assert payload["write_permissions_ref"] == _REAL_MATRIX_REF


# ── 2. No ref → no section, silent ─────────────────────────────────────────

class TestNoRef:

    def test_no_section_no_exception_no_warning(self, tmp_path, caplog):
        _write_fixture(tmp_path, _NO_REF_YAML, "proj_noref.ontology.yaml")
        with caplog.at_level(logging.WARNING):
            ontology = load_ontology("proj_noref", config_dir=str(tmp_path))
            assert ontology is not None
            payload = ontology_full_payload(ontology)
        assert "write_permissions" not in payload
        warnings = [
            r for r in caplog.records
            if r.name in (_MANAGER_LOGGER, _LOADER_LOGGER)
            and r.levelno == logging.WARNING
        ]
        assert warnings == []


# ── 3. Corrupt matrix → no section + exactly one warning ───────────────────

class TestCorruptRef:

    def test_corrupt_matrix_no_section_and_single_warning(self, tmp_path, caplog):
        _write_fixture(tmp_path, _CORRUPT_REF_YAML, "proj_corrupt.ontology.yaml")
        (tmp_path / "broken_matrix.json").write_text("{not json", encoding="utf-8")

        with caplog.at_level(logging.WARNING):
            ontology = load_ontology("proj_corrupt", config_dir=str(tmp_path))
            assert ontology is not None
            section = build_write_permissions_section(ontology, config_dir=str(tmp_path))

        assert section is None
        warnings = [
            r for r in caplog.records
            if r.name in (_MANAGER_LOGGER, _LOADER_LOGGER)
            and r.levelno == logging.WARNING
        ]
        assert len(warnings) == 1  # the permission_matrix loader warning only

    def test_unresolvable_ref_no_section_and_single_warning(self, tmp_path, caplog):
        yaml_text = _CORRUPT_REF_YAML.replace(
            "broken_matrix.json", "definitely_missing_matrix.json"
        )
        _write_fixture(tmp_path, yaml_text, "proj_corrupt.ontology.yaml")
        with caplog.at_level(logging.WARNING):
            ontology = load_ontology("proj_corrupt", config_dir=str(tmp_path))
            section = build_write_permissions_section(ontology, config_dir=str(tmp_path))
        assert section is None
        warnings = [
            r for r in caplog.records
            if r.name in (_MANAGER_LOGGER, _LOADER_LOGGER)
            and r.levelno == logging.WARNING
        ]
        assert len(warnings) == 1
        assert warnings[0].name == _MANAGER_LOGGER


# ── 4. Save round-trip: ref preserved, no matrix content leaked ────────────

class TestSaveRoundTrip:

    def test_ref_preserved_and_section_not_persisted(self, tmp_path, monkeypatch):
        yaml_path = _write_fixture(tmp_path, _FIXTURE_YAML)
        ontology = load_ontology("dealforce", config_dir=str(tmp_path))
        assert ontology is not None
        assert ontology.write_permissions_ref == _REAL_MATRIX_REF

        # Save must never attempt a DB mirror in tests (env-independent).
        from semantic_harness._00_common import quarantine_manager

        monkeypatch.setattr(
            quarantine_manager, "_upsert_canonical_file_to_db", lambda **kw: None
        )

        save_dir = tmp_path / "saved"
        save_dir.mkdir()
        saved_path = save_ontology(ontology, config_dir=str(save_dir))
        assert saved_path.exists()

        text = saved_path.read_text(encoding="utf-8")
        # Reference survives verbatim (round-trip, not expanded).
        assert "write_permissions_ref: permission_matrix/data/dealforce.json" in text
        # Inline section / matrix content never leaks into the YAML.
        assert "write_permissions:" not in text
        assert "probed_write_noop" not in text
        assert "probed_readonly_403" not in text

        reloaded = yaml.safe_load(saved_path.read_text(encoding="utf-8"))
        assert reloaded["write_permissions_ref"] == _REAL_MATRIX_REF
        assert "write_permissions" not in reloaded


# ── 4b. v2 role sections in the inline payload (matrix-v2 §6) ──────────────

_V1_ONLY_MATRIX_JSON = """\
{
  "project": "proj_v1",
  "version": "1.0",
  "generated_at": "2026-01-01",
  "accounts": {"test_account_role": "read_only"},
  "pages": [{"page": "SomePage", "capability": "unknown"}]
}
"""

_V1_ONLY_REF_YAML = """\
project: proj_v1
core_flows: []
triples: []
scenario_templates: []
write_permissions_ref: v1_only_matrix.json
"""


class TestV2RoleSections:

    def test_real_seed_role_capabilities_and_needs_evidence_inline(self):
        """The real dealforce seed flows through the payload for the
        OntologyBrowser role-matrix tab.

        Seed 2026-09-10.4: the Task 9 batch runtime DISCONFIRMED the
        SuperAdmin×TeamsView write cell (403), so it was downgraded to
        `probed_readonly_403` with a `needs_role_evidence` entry until a
        forensics role proves the write (spec role-aware-case-execution-
        matrix-v2 §4 seed downgrade + §5 dualization re-entry).
        """
        ontology = load_ontology("dealforce")
        assert ontology is not None
        section = ontology_full_payload(ontology)["write_permissions"]

        cells = {(c["role"], c["page"]): c for c in section["role_capabilities"]}
        # matrix v2.2 downgrade (2026-09-11, remodel-p2-edit-and-close-fail-
        # ledger Task 3): Admin×DictionaryPage was DOWNGRADED from
        # 'probed_writable' to 'probed_readonly_403' — the 13/13
        # P2-InlineEditModel privileged rerun failures + dual-account live
        # probes disconfirmed the Task 7 'runtime_confirmed' claim. The
        # awaiting-forensics state is carried by the needs_role_evidence
        # entry (DictionaryPage is pending, like TeamsView below).
        admin = cells[("Admin", "DictionaryPage")]
        assert admin["capability"] == "probed_readonly_403"
        assert admin["pending_confirmation"] is False
        assert "DOWNGRADED" in admin["evidence"]["notes"]

        super_admin = cells[("SuperAdmin", "TeamsView")]
        # 403 is runtime-confirmed evidence (not pending); the awaiting-
        # forensics state is carried by the needs_role_evidence entry below.
        assert super_admin["capability"] == "probed_readonly_403"
        assert super_admin["pending_confirmation"] is False

        # The disconfirmed TeamsView cell awaits role forensics.
        pending_pages = {e["page"] for e in section["needs_role_evidence"]}
        assert "TeamsView" in pending_pages, (
            f"TeamsView must have a pending evidence entry: {pending_pages}"
        )

    def test_v1_only_seed_yields_empty_v2_sections(self, tmp_path):
        """v1-only seed files load with EMPTY v2 sections (no exception) —
        the backward-compat contract of matrix-v2 §1."""
        (tmp_path / "v1_only_matrix.json").write_text(
            _V1_ONLY_MATRIX_JSON, encoding="utf-8",
        )
        _write_fixture(tmp_path, _V1_ONLY_REF_YAML, "proj_v1.ontology.yaml")
        ontology = load_ontology("proj_v1", config_dir=str(tmp_path))
        assert ontology is not None
        section = build_write_permissions_section(ontology, config_dir=str(tmp_path))

        assert section is not None
        assert section["role_capabilities"] == []
        assert section["needs_role_evidence"] == []
        assert section["pages"][0]["page"] == "SomePage"


# ── 5. Real dealforce.ontology.yaml integration smoke ──────────────────────

class TestRealDealforceOntology:

    def test_real_yaml_payload_contains_write_permissions(self):
        ontology = load_ontology("dealforce")
        assert ontology is not None
        assert ontology.write_permissions_ref == _REAL_MATRIX_REF
        payload = ontology_full_payload(ontology)

        section = payload["write_permissions"]
        pages = {p["page"]: p for p in section["pages"]}
        assert pages["ReferencePage"]["state"] == "probed_write_noop"
        assert pages["DictionaryPage"]["state"] == "probed_readonly_403"
        assert pages["UsersView"]["state"] == "probed_readonly_403"
        assert pages["RolesView"]["state"] == "probed_readonly_403"
        assert pages["TeamsView"]["state"] == "probed_readonly_403"

        flows = {f["flow"]: f for f in section["flow_verdicts"]}
        assert flows["Create Reference"]["verdict"] == "noop"
        assert flows["Create Reference"]["page"] == "ReferencePage"

    def test_cli_full_outputs_section_end_to_end(self):
        """The exact Python path C# LoadAsync falls back to (OntologyBLL
        TryInvokePythonLoadFullAsync → ontology_triples_cli --full)."""
        env = dict(os.environ)
        env["PYTHONPATH"] = str(_SCRIPTS)
        result = subprocess.run(
            [sys.executable, "-m", "semantic_harness._05_ontology.ontology_triples_cli",
             "--project", "dealforce", "--full"],
            cwd=str(_REPO_ROOT), env=env,
            capture_output=True, text=True, timeout=180,
        )
        assert result.returncode == 0, result.stderr
        data = json.loads(result.stdout)["data"]
        assert "write_permissions" in data
        section = data["write_permissions"]
        assert {p["page"]: p["state"] for p in section["pages"]}["ReferencePage"] == (
            "probed_write_noop"
        )
        # The persisted ref round-trips through the payload dump too.
        assert data["write_permissions_ref"] == _REAL_MATRIX_REF
