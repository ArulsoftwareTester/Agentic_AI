"""Task 9 (role-aware-case-execution-matrix-v2): batch validation of the
regenerated role-handle cases (wall + privileged).

Spec requirement ("批次验证"): enqueue ALL role-handle cases
(``RoleHandleStatus IN ('role_wall','role_privileged')``) for the project,
poll until every case settles, then reconcile:

  - privileged  → RunResult passed AND no denial signature in ActualResult
    (a 403 under the privileged account = forensics/account-resolution
    false-failure — the exact regression this spec exists to prevent);
  - wall        → the executor records the raw outcome; the negative
    expectation is judged HERE (analysis layer — there is no executor-side
    wall rewriting): failure + denial signature = the 权限墙 held (correct),
    pass + no denial = WALL_BROKEN alarm (安全级发现).

Long-running by design (118 cases × minutes each): the poll loop writes an
incremental progress JSON after every round so the batch can be inspected
or re-reported at any time via ``--report-only``.

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python scripts/ops/task9_batch_validate.py                     # full run
    python scripts/ops/task9_batch_validate.py --deadline-hours 8
    python scripts/ops/task9_batch_validate.py --report-only       # re-report
    python scripts/ops/task9_batch_validate.py --rejudge           # fix2 rejudge
    python scripts/ops/task9_batch_validate.py --annotate-ledger   # Task 2 P2:
        # retroactive anti-vacuous annotation of task9_final_ledger.json
        # (report-layer only — historical DB RunResult rows are NOT modified)
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe.role_api_client import RoleApiClient
from semantic_harness._48_action_handlers.helpers.step_builder import (
    is_row_existence_precondition,
    row_existence_token,
    validate_negative_verify_guard,
)
from semantic_harness._90_pipeline import case_importer
from semantic_harness._90_pipeline.drift_recovery import (
    _baseline_history_ids,
    _fetch_run_results_once,
    _is_fresh_row,
)

PROJECT = "dealforce"
ENV_ID = 1013449654450266112
# Library run-status badges are SUITE-SCOPED: GetDisplayStatusBatch filters
# RunHistory by (TestCaseId, EnvironmentId, SuiteId) and the suite view passes
# SuiteId=@SuiteId. Enqueue without SuiteId lands rows at SuiteId=0 → the batch
# runs execute fine but the UI shows no run result under any suite. Pass the
# project's Library suite so results are visible where the user looks.
SUITE_ID = 1013451009919295488  # "Test" suite (dealforce Library)
OUT_PATH = (
    _REPO_ROOT / "notes" / "dealforce" / "harness" / "task9_batch_report.json"
)
LEDGER_PATH = (
    _REPO_ROOT / "notes" / "dealforce" / "harness" / "task9_final_ledger.json"
)
POLL_INTERVAL_SEC = 60
TERMINAL_RESULTS = ("passed", "failed", "blocked")
# Same signature set as task7_run_privileged.py (consistency over cleverness).
DENIAL_SIGNATURES = ("403", "forbidden", "无权限", "权限不足", "denied",
                     "permission")


def _fetch_role_cases() -> list[dict]:
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT Id, TestName, RoleId, RoleHandleStatus "
            "FROM TestCaseEntity WHERE ProjectId = %s AND BaseIsDelete = 0 "
            "AND RoleHandleStatus IN ('role_wall','role_privileged') "
            "ORDER BY Id",
            (int(ProjectConfig.load(PROJECT).project_id or 0),),
            conn,
        )
        return [
            {"id": int(r[0]), "name": r[1], "role": r[2], "status": r[3]}
            for r in cursor.fetchall()
        ]
    finally:
        conn.close()


def _fetch_actual_result(case_id: int) -> str:
    """Latest history row's ActualResult (base64-decoded when needed)."""
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT TOP 1 ActualResult FROM TestCaseRunHistoryEntity "
            "WHERE TestCaseId = %s ORDER BY Id DESC",
            (case_id,),
            conn,
        )
        row = cursor.fetchone()
        actual = str(row[0]) if row and row[0] else ""
        if actual and not actual.lstrip().startswith("{"):
            try:
                decoded = base64.b64decode(actual, validate=True).decode(
                    "utf-8", errors="replace",
                )
                if decoded.strip():
                    actual = decoded
            except Exception:
                pass
        return actual
    finally:
        conn.close()


def classify(
    rec: dict,
    role_handle: str,
    actual: str,
    step_jsons: list | None = None,
    guard_form: str | None = None,
    case_name: str = "",
) -> str:
    """Analysis-layer verdict for ONE settled case.

    Privileged path unchanged (RunResult + denial signature).

    Wall path — fix2 step-evidence semantics (task9b): the raw pass/fail of
    a wall case is NOT the verdict. The decoded per-step evidence
    (TestCaseRunResultEntity, universal_verify_executor rows) decides:

      - negative guard ("no row containing '<marker>'"): absence observed
        (negated pass with matched_count=0, or the legacy positive-visibility
        engine failing with "should be visible but is not visible") =
        the write did NOT land → ``wall_held`` (sign-corrected);
      - the forbidden marker FOUND/visible under the wall account =
        ``WALL_BROKEN`` (safety alarm, highest priority);
      - survival guard ("at least 1 row containing '<marker>'" — P3 delete
        wall): row still present = ``wall_held``;
      - mangled whole-table filter verify ("verify 'table' table" →
        FILTER_MISMATCH) = ``wall_artifact_review`` (not attributable —
        standardization artifact, rerun needed);
      - P19 "Error State" family: no write assertion by design (task9b) →
        a bare pass under the wall account is ``wall_neutral``, never
        WALL_BROKEN;
      - no conclusive step evidence → legacy denial-based rules.
    """
    denial = any(s in actual.lower() for s in DENIAL_SIGNATURES)
    result = rec.get("result")
    if role_handle == "role_privileged":
        if result == "passed" and not denial:
            return "ok_pass"
        if result == "passed":
            return "suspicious_pass_with_denial"
        if denial:
            return "fail_403_denial"
        return "fail_other"
    # role_wall — step evidence first (fix2), denial fallback second.
    if step_jsons:
        wall = _wall_step_verdict(step_jsons, guard_form)
        if wall:
            return wall
    if result == "passed" and not denial and _is_neutral_wall_family(case_name):
        return "wall_neutral"
    if result == "failed" and denial:
        return "wall_denied_ok"
    if result == "passed" and not denial:
        return "WALL_BROKEN"
    if result == "passed":
        return "wall_pass_with_denial_review"
    return "wall_fail_other_review"


# Spec: add-journey-e2e-cases-project-overview-verdict-taxonomy (Task 1, P1).
# A verdict represents a GENUINE functional pass ONLY when the case actually
# exercised its write/verify path and passed it. Everything else — wall
# conclusions (wall_held / wall_neutral / wall_denied_ok / artifact reviews),
# environment blocks, vacuous passes, alarms (WALL_BROKEN), failures and
# not_run — must NOT be counted as functional pass. Existing verdict strings
# are unchanged; this is an additional output dimension only.
FUNCTIONAL_PASS_VERDICTS = frozenset({"ok_pass"})


def is_functional_pass(verdict: str | None) -> bool:
    """True ONLY for verdicts that represent a genuine functional pass.

    Per the P1 verdict taxonomy: ok_pass → true; wall_held / wall_neutral /
    environment_blocked / vacuous / WALL_BROKEN / wall_artifact_review and
    every fail_*/review/suspicious/not_run verdict → false.
    """
    return verdict in FUNCTIONAL_PASS_VERDICTS


def _is_neutral_wall_family(case_name: str) -> bool:
    """P19 'Error State' wall cases assert no write outcome (task9b): the
    scenario exercises an empty-fill error state, so a pass under the wall
    account carries no wall signal — it can neither hold nor break the wall.
    """
    name = (case_name or "").lower()
    return "error state" in name or "(p19)" in name


# ── fix2 wall step-evidence judging ──────────────────────────────────────────

_NEG_GUARD_PAT = "no row containing"
_SURVIVAL_GUARD_PAT = "at least 1 row containing"


def _fetch_tsc_steps(case_id: int) -> list:
    """Decoded TestStepComplete step list for a case ([] when missing or
    undecodable)."""
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT TOP 1 TestStepComplete FROM TestCaseEntity "
            "WHERE Id = %s",
            (case_id,),
            conn,
        )
        row = cursor.fetchone()
    finally:
        conn.close()
    raw = str(row[0]) if row and row[0] else ""
    if raw and not raw.lstrip().startswith(("{", "[")):
        try:
            raw = base64.b64decode(raw, validate=True).decode(
                "utf-8", errors="replace",
            )
        except Exception:
            return []
    try:
        return (json.loads(raw) or {}).get("steps") or []
    except Exception:
        return []


def _fetch_wall_guard_form(case_id: int) -> str | None:
    """Classify the case's wall-guard step TEXT from TestStepComplete.

    Returns "negative" | "survival" | None (no/mangled guard text).
    """
    steps = _fetch_tsc_steps(case_id)
    text = " ".join(str(s.get("action") or "") for s in steps
                    if isinstance(s, dict)).lower()
    if _NEG_GUARD_PAT in text:
        return "negative"
    if _SURVIVAL_GUARD_PAT in text:
        return "survival"
    return None


def _fetch_step_actuals(case_id: int) -> list:
    """Decoded per-step ActualResult JSON of the case's LATEST run.

    TestCaseRunResultEntity holds one row per executed step (keyed by
    RunGuid); rows with an empty ActualResult are bookkeeping rows. Only
    JSON-object payloads are returned.
    """
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT TOP 1 RunGuid FROM TestCaseRunResultEntity "
            "WHERE BaseIsDelete = 0 AND TestCaseId = %s ORDER BY Id DESC",
            (case_id,),
            conn,
        )
        row = cursor.fetchone()
        run_guid = str(row[0]) if row and row[0] else ""
        if not run_guid:
            return []
        case_importer._execute(
            cursor,
            "SELECT ActualResult FROM TestCaseRunResultEntity "
            "WHERE BaseIsDelete = 0 AND TestCaseId = %s AND RunGuid = %s "
            "ORDER BY Id ASC",
            (case_id, run_guid),
            conn,
        )
        raw_rows = [r[0] for r in cursor.fetchall()]
    finally:
        conn.close()
    out: list = []
    for raw in raw_rows:
        text = str(raw or "")
        if not text:
            continue
        if not text.lstrip().startswith("{"):
            try:
                text = base64.b64decode(text, validate=True).decode(
                    "utf-8", errors="replace",
                )
            except Exception:
                continue
        try:
            parsed = json.loads(text)
        except Exception:
            continue
        if isinstance(parsed, dict):
            out.append(parsed)
    return out


def _wall_step_verdict(step_jsons: list, guard_form: str | None) -> str | None:
    """fix2 verdict from decoded step evidence (see classify docstring).

    Priority: WALL_BROKEN > wall_held > wall_artifact_review. Returns None
    when no step is conclusive (caller falls back to denial-based rules).
    """
    broken = False
    held = False
    artifact = False
    # task9d (2026-09-11): when the case-level guard text match failed
    # (older standardizer mangled the TSC — e.g. "Verify no row containing
    # 'X' appears" persisted as "verify 'X' row"), derive the guard form
    # from the STEP-LEVEL hint polarity instead. The hint layer preserved
    # expected=false while the TSC text lost the phrase, so 15 P10 wall
    # cases fell into the inconclusive else-branch and landed in
    # wall_fail_other_review despite conclusive evidence.
    if guard_form is None:
        for j in step_jsons:
            if not isinstance(j, dict):
                continue
            h = j.get("intent_hint")
            if not isinstance(h, dict):
                continue
            a = h.get("assertion")
            a = a if isinstance(a, dict) else {}
            if (h.get("expected") is False or a.get("expected") is False
                    or h.get("negated") is True):
                guard_form = "negative"
                break
            if str(a.get("operator") or "").strip().lower() == "row_count":
                guard_form = "survival"
                break
    for j in step_jsons:
        if not isinstance(j, dict):
            continue
        status = str(j.get("status") or "").lower()
        if status not in ("passed", "failed"):
            continue
        hint = j.get("intent_hint")
        hint = hint if isinstance(hint, dict) else {}
        expected = hint.get("expected")
        root = str(j.get("_root_cause") or "").upper()
        err = str(j.get("error") or "").lower()
        verified = j.get("verified")
        verified = verified if isinstance(verified, dict) else {}
        matched = verified.get("matched_count", j.get("matched_count"))
        matched = int(matched) if isinstance(matched, (int, float)) else None
        negated = verified.get("negated")
        target_type = str(hint.get("target_type") or "").lower()
        label = str(hint.get("label") or "").strip().lower()

        # Standardization artifact: the marker leaked into whole-table filter
        # semantics ("verify 'table' table") — not attributable (task9b P3).
        if root == "FILTER_MISMATCH" and target_type == "table" \
                and label in ("", "table"):
            artifact = True
            continue

        if guard_form == "negative":
            if status == "passed" and (negated is True or expected is False):
                if matched is None or matched == 0:
                    held = True  # absence observed, negative intent honored
                else:
                    broken = True  # forbidden marker found while negated
            elif status == "failed" and expected is False \
                    and matched is not None and matched > 0:
                broken = True
            elif status == "failed" \
                    and "should be visible but is not visible" in err \
                    and expected is not True:
                # Legacy engine path: the negative intent executed as a
                # positive visibility check — the observed absence IS the
                # wall-held outcome (task9b P10 sign inversion).
                held = True
        elif guard_form == "survival":
            if status == "passed" and negated is not True \
                    and (matched is None or matched > 0):
                held = True  # row still present → delete was rejected
            elif status == "failed" and negated is True:
                broken = True  # a negated survival check passing would be odd;
                # failing a negated survival check means the row vanished
        else:
            # Guard text lost (mangled TSC): only the unmistakable signals
            # are safe here — a negated verify that observed absence, or a
            # filter artifact.
            if status == "passed" and (negated is True or expected is False) \
                    and (matched is None or matched == 0):
                held = True

    if broken:
        return "WALL_BROKEN"
    if held:
        return "wall_held"
    if artifact:
        return "wall_artifact_review"
    return None


# ── Task 2 (Phase P2): rejudge-side anti-vacuous guard ──────────────────────
# The generation side (step_builder.validate_negative_verify_guard) now
# inserts a row-existence precondition (matched_count>0) before delete-flow
# negative verifies. The rejudge side re-applies the SAME guard retroactively
# over already-recorded cases — REPORT-LAYER ONLY: verdicts in the batch
# report / final ledger are re-labeled; historical DB RunResult rows are
# never modified.

# Rejudge-only verdict string (additive; classify() never emits it — the
# pinned classifier vocabulary is unchanged). Vacuous = a pass that proves
# nothing: its delete-flow negative verify also passes when the row never
# existed, because no preceding precondition observed the token's existence.
VACUOUS_VERDICT = "vacuous"
VACUOUS_NOTE = "negative verify lacked precondition (anti-vacuous guard v2)"

# task9d mangled-TSC form: the older standardizer persisted "Verify no row
# containing 'X' appears in the table" as "verify 'X' row" (see
# _wall_step_verdict) — the text guard then sees no negative verify at all.
_MANGLED_NEG_VERIFY_RE = re.compile(
    r"^verify\s+'([^']+)'\s+row$", re.IGNORECASE,
)


def _is_delete_flow_steps(steps: list) -> bool:
    """True when the step list is a delete-style flow — the generation-side
    guard's scope (step_builder.py: P3/P51/P55). A negative verify asserting
    a PRE-EXISTING token's absence is vacuous without a precondition; the
    negative verifies of create/edit flows assert a to-be-created value's
    absence and are meaningful without one (out of scope here)."""
    return any(
        "delete" in str(s.get("action") or "").lower()
        for s in steps if isinstance(s, dict)
    )


def vacuous_guard_violation(steps: list) -> str | None:
    """Anti-vacuous guard over a decoded TestStepComplete step list.

    Returns the violation string, or None when every delete-flow negative
    verify is preceded by a row-existence precondition for the SAME token.

    Layer 1 — text parity with the generation-side guard
    (step_builder.validate_negative_verify_guard) for well-formed TSCs.
    Layer 2 — mangled-TSC fallback (task9d form above): the mangled
    table-level verify does NOT count as the token precondition — runtime
    evidence (run 1018175678689845248) shows it only observed the
    whole-table count, never the token itself.
    """
    if not steps or not _is_delete_flow_steps(steps):
        return None
    violation = validate_negative_verify_guard(steps)
    if violation:
        return violation
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        m = _MANGLED_NEG_VERIFY_RE.match(str(step.get("action") or "").strip())
        if not m:
            continue
        token = m.group(1)
        guarded = any(
            is_row_existence_precondition(str(p.get("action") or ""))
            and row_existence_token(str(p.get("action") or "")) == token
            for p in steps[:i] if isinstance(p, dict)
        )
        if not guarded:
            return (
                f"step {step.get('step_no')}: delete-flow negative verify "
                f"(mangled TSC form) for token {token!r} has no preceding "
                f"row-existence precondition (matched_count>0)"
            )
    return None


def _runtime_absence_without_precondition(step_jsons: list) -> str | None:
    """Runtime observed-absence fallback (mangled TSCs that lost the verify
    phrasing entirely): a PASSED negated verify with matched_count=0 and NO
    earlier PASSED positive match means the token's existence was never
    observed — the subsequent absence proves nothing (the vacuous-pass shape
    behind the P3-Delete-Privileged caveat rows)."""
    saw_positive = False
    for j in step_jsons:
        if not isinstance(j, dict):
            continue
        if str(j.get("status") or "").lower() != "passed":
            continue
        verified = j.get("verified")
        verified = verified if isinstance(verified, dict) else {}
        matched = verified.get("matched_count", j.get("matched_count"))
        if verified.get("negated") is True:
            if matched == 0 and not saw_positive:
                return (
                    "delete-flow absence observed (negated pass, "
                    "matched_count=0) with no earlier observed token "
                    "existence — vacuous negative verify"
                )
        elif isinstance(matched, (int, float)) and int(matched) > 0:
            saw_positive = True
    return None


def _vacuous_violation_for_case(
    case_id: int, runtime_steps: list | None = None,
) -> str | None:
    """Anti-vacuous guard violation for ONE case (DB reads only — this
    channel never writes to the DB).

    Layer 1+2 run over the decoded TestStepComplete steps (pure text); the
    runtime observed-absence fallback runs over the case's latest per-step
    evidence when the TSC text is mangled beyond recognition.
    """
    steps = _fetch_tsc_steps(case_id)
    violation = vacuous_guard_violation(steps)
    if violation:
        return violation
    if not steps or not _is_delete_flow_steps(steps):
        return None
    if runtime_steps is None:
        runtime_steps = _fetch_step_actuals(case_id)
    return _runtime_absence_without_precondition(runtime_steps)


def apply_vacuous_guard(row: dict, violation: str | None) -> bool:
    """Annotate ONE report/ledger row with the vacuous rejudge verdict.

    Vacuous semantics (P1 taxonomy): a PASS that proves nothing. Only
    pass-family rows flip (ok_pass → vacuous); non-pass rows keep their
    verdict — they never counted as functional pass anyway. Returns True
    when the row was annotated (idempotent: already-annotated rows skip).
    """
    if not violation or row.get("verdict") not in FUNCTIONAL_PASS_VERDICTS:
        return False
    row["pre_vacuous_verdict"] = row["verdict"]
    row["verdict"] = VACUOUS_VERDICT
    row["is_functional_pass"] = is_functional_pass(VACUOUS_VERDICT)
    row["vacuous_violation"] = violation
    if "verdict_source" in row:
        row["verdict_source"] = "rejudge_vacuous_guard_v2"
    note = str(row.get("note") or "")
    if VACUOUS_NOTE not in note:
        row["note"] = f"{note}; {VACUOUS_NOTE}" if note else VACUOUS_NOTE
    return True


def _write_report(payload: dict) -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )


def _summary(cases: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for c in cases:
        counts[c.get("verdict") or "not_run"] = (
            counts.get(c.get("verdict") or "not_run", 0) + 1
        )
    return counts


def report_only() -> int:
    payload = json.loads(OUT_PATH.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    counts = _summary(cases)
    print(f"[report] {OUT_PATH} cases={len(cases)}")
    for k in sorted(counts):
        print(f"  {k}: {counts[k]}")
    return 0


def rejudge_only() -> int:
    """Re-run fix2 wall judging over the EXISTING report (no enqueue).

    Task 9b: the raw report was produced with the pre-fix2 judging semantics
    (``pass + no denial = WALL_BROKEN``) while the executor ran standardized
    canonical steps. This mode re-decodes the per-step evidence and re-labels
    every settled role_wall row with the fix2 step-evidence semantics.
    """
    payload = json.loads(OUT_PATH.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    changed = 0
    judged = 0
    vacuous_annotated = 0
    for c in cases:
        if (c.get("status") or c.get("role_handle")) != "role_wall":
            continue
        result = c.get("result")
        if result not in TERMINAL_RESULTS:
            continue
        actual = _fetch_actual_result(c["id"])
        steps = _fetch_step_actuals(c["id"])
        guard = _fetch_wall_guard_form(c["id"])
        old = c.get("verdict")
        new = classify({"result": result}, "role_wall", actual, steps, guard,
                       c.get("name") or "")
        c["verdict"] = new
        c["is_functional_pass"] = is_functional_pass(new)
        c["guard_form"] = guard
        c["denial"] = any(s in actual.lower() for s in DENIAL_SIGNATURES)
        # Task 2 (P2): anti-vacuous guard — a pass-family verdict whose
        # delete-flow negative verify lacked its row-existence precondition
        # is vacuous (report-layer flip; DB RunResult rows untouched).
        if apply_vacuous_guard(c, _vacuous_violation_for_case(c["id"], steps)):
            vacuous_annotated += 1
        judged += 1
        if old != c["verdict"]:
            changed += 1
    # P1: every case row carries is_functional_pass (backfill rows the
    # rejudge loop did not touch, e.g. privileged / unsettled).
    for c in cases:
        if "is_functional_pass" not in c:
            c["is_functional_pass"] = is_functional_pass(c.get("verdict"))
    counts = _summary(cases)
    payload["summary"] = counts
    payload["rejudged_at"] = datetime.now().isoformat(timespec="seconds")
    _write_report(payload)
    print(f"[rejudge] {OUT_PATH} — judged={judged}, verdicts changed={changed}, "
          f"vacuous-annotated={vacuous_annotated}")
    for k in sorted(counts):
        print(f"  {k}: {counts[k]}")
    return 0


def annotate_ledger() -> int:
    """Task 2 (Phase P2): retroactive anti-vacuous annotation — REPORT-LAYER.

    Re-runs the rejudge-side anti-vacuous guard over every case in the final
    ledger (delete-flow scope: TSC text guard + mangled-TSC/runtime
    fallbacks) and flips pass-family rows (ok_pass) whose delete-flow
    negative verify lacked its row-existence precondition to the rejudge-only
    ``vacuous`` verdict. Historical DB RunResult rows are NEVER modified —
    only the ledger JSON is rewritten in place.
    """
    payload = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    annotated = 0
    for c in cases:
        try:
            case_id = int(c.get("id"))
        except (TypeError, ValueError):
            continue
        if apply_vacuous_guard(c, _vacuous_violation_for_case(case_id)):
            annotated += 1
    # P1: every ledger row carries is_functional_pass (backfill untouched
    # rows so the whole file exposes the same verdict → mapping dimension).
    for c in cases:
        if "is_functional_pass" not in c:
            c["is_functional_pass"] = is_functional_pass(c.get("verdict"))
    payload["verdict_summary"] = _summary(cases)
    # Cumulative counts: vacuous_annotated = rows currently carrying the
    # vacuous verdict (stable across idempotent re-runs);
    # vacuous_annotated_new = rows flipped by THIS run (0 on re-runs).
    payload["vacuous_annotated"] = sum(
        1 for c in cases if c.get("verdict") == VACUOUS_VERDICT)
    payload["vacuous_annotated_new"] = annotated
    payload["vacuous_annotated_at"] = datetime.now().isoformat(
        timespec="seconds")
    LEDGER_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    print(f"[annotate-ledger] {LEDGER_PATH} — rows={len(cases)}, "
          f"vacuous-annotated={annotated}")
    for c in cases:
        if c.get("verdict") == VACUOUS_VERDICT:
            print(f"  vacuous: {c.get('name')}")
    for k in sorted(payload["verdict_summary"]):
        print(f"  {k}: {payload['verdict_summary'][k]}")
    return 0


def _reset_stale_agent_bindings(case_ids: list[int], env_id: int) -> int:
    """Clear RunHistory.AgentAccountId on the row enqueue will REUSE.

    Task 9 batch diagnosis: EnqueueTestCaseService reuses the case's latest
    history row (UpdateExistingRunHistoryAsync) and resets run-state fields
    but NOT AgentAccountId — a previously stamped binding then fires
    resolution priority 1 and masks the RoleId exact match (priority 2),
    re-running privileged cases under the default account (jun.lu) → the
    Task 9 403 false-failures. Resetting the latest row = "re-resolve the
    account for THIS run" per P-Fix-RoleBasedSelection intent:
      - privileged (RoleId='Admin') → role match → junquan.chen
      - wall (RoleId NULL)          → falls to TestCase.AccountId default
    Older history rows keep their stamps (run audit trail untouched).
    """
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        ids = ",".join(str(i) for i in case_ids)
        cursor.execute(
            f"UPDATE h SET h.AgentAccountId = 0 "
            f"FROM TestCaseRunHistoryEntity h "
            f"WHERE h.TestCaseId IN ({ids}) "
            f"AND h.EnvironmentId = {int(env_id)} "
            f"AND h.AgentAccountId <> 0 "
            f"AND h.Id = (SELECT MAX(x.Id) FROM TestCaseRunHistoryEntity x "
            f"WHERE x.TestCaseId = h.TestCaseId "
            f"AND x.EnvironmentId = h.EnvironmentId)"
        )
        reset = int(cursor.rowcount or 0)
        conn.commit()
        return reset
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deadline-hours", type=float, default=8.0)
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument(
        "--rejudge", action="store_true",
        help="re-apply fix2 wall judging to the existing report (no enqueue)",
    )
    parser.add_argument(
        "--annotate-ledger", action="store_true",
        help="Task 2 P2: retroactive anti-vacuous annotation of "
             "task9_final_ledger.json (report-layer only, no DB writes)",
    )
    args = parser.parse_args()
    if args.report_only:
        return report_only()
    if args.rejudge:
        return rejudge_only()
    if args.annotate_ledger:
        return annotate_ledger()

    cases = _fetch_role_cases()
    ids = [c["id"] for c in cases]
    by_handle = {c["id"]: c["status"] for c in cases}
    print(f"[cases] {len(cases)} role-handle cases "
          f"(wall={sum(1 for c in cases if c['status'] == 'role_wall')}, "
          f"privileged={sum(1 for c in cases if c['status'] == 'role_privileged')})")
    if not cases:
        raise SystemExit("no role-handle cases found")

    baseline = _baseline_history_ids(ids)
    print(f"[baseline] {len(baseline)} watermarks")

    reset = _reset_stale_agent_bindings(ids, ENV_ID)
    print(f"[identity] reset stale AgentAccountId on {reset} reused rows "
          f"(Role match must decide the account for this run)")

    client = RoleApiClient()
    project_id = int(ProjectConfig.load(PROJECT).project_id or 0)
    enqueue = client.enqueue_cases(
        project_id=project_id, environment_id=ENV_ID, case_ids=ids,
        suite_id=SUITE_ID,
    )
    print(f"[enqueue] {json.dumps(enqueue, ensure_ascii=False)[:300]}")
    enqueued = int(enqueue.get("enqueued") or 0)
    if enqueued != len(ids):
        print(f"[enqueue] WARNING: enqueued={enqueued} != requested={len(ids)}")

    deadline = time.monotonic() + args.deadline_hours * 3600
    settled: dict[int, dict] = {}
    round_no = 0
    while time.monotonic() < deadline:
        round_no += 1
        try:
            snapshot = _fetch_run_results_once(ids)
        except Exception as exc:  # noqa: BLE001 — retry next round
            print(f"[poll] round {round_no}: query failed (retry): {exc}")
            time.sleep(POLL_INTERVAL_SEC)
            continue
        for cid in ids:
            if cid in settled:
                continue
            rec = snapshot.get(cid)
            if rec and rec.get("result") in TERMINAL_RESULTS and \
                    _is_fresh_row(rec, baseline.get(cid)):
                settled[cid] = rec
        print(f"[poll] round {round_no}: settled={len(settled)}/{len(ids)}")
        _write_report({
            "project": PROJECT,
            "batch_started_at": datetime.now().isoformat(timespec="seconds"),
            "deadline_hours": args.deadline_hours,
            "rounds": round_no,
            "settled": len(settled),
            "total": len(ids),
            "cases": [
                {
                    "id": c["id"], "name": c["name"], "role": c["role"],
                    "role_handle": c["status"],
                    "result": (settled.get(c["id"]) or {}).get("result"),
                    "verdict": None,
                }
                for c in cases
            ],
        })
        if len(settled) == len(ids):
            break
        time.sleep(POLL_INTERVAL_SEC)

    # ── Final reconciliation: ActualResult + verdict per settled case ──
    rows = []
    for c in cases:
        rec = settled.get(c["id"])
        if not rec:
            rows.append({**c, "result": "not_run", "verdict": "not_run",
                         "is_functional_pass": is_functional_pass("not_run"),
                         "denial": None})
            continue
        actual = _fetch_actual_result(c["id"])
        # fix2 wall judging: fetch step-level evidence + guard form.
        step_jsons: list | None = None
        guard_form: str | None = None
        if c["status"] == "role_wall":
            step_jsons = _fetch_step_actuals(c["id"])
            guard_form = _fetch_wall_guard_form(c["id"])
        verdict = classify(rec, c["status"], actual, step_jsons, guard_form)
        rows.append({
            **c,
            "result": rec.get("result"),
            "verdict": verdict,
            "is_functional_pass": is_functional_pass(verdict),
            "denial": any(s in actual.lower() for s in DENIAL_SIGNATURES),
            "guard_form": guard_form,
            "history_id": rec.get("history_id"),
        })

    counts = _summary(rows)
    payload = {
        "project": PROJECT,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "rounds": round_no,
        "total": len(rows),
        "summary": counts,
        "cases": rows,
    }
    _write_report(payload)

    print("\n===== Task 9 batch reconciliation =====")
    for k in sorted(counts):
        print(f"  {k}: {counts[k]}")
    wall_broken = [r for r in rows if r["verdict"] == "WALL_BROKEN"]
    for r in wall_broken:
        print(f"  !! WALL_BROKEN: {r['name']}")
    false403 = [r for r in rows if r["verdict"] == "fail_403_denial"]
    for r in false403[:10]:
        print(f"  !! privileged 403: {r['name']} role={r['role']}")
    print(f"[report] {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
