"""P71 Narrative-journey candidate miner — three-source synthesis (DRAFT).

Spec: add-journey-e2e-cases-project-overview-verdict-taxonomy, Phase P4
Task 4e. P70 delivers template-backed lifecycle journeys (breadth via the
generator); P71 delivers the "human tester's eye view" — 2-3 NARRATIVE
end-to-end journeys that read like the business stories a senior tester
would walk (e.g. "new client from registration to outcome").

Forensics (2026-09-11, tasks.md pre-facts) proved the ontology CANNOT be
the narrative source yet: core_flows are single-page CRUD primitives,
cross_object_flows carry FK hints but parent_page/child_page are empty,
business_flows.yaml has 16 domains with `entities: []`. The real material
is the SUT source + business docs. Hence THREE SOURCES:

  A. Source skeleton — FE source: ``src/api/client.ts`` function→endpoint
     map (writes AND reads) plus per-page attribution by scanning every
     top-level ``src/*.tsx`` unit for client-fn references (mutationFn or
     direct call).
  B. md flesh — ``docs/FEATURE_CHECKLIST.md`` (feature sections with
     delivery status) and ``docs/BUSINESS_LOGIC_PARITY_AUDIT.md`` (domain
     verdicts). These carry the BUSINESS narrative (goal, priority).
  C. Permission filter — ``_00_config/permission_matrix/data/<slug>.json``
     via the standard loader: every WRITE step is stamped with its page's
     capability (probed_writable / probed_readonly_403 / probed_write_noop
     / unknown) and any probed-writable role cell. Narrative steps that
     are blocked stay in the draft, clearly marked — a draft with zero
     writable steps says so explicitly (never silently empty).

  FK index (hint only) — ``config/scan_profiles/<slug>.ontology.yaml``
  cross_object_flows: entity-pair hints recorded in the artifact's
  diagnostics; NEVER used as routing truth (parent_page/child_page are
  empty in the current dealforce ontology).

OUTPUT — ``notes/<slug>/harness/narrative_journey_candidates.draft.json``:
CQ-form candidates (role / goal / steps / expected + per-step file:line
provenance + per-step permission verdict). DRAFT ONLY: top-level status
is ``requires_human_confirmation`` and every candidate carries
``confirmation.approved=false``. NOTHING here enters the scenario pool
until a human edits the confirmation block per candidate (spec §3:
"叙事旅程入池前人工确认").

KNOWN CAVEAT propagated into every artifact: the workspace FE source may
be OLDER than the deployed app (dealforce evidence:
``_00_config/live_ui_overrides/data/dealforce.json`` description), so
skeleton facts are candidate facts for humans to confirm against the live
app, not execution truth.

Usage:
    python -m semantic_harness._72_diagnosis.narrative_journey_candidates \
        --project dealforce
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Repo layout: _72_diagnosis → semantic_harness → scripts → repo root.
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

# ── Source C loader (reuse the standard permission-matrix module) ───────────
from semantic_harness._00_config.permission_matrix.loader import (  # noqa: E402
    load_matrix,
)

# FE write styles mined from client.ts:
#   1. direct fetch:  fetch("<path>", { method: "POST", ... })   (1-5 lines)
#   2. helper calls:  postJson<T>("<path>", body) / patchJson / delJson
_FETCH_RE = re.compile(r"fetch\(\s*(`[^`]*`|\"[^\"]*\")")
_METHOD_RE = re.compile(r"method:\s*\"(POST|PATCH|PUT|DELETE)\"")
_HELPER_OPEN_RE = re.compile(r"\b(?:postJson|patchJson|putJson|delJson|deleteJson)\b")
_PATH_LIT_RE = re.compile(r"(`[^`]*`|\"[^\"]*\")")
_API_PATH_RE = re.compile(r"^/?api/")
_FN_DEF_RE = re.compile(
    r"export\s+(?:async\s+)?function\s+(\w+)|export\s+const\s+(\w+)\s*="
)
_WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
# Path template markers that make an endpoint parameterized (still minable).
_QUOTES_RE = re.compile(r"[`\"]")
_CHECKLIST_SECTION_RE = re.compile(r"^###\s+(#\d+)\s+(.+)$")
_CHECKLIST_PRIORITY_RE = re.compile(r"（(P\d)）")
_CHECKBOX_RE = re.compile(r"^- \[(x|~| )\]\s+(.*)$")
_PARITY_ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(✅|⚠️|❌)([^|]*)\|\s*([^|]*?)\s*\|")


# ═════════════════════════════════════════════════════════════════════════════
# Source A — FE skeleton
# ═════════════════════════════════════════════════════════════════════════════

def _strip_quotes(literal: str) -> str:
    return _QUOTES_RE.sub("", literal).strip()


def parse_client_endpoints(client_ts: Path) -> Dict[str, Dict[str, Any]]:
    """Mine ``client.ts`` into {fn_name: {method, path, line, write}}.

    Single-pass event collection + deterministic pairing:

      1. Collect export-fn definitions, direct-fetch path literals,
         ``method:`` literals and helper calls (postJson/patchJson/...).
      2. Pair each fetch path with the FIRST ``method:`` literal within a
         5-line window at or after it (multi-line fetch objects); no
         method within the window ⇒ GET (client.ts reads use plain
         ``fetch(url)``).
      3. Attribute every event to the NEAREST preceding export definition
         (``export (async) function NAME`` / ``export const NAME =``).
         Direct-fetch entries never overwrite an already-attributed owner
         (first occurrence wins, deterministic order).
    """
    if not client_ts.exists():
        logger.warning("[P71] client.ts not found: %s", client_ts)
        return {}
    lines = client_ts.read_text(encoding="utf-8").splitlines()
    fn_at: List[Tuple[int, str]] = []
    fetch_at: List[Tuple[int, str]] = []
    method_at: List[Tuple[int, str]] = []
    helper_at: List[Tuple[int, str, str]] = []  # (lineno, method, path_lit)
    for lineno, raw in enumerate(lines, start=1):
        line = raw.strip()
        fn = _FN_DEF_RE.search(line)
        if fn:
            fn_at.append((lineno, fn.group(1) or fn.group(2) or ""))
        for m in _FETCH_RE.finditer(line):
            fetch_at.append((lineno, m.group(1)))
        for m in _METHOD_RE.finditer(line):
            method_at.append((lineno, m.group(1)))
        if _HELPER_OPEN_RE.search(line):
            # The path literal may sit on the helper line or 1-2 lines below
            # (arrow-function style: `export const f = (...) => postJson<T>(`
            # followed by the path on the next line).
            helper_method = (
                "POST" if "postJson" in line
                else "PATCH" if "patchJson" in line
                else "PUT" if "putJson" in line
                else "DELETE"
            )
            path_lit = None
            for m in _PATH_LIT_RE.finditer(line):
                path_lit = m.group(1)
                break
            if path_lit is None:
                for lookahead in range(1, 3):
                    if lineno - 1 + lookahead >= len(lines):
                        break
                    future = lines[lineno - 1 + lookahead]
                    for m in _PATH_LIT_RE.finditer(future):
                        if _API_PATH_RE.match(_strip_quotes(m.group(1))):
                            path_lit = m.group(1)
                            break
                    if path_lit is not None:
                        break
            if path_lit is not None:
                helper_at.append((lineno, helper_method, path_lit))

    def owner_of(lineno: int) -> str:
        owner = ""
        for f_lineno, f_name in fn_at:
            if f_lineno <= lineno and f_name:
                owner = f_name
            elif f_lineno > lineno:
                break
        return owner

    endpoints: Dict[str, Dict[str, Any]] = {}
    # Direct fetches: pair path → method within the window.
    used_methods: set = set()
    for p_lineno, path_lit in fetch_at:
        method = "GET"
        for m_lineno, m_method in method_at:
            if m_lineno in used_methods or m_lineno < p_lineno:
                continue
            if m_lineno - p_lineno > 5:
                break
            method = m_method
            used_methods.add(m_lineno)
            break
        owner = owner_of(p_lineno)
        if owner and owner not in endpoints:
            endpoints[owner] = {
                "method": method,
                "path": _strip_quotes(path_lit),
                "line": str(p_lineno),
                "write": method in _WRITE_METHODS,
            }
    # Helper calls (postJson/patchJson/putJson/delJson).
    for h_lineno, method, path_lit in helper_at:
        owner = owner_of(h_lineno)
        if owner and owner not in endpoints:
            endpoints[owner] = {
                "method": method,
                "path": _strip_quotes(path_lit),
                "line": str(h_lineno),
                "write": True,
            }
    return endpoints


def mine_page_units(
    src_dir: Path, client_fns: Dict[str, Dict[str, Any]]
) -> Dict[str, Dict[str, Any]]:
    """Attribute client-fn references to top-level ``src/*.tsx`` units.

    Flat layout (dealforce): page components live directly under ``src/``.
    Returns {unit_name: {file, inline, usages: {fn_name: [{"line", "via"}]}}}.
    ``via`` is ``mutationFn`` when the reference sits on a mutationFn line
    (write flows), else ``call``. App.tsx hosts several inline views
    (Teams/Users/WinLoss) — its unit name stays ``App`` with ``inline=true``
    so the draft honestly reports attribution ambiguity instead of guessing.
    """
    units: Dict[str, Dict[str, Any]] = {}
    if not src_dir.is_dir():
        logger.warning("[P71] FE src dir not found: %s", src_dir)
        return units
    for tsx in sorted(src_dir.glob("*.tsx")):
        unit = tsx.stem
        usages: Dict[str, List[Dict[str, str]]] = {}
        for lineno, raw in enumerate(
            tsx.read_text(encoding="utf-8").splitlines(), start=1
        ):
            stripped = raw.strip()
            # Import lines name client fns too — attribution noise, skip.
            if stripped.startswith("import ") or stripped.startswith("//"):
                continue
            for fn_name in client_fns:
                if not re.search(rf"\b{re.escape(fn_name)}\b", raw):
                    continue
                via = "mutationFn" if "mutationFn" in stripped else "call"
                usages.setdefault(fn_name, []).append(
                    {"line": str(lineno), "via": via}
                )
        units[unit] = {
            "file": str(tsx),
            "inline": unit == "App",
            "usages": usages,
        }
    return units


# ═════════════════════════════════════════════════════════════════════════════
# Source B — md flesh
# ═════════════════════════════════════════════════════════════════════════════

def parse_feature_checklist(md_path: Path) -> List[Dict[str, Any]]:
    """Parse ``### #N Title（P0）`` sections + checkbox status lines."""
    features: List[Dict[str, Any]] = []
    if not md_path.exists():
        logger.warning("[P71] FEATURE_CHECKLIST not found: %s", md_path)
        return features
    current: Optional[Dict[str, Any]] = None
    for lineno, raw in enumerate(
        md_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        section = _CHECKLIST_SECTION_RE.match(raw.strip())
        if section:
            if current:
                features.append(current)
            # Priority marker may be followed by trailing annotations
            # (e.g. "### #2 RFP Parsing（P0）✅ 本轮核心") — extract it
            # wherever it sits and strip it from the displayed title.
            title = section.group(2).strip()
            pm = _CHECKLIST_PRIORITY_RE.search(title)
            priority = pm.group(1) if pm else ""
            if pm:
                title = title[: pm.start()].strip()
            current = {
                "no": section.group(1),
                "title": title,
                "priority": priority,
                "anchor_line": str(lineno),
                "items": [],
            }
            continue
        box = _CHECKBOX_RE.match(raw.strip())
        if box and current is not None:
            status = {"x": "done", "~": "partial"}.get(box.group(1), "todo")
            current["items"].append(
                {"status": status, "text": box.group(2).strip()}
            )
    if current:
        features.append(current)
    return features


def parse_parity_verdicts(md_path: Path) -> List[Dict[str, Any]]:
    """Parse the parity-audit domain verdict table (✅/⚠️/❌ rows)."""
    verdicts: List[Dict[str, Any]] = []
    if not md_path.exists():
        logger.warning("[P71] PARITY_AUDIT not found: %s", md_path)
        return verdicts
    for lineno, raw in enumerate(
        md_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        row = _PARITY_ROW_RE.match(raw.strip())
        if row and row.group(1).lower() != "domain":
            verdicts.append(
                {
                    "domain": row.group(1).strip(),
                    "verdict": row.group(2).strip(),
                    "detail": row.group(3).strip(),
                    "notes": row.group(4).strip(),
                    "anchor_line": str(lineno),
                }
            )
    return verdicts


# ═════════════════════════════════════════════════════════════════════════════
# Source C — permission view
# ═════════════════════════════════════════════════════════════════════════════

def load_permission_view(project_slug: str) -> Dict[str, Any]:
    """Summarize the permission matrix for narrative gating.

    Returns {pages: {page: capability}, writable_roles: {page: [role]},
    needs_role_evidence: [page], matrix_version}. A draft with ZERO
    probed_writable page pairs is legitimate (dealforce v2.2 today) — the
    summary keeps it explicit rather than silent.
    """
    matrix = load_matrix(project_slug)
    pages: Dict[str, str] = {}
    writable_roles: Dict[str, List[str]] = {}
    if matrix is not None:
        for cell in matrix.pages:
            pages[cell.page] = cell.capability.value
        for cell in matrix.role_capabilities:
            if cell.capability.value == "probed_writable":
                writable_roles.setdefault(cell.page, []).append(cell.role)
    needs: List[str] = []
    if matrix is not None and getattr(matrix, "needs_role_evidence", None):
        for entry in matrix.needs_role_evidence:
            page = getattr(entry, "page", "") or ""
            if page and page not in needs:
                needs.append(page)
    return {
        "pages": pages,
        "writable_roles": writable_roles,
        "needs_role_evidence": needs,
        "matrix_version": getattr(matrix, "version", "") if matrix else "",
        "matrix_loaded": matrix is not None,
    }


# ═════════════════════════════════════════════════════════════════════════════
# FK index (hint only — never routing truth)
# ═════════════════════════════════════════════════════════════════════════════

def load_fk_hints(ontology_yaml: Path) -> List[Dict[str, str]]:
    """Load cross_object_flows entity pairs as diagnostics-only hints."""
    try:
        import yaml  # type: ignore
    except ImportError:
        logger.warning("[P71] pyyaml unavailable — FK hints skipped")
        return []
    if not ontology_yaml.exists():
        return []
    try:
        raw = yaml.safe_load(ontology_yaml.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        logger.warning("[P71] ontology YAML parse failed (%s): %s", ontology_yaml, exc)
        return []
    flows = raw.get("cross_object_flows") or []
    hints: List[Dict[str, str]] = []
    for flow in flows:
        if isinstance(flow, dict):
            hints.append(
                {
                    "parent_entity": str(flow.get("parent_entity") or ""),
                    "child_entity": str(flow.get("child_entity") or ""),
                    "parent_page": str(flow.get("parent_page") or ""),
                    "child_page": str(flow.get("child_page") or ""),
                    "detection_source": str(flow.get("detection_source") or ""),
                }
            )
    return hints


# ═════════════════════════════════════════════════════════════════════════════
# Narrative theme seeds (source B derived — anchors point at the md lines)
# ═════════════════════════════════════════════════════════════════════════════

DEALFORCE_THEME_SEEDS: List[Dict[str, Any]] = [
    {
        "cq_id": "NJ-1",
        "title_en": "RFP vertical: upload → async analysis → persisted history",
        "title_zh": "RFP 解析纵向链路：上传 → 异步分析 → 历史留痕",
        "role": "Pre-Sales Engineer",
        "goal_en": (
            "Upload an RFP, watch the async job complete, and find the "
            "structured analysis queryable afterwards."
        ),
        "goal_zh": "上传 RFP 后异步解析完成，解析结果持久化、可查询、可追溯。",
        "checklist_anchor": {"feature_no": "#2", "line": "71"},
        "parity_anchor": {"domain": "RFP cost model", "line": "16"},
        "steps": [
            {"client_fn": "uploadRfp", "kind": "create",
             "action_en": "Upload the RFP file and start the async analysis job",
             "expected_en": "Job accepted (job_id returned), upload confirmed"},
            {"client_fn": "getJob", "kind": "verify",
             "action_en": "Poll the analysis job until it reaches Succeeded",
             "expected_en": "Job status Succeeded (or Failed — visible, not silent)"},
            {"client_fn": "getAnalysis", "kind": "verify",
             "action_en": "Open the finished analysis by id",
             "expected_en": "4-dimension structured result (classification / volume / cost / operations) returned"},
        ],
    },
    {
        "cq_id": "NJ-2",
        "title_en": "Deal lifecycle: register → score → approve → log outcome",
        "title_zh": "机会全周期：建档 → Go/No-Go 评分 → 审批 → 成交登记",
        "role": "Pre-Sales Manager",
        "goal_en": (
            "Register a new deal, submit its Go/No-Go score, approve it, "
            "and record the win/loss outcome so patterns update."
        ),
        "goal_zh": "新机会建档、提交 Go/No-Go 评分、审批推进，最终登记输赢结果并反哺模式库。",
        "checklist_anchor": {"feature_no": "#1+#5+#8", "line": "64"},
        "parity_anchor": {"domain": "Win/Loss Learning", "line": "12"},
        "steps": [
            {"client_fn": "createDeal", "kind": "create",
             "action_en": "Register a new deal (with optional RFP attachment)",
             "expected_en": "Deal created, visible in the pipeline"},
            {"client_fn": "submitDealScore", "kind": "update",
             "action_en": "Submit the 20-criteria Go/No-Go score for the deal",
             "expected_en": "total_score + qualification + red-flag verdict returned"},
            {"client_fn": "approveDeal", "kind": "update",
             "action_en": "Approve the deal to advance its stage",
             "expected_en": "Deal stage advanced (next_step returned)"},
            {"client_fn": "logOutcome", "kind": "create",
             "page_declared": "WinLossView",
             "action_en": "Log the win/loss outcome with reason codes",
             "expected_en": "Outcome recorded, patterns_updated > 0"},
            {"client_fn": "listDealsPage", "kind": "verify",
             "preferred_unit": "Pipeline",
             "action_en": "Re-open the pipeline deal list and locate the deal",
             "expected_en": "Deal visible with the advanced stage"},
        ],
    },
    {
        "cq_id": "NJ-3",
        "title_en": "Reference ingest: manual save + bulk import in the knowledge base",
        "title_zh": "参考项目入库：手工建档 + 批量导入",
        "role": "Pre-Sales Engineer",
        "goal_en": (
            "Add a similar-project reference manually and import the "
            "legacy batch, then see both in the reference list."
        ),
        "goal_zh": "相似项目参考手工入库并批量导入旧库数据，列表可见。",
        "checklist_anchor": {"feature_no": "#3", "line": "80"},
        "parity_anchor": None,
        "steps": [
            {"client_fn": "saveReference", "kind": "create",
             "action_en": "Save one reference project via the create form",
             "expected_en": "Reference persisted and listed"},
            {"client_fn": "importReferences", "kind": "create",
             "action_en": "Bulk-import references from the legacy export",
             "expected_en": "imported/skipped counts reported, rows listed"},
            {"client_fn": "listReferences", "kind": "verify",
             "action_en": "Re-open the reference list",
             "expected_en": "Both the manual entry and imported rows visible"},
        ],
    },
    {
        "cq_id": "NJ-4",
        "title_en": "Team onboarding: invite member → assign global role",
        "title_zh": "团队治理：邀请成员 → 指派全局角色",
        "role": "Platform Admin",
        "goal_en": (
            "Invite a teammate to the workspace and assign their global "
            "role so governance audit captures the change."
        ),
        "goal_zh": "邀请成员进入工作区并指派全局角色，治理审计留痕。",
        "checklist_anchor": {"feature_no": "#12", "line": "133"},
        "parity_anchor": None,
        "steps": [
            {"client_fn": "inviteMember", "kind": "create",
             "page_declared": "TeamsView",
             "action_en": "Invite a member by email",
             "expected_en": "Member appears in the team roster"},
            {"client_fn": "setUserGlobalRole", "kind": "update",
             "page_declared": "UsersView",
             "action_en": "Assign the member's global role",
             "expected_en": "Role persisted on the user record"},
            {"client_fn": "listMembers", "kind": "verify",
             "page_declared": "TeamsView",
             "action_en": "Re-open the member list",
             "expected_en": "New member visible with the assigned role"},
        ],
    },
]

# Human-confirmation registry (spec §3: "叙事旅程入池前人工确认").
# Decisions from the 2026-09-11 confirmation session (confirmor:
# Administrator via AskUserQuestion record):
#   - ALL FOUR candidates (NJ-1..NJ-4) approved at the BUSINESS level
#     (steps + expectations match the app's real flow).
#   - NJ-4 step 3 (listMembers) page declared TeamsView by the human
#     (member roster renders in the inline Teams view of App.tsx).
#   - Ontology backfill scope: all three journey page pairs
#     (team_view_to_user_view fill + deal_view_to_outcome_view /
#     deal_view_to_scorecard_view new entries).
# Approval is BUSINESS-narrative only — it does NOT change permission
# stamps (write steps remain wall/blocked/noop/unknown per the matrix) and
# does NOT enter the scenario pool by itself. Living here (code, not the
# draft JSON) keeps the confirmation deterministic across regenerations.
DEALFORCE_CONFIRMATIONS: Dict[str, Dict[str, Any]] = {
    "NJ-1": {"approved": True, "confirmed_by": "Administrator",
             "confirmed_at": "2026-09-11"},
    "NJ-2": {"approved": True, "confirmed_by": "Administrator",
             "confirmed_at": "2026-09-11"},
    "NJ-3": {"approved": True, "confirmed_by": "Administrator",
             "confirmed_at": "2026-09-11"},
    "NJ-4": {"approved": True, "confirmed_by": "Administrator",
             "confirmed_at": "2026-09-11"},
}

# FE unit stem → permission-matrix page-name candidates. Only used when the
# naive stem/suffix match fails; every alias here is nav-truth derived
# (live_ui_overrides/data/dealforce.json), not invented.
DEALFORCE_UNIT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "NewDeal": ("PipelinePage",),      # NewDeal page registers deals (pipeline)
    "Historical": ("HistoricalPage",),
    "Reference": ("ReferencePage",),
    "RfpAnalyzer": ("RfpAnalyzerPage",),
    "Pipeline": ("PipelinePage",),
    "Scorecard": ("ScorecardPage",),
    "PipelineDashboard": ("PipelineDashboardPage",),
    "ExecSummary": ("ExecSummaryView",),
    "Governance": ("GovernancePage",),
    "Copilot": ("TaskBoardPage",),     # Copilot renders under TaskBoard nav
    "Dashboard": ("DashboardPage",),   # dead route removed from live app
    "QuoteAnalyzer": ("QuoteAnalyzerView",),
    "WinLoss": ("WinLossView",),
    "Teams": ("TeamsView",),
    "Users": ("UsersView",),
    "Roles": ("RolesView",),
    "Dictionary": ("DictionaryPage",),
}

_PAGE_SUFFIXES = ("Page", "View")


def attribute_page(
    unit: str,
    permission_view: Dict[str, Any],
    aliases: Optional[Dict[str, Tuple[str, ...]]] = None,
) -> Optional[str]:
    """Map a FE unit stem to a permission-matrix page name (or None).

    Order: exact stem → stem+Page/View suffix → alias table. None means
    "unattributed" (reported honestly; never guessed).

    Alias fallback (2026-09-11 human-confirmation prep): the alias table is
    nav-truth derived (live_ui_overrides evidence), while the permission
    matrix is PROBE coverage — a page can be real yet unprobed. When an
    alias target is missing from the matrix we still return it (the caller
    stamps capability ``unknown``); a known page with unknown capability is
    strictly more informative than "unattributed" and never invents
    evidence.
    """
    matrix_pages = permission_view["pages"]
    if unit in matrix_pages:
        return unit
    for suffix in _PAGE_SUFFIXES:
        if f"{unit}{suffix}" in matrix_pages:
            return f"{unit}{suffix}"
    unit_aliases = [a for a in (aliases or {}).get(unit, ()) if a]
    for alias in unit_aliases:
        if alias in matrix_pages:
            return alias
    if unit_aliases:
        return unit_aliases[0]
    return None


def resolve_step(
    seed_step: Dict[str, Any],
    endpoints: Dict[str, Dict[str, Any]],
    units: Dict[str, Dict[str, Any]],
    permission_view: Dict[str, Any],
    aliases: Dict[str, Tuple[str, ...]],
) -> Dict[str, Any]:
    """Resolve one seed step into a provenance+permission-stamped record."""
    fn = seed_step["client_fn"]
    record: Dict[str, Any] = {
        "order": 0,
        "kind": seed_step["kind"],
        "client_fn": fn,
        "action_en": seed_step["action_en"],
        "expected_en": seed_step["expected_en"],
        "endpoint": None,
        "page_unit": None,
        "page": None,
        "permission": None,
        "provenance": [],
        "status": "endpoint_missing",
    }
    ep = endpoints.get(fn)
    if ep is None:
        return record
    record["endpoint"] = {"method": ep["method"], "path": ep["path"]}
    record["provenance"].append(
        {"source": "fe", "file": "apps/web/src/api/client.ts", "line": ep["line"]}
    )
    # Page attribution: prefer mutationFn usage, then earliest call line.
    # A seed may declare ``preferred_unit`` to disambiguate client fns that
    # several pages reference (e.g. listDeals on Pipeline AND Scorecard) —
    # that only re-ranks SOURCE usages, it never fabricates one.
    preferred_unit = seed_step.get("preferred_unit") or ""
    best: Optional[Tuple[int, int, str, str, str]] = None
    for unit_name, unit_info in units.items():
        for usage in unit_info["usages"].get(fn, []):
            rank = 0 if usage["via"] == "mutationFn" else 1
            unit_rank = 0 if unit_name == preferred_unit else 1
            key = (unit_rank, rank, int(usage["line"]), unit_name, usage["via"])
            if best is None or key < best:
                best = key
    if best is not None:
        unit_rank, rank, lineno, unit_name, via = best
        record["page_unit"] = unit_name
        record["provenance"].append(
            {
                "source": "fe",
                "file": units[unit_name]["file"],
                "line": str(lineno),
                "via": via,
            }
        )
        page = attribute_page(unit_name, permission_view, aliases)
        record["page"] = page
        record["page_source"] = (
            "source_attributed" if page is not None else "unattributed"
        )
    else:
        record["status"] = "page_unattributed"
    # Inline-view fallback: App.tsx hosts several inline views (WinLoss /
    # Teams / Users) the miner cannot attribute structurally. A seed may
    # DECLARE the intended matrix page — stamped as ``seed_declared`` so the
    # human reviewer sees it is narrative intent, not source truth.
    if record.get("page") is None and seed_step.get("page_declared"):
        record["page"] = seed_step["page_declared"]
        record["page_source"] = "seed_declared"
        if record["status"] == "page_unattributed":
            record["status"] = "resolved"
    # Permission verdict (WRITE steps only — reads are not gated).
    if ep["method"] in _WRITE_METHODS:
        if record.get("page") is None:
            record["permission"] = {"status": "unattributed"}
        else:
            cap = permission_view["pages"].get(record["page"], "unknown")
            roles = permission_view["writable_roles"].get(record["page"], [])
            if roles:
                # Matrix v2 role axis: a probed_writable (role, page) cell is
                # the write permission — it overrides a page-level unknown.
                status = "writable"
            else:
                status = {
                    "probed_writable": "writable",
                    "probed_readonly_403": "blocked_readonly",
                    "probed_write_noop": "write_noop",
                }.get(cap, "unknown")
            record["permission"] = {
                "status": status,
                "capability": cap,
                "page": record["page"],
                "page_source": record.get("page_source", "unattributed"),
            }
            if roles:
                record["permission"]["writable_roles"] = roles
        if record["status"] != "page_unattributed":
            record["status"] = "resolved"
    else:
        record["permission"] = {"status": "read_not_gated"}
        record["status"] = "resolved"
    return record


def build_candidates(
    seeds: List[Dict[str, Any]],
    endpoints: Dict[str, Dict[str, Any]],
    units: Dict[str, Dict[str, Any]],
    permission_view: Dict[str, Any],
    aliases: Dict[str, Tuple[str, ...]],
) -> List[Dict[str, Any]]:
    """Assemble CQ-form narrative candidates from validated seeds."""
    candidates: List[Dict[str, Any]] = []
    for seed in seeds:
        steps: List[Dict[str, Any]] = []
        for idx, seed_step in enumerate(seed["steps"], start=1):
            step = resolve_step(seed_step, endpoints, units, permission_view, aliases)
            step["order"] = idx
            steps.append(step)
        write_steps = [s for s in steps if s["endpoint"] and s["endpoint"]["method"] in _WRITE_METHODS]
        blocked = [s for s in write_steps if s["permission"]["status"] in ("blocked_readonly", "write_noop")]
        writable = [s for s in write_steps if s["permission"]["status"] == "writable"]
        unknown = [s for s in write_steps if s["permission"]["status"] == "unknown"]
        unattributed = [s for s in write_steps if s["permission"]["status"] == "unattributed"]
        summary = {
            "write_steps": len(write_steps),
            "writable": len(writable),
            "blocked": len(blocked),
            "write_noop": len([s for s in write_steps if s["permission"]["status"] == "write_noop"]),
            "unknown": len(unknown),
            "unattributed": len(unattributed),
        }
        if not write_steps:
            summary["note"] = "no write steps resolved — narrative collapses to read-only checks"
        elif summary["writable"] == 0:
            summary["note"] = (
                "ZERO writable steps in the current permission matrix — the "
                "narrative is drafted for human review and stays a wall/"
                "blocked draft until a probed-writable role is provisioned "
                "(explicit, not silent)"
            )
        else:
            summary["note"] = (
                f"{summary['writable']} writable of {len(write_steps)} write "
                "steps — proceed to human confirmation"
            )
        candidate = {
            "cq_id": seed["cq_id"],
            "title_en": seed["title_en"],
            "title_zh": seed["title_zh"],
            "role": seed["role"],
            "goal_en": seed["goal_en"],
            "goal_zh": seed["goal_zh"],
            "provenance_md": {
                "checklist": seed["checklist_anchor"],
                "parity_audit": seed["parity_anchor"],
            },
            "steps": steps,
            "permission_summary": summary,
            "confirmation": {
                "status": "draft",
                "approved": False,
                "confirmed_by": None,
                "confirmed_at": None,
            },
        }
        candidates.append(candidate)
    return candidates


# ═════════════════════════════════════════════════════════════════════════════
# Artifact assembly + CLI
# ═════════════════════════════════════════════════════════════════════════════

def build_artifact(
    project_slug: str,
    app_src: Path,
    docs_dir: Path,
    repo_root: Path,
    seeds: Optional[List[Dict[str, Any]]] = None,
    aliases: Optional[Dict[str, Tuple[str, ...]]] = None,
) -> Dict[str, Any]:
    """Run the three-source synthesis and return the draft artifact dict."""
    seeds = seeds if seeds is not None else DEALFORCE_THEME_SEEDS
    aliases = aliases if aliases is not None else DEALFORCE_UNIT_ALIASES
    client_ts = app_src / "api" / "client.ts"
    endpoints = parse_client_endpoints(client_ts)
    units = mine_page_units(app_src, endpoints)
    features = parse_feature_checklist(docs_dir / "FEATURE_CHECKLIST.md")
    verdicts = parse_parity_verdicts(docs_dir / "BUSINESS_LOGIC_PARITY_AUDIT.md")
    permission_view = load_permission_view(project_slug)
    fk_hints = load_fk_hints(
        repo_root / "config" / "scan_profiles" / f"{project_slug}.ontology.yaml"
    )
    candidates = build_candidates(
        seeds, endpoints, units, permission_view, aliases
    )
    writable_pages = sorted(permission_view["writable_roles"])
    artifact = {
        "project": project_slug,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "requires_human_confirmation",
        "spec": "add-journey-e2e-cases-project-overview-verdict-taxonomy Phase P4 (P71)",
        "caveats": [
            "DRAFT ONLY — candidates do NOT enter the scenario pool until a "
            "human flips confirmation.approved per candidate (spec §3).",
            "The workspace FE source may be older than the deployed app — "
            "confirm every skeleton fact against the live app before approval "
            "(evidence: _00_config/live_ui_overrides/data/dealforce.json).",
            "Ontology cross_object_flows are diagnostics-only FK hints here; "
            "parent_page/child_page are empty and never used as routing truth.",
        ],
        "sources": {
            "fe_client_ts": {
                "file": str(client_ts),
                "endpoints_mined": len(endpoints),
                "write_endpoints": sum(1 for e in endpoints.values() if e["write"]),
            },
            "fe_units": {
                "count": len(units),
                "names": sorted(units.keys()),
            },
            "feature_checklist": {
                "file": str(docs_dir / "FEATURE_CHECKLIST.md"),
                "features_parsed": len(features),
            },
            "parity_audit": {
                "file": str(docs_dir / "BUSINESS_LOGIC_PARITY_AUDIT.md"),
                "domains_parsed": len(verdicts),
            },
            "permission_matrix": {
                "version": permission_view["matrix_version"],
                "loaded": permission_view["matrix_loaded"],
                "probed_writable_pages": writable_pages,
                "needs_role_evidence_pages": permission_view["needs_role_evidence"],
            },
            "ontology_fk_hints": {
                "file": str(repo_root / "config" / "scan_profiles" / f"{project_slug}.ontology.yaml"),
                "flows": len(fk_hints),
            },
        },
        "candidates": candidates,
        "diagnostics": {"fk_hints": fk_hints},
    }
    return artifact


def default_app_src(project_slug: str) -> Path:
    """Sibling SUT checkout (d:/EDGE/AI/codenew/DealForce/apps/web/src)."""
    return REPO_ROOT.parent / project_slug.capitalize() / "apps" / "web" / "src"


def write_draft(artifact: Dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("[P71] draft written: %s", out_path)
    return out_path


# ═════════════════════════════════════════════════════════════════════════════
# Human-approval core + CLI (Task 5.4 — spec §3 confirmation gate channel)
# ═════════════════════════════════════════════════════════════════════════════

class DraftUnreadableError(Exception):
    """draft.json is missing or not valid JSON (MCP endpoint maps to 422)."""


class CandidateNotFoundError(Exception):
    """candidate_id is not present in the draft (MCP endpoint maps to 404)."""


def default_draft_path(project: str) -> Path:
    """Standard draft location: notes/<slug>/harness/narrative_journey_candidates.draft.json."""
    slug = (project or "").strip().lower()
    return (
        REPO_ROOT / "notes" / slug / "harness"
        / "narrative_journey_candidates.draft.json"
    )


def _load_draft_file(draft_path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(draft_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        print(f"[P71] draft unreadable at {draft_path}: {exc}")
        return None


def _read_draft_strict(draft_path: Path) -> Dict[str, Any]:
    """Load the draft, raising DraftUnreadableError instead of printing."""
    try:
        draft = json.loads(Path(draft_path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError) as exc:
        raise DraftUnreadableError(f"{draft_path}: {exc}") from exc
    if not isinstance(draft, dict):
        raise DraftUnreadableError(f"{draft_path}: not a JSON object")
    return draft


def confirmation_state(
    approved: bool,
    approver: str,
    confirmed_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Confirmation block for one candidate.

    approved=True  → confirmed + approver + UTC timestamp (now unless
    ``confirmed_at`` overrides). approved=False → back to the fresh-draft
    state (same shape build_candidates emits): metadata cleared. Both
    directions are idempotent — repeated calls converge on the same block.
    """
    if approved:
        return {
            "status": "confirmed",
            "approved": True,
            "confirmed_by": approver,
            "confirmed_at": confirmed_at
            or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    return {
        "status": "draft",
        "approved": False,
        "confirmed_by": None,
        "confirmed_at": None,
    }


def set_candidate_approval(
    project: str,
    candidate_id: str,
    approved: bool,
    approver: str = "Administrator",
    draft_path: Optional[Path] = None,
    confirmed_at: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Toggle ONE candidate's human confirmation and persist the draft.

    Reusable approval core shared by the CLI (``--approve``) and the MCP
    endpoint POST /api/harness/narrative-journey/approve. Loads
    notes/<project>/harness/narrative_journey_candidates.draft.json (or the
    ``draft_path`` override), flips the candidate's confirmation block via
    confirmation_state(), and rewrites the file ATOMICALLY (tmp +
    os.replace, same JSON style/encoding as write_draft). Non-target
    candidates are untouched. Returns the UPDATED candidates list.

    Raises:
        DraftUnreadableError: draft.json missing or corrupt.
        CandidateNotFoundError: unknown candidate_id.
    """
    path = (
        Path(draft_path) if draft_path is not None else default_draft_path(project)
    )
    draft = _read_draft_strict(path)
    candidates = draft.get("candidates") or []
    for cand in candidates:
        if cand.get("cq_id") != candidate_id:
            continue
        cand["confirmation"] = confirmation_state(approved, approver, confirmed_at)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(draft, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp, path)
        logger.info(
            "[P71] approved=%s %s by %s — draft rewritten: %s",
            approved, candidate_id, approver, path,
        )
        return candidates
    raise CandidateNotFoundError(f"candidate '{candidate_id}' not found in {path}")


def approve_candidate(
    draft_path: Path,
    candidate_id: str,
    confirmed_by: str,
    confirmed_at: Optional[str] = None,
) -> bool:
    """Flip ONE candidate's confirmation to approved (spec §3 human gate).

    CLI channel — keeps the historical UX (before/after diff print, bool
    result) and delegates load/mutate/write to set_candidate_approval.
    Returns False when the draft or the candidate id is missing.
    """
    draft = _load_draft_file(draft_path)
    if draft is None:
        return False
    target = next(
        (c for c in draft.get("candidates", []) or []
         if c.get("cq_id") == candidate_id),
        None,
    )
    if target is None:
        print(f"[P71] candidate '{candidate_id}' not found in {draft_path}")
        return False
    before = dict(target.get("confirmation") or {})
    after = confirmation_state(True, confirmed_by, confirmed_at)
    print(f"[P71] {candidate_id} confirmation before: "
          f"{json.dumps(before, ensure_ascii=False, sort_keys=True)}")
    print(f"[P71] {candidate_id} confirmation after:  "
          f"{json.dumps(after, ensure_ascii=False, sort_keys=True)}")
    try:
        set_candidate_approval(
            project="", candidate_id=candidate_id, approved=True,
            approver=confirmed_by, draft_path=draft_path,
            confirmed_at=confirmed_at,
        )
    except DraftUnreadableError as exc:  # file changed between load and write
        print(f"[P71] draft unreadable at {draft_path}: {exc}")
        return False
    logger.info(
        "[P71] approved %s by %s — draft rewritten: %s",
        candidate_id, confirmed_by, draft_path,
    )
    return True


def list_candidates(draft_path: Path) -> int:
    """Print id / title / approved status per candidate. 0 ok, 1 no draft."""
    draft = _load_draft_file(draft_path)
    if draft is None:
        return 1
    candidates = draft.get("candidates", []) or []
    if not candidates:
        print(f"[P71] no candidates in {draft_path}")
        return 0
    for cand in candidates:
        conf = cand.get("confirmation") or {}
        print(
            f"{cand.get('cq_id', '?')}\t{cand.get('title_en', '')}\t"
            f"approved={conf.get('approved') is True}"
            f" by={conf.get('confirmed_by')} at={conf.get('confirmed_at')}"
        )
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="P71 narrative-journey candidate miner (three-source draft)"
    )
    parser.add_argument("--project", default="dealforce")
    parser.add_argument("--app-src", type=Path, default=None,
                        help="SUT FE src dir (default: sibling <Project>/apps/web/src)")
    parser.add_argument("--docs", type=Path, default=None,
                        help="SUT docs dir (default: sibling <Project>/docs)")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--approve", metavar="CANDIDATE_ID", default=None,
                        help="flip the candidate's confirmation to approved "
                             "(spec §3 human gate) and rewrite the draft")
    parser.add_argument("--confirmed-by", default=None,
                        help="required with --approve — who confirmed")
    parser.add_argument("--list", action="store_true",
                        help="list candidates (id / title / approved) and exit")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    project_slug = args.project.strip().lower()
    out = args.out or (
        args.repo_root / "notes" / project_slug / "harness"
        / "narrative_journey_candidates.draft.json"
    )
    # Approval/list channel — operates on the EXISTING draft, never re-mines.
    if args.list:
        return list_candidates(out)
    if args.approve:
        if not args.confirmed_by:
            parser.error("--approve requires --confirmed-by")
        return 0 if approve_candidate(out, args.approve, args.confirmed_by) else 1

    app_src = args.app_src or default_app_src(project_slug)
    docs_dir = args.docs or app_src.parents[2] / "docs"
    artifact = build_artifact(project_slug, app_src, docs_dir, args.repo_root)
    write_draft(artifact, out)

    writable_pages = artifact["sources"]["permission_matrix"]["probed_writable_pages"]
    print(f"[P71] candidates: {len(artifact['candidates'])}")
    print(f"[P71] probed_writable pages: {writable_pages or '(none — all drafts blocked)'}")
    print(f"[P71] draft: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
