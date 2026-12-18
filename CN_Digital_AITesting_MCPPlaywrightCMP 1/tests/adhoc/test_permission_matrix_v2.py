"""Permission matrix v2 unit tests (spec role-aware-case-execution-matrix-v2).

Covers the two v2 sections (``role_capabilities`` / ``needs_role_evidence``)
and the new loader APIs (``get_role_capability`` / ``find_min_privileged_role``
/ ``list_stale_role_cells`` / ``list_needs_role_evidence``), plus v1-only
seed backward compatibility. Pure-logic tests — no DB, no pipeline import.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_permission_matrix_v2.py -v --tb=short
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._00_config.permission_matrix import (  # noqa: E402
    MatrixState,
    find_min_privileged_role,
    get_role_capability,
    list_needs_role_evidence,
    list_stale_role_cells,
    load_matrix,
    validate_matrix,
)

_LOADER_LOGGER = "semantic_harness._00_config.permission_matrix.loader"

_EVIDENCE = {
    "artifact": "notes/probe_result.json",
    "timestamp": "2026-09-10T10:00:00+08:00",
}


def _v1_only_dict():
    """A minimal v1-only seed (no v2 sections at all)."""
    return {
        "project": "proj_a",
        "version": "2026-09-01.1",
        "generated_at": "2026-09-01",
        "pages": [
            {"page": "AlphaPage", "capability": "unknown"},
            {
                "page": "BetaPage",
                "capability": "probed_readonly_403",
                "evidence": dict(_EVIDENCE),
            },
        ],
    }


def _v2_dict(**overrides):
    """A minimal valid v2 seed with one writable role cell."""
    data = {
        "project": "proj_a",
        "version": "2026-09-10.1",
        "generated_at": "2026-09-10",
        "pages": [
            {
                "page": "DictionaryPage",
                "capability": "probed_readonly_403",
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
    data.update(overrides)
    return data


# ---------------------------------------------------------------------------
# schema v2
# ---------------------------------------------------------------------------


def test_v1_only_seed_loads_with_empty_v2_sections():
    matrix = validate_matrix(_v1_only_dict())
    assert matrix.role_capabilities == []
    assert matrix.needs_role_evidence == []


def test_valid_v2_matrix_passes():
    matrix = validate_matrix(_v2_dict())
    assert len(matrix.role_capabilities) == 2
    assert matrix.role_capabilities[0].capability == MatrixState.PROBED_WRITABLE


def test_duplicate_role_page_pair_fails():
    data = _v2_dict()
    data["role_capabilities"].append(
        {
            "role": "SuperAdmin",
            "page": "DictionaryPage",
            "capability": "probed_writable",
            "evidence": dict(_EVIDENCE),
        }
    )
    with pytest.raises(ValidationError, match="duplicate role capability cell"):
        validate_matrix(data)


def test_role_cell_non_unknown_without_evidence_fails():
    data = _v2_dict()
    data["role_capabilities"][0]["evidence"] = None
    with pytest.raises(ValidationError, match="without evidence"):
        validate_matrix(data)


def test_needs_role_evidence_requires_page_and_reason():
    base = _v2_dict()
    base["needs_role_evidence"] = [{"page": "RolesView", "reason": "x"}]
    validate_matrix(base)  # minimal valid entry passes

    missing_reason = _v2_dict()
    missing_reason["needs_role_evidence"] = [{"page": "RolesView"}]
    with pytest.raises(ValidationError):
        validate_matrix(missing_reason)

    blank_page = _v2_dict()
    blank_page["needs_role_evidence"] = [{"page": "  ", "reason": "x"}]
    with pytest.raises(ValidationError):
        validate_matrix(blank_page)


def test_needs_role_evidence_rejects_bad_timestamp():
    data = _v2_dict()
    data["needs_role_evidence"] = [
        {
            "page": "RolesView",
            "reason": "no writable role known",
            "first_seen": "not-a-date",
        }
    ]
    with pytest.raises(ValidationError):
        validate_matrix(data)


def test_pending_confirmation_flag_preserved():
    data = _v2_dict()
    data["role_capabilities"][0]["pending_confirmation"] = True
    matrix = validate_matrix(data)
    assert matrix.role_capabilities[0].pending_confirmation is True


# ---------------------------------------------------------------------------
# loader v2 APIs
# ---------------------------------------------------------------------------


def test_get_role_capability_hit_and_miss():
    matrix = validate_matrix(_v2_dict())
    assert (
        get_role_capability(matrix, "SuperAdmin", "DictionaryPage")
        == MatrixState.PROBED_WRITABLE.value
    )
    assert (
        get_role_capability(matrix, "Ghost", "DictionaryPage")
        == MatrixState.UNKNOWN.value
    )
    assert (
        get_role_capability(matrix, "SuperAdmin", "UnlistedPage")
        == MatrixState.UNKNOWN.value
    )
    assert get_role_capability(None, "SuperAdmin", "DictionaryPage") == (
        MatrixState.UNKNOWN.value
    )


def test_find_min_privileged_role_respects_caller_order():
    matrix = validate_matrix(_v2_dict())
    # SuperAdmin (index 0) is probed_writable → wins regardless of Admin.
    assert (
        find_min_privileged_role(matrix, "DictionaryPage", ["SuperAdmin", "Admin"])
        == "SuperAdmin"
    )
    # SuperAdmin not allowed (out of this env's domain) → falls to Admin,
    # whose cell is 403 → no privileged role.
    assert find_min_privileged_role(matrix, "DictionaryPage", ["Admin"]) is None


def test_find_min_privileged_role_skips_out_of_domain_cells_with_warning(
    caplog,
):
    data = _v2_dict()
    data["role_capabilities"].append(
        {
            "role": "Ghost",
            "page": "DictionaryPage",
            "capability": "probed_writable",
            "evidence": dict(_EVIDENCE),
        }
    )
    matrix = validate_matrix(data)
    with caplog.at_level("WARNING", logger=_LOADER_LOGGER):
        assert (
            find_min_privileged_role(matrix, "DictionaryPage", ["SuperAdmin"])
            == "SuperAdmin"
        )
        assert any(
            "not in environment role domain" in rec.message for rec in caplog.records
        )


def test_find_min_privileged_role_none_cases():
    assert find_min_privileged_role(None, "AnyPage", ["Admin"]) is None
    matrix = validate_matrix(_v2_dict())
    assert find_min_privileged_role(matrix, "AnyPage", ["Admin"]) is None
    assert find_min_privileged_role(matrix, "DictionaryPage", []) is None


def test_list_stale_role_cells_and_needs_role_evidence():
    data = _v2_dict()
    data["role_capabilities"].append(
        {
            "role": "Admin",
            "page": "TeamsView",
            "capability": "drift_suspected",
            "evidence": dict(_EVIDENCE),
        }
    )
    data["needs_role_evidence"] = [
        {
            "page": "RolesView",
            "action": "create_role",
            "reason": "all known roles 403/unknown",
            "first_seen": "2026-09-10",
        }
    ]
    matrix = validate_matrix(data)
    stale = list_stale_role_cells(matrix)
    assert [(c.role, c.page) for c in stale] == [("Admin", "TeamsView")]
    pend = list_needs_role_evidence(matrix)
    assert len(pend) == 1 and pend[0].page == "RolesView"
    # None-matrix safe defaults.
    assert list_stale_role_cells(None) == []
    assert list_needs_role_evidence(None) == []


# ---------------------------------------------------------------------------
# bundled dealforce seed (v2 upgrade)
# ---------------------------------------------------------------------------


def test_dealforce_seed_backfilled_role_cells():
    """Task 4 forensics backfill + Task 9 runtime downgrade (2026-09-10.4):

    - DictionaryPage=Admin probed_writable (high, runtime_confirmed).
    - TeamsView=SuperAdmin was probed_writable (static policy, pending) and
      was DOWNGRADED to probed_readonly_403 by the Task 9 batch runtime 403
      (seed's own rule: "403 -> downgrade + remove cell"). TeamsView now sits
      in needs_role_evidence — Admin/PM writability unprobed, forensics
      pending. The gate must therefore resolve NO privileged role for
      TeamsView (wall-only branch).
    """
    matrix = load_matrix("dealforce")
    assert matrix is not None
    # DictionaryPage: Admin is probed_writable (forensics confidence=high).
    assert (
        get_role_capability(matrix, "Admin", "DictionaryPage")
        == MatrixState.PROBED_WRITABLE.value
    )
    # TeamsView: SuperAdmin downgraded to probed_readonly_403 (runtime 403).
    assert (
        get_role_capability(matrix, "SuperAdmin", "TeamsView")
        == MatrixState.PROBED_READONLY_403.value
    )
    teams_cell = next(
        c
        for c in matrix.role_capabilities
        if c.role == "SuperAdmin" and c.page == "TeamsView"
    )
    assert teams_cell.pending_confirmation is False
    # Downgrade evidence: the disconfirmed static policy claim is recorded.
    assert "DOWNGRADED" in (teams_cell.evidence.notes if teams_cell.evidence else "")
    # TeamsView write actions await role forensics (wall-only branch input).
    assert [e.page for e in matrix.needs_role_evidence] == ["TeamsView"]
    # Gate consumption: min-privileged role resolves per page with the env role domain.
    env_domain = ["Admin", "PM", "SuperAdmin"]
    assert find_min_privileged_role(matrix, "DictionaryPage", env_domain) == "Admin"
    assert find_min_privileged_role(matrix, "TeamsView", env_domain) is None
    # v1 default-account view unchanged by the v2 backfill.
    assert (
        get_role_capability(matrix, "SuperAdmin", "DictionaryPage")
        == MatrixState.UNKNOWN.value
    )
