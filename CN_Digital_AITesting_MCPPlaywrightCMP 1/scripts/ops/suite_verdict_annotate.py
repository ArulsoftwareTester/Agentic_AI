"""Suite-wide five-bucket verdict annotation.

Re-scopes the task9 verdict taxonomy from the 115-case harness batch ledger
(task9_final_ledger.json, 2026-09-11) to the CURRENT platform UI suite: for
EVERY alive case with a history row in the suite — the same
latest-row-per-(TestCaseId, EnvironmentId, SuiteId) scope as
fetch_platform_execution.py — it classifies the latest outcome and writes
``notes/<project>/harness/suite_final_ledger.json`` with the same case-row
schema as task9_final_ledger.json. The overview packager prefers this
ledger when present (packager.py falls back to the task9 ledger).

Classification reuses the task9 classifier + anti-vacuous guard verbatim
(analysis layer only — historical DB rows are never modified):

  role_wall        → task9.fix2 step-evidence / denial rules (classify),
                     plus the schema-drift guard: a WALL_BROKEN with no
                     broken-shaped step evidence (no negated/matched_count
                     verify row — only positive-flow payloads) came from
                     the legacy "passed + no denial" fallback, not from
                     conclusive marker-found evidence → downgraded to
                     ``wall_artifact_review`` (rerun needed)
  role_privileged  → task9 RunResult + denial rules (classify), plus the
                     anti-vacuous guard on ok_pass (delete-flow negative
                     verify without a row-existence precondition)
  general (other)  → pass + vacuous violation = ``vacuous``;
                     pass                     = ``ok_pass``;
                     fail + denial signature  = ``fail_rbac_denial`` with
                     disposition ``environment_blocked_rbac`` (RBAC wall in
                     a non-wall case — environment, not case defect);
                     fail otherwise           = ``fail_other``
  not_run/cancelled/blocked → ``not_run`` family (other bucket)

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python scripts/ops/suite_verdict_annotate.py                 # annotate
    python scripts/ops/suite_verdict_annotate.py --suite-id X --environment-id Y
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO_ROOT / "scripts"
_OPS_DIR = Path(__file__).resolve().parent
for _p in (str(_SCRIPTS), str(_OPS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from semantic_harness._00_config.project_config import ProjectConfig  # noqa: E402
from semantic_harness._90_pipeline import case_importer as ci  # noqa: E402
import task9_batch_validate as task9  # noqa: E402

PROJECT = "dealforce"
OUT_PATH = (
    _REPO_ROOT / "notes" / "dealforce" / "harness" / "suite_final_ledger.json"
)
PLATFORM_SNAPSHOT = (
    _REPO_ROOT / "notes" / "dealforce" / "harness"
    / "platform_execution_summary.json"
)

# TestCaseRunHistoryEntity.RunResult is an int C# enum — same mapping as
# drift_recovery._RUN_RESULT_MAP.
_RUN_RESULT_MAP = {
    0: "not_run", 1: "passed", 2: "failed", 3: "cancelled", 4: "blocked",
}

# Latest row per (TestCaseId, EnvironmentId, SuiteId) — verbatim from
# fetch_platform_execution.LATEST_ROW_FILTER so the annotation scope is
# byte-identical to the overview platform snapshot.
_LATEST_ROW_FILTER = (
    "h.Id = (SELECT TOP 1 x.Id FROM TestCaseRunHistoryEntity x "
    "WHERE x.TestCaseId = h.TestCaseId "
    "AND x.EnvironmentId = h.EnvironmentId "
    "AND x.SuiteId = h.SuiteId "
    "ORDER BY x.BaseModifyTime DESC, x.Id DESC)"
)


def classify_general(
    result: str,
    actual: str,
    vacuous_violation: Optional[str],
) -> Tuple[str, Optional[str]]:
    """Analysis-layer verdict for ONE general (non-role-handle) case.

    Returns (verdict, disposition). Pure function — DB reads happen in the
    caller so this stays unit-testable.

    A pass is functional (ok_pass) unless the anti-vacuous guard flags a
    delete-flow negative verify without a row-existence precondition —
    that pass proves nothing (vacuous). A failure carrying a denial
    signature (403/forbidden/…) is the environment RBAC wall surfacing in
    a non-wall case: disposition environment_blocked_rbac (matches the
    task9 P2-privileged convention), verdict fail_rbac_denial.
    """
    if result in ("not_run", "cancelled", "blocked", ""):
        return result or "not_run", None
    if result == "passed":
        if vacuous_violation:
            return task9.VACUOUS_VERDICT, None
        return "ok_pass", None
    # failed
    denial = any(s in (actual or "").lower() for s in task9.DENIAL_SIGNATURES)
    if denial:
        return (
            "fail_rbac_denial",
            "environment_blocked_rbac (RBAC wall in a non-wall case: write "
            "denied by the environment account, not a case defect)",
        )
    return "fail_other", None


def _decode_db_text(raw: Any) -> str:
    """Base64-decode a platform text column when needed (task9 pattern)."""
    text = str(raw) if raw else ""
    if text and not text.lstrip().startswith("{"):
        try:
            decoded = base64.b64decode(text, validate=True).decode(
                "utf-8", errors="replace",
            )
            if decoded.strip():
                text = decoded
        except Exception:
            pass
    return text


def _fetch_suite_rows(suite_id: int, environment_id: int) -> List[Dict[str, Any]]:
    """Latest history row per alive suite case + the case's role handle."""
    conn = ci._get_connection(ci.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        ci._execute(
            cursor,
            "SELECT h.TestCaseId, h.TestName, h.RunResult, h.ActualResult, "
            "h.FailureCategory, h.Id, t.RoleHandleStatus "
            "FROM TestCaseRunHistoryEntity h "
            "JOIN TestCaseEntity t ON t.Id = h.TestCaseId "
            "WHERE h.EnvironmentId = %s AND h.SuiteId = %s "
            "AND ISNULL(t.BaseIsDelete, 0) = 0 "
            f"AND {_LATEST_ROW_FILTER} "
            "ORDER BY h.TestCaseId",
            (int(environment_id), int(suite_id)),
            conn,
        )
        return [
            {
                "case_id": int(r[0]),
                "name": r[1],
                "result": _RUN_RESULT_MAP.get(
                    int(r[2] or 0), str(r[2]),
                ),
                "actual": _decode_db_text(r[3]),
                "failure_category": r[4],
                "history_id": int(r[5]) if r[5] else None,
                "role_handle": r[6],
            }
            for r in cursor.fetchall()
        ]
    finally:
        conn.close()


def _resolve_targets(args: argparse.Namespace) -> Tuple[int, int]:
    """suite/env resolution: CLI → platform snapshot → ci resolvers."""
    suite_id = args.suite_id
    environment_id = args.environment_id
    if suite_id is None or environment_id is None:
        snap: Dict[str, Any] = {}
        if PLATFORM_SNAPSHOT.exists():
            try:
                snap = json.loads(
                    PLATFORM_SNAPSHOT.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                snap = {}
        suite_id = suite_id if suite_id is not None else snap.get("suite_id")
        environment_id = (
            environment_id
            if environment_id is not None
            else snap.get("environment_id")
        )
    if suite_id is None or environment_id is None:
        conn = ci._get_connection(ci.DEFAULT_CONN_STR)
        try:
            pid = int(ProjectConfig.load(PROJECT).project_id or 0)
            suite_id = suite_id or ci.resolve_default_suite_id(conn, pid)
            environment_id = (
                environment_id
                or ci.resolve_project_environment_id(conn, pid)
            )
        finally:
            conn.close()
    return int(suite_id), int(environment_id)


def _has_broken_step_evidence(step_jsons: Optional[List[Dict[str, Any]]]) -> bool:
    """True when ANY step row carries broken-SHAPED wall evidence — the only
    shapes from which task9's ``_wall_step_verdict`` can legitimately return
    WALL_BROKEN:

      - marker found under negation: negated/expected-false verify with
        matched_count > 0 (negative-guard break), or
      - a FAILED negated verify (survival-guard break: the row vanished).

    Probed 2026-09-14: the 46 WALL_BROKEN suite rows carry positive-flow
    verify payloads instead (cell_card_row_reresolve / disappears /
    row_text_contains — no negated, no matched_count), so their WALL_BROKEN
    necessarily came from the legacy ``passed + no denial`` fallback — a
    schema artifact of the platform recorder, not observed marker-found
    evidence.
    """
    for j in step_jsons or []:
        if not isinstance(j, dict):
            continue
        status = str(j.get("status") or "").lower()
        verified = j.get("verified")
        verified = verified if isinstance(verified, dict) else {}
        hint = j.get("intent_hint")
        hint = hint if isinstance(hint, dict) else {}
        matched = verified.get("matched_count", j.get("matched_count"))
        matched = int(matched) if isinstance(matched, (int, float)) else None
        negated = verified.get("negated") is True
        expected_false = (
            hint.get("expected") is False or verified.get("expected") is False
        )
        if negated and status == "failed":
            return True
        if (negated or expected_false) and matched is not None and matched > 0:
            return True
    return False


def annotate_case(
    rec: Dict[str, Any],
    runtime_steps: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """One suite row → one ledger case row (task9_final_ledger schema).

    role_wall / role_privileged go through task9.classify (step evidence
    first, denial fallback); general cases go through classify_general plus
    the anti-vacuous guard (guard runs DB reads only when the row passed).
    """
    role = (rec.get("role_handle") or "").strip()
    case_id = rec["case_id"]
    result = rec["result"]
    actual = rec.get("actual") or ""
    name = rec.get("name") or ""
    verdict: Optional[str] = None
    disposition: Optional[str] = None
    note = ""
    vacuous_violation: Optional[str] = None

    if role == "role_wall":
        guard_form = task9._fetch_wall_guard_form(case_id)
        step_jsons = runtime_steps
        if step_jsons is None:
            step_jsons = task9._fetch_step_actuals(case_id)
        verdict = task9.classify(
            {"result": result}, "role_wall", actual,
            step_jsons, guard_form, name,
        )
        # Schema-drift guard (2026-09-14): positive-flow verify payloads
        # (cell_card_row_reresolve / disappears / row_text_contains) carry no
        # wall-guard polarity fields, so task9.classify could only have
        # reached WALL_BROKEN via the legacy "passed + no denial" fallback —
        # the wall question is unanswered, not answered "broken". Downgrade
        # to the not-attributable review verdict (same bucket family as the
        # mangled-TSC artifact) instead of firing a false safety alarm.
        if verdict == "WALL_BROKEN" and not _has_broken_step_evidence(
                step_jsons):
            verdict = "wall_artifact_review"
            disposition = (
                "wall_schema_drift (no wall-guard polarity evidence on any "
                "step — no negated/matched_count verify rows; WALL_BROKEN "
                "came from the legacy pass+no-denial fallback, not "
                "conclusive marker-found evidence; rerun needed)"
            )
    elif role == "role_privileged":
        verdict = task9.classify(
            {"result": result}, "role_privileged", actual,
        )
        if verdict == "fail_403_denial":
            disposition = (
                "environment_blocked_rbac (privileged verify failed on the "
                "environment 403 — needs_role_evidence, not a case defect)"
            )
        if verdict == "ok_pass":
            # Anti-vacuous guard (same as general cases): a privileged pass
            # whose delete-flow negative verify lacked a row-existence
            # precondition proves nothing.
            vacuous_violation = task9._vacuous_violation_for_case(
                case_id, runtime_steps,
            )
            if vacuous_violation:
                verdict = task9.VACUOUS_VERDICT
    else:
        if result == "passed":
            vacuous_violation = task9._vacuous_violation_for_case(
                case_id, runtime_steps,
            )
        verdict, disposition = classify_general(
            result, actual, vacuous_violation,
        )

    is_functional = task9.is_functional_pass(verdict)
    if vacuous_violation:
        note = task9.VACUOUS_NOTE

    return {
        "id": case_id,
        "name": name,
        "role": None,
        "role_handle": role or None,
        "platform_result": result,
        "failure_category": rec.get("failure_category"),
        "latest_history_id": rec.get("history_id"),
        "verdict": verdict,
        "verdict_source": "suite_annotate",
        "disposition": disposition,
        "note": note,
        "vacuous_violation": vacuous_violation,
        "is_functional_pass": is_functional,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite-id", type=int, default=None)
    parser.add_argument("--environment-id", type=int, default=None)
    args = parser.parse_args()

    suite_id, environment_id = _resolve_targets(args)
    print(f"[suite-annotate] suite={suite_id} env={environment_id}")

    rows = _fetch_suite_rows(suite_id, environment_id)
    print(f"[suite-annotate] {len(rows)} alive suite cases (latest row each)")

    cases: List[Dict[str, Any]] = []
    verdict_counts: Dict[str, int] = {}
    functional = 0
    for rec in rows:
        row = annotate_case(rec)
        cases.append(row)
        verdict_counts[row["verdict"]] = (
            verdict_counts.get(row["verdict"], 0) + 1
        )
        if row["is_functional_pass"]:
            functional += 1

    ledger = {
        "project": PROJECT,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": (
            f"platform DB suite {suite_id} (env {environment_id}) — latest "
            "TestCaseRunHistoryEntity row per (TestCaseId, EnvironmentId, "
            "SuiteId), alive cases only; task9 classifier + anti-vacuous "
            "guard v2 + wall schema-drift guard applied report-layer only "
            "(DB rows never modified)"
        ),
        "suite_id": suite_id,
        "environment_id": environment_id,
        "total": len(cases),
        "functional_pass_count": functional,
        "functional_pass_rate": (
            round(functional / len(cases), 4) if cases else None
        ),
        "verdict_summary": dict(sorted(verdict_counts.items())),
        "cases": cases,
    }
    OUT_PATH.write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(f"[suite-annotate] ledger → {OUT_PATH}")
    print(f"[suite-annotate] verdicts: {ledger['verdict_summary']}")
    print(
        f"[suite-annotate] functional pass {functional}/{len(cases)} "
        f"({ledger['functional_pass_rate']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
