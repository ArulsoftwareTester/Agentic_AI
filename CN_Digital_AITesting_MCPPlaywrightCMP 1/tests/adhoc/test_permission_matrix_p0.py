"""Permission matrix Phase P0 unit tests (Tasks 1-3).

Spec: build-permission-matrix-p0 — "项目无关的矩阵模块" / "每项目一份矩阵
文件，缺失即 fallback" / "页面级 fallback 与证据态权威" / "证据完备性" /
"Flow 级权限 verdict 派生".

Pure-logic tests — no live pipeline, no Playwright, no scenario_router import
(the gate wiring itself is Task 4; the equivalence rehearsal here uses a stub
legacy_lookup with identical semantics to the legacy read-only list):

    1. schema: valid matrix passes (all five states); non-unknown cell
       without evidence fails; invalid state fails; duplicate page fails;
       bad ISO timestamp fails.
    2. loader: missing project → None silently; corrupt JSON → None + exactly
       one warning; schema-invalid file → None + exactly one warning; valid
       load → capability hit / unlisted page → "unknown"; success is cached.
    3. resolve_read_only three-layer priority + source labels.
    4. derive_flow_verdict (noop / unknown / denied_403 / allowed / n/a) and
       aggregate_flow_verdict severity.
    5. the bundled project seed: validates, 4 read-only pages + 1 write-noop
       page correct, every non-unknown evidence artifact exists on disk,
       no project literals in module source.
    6. equivalence rehearsal: for the full page universe, matrix-present and
       matrix-absent resolutions agree on every page; brand-new page names
       resolve non-readonly on both paths.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_permission_matrix_p0.py -v --tb=short
"""
from __future__ import annotations

import json
import logging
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
    WRITE_VERBS,
    MatrixState,
    PermissionMatrix,
    aggregate_flow_verdict,
    derive_flow_verdict,
    get_page_capability,
    load_matrix,
    resolve_read_only,
    resolve_read_only_with_source,
    validate_matrix,
)

_MODULE_DIR = (
    _REPO_ROOT / "scripts" / "semantic_harness" / "_00_config" / "permission_matrix"
)
_LOADER_LOGGER = "semantic_harness._00_config.permission_matrix.loader"
_LIVE_OVERRIDES_SEED = (
    _REPO_ROOT
    / "scripts"
    / "semantic_harness"
    / "_00_config"
    / "live_ui_overrides"
    / "data"
    / "dealforce.json"
)

_EVIDENCE = {
    "artifact": "notes/probe_result.json",
    "timestamp": "2026-09-08T10:00:00+08:00",
}


def _matrix_dict(pages, **overrides):
    base = {
        "project": "proj-test",
        "version": "2026-09-09.1",
        "generated_at": "2026-09-09",
        "pages": pages,
    }
    base.update(overrides)
    return base


def _cell(page, capability, with_evidence=True):
    cell = {"page": page, "capability": capability}
    if with_evidence and capability != "unknown":
        cell["evidence"] = dict(_EVIDENCE)
    return cell


def _loader_warnings(caplog):
    return [
        r for r in caplog.records
        if r.name == _LOADER_LOGGER and r.levelno == logging.WARNING
    ]


# ── 1. Schema ───────────────────────────────────────────────────────────────

class TestSchema:

    def test_valid_matrix_with_all_five_states_passes(self):
        pages = [
            _cell("UnknownPage", "unknown", with_evidence=False),
            _cell("WritablePage", "probed_writable"),
            _cell("ReadonlyPage", "probed_readonly_403"),
            _cell("NoopPage", "probed_write_noop"),
            _cell("DriftPage", "drift_suspected"),
        ]
        matrix = validate_matrix(_matrix_dict(pages))
        assert isinstance(matrix, PermissionMatrix)
        assert matrix.project == "proj-test"
        assert {c.capability for c in matrix.pages} == set(MatrixState)
        assert matrix.pages[1].evidence.artifact == "notes/probe_result.json"

    def test_valid_matrix_via_model_kwargs(self):
        matrix = PermissionMatrix(
            project="proj-test",
            version="2026-09-09.1",
            generated_at="2026-09-09",
            pages=[{"page": "P", "capability": MatrixState.PROBED_WRITABLE,
                    "evidence": _EVIDENCE}],
        )
        assert matrix.pages[0].capability is MatrixState.PROBED_WRITABLE

    def test_non_unknown_without_evidence_fails(self):
        for capability in (
            "probed_readonly_403", "probed_writable",
            "probed_write_noop", "drift_suspected",
        ):
            with pytest.raises(ValidationError):
                validate_matrix(_matrix_dict([_cell("P", capability, with_evidence=False)]))

    def test_invalid_state_fails(self):
        with pytest.raises(ValidationError):
            validate_matrix(_matrix_dict([{"page": "P", "capability": "probed_broken"}]))

    def test_duplicate_page_fails(self):
        pages = [
            _cell("SamePage", "probed_writable"),
            _cell("SamePage", "probed_readonly_403"),
        ]
        with pytest.raises(ValidationError, match="[Dd]uplicate"):
            validate_matrix(_matrix_dict(pages))

    def test_bad_evidence_timestamp_fails(self):
        evidence = {"artifact": "notes/probe.json", "timestamp": "09/08/2026"}
        with pytest.raises(ValidationError):
            validate_matrix(_matrix_dict([
                {"page": "P", "capability": "probed_writable", "evidence": evidence},
            ]))

    def test_absolute_evidence_artifact_fails(self):
        evidence = {"artifact": "D:/abs/probe.json", "timestamp": "2026-09-08"}
        with pytest.raises(ValidationError):
            validate_matrix(_matrix_dict([
                {"page": "P", "capability": "probed_writable", "evidence": evidence},
            ]))


# ── 2. Loader ───────────────────────────────────────────────────────────────

class TestLoader:

    def test_missing_project_returns_none_silently(self, caplog):
        with caplog.at_level(logging.WARNING, logger=_LOADER_LOGGER):
            assert load_matrix("definitely-no-matrix-project") is None
        assert _loader_warnings(caplog) == []

    def test_corrupt_json_returns_none_with_single_warning(self, tmp_path, caplog):
        (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
        with caplog.at_level(logging.WARNING, logger=_LOADER_LOGGER):
            assert load_matrix("broken", config_root=tmp_path) is None
        warnings = _loader_warnings(caplog)
        assert len(warnings) == 1

    def test_schema_invalid_matrix_returns_none_with_single_warning(self, tmp_path, caplog):
        bad = _matrix_dict([_cell("P", "probed_readonly_403", with_evidence=False)])
        (tmp_path / "badproj.json").write_text(json.dumps(bad), encoding="utf-8")
        with caplog.at_level(logging.WARNING, logger=_LOADER_LOGGER):
            assert load_matrix("badproj", config_root=tmp_path) is None
        warnings = _loader_warnings(caplog)
        assert len(warnings) == 1

    def test_valid_load_and_capability_lookup(self, tmp_path):
        good = _matrix_dict([
            _cell("WritablePage", "probed_writable"),
            _cell("UnknownPage", "unknown", with_evidence=False),
        ])
        (tmp_path / "projx.json").write_text(json.dumps(good), encoding="utf-8")
        matrix = load_matrix("projx", config_root=tmp_path)
        assert matrix is not None
        assert matrix.project == "proj-test"
        assert get_page_capability(matrix, "WritablePage") == "probed_writable"
        assert get_page_capability(matrix, "UnknownPage") == "unknown"
        assert get_page_capability(matrix, "NotListedPage") == "unknown"
        assert get_page_capability(None, "WritablePage") == "unknown"

    def test_successful_load_is_cached(self, tmp_path):
        good = _matrix_dict([_cell("WritablePage", "probed_writable")])
        (tmp_path / "cached.json").write_text(json.dumps(good), encoding="utf-8")
        first = load_matrix("cached", config_root=tmp_path)
        second = load_matrix("cached", config_root=tmp_path)
        assert first is not None and first is second


# ── 3. resolve_read_only three-layer priority ──────────────────────────────

class TestResolveReadOnly:

    def _matrix_with(self, page, capability):
        return validate_matrix(_matrix_dict([_cell(page, capability)]))

    def test_evidence_state_is_authoritative_over_legacy(self):
        # Probe evidence overrides a stale legacy entry: legacy says read-only,
        # the matrix says probed_writable → NOT read-only.
        writable = self._matrix_with("SomePage", "probed_writable")
        assert resolve_read_only(writable, "SomePage", lambda p: True) is False
        # And the reverse: matrix 403 wins even when legacy says writable.
        readonly = self._matrix_with("SomePage", "probed_readonly_403")
        assert resolve_read_only(readonly, "SomePage", lambda p: False) is True
        # probed_write_noop / drift_suspected are authoritative non-readonly too.
        for capability in ("probed_write_noop", "drift_suspected"):
            matrix = self._matrix_with("SomePage", capability)
            assert resolve_read_only(matrix, "SomePage", lambda p: True) is False

    def test_unknown_page_falls_back_to_legacy(self):
        legacy_readonly = {"LegacyReadonlyPage"}
        matrix = self._matrix_with("KnownPage", "probed_writable")
        # unknown cell (in matrix, state=unknown) → legacy consulted.
        assert resolve_read_only(
            matrix, "LegacyReadonlyPage", lambda p: p in legacy_readonly,
        ) is True
        # unlisted page → legacy consulted too.
        assert resolve_read_only(
            matrix, "UnlistedPage", lambda p: p in legacy_readonly,
        ) is False

    def test_none_matrix_falls_back_to_legacy(self):
        assert resolve_read_only(None, "AnyPage", lambda p: True) is True
        assert resolve_read_only(None, "AnyPage", lambda p: False) is False

    def test_source_labels(self):
        readonly = self._matrix_with("RPage", "probed_readonly_403")
        writable = self._matrix_with("WPage", "probed_writable")
        # Matrix-authorized decisions are labeled "matrix".
        assert resolve_read_only_with_source(readonly, "RPage", lambda p: False) == (True, "matrix")
        assert resolve_read_only_with_source(writable, "WPage", lambda p: True) == (False, "matrix")
        # unknown / unlisted / no-matrix decisions are labeled "legacy-fallback".
        assert resolve_read_only_with_source(
            readonly, "UnknownPage", lambda p: True,
        ) == (True, "legacy-fallback")
        assert resolve_read_only_with_source(
            None, "AnyPage", lambda p: False,
        ) == (False, "legacy-fallback")

    def test_equivalence_unknown_page_vs_no_matrix_same_lookup(self):
        # R3 confirmation point 1 (spec activate-ontology-consumption-layer1):
        # path ② (matrix present, page unknown/unlisted) and path ③ (no
        # matrix) must decide IDENTICALLY through the SAME legacy_lookup —
        # in the loader both fall through to the same return statement, so
        # the (readonly, source) pair must be equal for every page.
        legacy_readonly = {"DictPage"}
        def lookup(page: str) -> bool:
            return page in legacy_readonly
        matrix = self._matrix_with("KnownPage", "probed_writable")
        for page in ("DictPage", "UnlistedPage"):
            two = resolve_read_only_with_source(matrix, page, lookup)
            three = resolve_read_only_with_source(None, page, lookup)
            assert two == three, (page, two, three)
            assert two[1] == "legacy-fallback"
        # Sanity: the shared decisions ARE the legacy verdicts themselves.
        assert resolve_read_only_with_source(
            matrix, "DictPage", lookup) == (True, "legacy-fallback")
        assert resolve_read_only_with_source(
            matrix, "UnlistedPage", lookup) == (False, "legacy-fallback")


# ── 4. Flow verdicts ────────────────────────────────────────────────────────

class TestFlowVerdict:

    def test_write_verbs_is_the_single_frozenset_authority(self):
        assert isinstance(WRITE_VERBS, frozenset)
        for verb in ("create", "delete", "update", "edit", "submit",
                     "import", "add", "remove", "duplicate"):
            assert verb in WRITE_VERBS
        assert "search" not in WRITE_VERBS

    def test_noop(self):
        assert derive_flow_verdict("probed_write_noop", "create") == "noop"

    def test_unknown(self):
        assert derive_flow_verdict("unknown", "create") == "unknown"

    def test_denied_403(self):
        assert derive_flow_verdict("probed_readonly_403", "delete") == "denied_403"

    def test_allowed(self):
        assert derive_flow_verdict("probed_writable", "update") == "allowed"

    def test_non_write_action_is_na(self):
        assert derive_flow_verdict("probed_writable", "search") == "n/a"
        assert derive_flow_verdict("probed_readonly_403", "view") == "n/a"

    def test_drift_suspected_is_conservatively_unknown(self):
        assert derive_flow_verdict("drift_suspected", "create") == "unknown"

    def test_action_case_insensitive(self):
        assert derive_flow_verdict("probed_writable", "Create") == "allowed"

    def test_aggregate_takes_most_severe(self):
        assert aggregate_flow_verdict(["n/a", "allowed", "unknown"]) == "unknown"
        assert aggregate_flow_verdict(["noop", "denied_403", "allowed"]) == "denied_403"
        assert aggregate_flow_verdict(["allowed", "noop"]) == "noop"
        assert aggregate_flow_verdict(["allowed", "n/a"]) == "allowed"
        assert aggregate_flow_verdict([]) == "n/a"


# ── 5. Bundled project seed ────────────────────────────────────────────────

class TestBundledSeed:

    def test_seed_file_validates(self):
        raw = json.loads(
            (_MODULE_DIR / "data" / "dealforce.json").read_text(encoding="utf-8"),
        )
        matrix = validate_matrix(raw)
        assert matrix.project == "dealforce"
        # 2026-09-10.3: Task 7 runtime_confirmed write-back bump
        # (DictionaryPage Admin cell confirmed by the end-to-end
        # privileged run; see role_capabilities[0].evidence.notes).
        assert matrix.version >= "2026-09-10.3"
        assert matrix.accounts  # non-empty account summary

    def test_load_matrix_serves_the_seed(self):
        matrix = load_matrix("dealforce")
        assert matrix is not None
        assert matrix.version >= "2026-09-10.3"

    def test_four_readonly_pages_plus_reference_noop(self):
        matrix = load_matrix("dealforce")
        for page in ("DictionaryPage", "UsersView", "RolesView", "TeamsView"):
            assert get_page_capability(matrix, page) == "probed_readonly_403", page
        assert get_page_capability(matrix, "ReferencePage") == "probed_write_noop"

    def test_unknown_cells_cover_the_live_nav_surface(self):
        matrix = load_matrix("dealforce")
        assert matrix is not None
        overrides = json.loads(_LIVE_OVERRIDES_SEED.read_text(encoding="utf-8"))
        nav_pages = set(overrides.get("nav_menu") or {}) | set(overrides.get("route_url") or {})
        matrix_pages = {c.page for c in matrix.pages}
        assert nav_pages <= matrix_pages, "matrix must cover every live nav page"
        probed = {"DictionaryPage", "UsersView", "RolesView", "TeamsView", "ReferencePage"}
        for page in nav_pages - probed:
            assert get_page_capability(matrix, page) == "unknown", page

    def test_every_evidence_artifact_exists_on_disk(self):
        matrix = load_matrix("dealforce")
        assert matrix is not None
        for cell in matrix.pages:
            if cell.evidence is not None:
                artifact = _REPO_ROOT / cell.evidence.artifact
                assert artifact.exists(), f"{cell.page}: missing {cell.evidence.artifact}"


# ── 6. No project hardcoding in module source ──────────────────────────────

class TestNoProjectHardcoding:

    def test_module_sources_contain_no_project_literals(self):
        py_files = sorted(_MODULE_DIR.rglob("*.py"))
        assert py_files, "expected permission_matrix module sources"
        for path in py_files:
            source = path.read_text(encoding="utf-8").lower()
            for token in ("dealforce", "testing_coworker"):
                assert token not in source, f"{path.name} contains project literal {token!r}"


# ── 7. Equivalence rehearsal (matrix-present vs matrix-absent) ─────────────

class TestEquivalenceRehearsal:
    """Legacy read-only list stub: exactly the four probed-403 pages."""

    LEGACY_READONLY = {"DictionaryPage", "UsersView", "RolesView", "TeamsView"}

    def _legacy_lookup(self, page):
        return page in self.LEGACY_READONLY

    def test_universe_equivalence_matrix_present_vs_absent(self):
        matrix = load_matrix("dealforce")
        assert matrix is not None
        universe = (
            {c.page for c in matrix.pages}
            | self.LEGACY_READONLY
            | {"BrandNewPage"}
        )
        for page in sorted(universe):
            with_matrix = resolve_read_only(matrix, page, self._legacy_lookup)
            without_matrix = resolve_read_only(None, page, self._legacy_lookup)
            assert with_matrix == without_matrix, (
                f"page {page}: matrix-present={with_matrix} "
                f"matrix-absent={without_matrix}"
            )

    def test_brand_new_page_not_readonly_on_both_paths(self):
        matrix = load_matrix("dealforce")
        assert resolve_read_only(matrix, "BrandNewPage", self._legacy_lookup) is False
        assert resolve_read_only(None, "BrandNewPage", self._legacy_lookup) is False
        assert resolve_read_only_with_source(
            matrix, "BrandNewPage", self._legacy_lookup,
        ) == (False, "legacy-fallback")

    def test_probe_pages_resolve_readonly_and_noop_page_not(self):
        matrix = load_matrix("dealforce")
        assert matrix is not None
        for page in sorted(self.LEGACY_READONLY):
            assert resolve_read_only(matrix, page, self._legacy_lookup) is True
            source = resolve_read_only_with_source(matrix, page, self._legacy_lookup)
            assert source == (True, "matrix")
        # write-noop page stays generable (P0 does not tighten on noop).
        assert resolve_read_only(matrix, "ReferencePage", self._legacy_lookup) is False
