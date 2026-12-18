"""Tests for non-platform (e.g. DealForce) business flow probing.

business_flow_probe historically hardcoded the testing_coworker platform's
13 domains (A-M), its AIMCPPlaywright entity/BLL layout, and a ``pages/``
subdirectory. External projects (DealForce: flat FE layout with page
components directly under ``src/``, no C# backend, no entity directory)
must instead derive their domains from static_probe_results.json and
degrade gracefully on missing BE/entity paths — without regressing the
platform path.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._10_source_probe.business_flow_probe import (
    DEFAULT_DERIVED_SUB_DOMAINS,
    DOMAIN_DEFINITIONS,
    PAGE_NAME_TO_DOMAIN,
    _probe_with_paths,
    derive_domain_definitions,
    probe_business_flows,
    scan_page_action_verbs,
    scan_pages,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

# Minimal static_probe_results.json shaped like the real DealForce output:
# route page_names carry a "Page"/"View" suffix while component_import is
# the flat .tsx file (Dashboard.tsx) — plus an inline view with no file.
DEALFORCE_STATIC_PROBE: dict = {
    "route_inventory": [
        {"path": "/?view=dashboard", "page_name": "DashboardPage",
         "component_import": "Dashboard.tsx", "menu_path": "Dashboard"},
        {"path": "/?view=pipeline", "page_name": "PipelinePage",
         "component_import": "Pipeline.tsx", "menu_path": "Deal Pipeline"},
        {"path": "/?view=quote", "page_name": "QuoteAnalyzerView",
         "component_import": "", "menu_path": "Quote Analyzer"},
    ],
    "label_registry": [
        {"page_name": "DashboardPage", "label": "+ New Deal",
         "label_type": "button", "element_type": "button"},
        {"page_name": "PipelinePage", "label": "Create your first deal",
         "label_type": "button", "element_type": "button"},
        {"page_name": "PipelinePage", "label": "Export Summary",
         "label_type": "button", "element_type": "button"},
        {"page_name": "PipelinePage", "label": "Deal Name",
         "label_type": "form_label", "element_type": "form_field"},
        {"page_name": "QuoteAnalyzerView", "label": "Back to analyses",
         "label_type": "button", "element_type": "button"},
    ],
}

_PROBE_LOGGER = "semantic_harness._10_source_probe.business_flow_probe"


def _write_static_probe(harness_dir: Path, payload: dict) -> None:
    harness_dir.mkdir(parents=True, exist_ok=True)
    (harness_dir / "static_probe_results.json").write_text(
        json.dumps(payload), encoding="utf-8",
    )


def _make_flat_fe_src(tmp_path: Path) -> Path:
    """Flat FE layout (DealForce): page components directly under src/."""
    fe_src = tmp_path / "src"
    fe_src.mkdir()
    (fe_src / "Dashboard.tsx").write_text(
        "export default function DashboardPage() {"
        "  const handleCreate = () => {};"
        "  const onSearch = () => {};"
        "  return <button onClick={handleCreate}>+ New Deal</button>;"
        "}",
        encoding="utf-8",
    )
    (fe_src / "Pipeline.tsx").write_text(
        "export default function PipelinePage() {"
        "  const handleSearch = () => {};"
        "  return <input placeholder='Search deals' />;"
        "}",
        encoding="utf-8",
    )
    # Non-page files at the src root — must not map to any domain.
    (fe_src / "App.tsx").write_text(
        "export default function App() { return null; }", encoding="utf-8",
    )
    (fe_src / "main.tsx").write_text("render();", encoding="utf-8")
    return fe_src


def _make_config(tmp_path: Path, *, project: str, fe_src_path: Path,
                 be_src_path: Path = Path(), entity_src_path: Path = Path(),
                 harness_subdir: str = "harness") -> ProjectConfig:
    return ProjectConfig(
        project_name=project,
        fe_src_path=fe_src_path,
        be_src_path=be_src_path,
        entity_src_path=entity_src_path,
        output_dir=tmp_path / harness_subdir,
        repo_root=tmp_path,
    )


@pytest.fixture
def patch_config():
    """Factory fixture: monkeypatch ProjectConfig.load to a fake config."""
    def _patch(monkeypatch: pytest.MonkeyPatch, config: ProjectConfig) -> None:
        monkeypatch.setattr(
            ProjectConfig, "load",
            classmethod(lambda cls, project_name, base_dir=None: config),
        )
    return _patch


# ── derive_domain_definitions unit tests ────────────────────────────────────

class TestDeriveDomainDefinitions:
    """Verify project-scoped domain resolution."""

    def test_platform_returns_static_tables(self, tmp_path: Path):
        defs, page_map = derive_domain_definitions("testing_coworker", tmp_path)
        assert defs is DOMAIN_DEFINITIONS
        assert page_map is PAGE_NAME_TO_DOMAIN

    def test_derives_one_domain_per_route(self, tmp_path: Path):
        harness = tmp_path / "harness"
        _write_static_probe(harness, DEALFORCE_STATIC_PROBE)

        defs, page_map = derive_domain_definitions("dealforce", harness)

        assert [d[0] for d in defs] == ["P1", "P2", "P3"]
        # domain_name uses the menu label (menu_path) when present.
        assert [d[1] for d in defs] == ["Dashboard", "Deal Pipeline",
                                        "Quote Analyzer"]
        # Page mapping covers both the route page_name and the component
        # file stem (flat layouts name pages by file stem).
        assert page_map["DashboardPage"] == "P1"
        assert page_map["Dashboard"] == "P1"
        assert page_map["PipelinePage"] == "P2"
        assert page_map["Pipeline"] == "P2"
        assert page_map["QuoteAnalyzerView"] == "P3"

    def test_sub_domains_from_button_labels(self, tmp_path: Path):
        harness = tmp_path / "harness"
        _write_static_probe(harness, DEALFORCE_STATIC_PROBE)

        defs, _ = derive_domain_definitions("dealforce", harness)

        # DashboardPage: "+ New Deal" → create.
        assert defs[0][2] == ["create"]
        # PipelinePage: "Create your first deal" → create,
        #                "Export Summary" → export.
        assert defs[1][2] == ["create", "export"]
        # QuoteAnalyzerView: "Back to analyses" → no verbs → defaults.
        assert defs[2][2] == DEFAULT_DERIVED_SUB_DOMAINS

    def test_missing_file_falls_back_to_single_domain(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture,
    ):
        with caplog.at_level(logging.WARNING, logger=_PROBE_LOGGER):
            defs, page_map = derive_domain_definitions(
                "dealforce", tmp_path / "missing",
            )
        assert defs == [("P1", "dealforce", list(DEFAULT_DERIVED_SUB_DOMAINS))]
        assert page_map == {}
        assert any(
            r.levelno == logging.WARNING and "static_probe_results.json" in r.getMessage()
            for r in caplog.records
        )

    def test_malformed_json_falls_back(self, tmp_path: Path,
                                       caplog: pytest.LogCaptureFixture):
        harness = tmp_path / "harness"
        harness.mkdir()
        (harness / "static_probe_results.json").write_text(
            "{not json", encoding="utf-8",
        )
        with caplog.at_level(logging.WARNING, logger=_PROBE_LOGGER):
            defs, _ = derive_domain_definitions("dealforce", harness)
        assert defs == [("P1", "dealforce", list(DEFAULT_DERIVED_SUB_DOMAINS))]

    def test_no_routes_falls_back(self, tmp_path: Path,
                                  caplog: pytest.LogCaptureFixture):
        harness = tmp_path / "harness"
        _write_static_probe(harness, {"route_inventory": [],
                                      "label_registry": []})
        with caplog.at_level(logging.WARNING, logger=_PROBE_LOGGER):
            defs, _ = derive_domain_definitions("dealforce", harness)
        assert len(defs) == 1
        assert defs[0][1] == "dealforce"

    def test_none_harness_dir_falls_back(self):
        defs, page_map = derive_domain_definitions("dealforce", None)
        assert defs == [("P1", "dealforce", list(DEFAULT_DERIVED_SUB_DOMAINS))]
        assert page_map == {}


# ── Flat-layout scan tests ──────────────────────────────────────────────────

class TestFlatLayoutScans:
    """scan_pages / scan_page_action_verbs on a flat FE layout."""

    def test_scan_pages_flat_layout(self, tmp_path: Path):
        fe_src = _make_flat_fe_src(tmp_path)
        page_map = {"Dashboard": "P1", "Pipeline": "P2"}

        result = scan_pages(fe_src, page_map)

        assert result == {"P1": ["Dashboard"], "P2": ["Pipeline"]}

    def test_scan_page_action_verbs_flat_layout(self, tmp_path: Path):
        fe_src = _make_flat_fe_src(tmp_path)
        page_map = {"Dashboard": "P1", "Pipeline": "P2"}

        result = scan_page_action_verbs(fe_src, page_map)

        assert "create" in result["P1"]   # handleCreate in Dashboard.tsx
        assert "search" in result["P1"]   # onSearch in Dashboard.tsx
        assert "search" in result["P2"]   # handleSearch in Pipeline.tsx

    def test_scan_pages_directory_layout_unchanged(self, tmp_path: Path):
        """Platform directory-per-page layout still maps via PAGE_NAME_TO_DOMAIN."""
        pages_dir = tmp_path / "pages"
        (pages_dir / "Library").mkdir(parents=True)
        (pages_dir / "Library" / "Library.tsx").write_text(
            "export default function Library() { return null; }",
            encoding="utf-8",
        )
        (pages_dir / "README.md").write_text("doc", encoding="utf-8")

        result = scan_pages(pages_dir)

        assert result == {"A": ["Library"]}


# ── End-to-end: probe_business_flows with a monkeypatched config ────────────

class TestDealForceProbeBusinessFlows:
    """DealForce-shaped project: flat FE + empty be/entity config."""

    def test_flat_fe_generates_route_domains(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        patch_config, caplog: pytest.LogCaptureFixture,
    ):
        fe_src = _make_flat_fe_src(tmp_path)
        harness = tmp_path / "harness"
        _write_static_probe(harness, DEALFORCE_STATIC_PROBE)
        patch_config(monkeypatch, _make_config(
            tmp_path, project="dealforce", fe_src_path=fe_src,
        ))

        with caplog.at_level(logging.INFO, logger=_PROBE_LOGGER):
            flows = probe_business_flows("dealforce")

        by_id = {f.domain_id: f for f in flows}

        # Non-platform ids only — none of the platform A-M domains leak in.
        assert set(by_id) == {"P1", "P2", "P3"}
        platform_names = {d[1] for d in DOMAIN_DEFINITIONS}
        assert all(f.domain_name not in platform_names for f in flows)

        # Domain names come from static_probe_results.json pages.
        assert by_id["P1"].domain_name == "Dashboard"
        assert by_id["P2"].domain_name == "Deal Pipeline"
        assert by_id["P3"].domain_name == "Quote Analyzer"

        # Sub-domains from that page's button labels.
        assert by_id["P1"].sub_domains == ["create"]
        assert by_id["P2"].sub_domains == ["create", "export"]
        assert by_id["P3"].sub_domains == DEFAULT_DERIVED_SUB_DOMAINS

        # Flat FE scan mapped the page components to their domains.
        assert by_id["P1"].pages == ["Dashboard"]
        assert by_id["P2"].pages == ["Pipeline"]
        assert by_id["P3"].pages == []  # inline view — no component file

        # Action verbs from the flat .tsx scan.
        assert "create" in by_id["P1"].action_verbs
        assert "search" in by_id["P2"].action_verbs

        # No platform backend signals leak in.
        assert all(f.entities == [] for f in flows)
        assert all(f.bll_methods == 0 for f in flows)

        # Estimates stay positive.
        assert all(f.case_count_estimate >= 1 for f in flows)

        # JSON written with derived domains and no platform knots.
        data = json.loads(
            (harness / "business_flows_raw.json").read_text(encoding="utf-8"),
        )
        assert len(data["business_flows"]) == 3
        assert data["knots"] == []

        # Graceful degradation: INFO-level skips, no WARNING noise.
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert warnings == []
        messages = [r.getMessage() for r in caplog.records]
        assert any("skipping entity scan" in m for m in messages)
        assert any("skipping BLL scan" in m for m in messages)
        assert any("flat scan" in m for m in messages)

    def test_missing_static_probe_json_single_domain_fallback(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        patch_config, caplog: pytest.LogCaptureFixture,
    ):
        fe_src = _make_flat_fe_src(tmp_path)
        harness = tmp_path / "harness"
        harness.mkdir()  # exists but has no static_probe_results.json
        patch_config(monkeypatch, _make_config(
            tmp_path, project="dealforce", fe_src_path=fe_src,
        ))

        with caplog.at_level(logging.WARNING, logger=_PROBE_LOGGER):
            flows = probe_business_flows("dealforce")

        assert len(flows) == 1
        assert flows[0].domain_id == "P1"
        assert flows[0].domain_name == "dealforce"
        assert flows[0].sub_domains == DEFAULT_DERIVED_SUB_DOMAINS
        assert flows[0].case_count_estimate >= 1
        assert any(
            r.levelno == logging.WARNING
            and "static_probe_results.json" in r.getMessage()
            for r in caplog.records
        )

    def test_non_csharp_backend_skips_bll_scan_without_warnings(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        patch_config, caplog: pytest.LogCaptureFixture,
    ):
        """be_src_path set (e.g. FastAPI routers) but no YiSha.Business
        layout resolvable → BLL scan skipped with INFO, no WARNING noise."""
        fe_src = _make_flat_fe_src(tmp_path)
        harness = tmp_path / "harness"
        _write_static_probe(harness, DEALFORCE_STATIC_PROBE)
        # A real but non-C# backend directory (FastAPI-style layout).
        be_src = tmp_path / "api" / "src" / "dealforce" / "api" / "routers"
        be_src.mkdir(parents=True)
        (be_src / "deals.py").write_text(
            "@router.get('/deals')", encoding="utf-8",
        )
        patch_config(monkeypatch, _make_config(
            tmp_path, project="dealforce", fe_src_path=fe_src,
            be_src_path=be_src,
        ))

        with caplog.at_level(logging.INFO, logger=_PROBE_LOGGER):
            flows = probe_business_flows("dealforce")

        # Derived domains intact, no BLL signals.
        assert {f.domain_id for f in flows} == {"P1", "P2", "P3"}
        assert all(f.bll_methods == 0 for f in flows)

        # INFO degradation, no WARNING noise.
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert warnings == []
        messages = [r.getMessage() for r in caplog.records]
        assert any("skipping BLL scan" in m for m in messages)


class TestPlatformProbeUnchanged:
    """testing_coworker-shaped project keeps the DOMAIN_DEFINITIONS behavior."""

    def test_platform_structure_yields_13_domains(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        patch_config,
    ):
        # Platform-shaped tree: pages/ subdirectories + entity dir + BLL dir.
        fe_src = tmp_path / "web" / "src"
        pages_dir = fe_src / "pages"
        (pages_dir / "Library").mkdir(parents=True)
        (pages_dir / "Library" / "Library.tsx").write_text(
            "export default function Library() {"
            "  const handleCreate = () => {};"
            "  return null;"
            "}",
            encoding="utf-8",
        )
        (pages_dir / "RunPass").mkdir()
        (pages_dir / "RunPass" / "RunPass.tsx").write_text(
            "export default function RunPass() { return null; }",
            encoding="utf-8",
        )

        entity_root = tmp_path / "entity"
        entity_dir = entity_root / "AIMCPPlaywright"
        entity_dir.mkdir(parents=True)
        (entity_dir / "TestCaseEntity.cs").write_text(
            "public class TestCaseEntity { }", encoding="utf-8",
        )

        be_src = tmp_path / "be" / "YiSha.Web" / "YiSha.Admin.WebApi" / "Controllers"
        be_src.mkdir(parents=True)
        bll_dir = (tmp_path / "be" / "YiSha.Business" / "YiSha.Business"
                   / "AIMCPPlaywright")
        bll_dir.mkdir(parents=True)
        (bll_dir / "TestCaseBLL.cs").write_text(
            "namespace Test\n{\n"
            "    public class TestCaseBLL\n"
            "    {\n"
            "        public void Save() { }\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )

        patch_config(monkeypatch, _make_config(
            tmp_path, project="testing_coworker", fe_src_path=fe_src,
            be_src_path=be_src, entity_src_path=entity_root,
        ))

        flows = probe_business_flows("testing_coworker")

        assert len(flows) == 13
        by_id = {f.domain_id: f for f in flows}
        assert set(by_id) == {d[0] for d in DOMAIN_DEFINITIONS}
        assert by_id["A"].domain_name == "TestCase Lifecycle"
        assert "TestCaseEntity" in by_id["A"].entities
        assert by_id["A"].pages == ["Library"]
        assert by_id["C"].pages == ["RunPass"]
        assert by_id["A"].bll_methods >= 1
        assert all(f.case_count_estimate >= 1 for f in flows)

        # Platform knot detection still runs (derived domains skip it).
        data = json.loads(
            (tmp_path / "harness" / "business_flows_raw.json")
            .read_text(encoding="utf-8"),
        )
        assert len(data["business_flows"]) == 13
        assert len(data["knots"]) > 0


class TestProbeWithPathsDerivedDomains:
    """_probe_with_paths accepts derived definitions and None paths."""

    def test_none_paths_skip_scans_with_info(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture,
    ):
        defs, page_map = derive_domain_definitions("dealforce", None)
        with caplog.at_level(logging.INFO, logger=_PROBE_LOGGER):
            flows = _probe_with_paths(
                None, None, None, output_dir=None, ontology_path=None,
                domain_definitions=defs, page_to_domain=page_map,
            )
        assert len(flows) == 1
        messages = [r.getMessage() for r in caplog.records]
        assert any("Entity scan skipped" in m for m in messages)
        assert any("BLL scan skipped" in m for m in messages)
        assert any("FE page scan skipped" in m for m in messages)

    def test_platform_defaults_unchanged(self, tmp_path: Path):
        """Calling _probe_with_paths without overrides keeps 13 domains."""
        entity_dir = tmp_path / "entity"
        entity_dir.mkdir()
        flows = _probe_with_paths(entity_dir, None, None)
        assert len(flows) == 13
        assert {f.domain_id for f in flows} == {d[0] for d in DOMAIN_DEFINITIONS}
