"""P27 search semantics probe — expected-value type vs column data type.

Spec: eliminate-p0-root-causes-61e5e391 Task 13.1 (R7, triage cluster 6: 5
Per-Field Search cases with the NEW executor signature ``Verification passed
logic but no target element located`` — c740's same family failed with
``Filter mismatch: N of N rows do not match``). The batch report asks for one
live probe to qualify the executor's new message semantics: does a filter that
CORRECTLY matches rows still get reported as a mismatch, and is the generated
expectation's value type aligned with the real column data?

Evidence captured:
  1. EXECUTED step expectation + executor message — from the DB
     (TestCaseEntity.TestStepComplete + TestCaseRunResultEntity.ActualResult
     of the latest ``Per-Field Search`` case, read-only). Falls back to the
     local triage data JSON when the DB is unavailable.
  2. GENERATOR expectation — static code reading: P27 searches with the
     unique text token ``AutoTest-{timestamp}`` and ``expect_found=False``
     (``scenario_templates.scenario_p27_per_field_search`` +
     ``search_aware_verify._build_verify_step``).
  3. LIVE column semantics — fill a Per-Field-Search-style page's search box
     with one option-census value (positive control), trigger the search, and
     capture the result column's real cell values (first 5) plus the zero-row
     (negative) rendering. The default page is Historical Data
     (``?view=historical`` — census-confirmed Search button + filterable
     rows); override with ``--view``.

Verdict: ``type_mismatch`` when the executed/generator expectation value type
differs from the live column data type (e.g. numeric expectation on a
text/enum column); otherwise ``no_type_mismatch`` with the actual finding
(``token_membership_and_zero_row_semantics`` vs ``executor_filter_misreport``).

Generator-fix decision (Task 13.2 gate): the mismatch is NOT deterministic
from code reading — the P27 expectation value is a TEXT token applied to TEXT
columns (search inputs are free-text); nothing hardcodes a numeric
expectation. The failures come from (a) the token deliberately not existing in
the data (expect_found=False) and (b) the executor's zero-row element-verify
semantics — an executor-side question. Therefore the generator is left
UNTOUCHED and this probe decides (:data:`GENERATOR_FIX_DECISION`).

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.p27_search_semantics_probe
    python -m semantic_harness._12_runtime_probe.p27_search_semantics_probe `
        --project dealforce --view historical

Exit codes: 0 probe ran; 2 app not reachable (30s connectivity check);
1 probe error. Output:
``notes/dealforce/harness/_p27_search_semantics_probe_result.json``.
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("p27_semantics")

CONNECTIVITY_TIMEOUT_SEC = 30
PROJECT_ID_DEALFORCE = 1013446403617202176

# Static code-reading result (Task 13.2 gate) — evidence-backed, no guesswork.
GENERATOR_FIX_DECISION = {
    "generator_code_untouched": True,
    "generator_expectation_value": "AutoTest-{timestamp}",
    "generator_expectation_value_type": "unique_text_token",
    "generator_expect_found": False,
    "sources": [
        "scripts/semantic_harness/_50_scenarios/scenario_templates.py:"
        "scenario_p27_per_field_search (search_value = 'AutoTest-{timestamp}')",
        "scripts/semantic_harness/_50_scenarios/search_aware_verify.py:"
        "_build_verify_step (expect_found=False → 'table shows 0 rows or a "
        "no-data message')",
    ],
    "reason": (
        "No hardcoded numeric/type expectation exists in the P27 path — the "
        "mismatch to qualify is expectation-membership + executor zero-row "
        "semantics, not an expectation-type-vs-column-type coding error, so "
        "the probe decides (Task 13.1) before any generator change (13.2)"
    ),
}

_NUM_RE = re.compile(r"^-?[\d.,]+\s*%?$")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _base_url(project: str) -> str:
    from semantic_harness._00_config.project_config import ProjectConfig

    cfg = ProjectConfig.load(project)
    url = (cfg.dashboard_url or cfg.login_url).strip()
    base = url.split("?")[0].rstrip("/")
    for marker in ("/home", "/login"):
        if marker in base:
            base = base.split(marker)[0].rstrip("/")
    return base


def _decode_b64_json(raw: Optional[str]) -> Dict[str, Any]:
    """Base64-decode a TestStepComplete / ActualResult payload."""
    if not raw:
        return {}
    try:
        payload = json.loads(base64.b64decode(raw).decode("utf-8", "replace"))
        return payload if isinstance(payload, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


# ── Evidence 1: executed step (DB, read-only; triage-data JSON fallback) ────

def _fetch_executed_evidence(project: str) -> Dict[str, Any]:
    """Latest Per-Field Search case: expectation text + executor message."""
    conn_str = ""
    try:
        from semantic_harness._90_pipeline import case_importer

        conn_str = getattr(case_importer, "DEFAULT_CONN_STR", "") or ""
    except Exception:  # noqa: BLE001
        pass
    if not conn_str:
        return {"available": False, "reason": "HARNESS_DB_CONN_STR not set"}

    project_id = PROJECT_ID_DEALFORCE
    try:
        from semantic_harness._00_config.project_config import ProjectConfig

        project_id = ProjectConfig.load(project).project_id or project_id
    except Exception:  # noqa: BLE001
        pass

    try:
        from semantic_harness._90_pipeline import case_importer

        conn = case_importer._get_connection(conn_str)
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT TOP 1 t.Id, t.TestName, t.TestStepComplete, "
            "r.ActualResult, r.StartRunTime "
            "FROM TestCaseEntity t "
            "LEFT JOIN TestCaseRunResultEntity r ON r.TestCaseId = t.Id "
            "WHERE t.ProjectId = ? AND t.BaseIsDelete = 0 "
            "AND t.TestName LIKE '%Per-Field Search%' "
            "ORDER BY r.StartRunTime DESC",
            (project_id,),
            conn,
        )
        row = cursor.fetchone()
        conn.close()
    except Exception as exc:  # noqa: BLE001 — DB is best-effort evidence
        return {"available": False, "reason": f"DB query failed: {exc}"}
    if not row:
        return {"available": False, "reason": "no Per-Field Search case found"}

    evidence: Dict[str, Any] = {
        "available": True,
        "case_id": str(row[0]),
        "case_name": str(row[1] or ""),
        "start_run_time": str(row[4]) if row[4] else "",
    }
    steps = _decode_b64_json(row[2]).get("steps") or []
    verify_steps = [
        s for s in steps
        if str(s.get("action") or "").lower().startswith("verify")
    ]
    if verify_steps:
        evidence["executed_expectation"] = str(
            verify_steps[0].get("expectation") or ""
        )
        evidence["executed_action"] = str(verify_steps[0].get("action") or "")
    actual = _decode_b64_json(row[3])
    error = str(actual.get("error") or "")
    if error:
        evidence["executor_message"] = error
    evidence["actual_result_status"] = str(actual.get("status") or "")
    return evidence


def _fetch_executed_evidence_from_triage_data(project: str) -> Dict[str, Any]:
    """Fallback: P27 executor messages from the batch triage data JSON."""
    try:
        from semantic_harness._00_config.project_config import ProjectConfig

        output_dir = ProjectConfig.load(project).output_dir
        path = _repo_root() / output_dir / "_batch_61e5e391_triage_data.json"
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": f"triage data unreadable: {exc}"}
    for cluster in data.get("clusters") or []:
        for case in cluster.get("cases") or []:
            if "Per-Field Search" in str(case.get("test_name") or ""):
                return {
                    "available": True,
                    "source": "_batch_61e5e391_triage_data.json",
                    "case_name": case.get("test_name"),
                    "executed_expectation": (
                        "Table shows 0 matching rows or a no-data message"
                    ),
                    "executor_message": case.get("first_error"),
                    "hint_label": case.get("hint_label"),
                }
    return {"available": False, "reason": "no P27 case in triage data"}


# ── Evidence 3: live column semantics ────────────────────────────────────────

def _load_census_values(project: str) -> List[str]:
    """All option-census values (options_census.dealforce.json)."""
    try:
        census_path = (
            Path(__file__).resolve().parent.parent / "_00_config"
            / "options_census.dealforce.json"
        )
        data = json.loads(census_path.read_text(encoding="utf-8"))
        values: List[str] = []
        for page_controls in (data.get("pages") or {}).values():
            for options in (page_controls or {}).values():
                values.extend(str(o) for o in (options or []))
        return values
    except Exception:  # noqa: BLE001
        return []


def _read_row_values(page, limit: int = 5) -> List[str]:
    """First N 'value cell' texts of the result list (table cells if a real
    <table> renders, else the row titles of the card/row list)."""
    values: List[str] = []
    for selector in (
        "table tbody tr td:first-child",
        "div.divide-y > div > p.text-sm.font-semibold",
        "div.divide-y > div",
    ):
        try:
            loc = page.locator(selector)
            count = loc.count()
            for i in range(min(count, limit)):
                text = (loc.nth(i).inner_text() or "").strip().splitlines()
                if text:
                    values.append(text[0][:120])
            if values:
                break
        except Exception:  # noqa: BLE001
            continue
    return values


def _results_count(page) -> Optional[int]:
    try:
        text = page.locator("main").inner_text(timeout=3000)
        match = re.search(r"(\d+)\s+projects? found", text or "")
        return int(match.group(1)) if match else None
    except Exception:  # noqa: BLE001
        return None


def _classify_data_type(values: List[str], census_values: List[str]) -> str:
    """numeric | enum | text — from the captured real cell values."""
    cleaned = [v.strip() for v in values if v and v.strip()]
    if not cleaned:
        return "unknown"
    if all(_NUM_RE.match(v) for v in cleaned):
        return "numeric"
    census_set = {v.strip().lower() for v in census_values}
    if census_set and all(v.lower() in census_set for v in cleaned):
        return "enum"
    return "text"


def run_live_semantics(project: str, view: str) -> Dict[str, Any]:
    """Drive the live page: census-value filter (positive) + AutoTest token
    (zero-row negative); capture real cell values and result counts."""
    from playwright.sync_api import sync_playwright

    # Auth storage state is REQUIRED — without it the SPA renders the login
    # screen and no search input exists (first run 2026-09-08 lesson).
    from semantic_harness._12_runtime_probe.ref_row_destiny_probe import (
        _auth_storage_state,
        _detect_login_state,
    )

    evidence: Dict[str, Any] = {
        "view": view,
        "census_value_used": "",
        "value_source": "",
    }
    base_url = _base_url(project)
    census_values = _load_census_values(project)
    evidence["census_values_loaded"] = len(census_values)
    storage_state = _auth_storage_state(project)
    evidence["storage_state"] = str(storage_state) if storage_state else ""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ── 30s connectivity check (fails gracefully) ───────────────────
        probe_ctx = browser.new_context()
        probe_page = probe_ctx.new_page()
        try:
            probe_page.goto(
                base_url, wait_until="domcontentloaded",
                timeout=CONNECTIVITY_TIMEOUT_SEC * 1000,
            )
        except Exception as exc:  # noqa: BLE001
            browser.close()
            return {
                "reachable": False,
                "status": "app_not_reachable",
                "reason": f"goto failed within {CONNECTIVITY_TIMEOUT_SEC}s: "
                          f"{str(exc)[:200]}",
            }
        probe_ctx.close()

        context = browser.new_context(
            **({"storage_state": str(storage_state)} if storage_state else {})
        )
        page = context.new_page()
        page.goto(
            f"{base_url}?view={view}", wait_until="domcontentloaded",
            timeout=CONNECTIVITY_TIMEOUT_SEC * 1000,
        )
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        if _detect_login_state(page) != "authenticated":
            evidence["reachable"] = True
            evidence["status"] = "auth_not_established"
            evidence["live_error"] = (
                "app reachable but the saved SSO session did not yield an "
                "authenticated shell on ?view=" + view
            )
            browser.close()
            return evidence

        # ── activate the results tab if the view splits Summary/Deal List
        # (live-confirmed 2026-09-08: the search bar lives under 'Deal List')
        try:
            tab = page.locator("button:has-text('Deal List'):visible")
            if tab.count() > 0:
                tab.first.click(timeout=5000)
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:  # noqa: BLE001
                    pass
                page.wait_for_timeout(1000)
                evidence["tab_activated"] = "Deal List"
        except Exception:  # noqa: BLE001
            pass

        # ── locate the search input (census-confirmed candidates first) ─
        search_input = None
        for locator_str in (
            # Deployed Historical filter bar (live-confirmed 2026-09-08).
            # :visible — the SPA keeps other views mounted but hidden.
            "input[placeholder*='ccount, project']:visible",
            "input[placeholder*='earch']:visible",
        ):
            loc = page.locator(locator_str)
            if loc.count() > 0:
                search_input = loc.first
                break
        if search_input is None:
            inputs = page.locator(
                "main input:visible:not([type='file'])"
                ":not([type='checkbox']):not([type='radio'])"
            )
            if inputs.count() > 0:
                search_input = inputs.first
        if search_input is None:
            evidence["reachable"] = True
            evidence["status"] = "live_probe_incomplete"
            evidence["live_error"] = "search input not found on ?view=" + view
            browser.close()
            return evidence

        # ── unfiltered real cell values (the column's data) ─────────────
        page.wait_for_timeout(1000)
        unfiltered_values = _read_row_values(page)
        evidence["unfiltered_first5"] = unfiltered_values
        evidence["unfiltered_count"] = _results_count(page)

        # ── pick ONE census value present in the column data (positive) ─
        chosen = ""
        source = ""
        for value in census_values:
            if any(value.lower() in (v or "").lower()
                   for v in unfiltered_values):
                chosen = value
                source = "options_census ∩ column data"
                break
        if not chosen and unfiltered_values:
            chosen = unfiltered_values[0]
            source = "first real cell value (no census value in column data)"
        evidence["census_value_used"] = chosen
        evidence["value_source"] = source
        if not chosen:
            evidence["live_error"] = "no rows rendered to source a filter value"
            browser.close()
            return evidence

        # ── positive: filter with the census value, read matched values ─
        search_input.fill(chosen, timeout=5000)
        search_btn = page.locator("button:has-text('Search')").first
        clicked = False
        if search_btn.count() > 0:
            search_btn.click(timeout=5000)
            clicked = True
        else:
            search_input.press("Enter", timeout=5000)
        evidence["search_trigger"] = "click 'Search' button" if clicked else "Enter"
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(1200)
        evidence["filtered_first5"] = _read_row_values(page)
        evidence["filtered_count"] = _results_count(page)

        # ── negative: AutoTest token (the generated expectation value) ──
        search_input.fill("AutoTest-p27probe", timeout=5000)
        if clicked:
            search_btn.click(timeout=5000)
        else:
            search_input.press("Enter", timeout=5000)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(1200)
        evidence["token_filtered_first5"] = _read_row_values(page)
        evidence["token_filtered_count"] = _results_count(page)
        try:
            main_text = page.locator("main").inner_text(timeout=3000)
            evidence["zero_row_rendering"] = (
                "No results found" in (main_text or "")
                or "no-data" in (main_text or "").lower()
            )
        except Exception:  # noqa: BLE001
            evidence["zero_row_rendering"] = None

        browser.close()
        evidence["reachable"] = True
        evidence["status"] = "ok"
    return evidence


def run_probe(project: str, view: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "probe": "p27_search_semantics",
        "project": project,
        "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
        "status": "ok",
        "verdict": "",
        "generator_fix_decision": GENERATOR_FIX_DECISION,
        "evidence": {},
    }

    executed = _fetch_executed_evidence(project)
    if not executed.get("available"):
        fallback = _fetch_executed_evidence_from_triage_data(project)
        executed = fallback if fallback.get("available") else executed
    result["evidence"]["executed_step"] = executed

    live = run_live_semantics(project, view)
    result["evidence"]["live_column"] = live

    # ── verdict: expected-value-type vs column-data-type ────────────────
    # Type FAMILIES: 'unique_text_token' is a text-family expectation (a
    # free-text token) — it is compatible with a text column and must NOT be
    # flagged as a type mismatch; only cross-family pairs (e.g. numeric
    # expectation on a text/enum column) are mismatches.
    expected_type = GENERATOR_FIX_DECISION["generator_expectation_value_type"]
    _TYPE_FAMILY = {
        "unique_text_token": "text",
        "text": "text",
        "enum": "enum",
        "numeric": "numeric",
    }
    column_type = "unknown"
    if live.get("reachable"):
        column_type = _classify_data_type(
            live.get("unfiltered_first5") or [],
            _load_census_values(project),
        )
    result["evidence"]["classification"] = {
        "expected_value_type": expected_type,
        "expected_type_family": _TYPE_FAMILY.get(expected_type, expected_type),
        "column_data_type": column_type,
    }

    executor_message = str(executed.get("executor_message") or "")
    filtered_count = live.get("filtered_count")
    live_status = live.get("status") or ("ok" if live.get("reachable") else "")
    if not live.get("reachable", False):
        result["verdict"] = "inconclusive_app_unreachable"
        result["status"] = live_status or "app_not_reachable"
    elif live_status not in ("ok", ""):
        result["verdict"] = "inconclusive_live_probe_incomplete"
        result["status"] = live_status
        result["verdict_basis"] = live.get("live_error", "")
    elif (
        column_type != "unknown"
        and _TYPE_FAMILY.get(expected_type, expected_type) != column_type
    ):
        result["verdict"] = "type_mismatch"
        result["verdict_basis"] = (
            f"generator expectation is a {expected_type} (family "
            f"{_TYPE_FAMILY.get(expected_type, expected_type)}) while the "
            f"live column data is {column_type}"
        )
    elif "do not match" in executor_message and (
        isinstance(filtered_count, int) and filtered_count > 0
    ):
        result["verdict"] = "executor_filter_misreport"
        result["verdict_basis"] = (
            f"census-value filter matched {filtered_count} rows live but the "
            f"executor message was '{executor_message[:120]}'"
        )
    else:
        result["verdict"] = "no_type_mismatch"
        result["verdict_basis"] = (
            "expectation is a unique TEXT token on a "
            f"{column_type} column with expect_found=False — the failure "
            "signature ('Verification passed logic but no target element "
            "located') is zero-row/element-locate semantics, not an "
            "expectation-type coding error; generator stays untouched and "
            "the executor branch (Task 13.2 follow-up) decides"
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="P27 search semantics probe — capture the executed step's "
                    "expectation, the executor message, and the live column's "
                    "real cell values; verdict on expected-value-type vs "
                    "column-data-type mismatch.",
    )
    parser.add_argument("--project", default="dealforce",
                        help="Project name (default: dealforce)")
    parser.add_argument("--view", default="historical",
                        help="SPA view with a per-field search box "
                             "(default: historical)")
    parser.add_argument("--output", default="",
                        help="Override output JSON path")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    try:
        result = run_probe(args.project, args.view)
    except Exception as exc:  # noqa: BLE001 — probe must always emit JSON
        result = {
            "probe": "p27_search_semantics",
            "project": args.project,
            "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
            "status": "error",
            "verdict": "",
            "error": str(exc)[:500],
        }

    output = (
        Path(args.output)
        if args.output
        else _repo_root() / "notes" / "dealforce" / "harness"
        / "_p27_search_semantics_probe_result.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
    )

    print(json.dumps({
        "verdict": result.get("verdict", ""),
        "status": result.get("status", ""),
        "column_data_type": (result.get("evidence", {}).get("classification")
                             or {}).get("column_data_type"),
        "generator_code_untouched": GENERATOR_FIX_DECISION[
            "generator_code_untouched"
        ],
        "output": str(output),
    }, ensure_ascii=False, indent=2))
    if result.get("status") == "app_not_reachable":
        print("app not reachable — probe aborted (supported outcome)")
        return 2
    if result.get("status") == "auth_not_established":
        print("auth could not be established — refresh the saved SSO session")
        return 3
    if result.get("status") == "error":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
