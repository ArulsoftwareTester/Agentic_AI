"""Permission-matrix v2 write-gate unit tests (spec role-aware-case-execution-matrix-v2, Task 5).

The gate's semantics upgrade: the matrix is a ROLE capability table, not a
case life-or-death table — the permission system decides WHICH ROLE executes
a write scenario (RoleId), never whether the scenario is generated.

Covers:
  - the four branches of ``resolve_write_gate``: default-writable / dualized
    / wall-only / legacy-fallback, plus write-noop-kept and pass-through
  - dualized pairs expose ``(sid, min_privileged_role)`` respecting caller
    role order; out-of-domain role cells are warned and skipped
  - dual-production naming: ``privileged_case_name`` suffix (idempotent)
  - wall-only branch persists ``needs_role_evidence`` idempotently (two
    gate runs → one entry, last_seen updated, no duplicates)
  - dualization helpers: ``privileged_write_variants`` /
    ``with_privileged_variants`` append the privileged twin assignment
  - caller signature compatibility (``filter_write_scenarios_for_read_only``)

Pure logic: matrices are built in memory via ``validate_matrix``; the
project-wired consumer tests monkeypatch ``_load_gate_matrix`` /
``_gate_allowed_roles`` / the needs_role_evidence seam — no DB, no real
seed writes.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_scenario_router_permission_gate.py -v --tb=short
"""
from __future__ import annotations

import inspect
import json
import logging
import sys
import time
from pathlib import Path

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._00_config import nav_menu_config, permission_matrix  # noqa: E402
from semantic_harness._00_config.permission_matrix import validate_matrix  # noqa: E402
from semantic_harness._50_scenarios import scenario_router  # noqa: E402
from semantic_harness._50_scenarios.scenario_router import (  # noqa: E402
    PRIVILEGED_NAME_SUFFIX,
    WRITE_SCENARIO_SIDS,
    ScenarioAssignment,
    filter_write_scenarios_for_read_only,
    privileged_case_name,
    privileged_write_variants,
    resolve_write_gate,
    with_privileged_variants,
)

_GATE_LOGGER = "semantic_harness._50_scenarios.scenario_router"
_LOADER_LOGGER = "semantic_harness._00_config.permission_matrix.loader"

_EVIDENCE = {
    "artifact": "notes/probe_result.json",
    "timestamp": "2026-09-10T10:00:00+08:00",
}


def _matrix_dict():
    """A v2 seed exercising every branch: 403 page (+ role cells), a
    default-writable page, and a probed_write_noop page."""
    return {
        "project": "projx",
        "version": "2026-09-10.1",
        "generated_at": "2026-09-10",
        "pages": [
            {
                "page": "DictionaryPage",
                "capability": "probed_readonly_403",
                "evidence": dict(_EVIDENCE),
            },
            {
                "page": "WritablePage",
                "capability": "probed_writable",
                "evidence": dict(_EVIDENCE),
            },
            {
                "page": "NoopPage",
                "capability": "probed_write_noop",
                "evidence": dict(_EVIDENCE),
            },
        ],
        "role_capabilities": [
            {
                "role": "SuperAdmin",
                "page": "DictionaryPage",
                "capability": "probed_writable",
                "evidence": dict(_EVIDENCE),
            },
            {
                "role": "Admin",
                "page": "DictionaryPage",
                "capability": "probed_readonly_403",
                "evidence": dict(_EVIDENCE),
            },
        ],
        "needs_role_evidence": [],
    }


def _matrix():
    return validate_matrix(_matrix_dict())


# ---------------------------------------------------------------------------
# 1. The four branches (pure resolve_write_gate)
# ---------------------------------------------------------------------------


class TestFourBranches:

    def test_default_writable_page_passes_through(self):
        decision = resolve_write_gate(
            "WritablePage", ["P2", "P9"], _matrix(), allowed_roles=["Admin"],
        )
        assert decision.branch == "default-writable"
        assert decision.kept_sids == ("P2", "P9")
        assert decision.privileged == ()
        assert decision.needs_role_evidence is False

    def test_dualized_keeps_write_sids_and_pairs_min_privileged_role(self):
        # Write sids stay (they become the wall negative cases); the
        # (sid, role) pairs drive the privileged twin emission.
        decision = resolve_write_gate(
            "DictionaryPage", ["P2", "P9"], _matrix(),
            allowed_roles=["Admin", "SuperAdmin"],
        )
        assert decision.branch == "dualized"
        assert decision.kept_sids == ("P2", "P9")
        assert decision.privileged == (("P2", "SuperAdmin"),)
        assert decision.needs_role_evidence is False

    def test_dualized_ignores_non_writable_roles_before_the_writable_one(self):
        # Admin's cell is 403 → skipped; SuperAdmin (probed_writable) wins
        # regardless of its position in the caller's role order.
        decision = resolve_write_gate(
            "DictionaryPage", ["P2"], _matrix(),
            allowed_roles=["SuperAdmin", "Admin"],
        )
        assert decision.branch == "dualized"
        assert decision.privileged == (("P2", "SuperAdmin"),)

    def test_wall_only_when_no_writable_role_in_domain(self):
        decision = resolve_write_gate(
            "DictionaryPage", ["P2", "P9"], _matrix(), allowed_roles=["Admin"],
        )
        assert decision.branch == "wall-only"
        # The 403 rejection is a valid negative test → write sids KEPT.
        assert decision.kept_sids == ("P2", "P9")
        assert decision.privileged == ()
        assert decision.needs_role_evidence is True

    def test_wall_only_when_role_domain_empty(self):
        decision = resolve_write_gate(
            "DictionaryPage", ["P2"], _matrix(), allowed_roles=[],
        )
        assert decision.branch == "wall-only"
        assert decision.needs_role_evidence is True

    def test_out_of_domain_role_cell_skipped_with_warning(self, caplog):
        # SuperAdmin is probed_writable but outside this environment's role
        # domain (["PM"]) → warned, never used → wall-only.
        with caplog.at_level(logging.WARNING, logger=_LOADER_LOGGER):
            decision = resolve_write_gate(
                "DictionaryPage", ["P2"], _matrix(), allowed_roles=["PM"],
            )
        assert decision.branch == "wall-only"
        assert "not in environment" in caplog.text

    def test_legacy_fallback_drops_write_sids_without_matrix(self):
        # Whole-project fallback = pre-matrix (P0) behavior: write sids
        # dropped on legacy read-only pages, read sids survive.
        decision = resolve_write_gate(
            "LegacyRoPage", ["P2", "P9"], None, legacy_lookup=lambda p: True,
        )
        assert decision.branch == "legacy-fallback"
        assert decision.kept_sids == ("P9",)

    def test_no_matrix_non_readonly_page_passes(self):
        decision = resolve_write_gate(
            "SomePage", ["P2", "P9"], None, legacy_lookup=lambda p: False,
        )
        assert decision.branch == "pass"
        assert decision.kept_sids == ("P2", "P9")

    def test_write_noop_page_kept_as_product_bug_signal(self):
        decision = resolve_write_gate(
            "NoopPage", ["P2", "P9"], _matrix(), allowed_roles=["Admin"],
        )
        assert decision.branch == "write-noop-kept"
        assert decision.kept_sids == ("P2", "P9")

    def test_readonly_page_without_write_sids_passes(self):
        decision = resolve_write_gate(
            "DictionaryPage", ["P9"], _matrix(), allowed_roles=["Admin"],
        )
        assert decision.branch == "pass"
        assert decision.kept_sids == ("P9",)

    def test_menu_label_alias_resolves_to_component_page(self):
        decision = resolve_write_gate(
            "⚙️Configuration", ["P2"], _matrix(),
            allowed_roles=["SuperAdmin"],
            page_alias_map={"⚙️Configuration": "DictionaryPage"},
        )
        assert decision.branch == "dualized"
        assert decision.privileged == (("P2", "SuperAdmin"),)

    def test_matrix_import_failure_degrades_to_legacy(self, monkeypatch):
        monkeypatch.setattr(scenario_router, "_MATRIX_UNAVAILABLE_WARNED", False)
        monkeypatch.setitem(
            sys.modules, "semantic_harness._00_config.permission_matrix", None,
        )
        decision = resolve_write_gate(
            "LegacyRoPage", ["P2", "P9"], _matrix(),
            allowed_roles=["SuperAdmin"], legacy_lookup=lambda p: True,
        )
        assert decision.branch == "legacy-fallback"
        assert decision.kept_sids == ("P9",)


# ---------------------------------------------------------------------------
# 2. Dual-production naming convention
# ---------------------------------------------------------------------------


class TestPrivilegedNaming:

    def test_suffix_constant(self):
        assert PRIVILEGED_NAME_SUFFIX == " (Privileged)"

    def test_appends_suffix_once(self):
        assert privileged_case_name("⚙️Configuration - Update Entity (P2)") \
            == "⚙️Configuration - Update Entity (P2) (Privileged)"

    def test_idempotent_for_already_suffixed_names(self):
        name = "DictionaryPage - Edit (P2) (Privileged)"
        assert privileged_case_name(name) == name


# ---------------------------------------------------------------------------
# 3. wall-only branch persists needs_role_evidence idempotently
# ---------------------------------------------------------------------------


class TestNeedsRoleEvidenceIdempotency:

    _SEED = {
        "project": "projx",
        "version": "2026-09-10.1",
        "generated_at": "2026-09-10",
        "pages": [
            {
                "page": "DictionaryPage",
                "capability": "probed_readonly_403",
                "evidence": dict(_EVIDENCE),
            },
        ],
    }

    def test_two_gate_runs_yield_one_entry_with_fresh_last_seen(
        self, monkeypatch, tmp_path, caplog,
    ):
        seed_path = tmp_path / "projx.json"
        seed_path.write_text(json.dumps(self._SEED), encoding="utf-8")
        monkeypatch.setattr(nav_menu_config, "CURRENT_PROJECT", "projx")
        monkeypatch.setattr(
            scenario_router, "_load_gate_matrix",
            lambda: validate_matrix(self._SEED),
        )
        monkeypatch.setattr(
            scenario_router, "_gate_allowed_roles", lambda slug: ["SuperAdmin"],
        )
        # Redirect the upsert to the tmp seed (the gate itself never passes
        # config_root; the loader refuses to author NEW seed files).
        real_upsert = permission_matrix.upsert_needs_role_evidence

        def _tmp_upsert(slug, page, reason, action=None, **_kw):
            return real_upsert(slug, page, reason, action=action,
                               config_root=tmp_path)

        monkeypatch.setattr(
            permission_matrix, "upsert_needs_role_evidence", _tmp_upsert,
        )

        with caplog.at_level(logging.INFO, logger=_GATE_LOGGER):
            kept1 = filter_write_scenarios_for_read_only(
                "DictionaryPage", ["P2", "P9"],
            )
            kept2 = filter_write_scenarios_for_read_only(
                "DictionaryPage", ["P2", "P9"],
            )

        assert kept1 == ["P2", "P9"] == kept2  # wall cases KEPT, order kept
        assert "matrix-wall-only" in caplog.text
        entries = json.loads(seed_path.read_text(encoding="utf-8"))[
            "needs_role_evidence"
        ]
        assert len(entries) == 1  # idempotent: two runs → one entry
        entry = entries[0]
        assert entry["page"] == "DictionaryPage"
        # P2 is the write sid (P9 is read) — the reason names the wall sids.
        assert "P2" in entry["reason"] and "P9" not in entry["reason"]
        today = time.strftime("%Y-%m-%d")
        assert entry["first_seen"] == entry["last_seen"] == today


# ---------------------------------------------------------------------------
# 4. Dualization helpers (privileged twin emission)
# ---------------------------------------------------------------------------


@pytest.fixture()
def dualized_project(monkeypatch):
    """Project-wired gate: 403 page + SuperAdmin writable in the domain."""
    monkeypatch.setattr(nav_menu_config, "CURRENT_PROJECT", "projx")
    monkeypatch.setattr(
        scenario_router, "_load_gate_matrix", lambda: _matrix(),
    )
    monkeypatch.setattr(
        scenario_router, "_gate_allowed_roles",
        lambda slug: ["SuperAdmin", "Admin"],
    )


class TestDualizationHelpers:

    def test_privileged_write_variants_on_dualized_page(self, dualized_project):
        assert privileged_write_variants("DictionaryPage", ["P2", "P9"]) \
            == {"P2": "SuperAdmin"}

    def test_privileged_write_variants_empty_on_other_branches(
        self, dualized_project,
    ):
        # default-writable page → no role injection; wall-only page → no
        # privileged twin (only needs_role_evidence).
        assert privileged_write_variants("WritablePage", ["P2"]) == {}

    def test_with_privileged_variants_appends_twin_assignment(
        self, dualized_project,
    ):
        assignments = [
            ScenarioAssignment("P2", {"button": "Edit"}, source="override"),
            ScenarioAssignment("P9", {}, source="auto"),
        ]
        out = with_privileged_variants("DictionaryPage", assignments)
        assert len(out) == 3
        assert out[0] is assignments[0] and out[1] is assignments[1]
        twin = out[2]
        assert twin.scenario_id == "P2"
        assert twin.params == {"button": "Edit", "privileged_role": "SuperAdmin"}
        assert twin.source == "override"

    def test_with_privileged_variants_noop_when_not_dualized(
        self, dualized_project,
    ):
        assignments = [ScenarioAssignment("P2", {}, source="auto")]
        assert with_privileged_variants("WritablePage", assignments) \
            == assignments

    def test_with_privileged_variants_empty_input(self, dualized_project):
        assert with_privileged_variants("DictionaryPage", []) == []


# ---------------------------------------------------------------------------
# 5. Caller signature compatibility
# ---------------------------------------------------------------------------


class TestCallerSignature:

    def test_filter_signature_unchanged(self):
        params = list(
            inspect.signature(filter_write_scenarios_for_read_only).parameters
        )
        assert params == ["page", "sids"]

    def test_write_sids_set_untouched(self):
        # The gate branches on the SAME write-scenario set as P0 — no
        # scenario-id drift between the gate and the generator.
        assert {"P1", "P2", "P3", "P10", "P19", "P24"} <= WRITE_SCENARIO_SIDS
