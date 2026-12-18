"""Unit tests for the P71 narrative-journey candidate miner (Task 4e).

Covers the three-source synthesis building blocks:

  1. Source A — ``parse_client_endpoints``: direct fetch (single + multi
     line), helper calls (same-line + arrow-function path-on-next-line),
     nearest-export-owner attribution, GET default, first-owner-wins.
     ``mine_page_units``: flat-layout unit scan + mutationFn/call ranking.
  2. Source B — ``parse_feature_checklist`` (### #N sections + checkbox
     status) and ``parse_parity_verdicts`` (verdict table rows, header skip).
  3. Source C — ``load_permission_view`` over a synthetic matrix (monkeypatched
     loader): page capability map, probed_writable role cells, needs_role list.
  4. Resolution — ``attribute_page`` (exact/suffix/alias/unattributed) and
     ``resolve_step``: endpoint_missing, write gating (writable with role
     cell / blocked_readonly / write_noop / unknown / unattributed→
     page_declared fallback), read_not_gated, preferred_unit re-ranking.
  5. Artifact — ``build_candidates`` zero-writable summary note (explicit,
     not silent) and ``build_artifact``/``write_draft`` DRAFT gating: status
     requires_human_confirmation + confirmation.approved=false everywhere.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from semantic_harness._72_diagnosis import narrative_journey_candidates as njc


# ── Source A: client.ts endpoint mining ─────────────────────────────────────

class TestParseClientEndpoints:
    def _write(self, tmp_path: Path, body: str) -> Path:
        p = tmp_path / "client.ts"
        p.write_text(body, encoding="utf-8")
        return p

    def test_direct_fetch_single_line_get(self, tmp_path):
        src = self._write(tmp_path, (
            'export async function listThings(): Promise<Thing[]> {\n'
            '  const res = await fetch("/api/v1/things");\n'
            '  return res.json();\n'
            '}\n'
        ))
        eps = njc.parse_client_endpoints(src)
        assert eps["listThings"] == {
            "method": "GET", "path": "/api/v1/things",
            "line": "2", "write": False,
        }

    def test_direct_fetch_multiline_post(self, tmp_path):
        # Real client.ts style (logOutcome): path line + method line below.
        src = self._write(tmp_path, (
            'export async function logOutcome(input: In) {\n'
            '  const res = await fetch("/api/v1/outcomes", {\n'
            '    method: "POST",\n'
            '    body: JSON.stringify(input),\n'
            '  });\n'
            '}\n'
        ))
        eps = njc.parse_client_endpoints(src)
        assert eps["logOutcome"]["method"] == "POST"
        assert eps["logOutcome"]["path"] == "/api/v1/outcomes"
        assert eps["logOutcome"]["write"] is True

    def test_helper_same_line(self, tmp_path):
        src = self._write(tmp_path, (
            'export const saveThing = (body: In) =>\n'
            '  postJson<Thing>("/api/v1/things", body);\n'
        ))
        eps = njc.parse_client_endpoints(src)
        # Path sits on line 2 (the continuation); owner is the const on line 1.
        assert eps["saveThing"]["method"] == "POST"
        assert eps["saveThing"]["path"] == "/api/v1/things"
        assert eps["saveThing"]["write"] is True

    def test_helper_path_on_next_line(self, tmp_path):
        # Real client.ts style (submitDealScore): arrow fn + postJson generic
        # with the path literal on the FOLLOWING line.
        src = self._write(tmp_path, (
            'export const submitThing = (\n'
            '  thingId: string,\n'
            '  body: Body,\n'
            ') => postJson<{ total: number }>(\n'
            '  `/api/v1/things/${thingId}/score`,\n'
            '  body,\n'
            ');\n'
        ))
        eps = njc.parse_client_endpoints(src)
        assert eps["submitThing"]["method"] == "POST"
        assert eps["submitThing"]["path"] == "/api/v1/things/${thingId}/score"

    def test_nearest_owner_and_first_wins(self, tmp_path):
        src = self._write(tmp_path, (
            'export async function one() {\n'
            '  const r = await fetch("/api/v1/one", { method: "POST" });\n'
            '}\n'
            'export async function two() {\n'
            '  const r = await fetch("/api/v1/two");\n'
            '}\n'
        ))
        eps = njc.parse_client_endpoints(src)
        assert eps["one"]["method"] == "POST"
        assert eps["two"]["method"] == "GET"
        assert eps["one"]["line"] == "2"
        assert eps["two"]["line"] == "5"

    def test_missing_file_returns_empty(self, tmp_path):
        assert njc.parse_client_endpoints(tmp_path / "nope.ts") == {}


class TestMinePageUnits:
    def test_flat_layout_units_and_ranking(self, tmp_path):
        client_fns = {"createDeal": {}, "listDeals": {}}
        (tmp_path / "NewDeal.tsx").write_text(
            'import { createDeal } from "./api/client";\n'
            'const m = useMutation({ mutationFn: () => createDeal(body) });\n',
            encoding="utf-8",
        )
        (tmp_path / "Scorecard.tsx").write_text(
            'const deals = useQuery({ queryFn: listDeals });\n',
            encoding="utf-8",
        )
        units = njc.mine_page_units(tmp_path, client_fns)
        assert set(units) == {"NewDeal", "Scorecard"}
        assert units["NewDeal"]["usages"]["createDeal"][0]["via"] == "mutationFn"
        assert units["Scorecard"]["usages"]["listDeals"][0]["via"] == "call"

    def test_missing_dir_returns_empty(self, tmp_path):
        assert njc.mine_page_units(tmp_path / "nope", {}) == {}


# ── Source B: md parsers ────────────────────────────────────────────────────

class TestMdParsers:
    def test_feature_checklist_sections_and_status(self, tmp_path):
        md = tmp_path / "FEATURE_CHECKLIST.md"
        md.write_text(
            "# DealForce\n"
            "### #2 RFP Intelligent Parsing（P0）✅ 本轮核心\n"
            "- [x] 上传 RFP → 异步 Job → 落库\n"
            "- [~] 历史分析可对比\n"
            "- [ ] 富文本抽取\n"
            "### #8 Win / Loss Outcome Management（P0）\n"
            "- [ ] 结果登记\n",
            encoding="utf-8",
        )
        features = njc.parse_feature_checklist(md)
        assert [f["no"] for f in features] == ["#2", "#8"]
        assert features[0]["priority"] == "P0"
        statuses = [i["status"] for i in features[0]["items"]]
        assert statuses == ["done", "partial", "todo"]
        assert features[0]["anchor_line"] == "2"

    def test_parity_verdict_rows(self, tmp_path):
        md = tmp_path / "BUSINESS_LOGIC_PARITY_AUDIT.md"
        md.write_text(
            "| Domain | Verdict | Notes |\n"
            "|---|---|---|\n"
            "| Win/Loss Learning | ✅ MATCH | identical. |\n"
            "| RFP cost model | ❌ **DIFFERENT/MISSING** | The headline gap. |\n",
            encoding="utf-8",
        )
        verdicts = njc.parse_parity_verdicts(md)
        assert [v["domain"] for v in verdicts] == ["Win/Loss Learning", "RFP cost model"]
        assert verdicts[0]["verdict"] == "✅"
        assert verdicts[1]["verdict"] == "❌"
        assert all(v["domain"].lower() != "domain" for v in verdicts)

    def test_missing_md_warns_and_returns_empty(self, tmp_path):
        assert njc.parse_feature_checklist(tmp_path / "no.md") == []
        assert njc.parse_parity_verdicts(tmp_path / "no.md") == []


# ── Source C: permission view (synthetic matrix) ────────────────────────────

def _matrix(monkeypatch, tmp_path: Path) -> None:
    """Write a synthetic matrix into the bundled data dir the loader reads.

    load_matrix resolves data/<slug>.json under the module's _DATA_DIR —
    write the synthetic slug there (the loader caches by path, so use a
    unique slug per test run) and point the loader at it via config_root.
    """
    from semantic_harness._00_config.permission_matrix import loader as pm_loader

    cfg = tmp_path / "matrix"
    cfg.mkdir()
    (cfg / "synthetic.json").write_text(json.dumps({
        "project": "synthetic",
        "version": "test.1",
        "generated_at": "2026-09-11",
        "accounts": {"test_account_role": "read_only"},
        "pages": [
            {"page": "TeamsView", "capability": "probed_readonly_403",
             "evidence": {"artifact": "probe_a.json", "timestamp": "2026-09-11"}},
            {"page": "ReferencePage", "capability": "probed_write_noop",
             "evidence": {"artifact": "probe_b.json", "timestamp": "2026-09-11"}},
            {"page": "HistoricalPage", "capability": "unknown"},
        ],
        "role_capabilities": [
            {"role": "Admin", "page": "HistoricalPage",
             "capability": "probed_writable", "pending_confirmation": False,
             "evidence": {"artifact": "probe_c.json", "timestamp": "2026-09-11"}},
        ],
        "needs_role_evidence": [
            {"page": "TeamsView", "reason": "all roles 403"},
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(
        njc, "load_matrix",
        lambda slug: pm_loader.load_matrix("synthetic", config_root=cfg),
    )


class TestLoadPermissionView:
    def test_pages_roles_and_needs(self, monkeypatch, tmp_path):
        _matrix(monkeypatch, tmp_path)
        view = njc.load_permission_view("synthetic")
        assert view["pages"] == {
            "TeamsView": "probed_readonly_403",
            "ReferencePage": "probed_write_noop",
            "HistoricalPage": "unknown",
        }
        assert view["writable_roles"] == {"HistoricalPage": ["Admin"]}
        assert view["needs_role_evidence"] == ["TeamsView"]
        assert view["matrix_loaded"] is True


# ── Resolution ──────────────────────────────────────────────────────────────

def _permission_view() -> Dict[str, Any]:
    return {
        "pages": {
            "TeamsView": "probed_readonly_403",
            "ReferencePage": "probed_write_noop",
            "HistoricalPage": "unknown",
        },
        "writable_roles": {"HistoricalPage": ["Admin"]},
        "needs_role_evidence": [],
        "matrix_version": "test.1",
        "matrix_loaded": True,
    }


def _units() -> Dict[str, Dict[str, Any]]:
    return {
        "NewDeal": {
            "file": "src/NewDeal.tsx",
            "inline": False,
            "usages": {"createDeal": [{"line": "65", "via": "mutationFn"}]},
        },
        "Scorecard": {
            "file": "src/Scorecard.tsx",
            "inline": False,
            "usages": {"listDeals": [{"line": "43", "via": "call"}]},
        },
        "Pipeline": {
            "file": "src/Pipeline.tsx",
            "inline": False,
            "usages": {"listDeals": [{"line": "50", "via": "call"}]},
        },
        "App": {
            "file": "src/App.tsx",
            "inline": True,
            "usages": {"logOutcome": [{"line": "520", "via": "mutationFn"}]},
        },
    }


def _endpoints() -> Dict[str, Dict[str, Any]]:
    return {
        "createDeal": {"method": "POST", "path": "/api/v1/deals",
                       "line": "779", "write": True},
        "listDeals": {"method": "GET", "path": "/api/v1/deals",
                      "line": "757", "write": False},
        "logOutcome": {"method": "POST", "path": "/api/v1/outcomes",
                       "line": "230", "write": True},
        "saveReference": {"method": "POST", "path": "/api/v1/knowledge/references",
                          "line": "902", "write": True},
    }


class TestAttributePage:
    def test_exact_suffix_alias_and_none(self):
        view = _permission_view()
        aliases = {"NewDeal": ("HistoricalPage",)}
        assert njc.attribute_page("TeamsView", view, aliases) == "TeamsView"
        assert njc.attribute_page("Reference", view, aliases) == "ReferencePage"
        assert njc.attribute_page("NewDeal", view, aliases) == "HistoricalPage"
        assert njc.attribute_page("Scorecard", view, aliases) is None

    def test_alias_target_missing_from_matrix_still_attributes(self):
        # The alias table is nav-truth; the matrix is PROBE coverage. A real
        # page the matrix has not probed yet (ScorecardPage) must still be
        # attributed — the caller stamps capability "unknown" (never
        # "unattributed", which would hide known attribution knowledge).
        view = _permission_view()  # no ScorecardPage in pages
        aliases = {"Scorecard": ("ScorecardPage",)}
        assert njc.attribute_page("Scorecard", view, aliases) == "ScorecardPage"


class TestResolveStep:
    def test_endpoint_missing(self):
        step = njc.resolve_step(
            {"client_fn": "nope", "kind": "create",
             "action_en": "a", "expected_en": "e"},
            _endpoints(), _units(), _permission_view(), {},
        )
        assert step["status"] == "endpoint_missing"
        assert step["endpoint"] is None

    def test_write_unknown_capability(self):
        # Page capability unknown AND no probed-writable role cell (the shared
        # fixture carries an Admin cell for HistoricalPage — strip it here so
        # "unknown" means what the matrix v2 design says: no evidence at all).
        view = _permission_view()
        view["writable_roles"] = {}
        step = njc.resolve_step(
            {"client_fn": "createDeal", "kind": "create",
             "action_en": "a", "expected_en": "e"},
            _endpoints(), _units(), view,
            {"NewDeal": ("HistoricalPage",)},
        )
        # NewDeal → HistoricalPage (alias) — never invent a capability.
        assert step["status"] == "resolved"
        assert step["page"] == "HistoricalPage"
        assert step["page_source"] == "source_attributed"
        assert step["permission"]["status"] == "unknown"

    def test_write_blocked_readonly(self):
        eps = dict(_endpoints())
        eps["inviteMember"] = {"method": "POST", "path": "/api/v1/org/members",
                               "line": "1033", "write": True}
        units = dict(_units())
        units["App"]["usages"]["inviteMember"] = [{"line": "1322", "via": "mutationFn"}]
        step = njc.resolve_step(
            {"client_fn": "inviteMember", "kind": "create",
             "page_declared": "TeamsView",
             "action_en": "a", "expected_en": "e"},
            eps, units, _permission_view(), {},
        )
        # App inline → unattributed → seed declares TeamsView → blocked 403.
        assert step["page"] == "TeamsView"
        assert step["page_source"] == "seed_declared"
        assert step["permission"]["status"] == "blocked_readonly"
        assert step["permission"]["capability"] == "probed_readonly_403"

    def test_write_noop_and_writable_role_cell(self):
        view = _permission_view()
        units = dict(_units())
        units["Reference"] = {
            "file": "src/Reference.tsx", "inline": False,
            "usages": {"saveReference": [{"line": "77", "via": "mutationFn"}]},
        }
        step_noop = njc.resolve_step(
            {"client_fn": "saveReference", "kind": "create",
             "action_en": "a", "expected_en": "e"},
            _endpoints(), units, view, {},
        )
        assert step_noop["page"] == "ReferencePage"
        assert step_noop["permission"]["status"] == "write_noop"

        eps = dict(_endpoints())
        eps["deleteHistory"] = {"method": "DELETE", "path": "/api/v1/history/x",
                                "line": "1", "write": True}
        units["Historical"] = {
            "file": "src/Historical.tsx", "inline": False,
            "usages": {"deleteHistory": [{"line": "10", "via": "mutationFn"}]},
        }
        step_writable = njc.resolve_step(
            {"client_fn": "deleteHistory", "kind": "delete",
             "action_en": "a", "expected_en": "e"},
            eps, units, view, {},
        )
        assert step_writable["page"] == "HistoricalPage"
        assert step_writable["permission"]["status"] == "writable"
        assert step_writable["permission"]["writable_roles"] == ["Admin"]

    def test_read_not_gated_and_preferred_unit(self):
        step = njc.resolve_step(
            {"client_fn": "listDeals", "kind": "verify",
             "preferred_unit": "Pipeline",
             "action_en": "a", "expected_en": "e"},
            _endpoints(), _units(), _permission_view(), {},
        )
        # Both Scorecard(43) and Pipeline(50) reference listDeals; the seed's
        # preferred_unit re-ranks to Pipeline WITHOUT fabricating a usage.
        assert step["page_unit"] == "Pipeline"
        assert step["permission"]["status"] == "read_not_gated"
        assert step["provenance"][1]["line"] == "50"


# ── Artifact assembly + draft gating ────────────────────────────────────────

_SEED = {
    "cq_id": "NJ-T",
    "title_en": "t", "title_zh": "t", "role": "Tester",
    "goal_en": "g", "goal_zh": "g",
    "checklist_anchor": {"feature_no": "#2", "line": "71"},
    "parity_anchor": None,
    "steps": [
        {"client_fn": "createDeal", "kind": "create",
         "action_en": "a1", "expected_en": "e1"},
        {"client_fn": "listDeals", "kind": "verify",
         "action_en": "a2", "expected_en": "e2"},
    ],
}


class TestBuildCandidates:
    def test_draft_gating_and_zero_writable_note(self):
        candidates = njc.build_candidates(
            [_SEED], _endpoints(), _units(), _permission_view(),
            {"NewDeal": ("PipelinePage",)},
        )
        assert len(candidates) == 1
        cand = candidates[0]
        # Draft gating: human confirmation required BEFORE pool entry.
        assert cand["confirmation"]["status"] == "draft"
        assert cand["confirmation"]["approved"] is False
        assert cand["permission_summary"]["writable"] == 0
        assert "ZERO writable" in cand["permission_summary"]["note"]

    def test_writable_summary_when_role_exists(self):
        view = _permission_view()
        view["pages"]["PipelinePage"] = "unknown"
        view["writable_roles"]["PipelinePage"] = ["Admin"]
        candidates = njc.build_candidates(
            [_SEED], _endpoints(), _units(), view,
            {"NewDeal": ("PipelinePage",)},
        )
        assert candidates[0]["permission_summary"]["writable"] == 1
        assert "ZERO writable" not in candidates[0]["permission_summary"]["note"]


class TestBuildArtifactAndDraft:
    def test_artifact_shape_and_draft_file(self, tmp_path, monkeypatch):
        app_src = tmp_path / "web" / "src"
        (app_src / "api").mkdir(parents=True)
        (app_src / "api" / "client.ts").write_text(
            'export async function createDeal() {\n'
            '  const res = await fetch("/api/v1/deals", { method: "POST" });\n'
            '}\n',
            encoding="utf-8",
        )
        (app_src / "NewDeal.tsx").write_text(
            'const m = useMutation({ mutationFn: () => createDeal() });\n',
            encoding="utf-8",
        )
        docs = tmp_path / "docs"
        docs.mkdir()
        (docs / "FEATURE_CHECKLIST.md").write_text(
            "### #1 Opportunity（P0）\n- [ ] UI\n", encoding="utf-8"
        )
        (docs / "BUSINESS_LOGIC_PARITY_AUDIT.md").write_text(
            "| Domain | Verdict | Notes |\n|---|---|---|\n"
            "| Dashboard | ⚠️ PARTIAL | fields dropped. |\n", encoding="utf-8"
        )
        _matrix(monkeypatch, tmp_path)
        # build_artifact reads FK hints from
        # <repo_root>/config/scan_profiles/<slug>.ontology.yaml — mirror the
        # production layout instead of dumping onto.yaml at tmp_path root.
        profile_dir = tmp_path / "config" / "scan_profiles"
        profile_dir.mkdir(parents=True)
        (profile_dir / "synthetic.ontology.yaml").write_text(
            "cross_object_flows:\n"
            "- parent_entity: DealView\n"
            "  child_entity: CreateDealInput\n"
            "  parent_page: ''\n"
            "  child_page: ''\n"
            "  detection_source: foreign_key\n",
            encoding="utf-8",
        )

        artifact = njc.build_artifact(
            "synthetic", app_src, docs, tmp_path,
            seeds=[_SEED],
            aliases={"NewDeal": ("HistoricalPage",)},
        )
        assert artifact["status"] == "requires_human_confirmation"
        assert len(artifact["caveats"]) == 3
        assert artifact["sources"]["fe_client_ts"]["write_endpoints"] == 1
        assert artifact["sources"]["fe_units"]["count"] == 1
        assert artifact["sources"]["feature_checklist"]["features_parsed"] == 1
        assert artifact["sources"]["parity_audit"]["domains_parsed"] == 1
        assert artifact["sources"]["permission_matrix"]["probed_writable_pages"] == [
            "HistoricalPage"
        ]
        assert artifact["diagnostics"]["fk_hints"][0]["parent_entity"] == "DealView"
        # The NewDeal unit's createDeal usage → alias to HistoricalPage which
        # HAS an Admin probed_writable cell → the summary shows writable=1.
        cand = artifact["candidates"][0]
        assert cand["steps"][0]["page"] == "HistoricalPage"
        assert cand["permission_summary"]["writable"] == 1

        out = tmp_path / "draft.json"
        njc.write_draft(artifact, out)
        reloaded = json.loads(out.read_text(encoding="utf-8"))
        assert reloaded["status"] == "requires_human_confirmation"
        assert all(
            c["confirmation"]["approved"] is False for c in reloaded["candidates"]
        )
