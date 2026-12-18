"""Task 6 (spec add-journey-e2e-cases-project-overview-verdict-taxonomy):
full-project final ledger refresh under the verdict taxonomy v2.

Sweeps ALL non-deleted dealforce cases in the DB, joins the latest
TestCaseRunHistoryEntity row per case, and classifies every case with the
SAME verdict machinery the task9 role batch used:

  - role_wall / role_privileged cases → task9 fix2 step-evidence judging
    (``classify``: WALL_BROKEN alarm > wall_held > artifact review >
    denial fallback);
  - normal cases → denial-signature mapping (passed=ok_pass, failed+403
    signature=environment_blocked, else fail_other, blocked=blocked_-
    environment);

then applies the anti-vacuous guard (delete-flow negative verify without a
preceding row-existence precondition → ``vacuous``, never a functional
pass) and joins each case's scenario_id from generated_cases_v2.json.

Output ``task6_final_ledger.json`` carries per-case
(latest_db_result, verdict, is_functional_pass, note) plus the
meeting-ready before/after comparison: the old single-number pass rate →
decomposed verdict rates + new fault-injection/journey coverage counts.

Read-only wrt the DB (report-layer only, historical RunResult rows are
never modified). Idempotent — re-run after every batch to refresh.

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python scripts/ops/task6_full_ledger.py                 # build ledger
    python scripts/ops/task6_full_ledger.py --report-only   # print summary
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
if str(_SCRIPTS / "ops") not in sys.path:
    sys.path.insert(0, str(_SCRIPTS / "ops"))

import task9_batch_validate as t9  # noqa: E402  (verdict machinery reuse)

from semantic_harness._00_config.project_config import ProjectConfig  # noqa: E402
from semantic_harness._90_pipeline import case_importer  # noqa: E402
from semantic_harness._90_pipeline.drift_recovery import (  # noqa: E402
    _fetch_run_results_once,
)

PROJECT = "dealforce"

OUT_PATH = _REPO_ROOT / "notes" / "dealforce" / "harness" / "task6_final_ledger.json"
OLD_LEDGER_PATH = (
    _REPO_ROOT / "notes" / "dealforce" / "harness" / "task9_final_ledger.json"
)
PIPELINE_REPORT_PATH = (
    _REPO_ROOT / "notes" / "dealforce" / "harness" / "pipeline_run_report.json"
)
GENERATED_CASES_PATH = (
    _REPO_ROOT / "notes" / "dealforce" / "harness" / "generated_cases_v2.json"
)
JOURNEY_SKIP_PATH = (
    _REPO_ROOT / "notes" / "dealforce" / "harness" / "journey_skip_records.json"
)

FAULT_SCENARIO_SIDS = ("P56", "P57", "P58", "P59")
JOURNEY_SCENARIO_SIDS = ("P70",)

# Scenario-id fallback when the case name is absent from the current
# generated file (older generations / manual cases).
_SCENARIO_RE = re.compile(r"\(P(\d+)\)")

# The full sweep opens many short-lived pymssql connections to Azure SQL;
# transient 20009/10060 failures are routine under that pattern. Retry
# (NOT swallow) — a persistent outage must still surface.
_RETRY_ATTEMPTS = 4
_RETRY_BACKOFF_SEC = 3.0


def _retry(fn, *args, **kwargs):
    """Call fn with transient-DB-failure retries (pymssql 20009 family)."""
    last: Exception | None = None
    for attempt in range(1, _RETRY_ATTEMPTS + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 — classify by message
            msg = str(exc)
            transient = any(
                s in msg for s in ("20009", "10060", "10061", "Adaptive Server",
                                   "Unable to connect", "timeout")
            )
            last = exc
            if not transient or attempt == _RETRY_ATTEMPTS:
                raise
            wait = _RETRY_BACKOFF_SEC * attempt
            print(f"[retry {attempt}/{_RETRY_ATTEMPTS}] transient DB error "
                  f"({msg[:80]!r}) — sleeping {wait:.0f}s", flush=True)
            time.sleep(wait)
    raise last  # pragma: no cover — loop always returns or raises


# ── DB sweep ────────────────────────────────────────────────────────────────

def _fetch_all_cases() -> list[dict]:
    """All non-deleted project cases: Id, TestName, RoleHandleStatus."""
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT Id, TestName, RoleHandleStatus "
            "FROM TestCaseEntity WHERE ProjectId = %s AND BaseIsDelete = 0 "
            "ORDER BY Id",
            (int(ProjectConfig.load(PROJECT).project_id or 0),),
            conn,
        )
        return [
            {
                "id": int(r[0]),
                "name": r[1] or "",
                "role_handle": (r[2] or "") or None,
            }
            for r in cursor.fetchall()
        ]
    finally:
        conn.close()


# ── scenario join ───────────────────────────────────────────────────────────

def _load_scenario_map() -> dict[str, str]:
    """case_name → scenario_id from the current generated file."""
    try:
        raw = json.loads(GENERATED_CASES_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out: dict[str, str] = {}
    for c in raw.get("cases") or []:
        name = str(c.get("case_name") or "")
        sid = str(c.get("scenario_id") or "")
        if name and sid:
            out[name] = sid
    return out


def _scenario_for(name: str, scenario_map: dict[str, str]) -> str:
    if name in scenario_map:
        return scenario_map[name]
    m = _SCENARIO_RE.search(name)
    return f"P{m.group(1)}" if m else ""


# ── verdict taxonomy v2 ─────────────────────────────────────────────────────

def _classify_normal(result: str, actual: str) -> str:
    """Verdict for a case WITHOUT the role-handle dualization marker.

    passed → ok_pass (denial signature ⇒ suspicious_pass_with_denial);
    failed → 403-family denial signature ⇒ environment_blocked, else
    fail_other; blocked → blocked_environment; nothing → not_run.
    """
    low = (actual or "").lower()
    denial = any(s in low for s in t9.DENIAL_SIGNATURES)
    if result == "passed":
        return "suspicious_pass_with_denial" if denial else "ok_pass"
    if result == "failed":
        hard_403 = any(
            s in low for s in ("403", "forbidden", "无权限", "权限不足")
        )
        return "environment_blocked" if (denial and hard_403) else "fail_other"
    if result == "blocked":
        return "blocked_environment"
    return "not_run"


def _classify_case(rec: dict, actual: str, history: dict | None) -> tuple[str, str]:
    """Returns (verdict, note) for one case. Role cases reuse the task9
    fix2 machinery verbatim; normal cases take the denial-signature map."""
    role_handle = rec.get("role_handle")
    result = (history or {}).get("result") or "not_run"
    if role_handle in ("role_wall", "role_privileged"):
        step_jsons = t9._fetch_step_actuals(rec["id"])
        guard_form = t9._fetch_wall_guard_form(rec["id"])
        verdict = t9.classify(
            {"result": result}, role_handle, actual,
            step_jsons=step_jsons, guard_form=guard_form,
            case_name=rec.get("name") or "",
        )
        note = "task9 fix2 step-evidence judging (reused)"
        return verdict, note
    return _classify_normal(result, actual), ""


# ── ledger build ────────────────────────────────────────────────────────────

def build_ledger() -> dict:
    cases = _fetch_all_cases()
    history_map = _fetch_run_results_once([c["id"] for c in cases])
    scenario_map = _load_scenario_map()

    rows: list[dict] = []
    for rec in cases:
        history = history_map.get(rec["id"])
        result = (history or {}).get("result") or "not_run"
        # Latest ActualResult (denial-signature source) — only when a run
        # exists; _fetch_actual_result returns "" otherwise.
        actual = _retry(t9._fetch_actual_result, rec["id"]) if history else ""
        verdict, note = _classify_case(rec, actual, history)

        row = {
            "id": rec["id"],
            "name": rec["name"],
            "scenario_id": _scenario_for(rec["name"], scenario_map),
            "role_handle": rec["role_handle"],
            "latest_db_result": result,
            "latest_history_id": (history or {}).get("history_id"),
            "result_time": str((history or {}).get("modify_time") or ""),
            "verdict": verdict,
            "verdict_source": (
                "task9_fix2_reused" if rec.get("role_handle") else "db_denial_map"
            ),
            "is_functional_pass": t9.is_functional_pass(verdict),
            "note": note,
        }

        # Anti-vacuous guard — only pass-family rows can flip to vacuous.
        if verdict in t9.FUNCTIONAL_PASS_VERDICTS:
            violation = t9._vacuous_violation_for_case(rec["id"])
            if violation and t9.apply_vacuous_guard(row, violation):
                row["verdict_source"] = "rejudge_vacuous_guard_v2"

        rows.append(row)

    verdict_summary = dict(sorted(Counter(r["verdict"] for r in rows).items()))
    by_scenario: dict[str, dict] = defaultdict(
        lambda: {"total": 0, "functional_pass": 0}
    )
    for r in rows:
        key = r["scenario_id"] or "(none)"
        by_scenario[key]["total"] += 1
        if r["is_functional_pass"]:
            by_scenario[key]["functional_pass"] += 1

    fault_rows = [r for r in rows if r["scenario_id"] in FAULT_SCENARIO_SIDS]
    journey_rows = [r for r in rows if r["scenario_id"] in JOURNEY_SCENARIO_SIDS]
    journey_skips = []
    try:
        journey_skips = json.loads(JOURNEY_SKIP_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass

    before_after = _before_after(rows, verdict_summary, len(fault_rows),
                                 len(journey_rows), journey_skips)

    return {
        "project": PROJECT,
        "generated_at": datetime.now().isoformat(),
        "taxonomy": "v2 (ok_pass / wall_held / environment_blocked / "
                    "vacuous / fail_other / ...; is_functional_pass only "
                    "for ok_pass)",
        "total": len(rows),
        "verdict_summary": verdict_summary,
        "functional_pass_count": sum(1 for r in rows if r["is_functional_pass"]),
        "by_scenario": dict(sorted(by_scenario.items())),
        "new_coverage": {
            "fault_injection_cases": len(fault_rows),
            "fault_injection_by_sid": dict(
                sorted(Counter(r["scenario_id"] for r in fault_rows).items())
            ),
            "journey_cases": len(journey_rows),
            "journey_skip_records": journey_skips,
        },
        "before_after": before_after,
        "cases": rows,
    }


def _before_after(
    rows: list[dict], verdict_summary: dict,
    fault_count: int, journey_count: int, journey_skips: list,
) -> dict:
    """Meeting-ready before/after comparison block."""
    after_total = len(rows) or 1
    after = {
        "total": len(rows),
        "functional_pass_rate": round(
            sum(1 for r in rows if r["is_functional_pass"]) / after_total, 4),
        "verdict_summary": verdict_summary,
    }
    before: dict = {"note": "sources missing — comparison partial"}
    try:
        old = json.loads(OLD_LEDGER_PATH.read_text(encoding="utf-8"))
        old_total = int(old.get("total") or 0) or 1
        before = {
            "source": f"task9_final_ledger.json ({old.get('generated_at', '')})",
            "scope": f"{old_total} role-handle cases",
            "verdict_summary": old.get("verdict_summary"),
            "functional_pass_rate": round(
                int(old.get("verdict_summary", {}).get("ok_pass", 0)) / old_total,
                4),
        }
    except Exception:
        pass
    try:
        pr = json.loads(PIPELINE_REPORT_PATH.read_text(encoding="utf-8"))
        pre = pr.get("precheck_summary") or {}
        before["single_number_pass_rate_source"] = (
            f"pipeline_run_report.json ({pr.get('run_timestamp', '')} "
            f"precheck, {pre.get('total_cases_prechecked', '?')} cases)"
        )
        before["single_number_pass_rate"] = pre.get("pass_rate")
    except Exception:
        pass
    return {
        "before": before,
        "after": after,
        "narrative": (
            "单一通过率 → 分解通过率：功能通过 / 权限墙成立 / 环境封锁 / "
            "空洞通过 / 真实失败 分列；新增故障注入覆盖 "
            f"{fault_count} 例 (P56-P59)，旅程 {journey_count} 例 "
            f"({len(journey_skips)} 个候选页对被合规门控跳过，详见 "
            "journey_skip_records.json)"
        ),
    }


# ── CLI ─────────────────────────────────────────────────────────────────────

def _print_summary(ledger: dict) -> None:
    print(f"total cases: {ledger['total']}")
    for v, n in ledger["verdict_summary"].items():
        print(f"  {v}: {n}")
    fp = ledger["functional_pass_count"]
    print(f"functional pass: {fp}/{ledger['total']} "
          f"({fp / max(ledger['total'], 1):.1%})")
    print(f"new coverage: fault_injection="
          f"{ledger['new_coverage']['fault_injection_cases']} "
          f"journey={ledger['new_coverage']['journey_cases']} "
          f"journey_skips={len(ledger['new_coverage']['journey_skip_records'])}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Task 6: full-project final ledger (verdict taxonomy v2)")
    parser.add_argument(
        "--report-only", action="store_true",
        help="print the summary of the EXISTING ledger file (no DB sweep)")
    args = parser.parse_args()

    if args.report_only:
        if not OUT_PATH.exists():
            print(f"ledger not found: {OUT_PATH}", file=sys.stderr)
            return 1
        _print_summary(json.loads(OUT_PATH.read_text(encoding="utf-8")))
        return 0

    ledger = build_ledger()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(ledger, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8")
    print(f"ledger written -> {OUT_PATH}")
    _print_summary(ledger)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
