"""Project overview packager — Phase P5 (spec:
add-journey-e2e-cases-project-overview-verdict-taxonomy §Phase P5).

Aggregates EXISTING harness artifacts into a single
``notes/{project}/harness/project_overview.json`` so a new team member can
answer, from one page and without reading code:

  1. Which pages exist (and which are writable)   → page_inventory
  2. Who can write where                          → permission_matrix
  3. What is covered by cases                     → coverage_map
  4. The REAL composition of the pass rate        → verdict_breakdown
     (functional-only headline + wall_held / environment_blocked / vacuous
     / other buckets — wall confirmations and vacuous passes must never
     inflate the "pass rate")
  5. Writable page-pairs AND permission-blocked page-pairs (dual lists
     with reasons) → page_pairs — makes "journey coverage is low because
     the environment blocks writes" explicit instead of blaming templates.
  6. The case lifecycle across BOTH stages → case_pipeline:
     generation funnel (stage_funnel.json) + DB import summary
     (case_import_report.json); execution outcomes stay in
     verdict_breakdown so the funnel reads generated → imported → executed.
  7. Ontology usage → ontology_usage: freshness audit vs runtime census
     (ontology_freshness_report.json), ontology scale (entities / flows /
     census test points) and open gaps (ontology_gap_report.json).

Design rules:
  - Aggregate only, never fabricate: a missing artifact yields an empty
    block with ``found: false`` (verdict block: ``report_found: false``).
  - Every block records its source file paths (repo-relative) for
    traceability.
  - Data-driven per project: all paths derive from the ``--project`` slug.
  - The functional-pass mapping is REUSED from
    ``scripts/ops/task9_batch_validate.py`` (``is_functional_pass`` /
    ``FUNCTIONAL_PASS_VERDICTS``) via lazy import with a pinned fallback —
    identical convention to ``src/mcp_server/verdict_annotations/api.py``.

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/scripts/):
    python -m semantic_harness._95_project_overview.packager --project dealforce

Tests:
    python -m pytest semantic_harness/_95_project_overview/test_packager.py -q
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
_SCRIPTS_OPS_DIR = _REPO_ROOT / "scripts" / "ops"

for _p in (str(_SCRIPTS_DIR), str(_SCRIPTS_OPS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Single source of truth for the policy-heal block: the write-family
# scenario ids and the authoritative matrix-readonly states live in the
# harness itself (imported, never copied — drift-proof by construction).
from semantic_harness._50_scenarios.scenario_router import (  # noqa: E402
    WRITE_SCENARIO_SIDS,
)
from semantic_harness._00_config.permission_matrix.loader import (  # noqa: E402
    _MATRIX_READONLY_STATES,
)

# ── Artifact file names (all under notes/{project}/harness/ unless noted) ──
OVERVIEW_FILE_NAME = "project_overview.json"
ELEMENT_REGISTRY_FILE = "element_registry.json"
ROUTE_TO_MENU_FILE = "route_to_menu.json"
CENSUS_RELIABILITY_FILE = "census_reliability_report.json"
GENERATED_CASES_FILE = "generated_cases_v2.json"
SCENARIO_COVERAGE_FILE = "scenario_coverage_report.json"
LEDGER_FILE_NAME = "task9_final_ledger.json"
# Case lifecycle (Block 6).
STAGE_FUNNEL_FILE = "stage_funnel.json"
CASE_IMPORT_FILE = "case_import_report.json"
PIPELINE_RUN_FILE = "pipeline_run_report.json"
# Platform execution truth snapshot (Block 6) — produced by
# fetch_platform_execution.py from the .NET platform DB.
PLATFORM_EXECUTION_FILE = "platform_execution_summary.json"
# Ontology usage (Block 7).
ONTOLOGY_FRESHNESS_FILE = "ontology_freshness_report.json"
ONTOLOGY_GAP_FILE = "ontology_gap_report.json"
# Lives under scripts/, not notes/ — resolved relative to repo root.
PERMISSION_MATRIX_REL = (
    "scripts/semantic_harness/_00_config/permission_matrix/data/{slug}.json"
)

SCHEMA_VERSION = 2
SPEC_REF = (
    "add-journey-e2e-cases-project-overview-verdict-taxonomy Phase P5"
)

# ── Code coverage report (MCPPlaywright-CodeCoverage-Spec.md Phase P1) ──────
# Separate artifact (never merged into project_overview.json) served by the
# read-only MCP endpoint /api2/code-coverage and rendered in the frontend
# "Code Coverage" tab. P1 = Page + Element layers from EXISTING artifacts;
# the js block stays a reserved slot until P4 (CDP) lands.
COVERAGE_FILE_NAME = "code_coverage.json"
COVERAGE_HISTORY_FILE = "coverage_history.json"
COVERAGE_SCHEMA_VERSION = 1
COVERAGE_SPEC_REF = "MCPPlaywright-CodeCoverage-Spec.md Phase P1"
COVERAGE_HISTORY_CAP = 20          # trend = append-only list, last N runs
UNHIT_ELEMENTS_CAP = 20            # payload discipline: top-N per page
CASES_SAMPLE_CAP = 10              # payload discipline: per-page sample
UNMATCHED_RATIO_WARN = 0.30        # UI warning threshold (spec 1.1)

# ── Verdict taxonomy buckets (spec P1 verdict taxonomy + P5 breakdown) ─────
# functional_pass: the ops mapping (ONLY ok_pass in v1). Source of truth is
#   task9_batch_validate.is_functional_pass — lazy-imported below.
# environment_blocked: disposition says so (ops final call, e.g.
#   "environment_blocked_rbac") — takes priority over verdict-derived buckets.
# wall_held: verdicts that confirm the permission wall held (incl. the
#   denial-fallback wall verdict).
# vacuous: passes that exercise no write/verify path (no wall signal by
#   design, or a pass that coexists with a denial signature) — never
#   functional passes per the P1 taxonomy.
# other: alarms (WALL_BROKEN), artifact reviews, plain failures, not_run…
BUCKET_FUNCTIONAL = "functional_pass"
BUCKET_ENVIRONMENT = "environment_blocked"
BUCKET_WALL_HELD = "wall_held"
BUCKET_VACUOUS = "vacuous"
BUCKET_OTHER = "other"

BREAKDOWN_BUCKETS = (
    BUCKET_FUNCTIONAL,
    BUCKET_WALL_HELD,
    BUCKET_ENVIRONMENT,
    BUCKET_VACUOUS,
    BUCKET_OTHER,
)

# Pinned v1 mapping — used only when the ops module cannot be imported.
_FUNCTIONAL_PASS_FALLBACK = frozenset({"ok_pass"})
WALL_HELD_VERDICTS = frozenset({"wall_held", "wall_denied_ok"})
VACUOUS_VERDICTS = frozenset({
    "vacuous",                         # rejudge-only (anti-vacuous guard v2):
                                       # negative verify lacked a precondition
    "wall_neutral",                    # P19 error-state: no write assertion
    "suspicious_pass_with_denial",     # pass + 403 signature = verified nothing
    "wall_pass_with_denial_review",
})
ENV_BLOCKED_DISPOSITION_MARKERS = ("environment_blocked",)

# Matrix capability states (mirrors _00_config/permission_matrix schema;
# duplicated as plain strings so the packager stays import-light).
STATE_WRITABLE = "probed_writable"
STATE_READONLY_403 = "probed_readonly_403"
STATE_WRITE_NOOP = "probed_write_noop"
STATE_DRIFT = "drift_suspected"
STATE_UNKNOWN = "unknown"
STATE_NEEDS_ROLE_EVIDENCE = "needs_role_evidence"
BLOCKED_STATES = frozenset({STATE_READONLY_403, STATE_WRITE_NOOP, STATE_DRIFT})


def _is_functional_pass(verdict: Any) -> bool:
    """verdict → genuine functional pass?

    Source of truth: ``scripts/ops/task9_batch_validate.is_functional_pass``
    (lazy import; sys.path bootstrapped above, same convention as the ops
    scripts themselves). Falls back to the pinned v1 mapping (ONLY
    ``ok_pass``) if the import fails so the packager still answers.
    """
    try:
        from task9_batch_validate import is_functional_pass as _fn

        return bool(_fn(verdict))
    except Exception:  # noqa: BLE001 — keep packaging with the pinned mapping
        return verdict in _FUNCTIONAL_PASS_FALLBACK


# ── Small IO helpers ────────────────────────────────────────────────────────


def _repo_rel(path: Path) -> str:
    """Repo-relative posix path string for traceability output."""
    try:
        return path.resolve().relative_to(_REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _load_json(path: Path, errors: List[str]) -> Optional[Any]:
    """Read a JSON artifact; None (with one error note) when missing/broken."""
    if not path.exists():
        errors.append(f"not found: {_repo_rel(path)}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"unreadable ({_repo_rel(path)}): {exc}")
        return None


def _source_entry(rel: str, found: bool) -> Dict[str, Any]:
    return {"path": rel, "found": found}


# ── Block 1: page inventory with writability ───────────────────────────────


def _build_page_inventory(
    repo_root: Path,
    slug: str,
    matrix: Optional[dict],
    sources: List[Dict[str, Any]],
    errors: List[str],
) -> Dict[str, Any]:
    """Union of element-registry pages + permission-matrix pages, each with
    its write capability, menu label, element count and census reliability."""
    harness = repo_root / "notes" / slug / "harness"

    registry_raw = _load_json(harness / ELEMENT_REGISTRY_FILE, errors)
    registry_found = isinstance(registry_raw, list)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{ELEMENT_REGISTRY_FILE}", registry_found))

    element_counts: Dict[str, int] = {}
    if registry_found:
        for el in registry_raw:
            if not isinstance(el, dict):
                continue
            page = str(el.get("page") or "").strip()
            if page:
                element_counts[page] = element_counts.get(page, 0) + 1

    menu_labels: Dict[str, str] = {}
    route_raw = _load_json(harness / ROUTE_TO_MENU_FILE, errors)
    route_found = isinstance(route_raw, dict) and isinstance(
        route_raw.get("entries"), list)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{ROUTE_TO_MENU_FILE}", route_found))
    if route_found:
        for entry in route_raw["entries"]:  # type: ignore[index]
            if not isinstance(entry, dict):
                continue
            page = str(entry.get("page_name") or "").strip()
            label = str(entry.get("menu_label") or "").strip()
            if page and label:
                menu_labels[page] = label

    census: Dict[str, dict] = {}
    census_raw = _load_json(harness / CENSUS_RELIABILITY_FILE, errors)
    census_found = isinstance(census_raw, dict) and isinstance(
        census_raw.get("pages"), dict)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{CENSUS_RELIABILITY_FILE}", census_found))
    if census_found:
        census = census_raw["pages"]  # type: ignore[assignment]

    matrix_cells: Dict[str, dict] = {}
    if isinstance(matrix, dict):
        for cell in matrix.get("pages") or []:
            if isinstance(cell, dict) and str(cell.get("page") or "").strip():
                matrix_cells[str(cell["page"]).strip()] = cell

    ordered_pages: List[str] = []
    for page in matrix_cells:
        if page not in ordered_pages:
            ordered_pages.append(page)
    for page in element_counts:
        if page not in ordered_pages:
            ordered_pages.append(page)

    pages_out: List[Dict[str, Any]] = []
    for page in ordered_pages:
        cell = matrix_cells.get(page)
        capability = (
            str(cell.get("capability") or STATE_UNKNOWN) if cell else STATE_UNKNOWN
        )
        evidence = cell.get("evidence") if isinstance(cell, dict) else None
        census_entry = census.get(page)
        pages_out.append({
            "page": page,
            "menu_label": menu_labels.get(page),
            "element_count": element_counts.get(page, 0),
            "write_capability": capability,
            "writable": capability == STATE_WRITABLE,
            "evidence_artifact": (
                evidence.get("artifact") if isinstance(evidence, dict) else None
            ),
            "census": (
                {
                    "probed": census_entry.get("probed"),
                    "visible_ratio": census_entry.get("visible_ratio"),
                    "unreliable": census_entry.get("unreliable"),
                    "guarded": census_entry.get("guarded"),
                }
                if isinstance(census_entry, dict) else None
            ),
        })

    return {
        "found": bool(registry_found or matrix is not None),
        "total_pages": len(pages_out),
        "writable_page_count": sum(1 for p in pages_out if p["writable"]),
        "pages": pages_out,
    }


# ── Block 2: role × page permission matrix ─────────────────────────────────


def _build_permission_matrix_block(
    matrix: Optional[dict],
    matrix_rel: str,
    matrix_found: bool,
) -> Dict[str, Any]:
    """Echo the raw permission matrix (the config file is the single source
    of truth — re-typing its fields here would create a second drift site)."""
    if not matrix_found or not isinstance(matrix, dict):
        return {
            "found": False,
            "source_path": matrix_rel,
            "accounts": {},
            "pages": [],
            "role_capabilities": [],
            "needs_role_evidence": [],
        }
    return {
        "found": True,
        "source_path": matrix_rel,
        "version": matrix.get("version"),
        "generated_at": matrix.get("generated_at"),
        "accounts": matrix.get("accounts") or {},
        "pages": matrix.get("pages") or [],
        "role_capabilities": matrix.get("role_capabilities") or [],
        "needs_role_evidence": matrix.get("needs_role_evidence") or [],
        "notes": matrix.get("notes"),
    }


# ── Block 3: scenario coverage map ─────────────────────────────────────────


def _match_page_by_menu_label(
    case_name: str, label_to_page: Dict[str, str]
) -> Optional[str]:
    """Longest menu-label prefix match of a case name → page name.

    Case names embed the nav label they start on, e.g.
    "🗂️ Deals - Search/Filter (P4) - …" → PipelinePage. Longest label wins
    so "⚙️Configuration" style labels are not shadowed by shorter ones.
    """
    name = " ".join(str(case_name or "").split())
    for label in sorted(label_to_page, key=len, reverse=True):
        if name.startswith(label):
            return label_to_page[label]
    return None


def _build_coverage_map(
    repo_root: Path,
    slug: str,
    inventory: Dict[str, Any],
    matrix: Optional[dict],
    sources: List[Dict[str, Any]],
    errors: List[str],
) -> Dict[str, Any]:
    """Per-page case coverage derived from the latest generated-cases
    artifact + the route→menu label map; pages with zero cases are listed
    as uncovered with the permission reason when a write wall explains it."""
    harness = repo_root / "notes" / slug / "harness"

    route_raw = _load_json(harness / ROUTE_TO_MENU_FILE, errors)
    route_found = isinstance(route_raw, dict) and isinstance(
        route_raw.get("entries"), list)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{ROUTE_TO_MENU_FILE}", route_found))
    label_to_page: Dict[str, str] = {}
    if route_found:
        for entry in route_raw["entries"]:  # type: ignore[index]
            if isinstance(entry, dict) and entry.get("page_name") \
                    and entry.get("menu_label"):
                label_to_page[str(entry["menu_label"])] = str(entry["page_name"])

    cases_raw = _load_json(harness / GENERATED_CASES_FILE, errors)
    cases_found = isinstance(cases_raw, dict) and isinstance(
        cases_raw.get("cases"), list)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{GENERATED_CASES_FILE}", cases_found))

    page_stats: Dict[str, Dict[str, Any]] = {}
    all_pages = [p["page"] for p in inventory.get("pages", [])]
    for page in all_pages:
        page_stats[page] = {"page": page, "case_count": 0, "scenario_ids": []}

    unmapped = 0
    total_cases = 0
    if cases_found:
        for case in cases_raw["cases"]:  # type: ignore[index]
            if not isinstance(case, dict):
                continue
            total_cases += 1
            page = _match_page_by_menu_label(
                case.get("case_name") or "", label_to_page)
            if page is None:
                unmapped += 1
                continue
            stats = page_stats.setdefault(
                page, {"page": page, "case_count": 0, "scenario_ids": []})
            stats["case_count"] += 1
            sid = str(case.get("scenario_id") or "").strip()
            if sid and sid not in stats["scenario_ids"]:
                stats["scenario_ids"].append(sid)

    covered = [
        {**stats, "scenario_ids": sorted(stats["scenario_ids"])}
        for stats in page_stats.values()
        if stats["case_count"] > 0
    ]
    covered.sort(key=lambda s: (-s["case_count"], s["page"]))

    blocked_pages = _blocked_page_reasons(matrix)
    uncovered = []
    for page in all_pages:
        if page_stats.get(page, {}).get("case_count", 0) > 0:
            continue
        reason = blocked_pages.get(page)
        uncovered.append({
            "page": page,
            "permission_blocked": bool(reason),
            "reason": reason,
        })
    uncovered.sort(key=lambda u: (not u["permission_blocked"], u["page"]))

    scenario_raw = _load_json(harness / SCENARIO_COVERAGE_FILE, errors)
    scenario_found = isinstance(scenario_raw, dict)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{SCENARIO_COVERAGE_FILE}", scenario_found))

    return {
        "found": cases_found,
        "source_cases": f"notes/{slug}/harness/{GENERATED_CASES_FILE}",
        "total_cases": total_cases,
        "unmapped_case_count": unmapped,
        "covered_pages": covered,
        "uncovered_pages": uncovered,
        "missing_scenarios": (
            scenario_raw.get("missing_scenarios")
            if scenario_found and isinstance(
                scenario_raw.get("missing_scenarios"), list)
            else []
        ),
    }


def _blocked_page_reasons(matrix: Optional[dict]) -> Dict[str, str]:
    """page → human-readable permission reason, from the matrix only."""
    reasons: Dict[str, str] = {}
    if not isinstance(matrix, dict):
        return reasons
    for cell in matrix.get("pages") or []:
        if not isinstance(cell, dict):
            continue
        page = str(cell.get("page") or "").strip()
        state = str(cell.get("capability") or "").strip()
        if not page or state not in BLOCKED_STATES:
            continue
        evidence = cell.get("evidence") if isinstance(cell, dict) else None
        note = evidence.get("notes") if isinstance(evidence, dict) else None
        reasons[page] = (
            f"{state}: {str(note).strip()}" if note else state
        )
    for entry in matrix.get("needs_role_evidence") or []:
        if not isinstance(entry, dict):
            continue
        page = str(entry.get("page") or "").strip()
        if not page:
            continue
        reason = str(entry.get("reason") or "").strip()
        action = str(entry.get("action") or "").strip()
        text = f"{STATE_NEEDS_ROLE_EVIDENCE}"
        if action:
            text += f" ({action})"
        if reason:
            text += f": {reason}"
        existing = reasons.get(page)
        reasons[page] = f"{existing} | {text}" if existing else text
    return reasons


# ── Block 4: verdict pass-rate breakdown ───────────────────────────────────


def _classify_verdict(verdict: Any, disposition: Any) -> str:
    """One settled case → one of the five P5 breakdown buckets.

    Priority: functional pass (ops mapping) → environment_blocked
    (disposition is the ops final call) → wall_held → vacuous → other.
    """
    if _is_functional_pass(verdict):
        return BUCKET_FUNCTIONAL
    disp = str(disposition or "").lower()
    if any(marker in disp for marker in ENV_BLOCKED_DISPOSITION_MARKERS):
        return BUCKET_ENVIRONMENT
    if verdict in WALL_HELD_VERDICTS:
        return BUCKET_WALL_HELD
    if verdict in VACUOUS_VERDICTS:
        return BUCKET_VACUOUS
    return BUCKET_OTHER


def _build_verdict_breakdown(
    repo_root: Path,
    slug: str,
    sources: List[Dict[str, Any]],
    errors: List[str],
) -> Dict[str, Any]:
    """Functional-only headline rate + the five-bucket decomposition of the
    task9 final ledger. Missing report → report_found:false, zero counts."""
    ledger_rel = f"notes/{slug}/harness/{LEDGER_FILE_NAME}"
    ledger_raw = _load_json(repo_root / "notes" / slug / "harness" / LEDGER_FILE_NAME,
                            errors)
    ledger_found = isinstance(ledger_raw, dict)
    sources.append(_source_entry(ledger_rel, ledger_found))

    empty_breakdown = {bucket: 0 for bucket in BREAKDOWN_BUCKETS}
    if not ledger_found:
        return {
            "report_found": False,
            "report_path": ledger_rel,
            "report_generated_at": None,
            "total": 0,
            "breakdown": empty_breakdown,
            "verdict_counts": {},
            "headline_functional_pass_rate": None,
        }

    cases = ledger_raw.get("cases") or []  # type: ignore[union-attr]
    breakdown = {bucket: 0 for bucket in BREAKDOWN_BUCKETS}
    verdict_counts: Dict[str, int] = {}
    for case in cases:
        if not isinstance(case, dict):
            continue
        verdict = case.get("verdict")
        key = str(verdict) if verdict is not None else "unknown"
        verdict_counts[key] = verdict_counts.get(key, 0) + 1
        breakdown[_classify_verdict(verdict, case.get("disposition"))] += 1

    total = sum(breakdown.values())
    headline = None
    if total > 0:
        headline = round(breakdown[BUCKET_FUNCTIONAL] / total, 4)

    return {
        "report_found": True,
        "report_path": ledger_rel,
        "report_generated_at": ledger_raw.get("generated_at"),  # type: ignore[union-attr]
        "total": total,
        "breakdown": breakdown,
        "verdict_counts": dict(sorted(verdict_counts.items())),
        "headline_functional_pass_rate": headline,
    }


# ── Block 5: writable / permission-blocked page-pairs ──────────────────────


def _build_page_pairs(matrix: Optional[dict], matrix_found: bool) -> Dict[str, Any]:
    """Dual lists derived from the permission matrix (its actual field names:
    ``pages[].capability``, ``role_capabilities[].capability`` and
    ``needs_role_evidence`` entries) so "journey coverage is low" is
    attributable to the environment, not to missing templates."""
    if not matrix_found or not isinstance(matrix, dict):
        return {"found": False, "writable": [], "permission_blocked": []}

    writable: List[Dict[str, Any]] = []
    blocked: List[Dict[str, Any]] = []

    for cell in matrix.get("pages") or []:
        if not isinstance(cell, dict):
            continue
        page = str(cell.get("page") or "").strip()
        state = str(cell.get("capability") or "").strip()
        if not page:
            continue
        evidence = cell.get("evidence") if isinstance(cell, dict) else None
        artifact = evidence.get("artifact") if isinstance(evidence, dict) else None
        if state == STATE_WRITABLE:
            writable.append({
                "page": page,
                "role": None,
                "capability": state,
                "evidence_artifact": artifact,
                "reason": f"page cell {state} (test account)",
            })
        elif state in BLOCKED_STATES:
            note = evidence.get("notes") if isinstance(evidence, dict) else None
            blocked.append({
                "page": page,
                "role": None,
                "action": None,
                "state": state,
                "reason": str(note).strip() if note else state,
            })

    for cell in matrix.get("role_capabilities") or []:
        if not isinstance(cell, dict):
            continue
        page = str(cell.get("page") or "").strip()
        role = str(cell.get("role") or "").strip()
        state = str(cell.get("capability") or "").strip()
        if not page or not role:
            continue
        evidence = cell.get("evidence") if isinstance(cell, dict) else None
        artifact = evidence.get("artifact") if isinstance(evidence, dict) else None
        if state == STATE_WRITABLE:
            writable.append({
                "page": page,
                "role": role,
                "capability": state,
                "evidence_artifact": artifact,
                "reason": (
                    f"role cell {state} (pending_confirmation="
                    f"{bool(cell.get('pending_confirmation'))})"
                ),
            })
        elif state in BLOCKED_STATES:
            note = evidence.get("notes") if isinstance(evidence, dict) else None
            blocked.append({
                "page": page,
                "role": role,
                "action": None,
                "state": state,
                "reason": str(note).strip() if note else state,
            })

    for entry in matrix.get("needs_role_evidence") or []:
        if not isinstance(entry, dict):
            continue
        page = str(entry.get("page") or "").strip()
        if not page:
            continue
        blocked.append({
            "page": page,
            "role": None,
            "action": entry.get("action"),
            "state": STATE_NEEDS_ROLE_EVIDENCE,
            "reason": str(entry.get("reason") or "").strip(),
        })

    writable.sort(key=lambda w: (w["page"], w["role"] or ""))
    blocked.sort(key=lambda b: (b["page"], b["role"] or "", b["state"]))
    return {"found": True, "writable": writable, "permission_blocked": blocked}


# ── Block 6: case lifecycle (generation funnel + DB import) ────────────────


def _build_case_pipeline(
    repo_root: Path,
    slug: str,
    sources: List[Dict[str, Any]],
    errors: List[str],
) -> Dict[str, Any]:
    """Generation funnel (stage_funnel.json) + DB import summary
    (case_import_report.json) + platform execution truth
    (platform_execution_summary.json, from fetch_platform_execution.py).
    The harness-side task9 ledger execution decomposition stays in
    ``verdict_breakdown`` so the UI funnel reads
    generated → imported → executed (platform) → passed (platform).
    """
    harness = repo_root / "notes" / slug / "harness"

    funnel_rel = f"notes/{slug}/harness/{STAGE_FUNNEL_FILE}"
    funnel_raw = _load_json(harness / STAGE_FUNNEL_FILE, errors)
    funnel_found = isinstance(funnel_raw, dict)
    sources.append(_source_entry(funnel_rel, funnel_found))

    generation: Dict[str, Any] = {
        "found": funnel_found,
        "source_path": funnel_rel if funnel_found else None,
        "total_input": None,
        "total_output": None,
        "total_dropped": None,
        "latest_run_at": None,
        "stages": [],
    }
    if funnel_found:
        stages_out: List[Dict[str, Any]] = []
        for stage in funnel_raw.get("stages") or []:  # type: ignore[union-attr]
            if not isinstance(stage, dict):
                continue
            reason_counts: Dict[str, int] = {}
            for drop in stage.get("dropped") or []:
                if not isinstance(drop, dict):
                    continue
                reason = str(drop.get("reason") or "").strip() or "unknown"
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
            top_reasons = [
                {"reason": reason, "count": count}
                for reason, count in sorted(
                    reason_counts.items(), key=lambda kv: (-kv[1], kv[0])
                )[:3]
            ]
            stages_out.append({
                "name": str(stage.get("name") or "").strip(),
                "input_count": stage.get("input_count"),
                "output_count": stage.get("output_count"),
                "dropped_count": len(stage.get("dropped") or []),
                "top_drop_reasons": top_reasons,
            })
        generation.update({
            "total_input": funnel_raw.get("total_input"),      # type: ignore[union-attr]
            "total_output": funnel_raw.get("total_output"),    # type: ignore[union-attr]
            "total_dropped": funnel_raw.get("total_dropped"),  # type: ignore[union-attr]
            "stages": stages_out,
        })

    # Latest full-pipeline run timestamp (context only — never required).
    run_raw = _load_json(harness / PIPELINE_RUN_FILE, errors)
    run_found = isinstance(run_raw, dict)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{PIPELINE_RUN_FILE}", run_found))
    if run_found and run_raw.get("run_timestamp"):  # type: ignore[union-attr]
        generation["latest_run_at"] = run_raw.get("run_timestamp")  # type: ignore[union-attr]

    import_rel = f"notes/{slug}/harness/{CASE_IMPORT_FILE}"
    import_raw = _load_json(harness / CASE_IMPORT_FILE, errors)
    import_found = isinstance(import_raw, dict)
    sources.append(_source_entry(import_rel, import_found))
    import_summary = (
        import_raw.get("summary") if import_found else None  # type: ignore[union-attr]
    )
    summary_dict = import_summary if isinstance(import_summary, dict) else {}
    import_block: Dict[str, Any] = {
        "found": import_found,
        "source_path": import_rel if import_found else None,
        "mode": import_raw.get("mode") if import_found else None,  # type: ignore[union-attr]
        "total": summary_dict.get("total"),
        "inserted": summary_dict.get("inserted"),
        "updated": summary_dict.get("updated"),
        "skipped": summary_dict.get("skipped"),
        "error_count": len(summary_dict.get("errors") or []),
    }

    # Platform execution truth (fetch_platform_execution.py snapshot) — the
    # REAL suite-page outcomes for the execution stage; preferred over the
    # harness-side task9 ledger when present.
    platform_rel = f"notes/{slug}/harness/{PLATFORM_EXECUTION_FILE}"
    platform_raw = _load_json(harness / PLATFORM_EXECUTION_FILE, errors)
    platform_found = isinstance(platform_raw, dict)
    sources.append(_source_entry(platform_rel, platform_found))
    platform_counts = (
        platform_raw.get("result_counts") if platform_found else None  # type: ignore[union-attr]
    )
    platform_counts_dict = platform_counts if isinstance(platform_counts, dict) else {}
    platform_block: Dict[str, Any] = {
        "found": platform_found,
        "source_path": platform_rel if platform_found else None,
        "suite_id": platform_raw.get("suite_id") if platform_found else None,  # type: ignore[union-attr]
        "environment_id": (
            platform_raw.get("environment_id") if platform_found else None  # type: ignore[union-attr]
        ),
        "suite_cases_total": (
            platform_raw.get("suite_cases_total") if platform_found else None  # type: ignore[union-attr]
        ),
        "executed": platform_raw.get("executed") if platform_found else None,  # type: ignore[union-attr]
        "pass_rate": platform_raw.get("pass_rate") if platform_found else None,  # type: ignore[union-attr]
        "result_counts": {
            "success": platform_counts_dict.get("success", 0),
            "failure": platform_counts_dict.get("failure", 0),
            "cancelled": platform_counts_dict.get("cancelled", 0),
            "blocked": platform_counts_dict.get("blocked", 0),
            "not_run": platform_counts_dict.get("not_run", 0),
        },
        "failures": platform_raw.get("failures") if platform_found else [],  # type: ignore[union-attr]
        "run_window": platform_raw.get("run_window") if platform_found else None,  # type: ignore[union-attr]
        "snapshot_at": (
            platform_raw.get("generated_at") if platform_found else None  # type: ignore[union-attr]
        ),
    }

    return {
        "found": funnel_found or import_found or platform_found,
        "generation": generation,
        "import": import_block,
        "platform_execution": platform_block,
    }


# ── Block 7: ontology usage (freshness + scale + gaps) ─────────────────────


def _build_ontology_usage(
    repo_root: Path,
    slug: str,
    sources: List[Dict[str, Any]],
    errors: List[str],
) -> Dict[str, Any]:
    """Ontology usage summary — how big the ontology is, how fresh it is
    vs the runtime census, and which gaps are still open:
      - freshness ← ontology_freshness_report.json (drift audit verdict)
      - scale + gaps ← ontology_gap_report.json
    """
    harness = repo_root / "notes" / slug / "harness"

    fresh_rel = f"notes/{slug}/harness/{ONTOLOGY_FRESHNESS_FILE}"
    fresh_raw = _load_json(harness / ONTOLOGY_FRESHNESS_FILE, errors)
    fresh_found = isinstance(fresh_raw, dict)
    sources.append(_source_entry(fresh_rel, fresh_found))
    freshness: Dict[str, Any] = {
        "found": fresh_found,
        "source_path": fresh_rel if fresh_found else None,
        "verdict": None,
        "drift_rate": None,
        "threshold": None,
        "total_registry_elements": None,
        "confirmed_count": None,
        "missing_count": None,
        "new_unregistered_count": None,
        "expected_hidden_count": None,
        "census_probe_time": None,
        "checked_at": None,
    }
    if fresh_found:
        freshness.update({
            "verdict": fresh_raw.get("verdict"),                    # type: ignore[union-attr]
            "drift_rate": fresh_raw.get("drift_rate"),              # type: ignore[union-attr]
            "threshold": fresh_raw.get("threshold"),                # type: ignore[union-attr]
            "total_registry_elements": fresh_raw.get("total_registry_elements"),  # type: ignore[union-attr]
            "confirmed_count": fresh_raw.get("confirmed_count"),    # type: ignore[union-attr]
            "missing_count": fresh_raw.get("missing_count"),        # type: ignore[union-attr]
            "new_unregistered_count": fresh_raw.get("new_unregistered_count"),    # type: ignore[union-attr]
            "expected_hidden_count": fresh_raw.get("expected_hidden_count"),      # type: ignore[union-attr]
            "census_probe_time": fresh_raw.get("census_probe_time"),  # type: ignore[union-attr]
            "checked_at": fresh_raw.get("generated_at"),            # type: ignore[union-attr]
        })

    gap_rel = f"notes/{slug}/harness/{ONTOLOGY_GAP_FILE}"
    gap_raw = _load_json(harness / ONTOLOGY_GAP_FILE, errors)
    gap_found = isinstance(gap_raw, dict)
    sources.append(_source_entry(gap_rel, gap_found))
    gap_summary = gap_raw.get("summary") if gap_found else None  # type: ignore[union-attr]
    gap_summary_dict = gap_summary if isinstance(gap_summary, dict) else {}
    scale: Dict[str, Any] = {
        "found": gap_found,
        "source_path": gap_rel if gap_found else None,
        "entity_count": gap_summary_dict.get("ontology_entity_count"),
        "core_flow_count": gap_summary_dict.get("ontology_core_flow_count"),
        "cross_object_flow_count": gap_summary_dict.get(
            "ontology_cross_object_flow_count"),
        "census_test_points": gap_summary_dict.get("census_total_test_points"),
        "census_pages_count": gap_summary_dict.get("census_pages_count"),
    }
    gaps: List[Dict[str, Any]] = []
    if gap_found and isinstance(gap_raw.get("gaps"), list):  # type: ignore[union-attr]
        for gap in gap_raw["gaps"]:  # type: ignore[index]
            if not isinstance(gap, dict):
                continue
            gaps.append({
                "type": str(gap.get("type") or "").strip(),
                "detail": str(gap.get("detail") or "").strip(),
            })

    return {
        "found": fresh_found or gap_found,
        "freshness": freshness,
        "scale": scale,
        "gap_count": len(gaps),
        "gaps": gaps,
    }


# ── Code coverage report (spec Phase P1) ───────────────────────────────────


def _norm_label(value: Any) -> str:
    """Registry/target label → match key: strip emoji/symbols, casefold,
    collapse whitespace, strip the trailing required-marker ``*``
    ("Opportunity Name *" and "opportunity name" must join, and the
    registry's "🔍 Search" must join a case target's "Search")."""
    return _strip_emoji(value).rstrip("*").strip()


# intent_hint.target.type → registry element_type candidates. Only targets
# whose type maps to a registry element_type are eligible for the element
# ratio; everything else is navigation/feedback noise (counted, never
# silently dropped into "unmatched").
_TARGET_TYPE_TO_ELEMENT_TYPES: Dict[str, Tuple[str, ...]] = {
    "input": ("form_field", "search_input"),
    "form_field": ("form_field", "search_input"),
    "button": ("button",),
    "table": ("table_column",),
    "table_cell": ("table_column",),
    # Tabs and links are real interactive elements — the registry stores
    # them as buttons (e.g. the "Summary"/"Deal List" tabs), so a click-tab
    # step must count as touching that element.
    "tab": ("button",),
    "link": ("button",),
}
# Navigation/feedback-only targets that can never be registry elements.
# (tab/link were removed: they ARE interactive and map to button above.)
_NON_REGISTRY_TARGET_TYPES = frozenset({
    "menu", "toast", "text", "row", "section", "page",
})


def _append_coverage_history(
    harness: Path, point: Dict[str, Any], errors: List[str]
) -> List[Dict[str, Any]]:
    """Append the current run to coverage_history.json (cap last N) and
    return the full history for the trend block. Failures are recorded in
    ``errors`` and never break the report."""
    path = harness / COVERAGE_HISTORY_FILE
    try:
        history: List[Any] = []
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                history = loaded
        history.append(point)
        history = history[-COVERAGE_HISTORY_CAP:]
        path.write_text(
            json.dumps(history, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return [h for h in history if isinstance(h, dict)]
    except Exception as e:  # noqa: BLE001 — history is best-effort
        errors.append(f"coverage history update failed ({path}): {e}")
        return [point]


def _merge_ranges(ranges: List[Tuple[int, int]]) -> List[List[int]]:
    """Merge (start, end) offsets into a sorted, non-overlapping union."""
    rs = sorted((max(0, int(a)), max(0, int(b))) for a, b in ranges if b > a)
    out: List[List[int]] = []
    for a, b in rs:
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _strip_emoji(text: Any) -> str:
    """Normalize a menu label for matching: drop emoji/symbols, collapse
    whitespace, casefold ("📊 Intelligence Hub" == "intelligence hub")."""
    return " ".join(re.sub(r"[^\w\s&/-]", " ", str(text or "")).split()).casefold()


def _load_js_view_page_map(harness: Path, errors: List[str]) -> Dict[str, str]:
    """Build URL view-id → registry page_name from runtime evidence.

    view_map.json (written by a one-time nav sweep of the DEPLOYED app)
    maps nav label → view id; route_to_menu.json maps page_name →
    menu_label. Join on the emoji-stripped, casefolded label. Missing
    artifacts simply yield an empty map (per-page JS stays null).
    """
    view_to_page: Dict[str, str] = {}
    try:
        vm_path = harness / "js_coverage" / "view_map.json"
        view_map = {}
        if vm_path.exists():
            data = json.loads(vm_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                view_map = data.get("map") or {}
        route_path = harness / "route_to_menu.json"
        entries = []
        if route_path.exists():
            data = json.loads(route_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                entries = data.get("entries") or []
        label_to_page = {
            _strip_emoji(e.get("menu_label")): str(e.get("page_name") or "")
            for e in entries if isinstance(e, dict)
        }
        for label, view in view_map.items():
            page = label_to_page.get(_strip_emoji(label))
            if page and view:
                view_to_page[str(view)] = page
    except Exception as e:  # noqa: BLE001 — mapping is best-effort
        errors.append(f"js view_map load failed ({harness / 'js_coverage'}): {e}")
    return view_to_page


def _aggregate_js_coverage(harness: Path, errors: List[str]) -> Dict[str, Any]:
    """Aggregate per-run CDP JS coverage files (js_coverage/{run_guid}.json)
    into a single executed-bytes ratio plus per-script and per-page views.

    Each run file holds per-script count>0 block ranges (already merged by
    the collector) and the SPA views the run visited. Ranges are unioned
    across runs per script URL; the ratio is
    sum(union length) / sum(total_bytes). Per-page ratios are a LOWER BOUND:
    union of ranges from runs whose views map to that page (a shared SPA
    bundle means pages are not exclusive). No run files -> found=False so
    the report keeps an honest empty state.
    """
    empty = {
        "found": False,
        "executed_ratio": None,
        "script_count": 0,
        "runs": 0,
        "scripts": [],
        "js_by_page": {},
        "views_unmapped": [],
        "note": "no js_coverage run files (flag off or no runs yet)",
    }
    js_dir = harness / "js_coverage"
    try:
        files = sorted(p for p in js_dir.glob("*.json") if p.name != "view_map.json") \
            if js_dir.is_dir() else []
    except OSError as e:
        errors.append(f"js_coverage dir unreadable ({js_dir}): {e}")
        return empty
    if not files:
        return empty
    view_to_page = _load_js_view_page_map(harness, errors)
    runs_data: List[Dict[str, Any]] = []
    runs = 0
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — one bad file must not kill the report
            errors.append(f"js_coverage run file skipped ({path}): {e}")
            continue
        if not isinstance(data, dict):
            continue
        runs += 1
        runs_data.append({
            "views": [str(v) for v in (data.get("views") or [])],
            "scripts": data.get("scripts") or [],
        })
    # Overall union per script URL across ALL runs (+ per-script stats).
    per_url: Dict[str, Dict[str, Any]] = {}
    for run in runs_data:
        for entry in run["scripts"]:
            url = str(entry.get("url") or "")
            total = entry.get("total_bytes") or 0
            ranges = entry.get("ranges") or []
            if not url or not total or not ranges:
                continue
            slot = per_url.setdefault(url, {"total": 0, "ranges": []})
            slot["total"] = max(slot["total"], int(total))
            slot["ranges"].extend((int(a), int(b)) for a, b in ranges if b > a)
    if not per_url:
        return {**empty, "runs": runs}
    total_bytes = 0
    executed_bytes = 0
    scripts_out: List[Dict[str, Any]] = []
    for url, slot in per_url.items():
        union = _merge_ranges(slot["ranges"])
        run_total = slot["total"]
        run_exec = sum(b - a for a, b in union)
        total_bytes += run_total
        executed_bytes += run_exec
        scripts_out.append({
            "url": url,
            "executed_bytes": run_exec,
            "total_bytes": run_total,
            "ratio": round(run_exec / run_total, 4) if run_total else None,
        })
    scripts_out.sort(key=lambda s: -(s["total_bytes"] or 0))
    # Per-page attribution: union of ranges from runs that visited a view
    # mapped to the page (lower bound — shared bundle, non-exclusive).
    page_views: Dict[str, set] = {}
    views_unmapped: List[str] = []
    for run in runs_data:
        for view in run["views"]:
            page = view_to_page.get(view)
            if page:
                page_views.setdefault(page, set()).add(view)
            elif view not in views_unmapped:
                views_unmapped.append(view)
    js_by_page: Dict[str, float] = {}
    for page, views in page_views.items():
        page_url: Dict[str, Dict[str, Any]] = {}
        for run in runs_data:
            if not (set(run["views"]) & views):
                continue
            for entry in run["scripts"]:
                url = str(entry.get("url") or "")
                total = entry.get("total_bytes") or 0
                ranges = entry.get("ranges") or []
                if not url or not total or not ranges:
                    continue
                slot = page_url.setdefault(url, {"total": 0, "ranges": []})
                slot["total"] = max(slot["total"], int(total))
                slot["ranges"].extend((int(a), int(b)) for a, b in ranges if b > a)
        p_total = sum(s["total"] for s in page_url.values())
        p_exec = sum(
            b - a for s in page_url.values() for a, b in _merge_ranges(s["ranges"]))
        if p_total:
            js_by_page[page] = round(p_exec / p_total, 4)
    return {
        "found": True,
        "executed_ratio": round(executed_bytes / total_bytes, 4)
        if total_bytes else None,
        "script_count": len(scripts_out),
        "runs": runs,
        "scripts": scripts_out[:10],
        "js_by_page": js_by_page,
        "views_unmapped": views_unmapped,
        "note": "union of count>0 block ranges across runs; per-page is a "
                "lower bound (runs visiting the page, shared bundle)",
    }


def _build_code_coverage(
    repo_root: Path,
    slug: str,
    inventory: Dict[str, Any],
    sources: List[Dict[str, Any]],
    errors: List[str],
) -> Dict[str, Any]:
    """Three-layer coverage snapshot (P1 = Page + Element; js reserved).

    Join (deterministic, no LLM): generated-case steps carry
    ``intent_hint.target.{type,label}``; the element registry is keyed by
    ``(page, label, element_type)``. A case maps to a page via its own
    ``page_name`` (same component-name space as the registry). Unreliable
    census pages are excluded from the element denominator.
    """
    harness = repo_root / "notes" / slug / "harness"

    registry_raw = _load_json(harness / ELEMENT_REGISTRY_FILE, errors)
    registry = registry_raw if isinstance(registry_raw, list) else []
    registry_found = bool(registry)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{ELEMENT_REGISTRY_FILE}", registry_found))

    cases_raw = _load_json(harness / GENERATED_CASES_FILE, errors)
    cases = cases_raw.get("cases") if isinstance(cases_raw, dict) else None
    cases_found = isinstance(cases, list)
    sources.append(_source_entry(
        f"notes/{slug}/harness/{GENERATED_CASES_FILE}", cases_found))

    census_raw = _load_json(harness / CENSUS_RELIABILITY_FILE, errors)
    census_pages: Dict[str, dict] = {}
    if isinstance(census_raw, dict) and isinstance(
            census_raw.get("pages"), dict):
        census_pages = census_raw["pages"]  # type: ignore[assignment]

    # Registry index: page → normalized label → [(element_id, element_type)]
    reg_by_page: Dict[str, Dict[str, List[Tuple[str, str]]]] = {}
    element_total_by_page: Dict[str, int] = {}
    for entry in registry:
        if not isinstance(entry, dict):
            continue
        page = str(entry.get("page") or "").strip()
        label = _norm_label(entry.get("label"))
        eid = str(entry.get("element_id") or "").strip()
        etype = str(entry.get("element_type") or "").strip()
        if not page or not label or not eid:
            continue
        reg_by_page.setdefault(page, {}).setdefault(label, []).append(
            (eid, etype))
        element_total_by_page[page] = element_total_by_page.get(page, 0) + 1

    page_case_counts: Dict[str, int] = {}
    page_case_samples: Dict[str, List[str]] = {}
    page_hit_labels: Dict[str, set] = {}
    hit_ids: set = set()
    match_type_label = 0
    match_label_only = 0
    unmatched = 0
    non_registry_targets = 0
    no_label_targets = 0
    unmapped_cases = 0

    for case in cases if cases_found else []:
        if not isinstance(case, dict):
            continue
        page = str(case.get("page_name") or "").strip()
        if not page:
            unmapped_cases += 1
            continue
        page_case_counts[page] = page_case_counts.get(page, 0) + 1
        name = str(case.get("case_name") or "").strip()
        sample = page_case_samples.setdefault(page, [])
        if name and len(sample) < CASES_SAMPLE_CAP:
            sample.append(name)
        page_labels = reg_by_page.get(page, {})
        for step in case.get("steps") or []:
            if not isinstance(step, dict):
                continue
            hint = step.get("intent_hint")
            if not isinstance(hint, dict):
                continue
            target = (hint.get("target")
                      if isinstance(hint.get("target"), dict) else {})
            label = _norm_label(target.get("label"))
            ttype = str(target.get("type") or "").strip()
            if not label:
                no_label_targets += 1
                continue
            if ttype in _NON_REGISTRY_TARGET_TYPES or not ttype:
                non_registry_targets += 1
                continue
            entries = page_labels.get(label)
            if not entries:
                unmatched += 1
                continue
            page_hit_labels.setdefault(page, set()).add(label)
            hit_ids.update(eid for eid, _ in entries)
            expected = _TARGET_TYPE_TO_ELEMENT_TYPES.get(ttype)
            if expected and any(etype in expected for _, etype in entries):
                match_type_label += 1
            else:
                match_label_only += 1

    # P4: aggregate per-run CDP V8 precise coverage (js_coverage/*.json).
    # Must run before the per-page rows loop — rows carry js_executed_ratio.
    js_coverage = _aggregate_js_coverage(harness, errors)
    js_by_page = js_coverage.get("js_by_page") or {}

    # Per-page rows (base = page inventory; worst measured coverage first).
    # Guarded pages (client-side access guard instead of the page UI —
    # dealforce DictionaryPage 2026-09-14) are also excluded from the
    # denominator: their registered elements cannot render for the test
    # account, so a 0-hit ratio would be a truthful zero, not a coverage
    # gap. Excluded, but flagged ``guarded`` so downstream shows WHY.
    def _census_entry(page: str) -> dict:
        return census_pages.get(page) or {}

    def _is_unreliable(page: str) -> bool:
        entry = _census_entry(page)
        return bool(entry.get("unreliable") or entry.get("guarded"))

    def _is_plain_unreliable(page: str) -> bool:
        return bool(_census_entry(page).get("unreliable"))

    all_pages = [p["page"] for p in inventory.get("pages", [])
                 if isinstance(p, dict) and p.get("page")]
    rows: List[Dict[str, Any]] = []
    for page in all_pages:
        total = element_total_by_page.get(page, 0)
        case_count = page_case_counts.get(page, 0)
        unreliable = _is_unreliable(page)
        guarded = bool(_census_entry(page).get("guarded"))
        hit_labels = page_hit_labels.get(page, set())
        if unreliable:
            # Excluded from the denominator — visibility without judgment.
            # ``unreliable`` keeps its true meaning (probe failure); a
            # guarded page is excluded via ``guarded`` instead.
            rows.append({
                "page": page,
                "case_count": case_count,
                "cases": page_case_samples.get(page, []),
                "element_total": total,
                "element_hit": None,
                "element_ratio": None,
                "unhit_elements": [],
                "unreliable": _is_plain_unreliable(page),
                "guarded": guarded,
                "js_executed_ratio": js_by_page.get(page),
            })
            continue
        ratio = (len(hit_labels) / total) if total else None
        unhit = []
        if total:
            unhit = sorted(
                label for label in reg_by_page.get(page, {})
                if label not in hit_labels
            )[:UNHIT_ELEMENTS_CAP]
        rows.append({
            "page": page,
            "case_count": case_count,
            "cases": page_case_samples.get(page, []),
            "element_total": total,
            "element_hit": len(hit_labels) if total else None,
            "element_ratio": round(ratio, 4) if ratio is not None else None,
            "unhit_elements": unhit,
            "unreliable": False,
            "guarded": False,
            "js_executed_ratio": js_by_page.get(page),
        })
    rows.sort(key=lambda r: (
        r["element_ratio"] if r["element_ratio"] is not None else 2.0,
        -r["case_count"],
        r["page"],
    ))

    # Summary (element layer excludes unreliable pages).
    reliable_pages = [p for p in element_total_by_page if not _is_unreliable(p)]
    reliable_total = sum(element_total_by_page[p] for p in reliable_pages)
    reliable_hit = sum(
        len(page_hit_labels.get(p, set()) & set(reg_by_page.get(p, {})))
        for p in reliable_pages)
    covered_pages = sum(1 for p in all_pages if page_case_counts.get(p, 0) > 0)
    total_pages = len(all_pages)

    # Gap lists + plain-rule suggestions (no scoring engine).
    pages_no_cases = sorted(
        (p for p in all_pages if page_case_counts.get(p, 0) == 0),
        key=lambda p: (-element_total_by_page.get(p, 0), p))
    elements_top: List[str] = []
    for row in rows:
        for label in row.get("unhit_elements") or []:
            elements_top.append(f"{label} ({row['page']})")
        if len(elements_top) >= UNHIT_ELEMENTS_CAP:
            break
    elements_top = elements_top[:UNHIT_ELEMENTS_CAP]
    suggested: List[str] = []
    for page in pages_no_cases[:5]:
        suggested.append(
            f"Generate a case for {page} — "
            f"{element_total_by_page.get(page, 0)} registered elements, "
            f"0 cases")
    for row in rows:
        if len(suggested) >= 8:
            break
        ratio = row["element_ratio"]
        if (row["case_count"] > 0 and ratio is not None and ratio < 0.5):
            suggested.append(
                f"Extend coverage on {row['page']} — "
                f"{row['element_total'] - (row['element_hit'] or 0)} of "
                f"{row['element_total']} elements never touched "
                f"({round(ratio * 100)}%)")

    matching_candidates = match_type_label + match_label_only + unmatched
    unmatched_ratio = (
        round(unmatched / matching_candidates, 4)
        if matching_candidates else None)

    generated_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    history = _append_coverage_history(harness, {
        "date": generated_at[:10],
        "generated_at": generated_at,
        "page_ratio": round(covered_pages / total_pages, 4)
        if total_pages else None,
        "element_ratio": round(reliable_hit / reliable_total, 4)
        if reliable_total else None,
    }, errors)

    return {
        "schema_version": COVERAGE_SCHEMA_VERSION,
        "spec": COVERAGE_SPEC_REF,
        "found": registry_found and cases_found,
        "sources": sources,
        "summary": {
            "page_coverage": {
                "covered": covered_pages,
                "total": total_pages,
                "ratio": round(covered_pages / total_pages, 4)
                if total_pages else None,
            },
            "element_coverage": {
                "hit": reliable_hit,
                "total": reliable_total,
                "ratio": round(reliable_hit / reliable_total, 4)
                if reliable_total else None,
            },
            "js_coverage": js_coverage,
        },
        "element_matching": {
            "matched_by_type_and_label": match_type_label,
            "matched_by_label_only": match_label_only,
            "unmatched": unmatched,
            "unmatched_ratio": unmatched_ratio,
            "unmatched_ratio_warn_threshold": UNMATCHED_RATIO_WARN,
            "non_registry_targets": non_registry_targets,
            "no_label_targets": no_label_targets,
            "unmapped_cases": unmapped_cases,
        },
        "pages": rows,
        "uncovered": {
            "pages": pages_no_cases,
            "elements_top": elements_top,
            "suggested_actions": suggested,
        },
        "trend": history,
        "generated_at": generated_at,
        "errors": errors,
    }


def _build_policy_heal_block(
    root: Path, slug: str, matrix: Optional[Dict[str, Any]], errors: List[str]
) -> Dict[str, Any]:
    """Policy-heal snapshot: write-success cases on matrix-readonly pages that
    were healed into ``role_wall`` negatives (wrapup of the
    activate-ontology-consumption-layer1 spec).

    Computed by diffing the newest ``generated_cases_v2.backup-*.json``
    baseline against the current artifact — never hard-coded. ``found=false``
    when no baseline backup exists (projects without a heal event, e.g.
    testing_coworker): the UI must not render the section.
    """
    harness = root / "notes" / slug / "harness"
    backups = sorted(harness.glob("generated_cases_v2.backup-*.json"))
    if not backups:
        return {
            "found": False,
            "note": "no generated_cases_v2.backup-*.json baseline — no heal event",
        }
    baseline_raw = _load_json(backups[-1], errors)
    current_raw = _load_json(harness / GENERATED_CASES_FILE, errors)
    baseline_cases = baseline_raw.get("cases") if isinstance(baseline_raw, dict) else None
    current_cases = current_raw.get("cases") if isinstance(current_raw, dict) else None
    if not isinstance(baseline_cases, list) or not isinstance(current_cases, list):
        return {
            "found": False,
            "note": "baseline or current generated_cases_v2.json not readable",
        }

    restricted = {
        str(c["page"])
        for c in (matrix or {}).get("pages", [])
        if c.get("capability") in _MATRIX_READONLY_STATES
    }

    def _page(c: Dict[str, Any]) -> str:
        return str(c.get("page") or c.get("page_name") or "")

    def _stale(c: Dict[str, Any]) -> bool:
        # Same predicate the generator applies at build time
        # (_build_case_dict): write-family scenario on a matrix-readonly
        # page must be a role_wall case.
        return (
            _page(c) in restricted
            and c.get("scenario_id") in WRITE_SCENARIO_SIDS
            and c.get("role_handle") != "role_wall"
        )

    stale = [c for c in baseline_cases if _stale(c)]
    residual = [c for c in current_cases if _stale(c)]
    by_scenario: Dict[str, int] = {}
    for c in stale:
        sid = str(c.get("scenario_id") or "?")
        by_scenario[sid] = by_scenario.get(sid, 0) + 1

    # Cases the heal stamped that are NOT in the baseline (R0-regenerated
    # element-level probes matching the same predicate) — they complete the
    # wall delta story: wall_after - wall_before == len(stale) + extra.
    baseline_names = {str(c.get("case_name")) for c in baseline_cases}
    stamped_extra = [
        c
        for c in current_cases
        if _page(c) in restricted
        and c.get("scenario_id") in WRITE_SCENARIO_SIDS
        and c.get("role_handle") == "role_wall"
        and str(c.get("case_name")) not in baseline_names
    ]

    current_by_name: Dict[str, Dict[str, Any]] = {}
    for c in current_cases:
        current_by_name.setdefault(str(c.get("case_name")), c)
    rewritten = sum(
        1
        for c in stale
        if current_by_name.get(str(c.get("case_name")), {}).get("steps")
        != c.get("steps")
    )

    # Per-case drill-down detail for the UI (click-to-filter on the donut
    # slices and page tags). kind reconciles 1:1 with the aggregates:
    # rewritten + neutral == stale_cases, stamped == element_level_stamped.
    healed_cases = []
    for c in stale:
        name = str(c.get("case_name"))
        is_rewritten = (
            current_by_name.get(name, {}).get("steps") != c.get("steps")
        )
        healed_cases.append({
            "name": name,
            "scenario_id": str(c.get("scenario_id") or "?"),
            "page": _page(c) or "?",
            "kind": "rewritten" if is_rewritten else "neutral",
        })
    for c in stamped_extra:
        healed_cases.append({
            "name": str(c.get("case_name")),
            "scenario_id": str(c.get("scenario_id") or "?"),
            "page": _page(c) or "?",
            "kind": "stamped",
        })
    healed_cases.sort(key=lambda d: (d["scenario_id"], d["name"]))

    wall_before = sum(
        1 for c in baseline_cases if c.get("role_handle") == "role_wall")
    wall_after = sum(
        1 for c in current_cases if c.get("role_handle") == "role_wall")
    wall_by_page: Dict[str, int] = {}
    for c in current_cases:
        if c.get("role_handle") == "role_wall":
            pg = _page(c) or "?"
            wall_by_page[pg] = wall_by_page.get(pg, 0) + 1

    # When the matrix upgrade that made the baseline stale was probed:
    # latest evidence timestamp across restricted pages.
    probed = [
        str((c.get("evidence") or {}).get("timestamp") or "")
        for c in (matrix or {}).get("pages", [])
        if c.get("capability") in _MATRIX_READONLY_STATES
    ]
    upgrade_date = max([p for p in probed if p] or [""]) or None

    return {
        "found": True,
        "baseline_source": backups[-1].name,
        "matrix_upgrade_date": upgrade_date,
        "restricted_pages": sorted(restricted),
        "stale_cases": len(stale),
        "stale_by_scenario": dict(sorted(by_scenario.items())),
        "element_level_stamped": len(stamped_extra),
        "steps_rewritten": rewritten,
        "steps_kept_neutral": len(stale) - rewritten,
        "healed_cases": healed_cases,
        "residual_positive_after_heal": len(residual),
        "wall_total_before": wall_before,
        "wall_total_after": wall_after,
        "wall_by_page_after": dict(sorted(wall_by_page.items())),
    }


def build_code_coverage(
    project: str, repo_root: Optional[Path] = None
) -> Dict[str, Any]:
    """Build the code_coverage payload (dict, not yet written)."""
    slug = str(project or "").strip()
    if not slug:
        raise ValueError("project slug is required")
    root = Path(repo_root) if repo_root else _REPO_ROOT
    errors: List[str] = []

    matrix_rel = PERMISSION_MATRIX_REL.format(slug=slug)
    matrix_path = root / matrix_rel
    matrix_found = matrix_path.exists()
    matrix = _load_json(matrix_path, errors) if matrix_found else None
    sources: List[Dict[str, Any]] = [_source_entry(matrix_rel, matrix_found)]
    inventory = _build_page_inventory(root, slug, matrix, sources, errors)
    payload = _build_code_coverage(root, slug, inventory, sources, errors)
    payload["policy_heal"] = _build_policy_heal_block(root, slug, matrix, errors)
    return payload


def write_code_coverage(
    project: str, repo_root: Optional[Path] = None, out_path: Optional[Path] = None
) -> Path:
    """Build + write code_coverage.json; returns the written path."""
    root = Path(repo_root) if repo_root else _REPO_ROOT
    payload = build_code_coverage(project, root)
    target = Path(out_path) if out_path else (
        root / "notes" / project.strip() / "harness" / COVERAGE_FILE_NAME
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


# ── Assembly ───────────────────────────────────────────────────────────────


def build_project_overview(
    project: str, repo_root: Optional[Path] = None
) -> Dict[str, Any]:
    """Build the full project_overview payload (dict, not yet written)."""
    slug = str(project or "").strip()
    if not slug:
        raise ValueError("project slug is required")
    root = Path(repo_root) if repo_root else _REPO_ROOT
    errors: List[str] = []

    matrix_rel = PERMISSION_MATRIX_REL.format(slug=slug)
    matrix_path = root / matrix_rel
    matrix_found = matrix_path.exists()
    matrix = _load_json(matrix_path, errors) if matrix_found else None

    sources: List[Dict[str, Any]] = [
        _source_entry(matrix_rel, matrix_found)
    ]
    inventory = _build_page_inventory(root, slug, matrix, sources, errors)
    matrix_block = _build_permission_matrix_block(matrix, matrix_rel, matrix_found)
    coverage = _build_coverage_map(root, slug, inventory, matrix, sources, errors)
    verdicts = _build_verdict_breakdown(root, slug, sources, errors)
    page_pairs = _build_page_pairs(matrix, matrix_found)
    case_pipeline = _build_case_pipeline(root, slug, sources, errors)
    ontology = _build_ontology_usage(root, slug, sources, errors)

    return {
        "schema_version": SCHEMA_VERSION,
        "spec": SPEC_REF,
        "project": slug,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sources": sources,
        "page_inventory": inventory,
        "permission_matrix": matrix_block,
        "coverage_map": coverage,
        "verdict_breakdown": verdicts,
        "page_pairs": page_pairs,
        "case_pipeline": case_pipeline,
        "ontology_usage": ontology,
        "errors": errors,
    }


def write_project_overview(
    project: str, repo_root: Optional[Path] = None, out_path: Optional[Path] = None
) -> Path:
    """Build + write project_overview.json; returns the written path."""
    root = Path(repo_root) if repo_root else _REPO_ROOT
    payload = build_project_overview(project, root)
    target = Path(out_path) if out_path else (
        root / "notes" / project.strip() / "harness" / OVERVIEW_FILE_NAME
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Package harness artifacts into project_overview.json "
                    "(Phase P5)."
    )
    parser.add_argument("--project", required=True,
                        help="project slug, e.g. dealforce")
    parser.add_argument("--repo-root", default=None,
                        help="repo root override (defaults to this file's repo)")
    args = parser.parse_args(argv)

    root = Path(args.repo_root).resolve() if args.repo_root else None
    out = write_project_overview(args.project, root)
    print(f"project_overview written: {out}")
    cc_out = write_code_coverage(args.project, root)
    print(f"code_coverage written: {cc_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
