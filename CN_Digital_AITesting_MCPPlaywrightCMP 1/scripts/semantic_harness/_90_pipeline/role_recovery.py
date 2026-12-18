"""One-click role-permission recovery orchestrator (spec Task 4).

Closes the loop opened by the role-permission-triage skill
(:mod:`semantic_harness._12_runtime_probe.role_triage`): when a case's run
hits a PERMISSION DENIAL (403 / Forbidden / 无权限 / PermissionDenied), this
module performs the spec's 双轨处置 (dual-track disposal) in one command:

  1. DETECT  — read-only DB scan of the project's recent TestCaseRunResult
               rows for denial signatures (403/Forbidden/无权限/...). The
               DealForce denial detail embeds the denied role
               (``role 'x' may not 'act' on 'obj'``) — extracted as the
               wall case's causing role.
  2. TRIAGE  — the skill (:func:`triage_permission_failure`) derives
               ``{required_role, evidence, confidence}`` per denied case
               from the SUT source; confidence selects the disposal track:
                 high   → FULL dual-track (mark wall + clone + enqueue)
                 medium → wall + clone generated, NOT enqueued (the Library
                          "待确认" Popconfirm → ConfirmRoleHandle finishes it)
                 low    → needs_human (no clone — no trustworthy role)
  3. DISPOSE — wall track: ``POST /TestCase/UpdateRoleHandleStatus
               (Status="role_wall", Detail=evidence JSON)``; the causing
               role backfills the case's EMPTY RoleId only (manual values
               are protected by the backend). Privileged track: clone the
               case (same steps/URL, name ``"[Role-Privileged] {orig}"``,
               Tag ``role-handle``) → ``case_importer.import_cases
               (mode="incremental")`` (upsert-by-name ⇒ idempotent) →
               ``UpdateRoleHandleStatus(Status="role_privileged",
               RoleId=required_role)`` backfills the clone's empty RoleId
               → ``EnqueueAllForProject`` (high only).
  4. POLL    — ``TestCaseRunHistoryEntity`` (reuses drift_recovery's
               watermark polling) until every enqueued id settles, then the
               explicit wall verdict (spec checklist):
                 privileged rerun passed          → Detail="confirmed"
                 wall rerun shows a denial signal → wall HELD (PASS:
                 expected=false semantics — the wall did its job)
                 wall rerun shows business success → wall_broken ALARM
                 (Detail gains 'wall_broken'; GetRoleHandleSummary counts it)
                 wall rerun fails otherwise       → ordinary failure (kept)
  5. REPORT  — ``notes/<project>/harness/role_recovery_report.json`` with
               per-case rows and totals (denied_cases, wall_marked,
               privileged_created, privileged_enqueued, privileged_confirmed,
               wall_held, wall_broken, needs_human).

Every action is logged with a structured ``[RoleRecovery] stage=...`` prefix.
Cases already marked ``role_privileged`` are skipped (the clone, not the
original, owns the positive path); re-processing a wall case is idempotent —
the deterministic clone name upserts in place and markers are re-stamped.

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._90_pipeline.role_recovery --project dealforce `
        --environment-id 1013449654450266112
    # plan only — detection + triage, NO marker/clone/enqueue side effects:
    python -m semantic_harness._90_pipeline.role_recovery --project dealforce --dry-run
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import re
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe.drift_api_client import DriftApiError
from semantic_harness._12_runtime_probe.drift_detector import _resolve_project_id
from semantic_harness._12_runtime_probe.role_api_client import (
    STATUS_NEEDS_HUMAN,
    STATUS_ROLE_PRIVILEGED,
    STATUS_ROLE_WALL,
    RoleApiClient,
    build_role_handle_detail,
)
from semantic_harness._12_runtime_probe.role_triage import (
    fetch_role_domain,
    triage_permission_failure,
)

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────────────

REPORT_FILENAME = "role_recovery_report.json"

# Privileged clone naming (deterministic ⇒ incremental import upserts the
# same row on re-runs — no duplicate clones).
PRIVILEGED_NAME_PREFIX = "[Role-Privileged]"
PRIVILEGED_TAG = "role-handle"

# Denial signatures scanned against the DECODED ActualResult text (spec:
# 覆盖 403/Forbidden/无权限/RBAC 拒绝).
DENIAL_RE = re.compile(
    r"403|forbidden|permissiondenied|access\s*denied|not\s*allowed"
    r"|无权限|权限不足|权限拒绝|拒绝访问",
    re.IGNORECASE,
)
# Business-success marker inside a decoded ActualResult JSON payload
# ({"status": "passed", ...} — the executor's universal verdict envelope).
SUCCESS_RE = re.compile(r'"status"\s*:\s*"passed"', re.IGNORECASE)
# DealForce PermissionDenied message: role 'x' may not 'act' on 'obj'.
DENIED_ROLE_RE = re.compile(r"role\s+'([\w\- ]+?)'", re.IGNORECASE)

# Detection window: recent run-result rows scanned (decode-side filter).
DETECT_ROW_LIMIT = 400

# Reuse the proven watermark polling from drift_recovery (same DB table,
# same EnqueueAllForProject reuse-in-place semantics).
from semantic_harness._90_pipeline.drift_recovery import (  # noqa: E402
    POLL_INTERVAL_SEC,
    POLL_TIMEOUT_SEC,
    _baseline_history_ids,
    _poll_run_results,
)


# ── Payload decoding (ActualResult / TestStepComplete are sometimes b64) ────

def _unescape_unicode(text: str) -> str:
    """Resolve literal ``\\uXXXX`` escapes (some serializers escape CJK) so
    the Chinese denial signatures (无权限/权限不足/拒绝访问) match."""
    if "\\u" not in text:
        return text
    return re.sub(
        r"\\u([0-9a-fA-F]{4})",
        lambda m: chr(int(m.group(1), 16)),
        text,
    )


def decode_payload(text: Any) -> str:
    """Best-effort decode of a run-result / step payload: base64 → utf-8
    when it decodes to mostly-printable text (JSON envelopes and plain
    messages alike), else the raw text unchanged."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    try:
        decoded = base64.b64decode(raw, validate=True).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 — plain-text payloads are the norm
        return _unescape_unicode(raw)
    if not decoded:
        return raw
    printable = sum(ch.isprintable() or ch in "\n\r\t" for ch in decoded)
    if decoded.lstrip()[:1] in ("{", "[") or printable / len(decoded) > 0.9:
        return _unescape_unicode(decoded)
    return _unescape_unicode(raw)


def classify_wall_outcome(actual_text: str) -> str:
    """Explicit wall verdict for a wall-case rerun (spec checklist):

    - denial signal present                     → ``wall_held`` (the wall
      did its job — counts as the wall case PASSING, expected=false)
    - business-success signal without denial    → ``wall_broken`` alarm
    - anything else (login errors, timeouts...) → ``failure`` (ordinary)
    """
    text = decode_payload(actual_text)
    if DENIAL_RE.search(text):
        return "wall_held"
    if SUCCESS_RE.search(text):
        return "wall_broken"
    return "failure"


# ── Step 1: detection (read-only DB) ─────────────────────────────────────────

def fetch_denial_cases(
    project: str,
    project_id: int,
    top: int = 20,
    conn=None,
) -> List[Dict[str, Any]]:
    """Recent permission-denied cases of the project (read-only DB).

    Scans the latest ``DETECT_ROW_LIMIT`` run-result rows, decodes
    ``ActualResult`` client-side (base64 payloads), and keeps one row per
    case carrying the case payload needed by triage/clone (name, module,
    steps, start_url, markers) plus the denial evidence snippets.

    Cases already marked ``role_privileged`` are skipped (clones own the
    positive path; originals keep their wall marker).
    """
    from semantic_harness._90_pipeline import case_importer

    owned = conn is None
    try:
        if owned:
            conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            """
SELECT TOP %d r.Id, r.TestCaseId, r.ActualResult,
       t.TestName, t.Module, t.StartUrl, t.Tag, t.RoleId,
       t.RoleHandleStatus, t.RoleHandleDetail,
       CAST(t.TestStepComplete AS NVARCHAR(MAX))
FROM TestCaseRunResultEntity r
JOIN TestCaseEntity t ON t.Id = r.TestCaseId
WHERE r.BaseIsDelete = 0 AND t.BaseIsDelete = 0 AND t.ProjectId = %s
ORDER BY r.BaseModifyTime DESC
""" % (int(DETECT_ROW_LIMIT), int(project_id)),
            (),
            conn,
        )
        rows = cursor.fetchall()
    finally:
        if owned:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    cases: Dict[int, Dict[str, Any]] = {}
    for run_id, case_id, actual, name, module, start_url, tag, role_id, \
            handle_status, handle_detail, steps_raw in rows:
        cid = int(case_id)
        decoded = decode_payload(actual)
        if not DENIAL_RE.search(decoded):
            continue
        entry = cases.get(cid)
        if entry is None:
            status = str(handle_status or "").strip()
            if status == STATUS_ROLE_PRIVILEGED:
                cases[cid] = {"skip": True, "reason": "already role_privileged"}
                continue
            entry = cases[cid] = {
                "case_id": cid,
                "case_name": str(name or ""),
                "module": str(module or ""),
                "start_url": str(start_url or ""),
                "tag": str(tag or ""),
                "role_id": str(role_id or "").strip(),
                "role_handle_status": status,
                "role_handle_detail": str(handle_detail or ""),
                "steps_json": decode_payload(steps_raw),
                "denials": [],
            }
        if len(entry["denials"]) < 3:
            entry["denials"].append({
                "run_id": int(run_id),
                "actual": decoded[:300],
            })

    out = [c for c in cases.values() if not c.get("skip")]
    skipped = [c for c in cases.values() if c.get("skip")]
    if skipped:
        logger.info(
            "[RoleRecovery] stage=detect skipped %d already-disposed case(s)",
            len(skipped),
        )
    out.sort(key=lambda c: -c["case_id"])
    logger.info(
        "[RoleRecovery] stage=detect scanned %d run-result row(s) — "
        "%d denied case(s) (window cap %d)",
        len(rows), len(out[:top]), top,
    )
    return out[:top]


def extract_denied_role(denials: Sequence[Dict[str, Any]]) -> str:
    """The role that CAUSED the denial (DealForce embeds
    ``role 'x' may not ...`` in the 403 detail) — wall-case RoleId backfill
    candidate. Empty when the snippets don't name one."""
    for d in denials:
        m = DENIED_ROLE_RE.search(str(d.get("actual") or ""))
        if m:
            return m.group(1).strip()
    return ""


# ── Step 2: triage input derivation (pure) ───────────────────────────────────

_WRITE_HINT_ACTIONS = {"fill", "click", "select", "upload", "submit",
                       "toggle", "check", "uncheck", "clear"}
_NAV_TARGET_TYPES = {"menu", "nav", "navbar", "sidebar", "tab", "tabs",
                     "link", "breadcrumb", "pager", "pagination"}
_API_PATH_RE = re.compile(r"/api/v\d+/[\w\-/.]+")


def _hint_target_type(hint: Dict[str, Any]) -> str:
    """Target type from an intent_hint — nested ``target.type`` or flat
    ``target_type`` (both shapes appear in recorded steps)."""
    target = hint.get("target")
    if isinstance(target, dict):
        return str(target.get("type") or "").strip().lower()
    return str(hint.get("target_type") or "").strip().lower()


def derive_triage_input(case: Dict[str, Any]) -> Tuple[str, str, str]:
    """(action, api_path, target) for the skill from a denied case.

    - ``api_path``: first /api/vN/... URL in the denial snippets (the actual
      wall the step hit); empty when the harness didn't capture one.
    - ``action``: the first NON-navigation write-class intent_hint action in
      the case steps (a denial is a state change until proven read; menu/tab
      hops only move between pages, they are not the wall the step hit);
      falls back to the first non-navigation verb, then the first verb of
      any step, then "write".
    - ``target``: the ``?view=`` page key from start_url, else the module.
    """
    api_path = ""
    for d in case.get("denials") or []:
        m = _API_PATH_RE.search(str(d.get("actual") or ""))
        if m:
            api_path = m.group(0)
            break

    action = ""
    try:
        steps = (json.loads(case.get("steps_json") or "{}") or {}).get(
            "steps", [],
        )
    except ValueError:
        steps = []
    fallback = ""
    first_any = ""
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        hint = step.get("intent_hint") or {}
        verb = str(hint.get("action") or "").strip().lower()
        if verb and not first_any:
            first_any = verb
        if _hint_target_type(hint) in _NAV_TARGET_TYPES:
            continue  # navigation hops don't change business state
        if not fallback and verb:
            fallback = verb
        if verb in _WRITE_HINT_ACTIONS:
            action = verb
            break
    if not action:
        action = fallback or first_any or "write"

    view = ""
    m = re.search(r"[?&]view=([\w\-]+)", str(case.get("start_url") or ""))
    if m:
        view = m.group(1)
    target = view or str(case.get("module") or "")
    return action, api_path, target


# ── Step 3: privileged clone building + import ───────────────────────────────

def build_privileged_clone_case(
    case: Dict[str, Any],
    project: str,
) -> Optional[Dict[str, Any]]:
    """Importer-ready clone of a denied case (same steps/URL, privileged
    name/tag). Returns None when the case payload carries no usable steps."""
    try:
        payload = json.loads(case.get("steps_json") or "{}") or {}
        steps = payload.get("steps") or []
    except ValueError:
        steps = []
    if not steps:
        logger.warning(
            "[RoleRecovery] stage=clone case %s has no decodable steps — "
            "clone skipped", case.get("case_id"),
        )
        return None
    module = case.get("module") or ""
    return {
        "case_name": f"{PRIVILEGED_NAME_PREFIX} {case.get('case_name', '')}".strip(),
        "module": module,
        "page_name": module,
        "project": project,
        "tag": PRIVILEGED_TAG,
        "steps": steps,
        **({"start_url": case["start_url"]} if case.get("start_url") else {}),
    }


def import_privileged_clones(
    clone_cases: List[Dict[str, Any]],
    project: str,
    project_id: int,
    conn_str: str = "",
) -> Dict[str, int]:
    """Import clones via the EXISTING importer (incremental mode — upsert by
    TestName, deletes nothing) and resolve ``{case_name: case_id}``."""
    if not clone_cases:
        return {}
    from semantic_harness._90_pipeline import case_importer

    results = case_importer.import_cases(
        cases=clone_cases,
        project_id=project_id,
        mode="incremental",
        conn_str=conn_str or case_importer.DEFAULT_CONN_STR,
        project_name=project or None,
    )
    name_to_id: Dict[str, int] = {}
    for r in results or []:
        if str(getattr(r, "action", "")) == "error":
            logger.error(
                "[RoleRecovery] stage=clone import failed for '%s': %s",
                getattr(r, "case_name", "?"), getattr(r, "reason", ""),
            )
            continue
        cid = int(getattr(r, "case_id", 0) or 0)
        if cid > 0:
            name_to_id[str(getattr(r, "case_name", ""))] = cid
    return name_to_id


# ── Run-result evidence (wall verdicts / privileged confirmation) ────────────

def fetch_latest_run_results(
    case_ids: Sequence[int], conn=None,
) -> Dict[int, str]:
    """Latest decoded ActualResult per case from TestCaseRunResultEntity
    (read-only) — the denial/success evidence for the explicit verdicts."""
    ids = [int(c) for c in (case_ids or []) if int(c) > 0]
    if not ids:
        return {}
    from semantic_harness._90_pipeline import case_importer

    owned = conn is None
    try:
        if owned:
            conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT TestCaseId, ActualResult, Id FROM TestCaseRunResultEntity "
            "WHERE BaseIsDelete = 0 AND TestCaseId IN %s ORDER BY Id DESC",
            (tuple(ids),),
            conn,
        )
        out: Dict[int, str] = {}
        for tc_id, actual, _rid in cursor.fetchall():
            key = int(tc_id)
            if key in out:
                continue  # first row per case = latest (ORDER BY Id DESC)
            out[key] = decode_payload(actual)
        return out
    finally:
        if owned:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


# ── Main flow ────────────────────────────────────────────────────────────────

def run_role_recovery(
    project: str,
    environment_id: str = "",
    dry_run: bool = False,
    top: int = 20,
    rerun: bool = True,
    api_base: Optional[str] = None,
) -> Dict[str, Any]:
    """Detect → triage → dual-track dispose → poll → report (see module docstring).

    Args:
        project: Project name (e.g. "dealforce").
        environment_id: Backend EnvironmentId for the rerun/enqueue (required
            unless ``dry_run``).
        dry_run: Detection + triage only — plan rows with ``action="planned"``,
            NO marker/clone/enqueue side effects.
        top: Max denied cases processed per run.
        rerun: When False, skip the post-disposal wall/privileged rerun
            (markers + clones + enqueue still happen).
        api_base: Backend base URL override.

    Returns:
        The report dict (also written to the project's harness output dir).
    """
    environment_id = str(environment_id or "").strip()
    if not dry_run and not environment_id:
        raise ValueError(
            "environment_id is required when dry_run=False (enqueue/rerun "
            "target environment)",
        )
    project_id = _resolve_project_id(project)
    if project_id <= 0:
        raise RuntimeError(
            f"cannot resolve project_id for '{project}' — set project_id in "
            "the project config or the HARNESS_PROJECT_ID env var",
        )
    client = RoleApiClient(api_base=api_base)

    # ── Step 1: detect permission denials ────────────────────────────────
    denied_cases = fetch_denial_cases(project, project_id, top=top)
    report: Dict[str, Any] = {
        "project": project,
        "project_id": project_id,
        "generated_at": datetime.now().astimezone().isoformat(),
        "dry_run": dry_run,
        "cases": [],
        "totals": {
            "denied_cases": len(denied_cases),
            "wall_marked": 0, "roleid_backfilled": 0,
            "privileged_created": 0, "privileged_enqueued": 0,
            "privileged_confirmed": 0,
            "wall_held": 0, "wall_broken": 0, "needs_human": 0,
        },
        "report_path": "",
    }
    if not denied_cases:
        logger.info("[RoleRecovery] stage=detect no permission denials — done")
        return _write_report(project, report)

    # ── Step 2: triage each denied case via the skill ─────────────────────
    triaged: List[Dict[str, Any]] = []
    for case in denied_cases:
        action, api_path, target = derive_triage_input(case)
        triage = triage_permission_failure(
            project,
            action=action,
            api_path=api_path,
            target=target,
            environment_id=environment_id or None,
        )
        denied_role = extract_denied_role(case.get("denials") or [])
        triaged.append({
            "case": case, "triage": triage,
            "action": action, "api_path": api_path, "target": target,
            "denied_role": denied_role,
        })
        logger.info(
            "[RoleRecovery] stage=triage case=%d '%s' api=%s → role=%s "
            "confidence=%s denied_as=%s cache_hit=%s",
            case["case_id"], case["case_name"][:60], api_path or "-",
            triage.required_role or "-", triage.confidence,
            denied_role or "-", triage.cache_hit,
        )

    # ── Dry-run: plan only ────────────────────────────────────────────────
    if dry_run:
        for item in triaged:
            case, triage = item["case"], item["triage"]
            plan = {
                "high": "mark role_wall + clone privileged + enqueue both",
                "medium": "mark role_wall + clone privileged (NOT enqueued — "
                          "Library 待确认 confirm)",
                "low": "mark needs_human",
            }[triage.confidence]
            report["cases"].append({
                "case_id": case["case_id"],
                "case_name": case["case_name"],
                "before": case["role_handle_status"],
                "action": "planned",
                "after": "not_run",
                "detail": (
                    f"{plan} | required_role={triage.required_role or '-'} "
                    f"confidence={triage.confidence} "
                    f"denied_as={item['denied_role'] or '-'} "
                    f"reason={triage.reason}"
                ),
            })
            if triage.confidence == "low":
                report["totals"]["needs_human"] += 1
            else:
                report["totals"]["wall_marked"] += 1
                report["totals"]["privileged_created"] += 1
                if triage.confidence == "high":
                    report["totals"]["privileged_enqueued"] += 1
        logger.info(
            "[RoleRecovery] stage=plan DRY-RUN — %d denied case(s): "
            "high=%d medium=%d low=%d; no side effects performed",
            len(triaged),
            sum(1 for i in triaged if i["triage"].confidence == "high"),
            sum(1 for i in triaged if i["triage"].confidence == "medium"),
            sum(1 for i in triaged if i["triage"].confidence == "low"),
        )
        return _write_report(project, report)

    # ── Step 3: dual-track disposal (non-dry-run) ─────────────────────────
    enqueued_ids: List[int] = []       # (privileged clones, high only)
    wall_rerun_ids: List[int] = []     # original wall cases (rerun=True)
    clone_rows: Dict[int, Dict[str, Any]] = {}

    # Medium/low first pass is identical to high except enqueue — process
    # per confidence bucket so one case's failure never blocks the others.
    for item in triaged:
        case, triage = item["case"], item["triage"]
        case_id = case["case_id"]
        detail = build_role_handle_detail(
            triage.required_role, triage.confidence, triage.evidence,
            triage.reason,
        )
        row: Dict[str, Any] = {
            "case_id": case_id,
            "case_name": case["case_name"],
            "before": case["role_handle_status"],
            "action": "disposed",
            "after": "not_run",
            "detail": "",
        }

        # ── Wall track (all non-low cases) ────────────────────────────────
        if triage.confidence in ("high", "medium"):
            # Wall case RoleId backfill: the role that CAUSED the 403 —
            # only meaningful when it exists in the role domain; the backend
            # additionally fills EMPTY RoleIds only (manual values protected).
            wall_role = ""
            if item["denied_role"]:
                domain = triage.role_domain or fetch_role_domain(environment_id)
                if item["denied_role"].strip().lower() in {
                    r.lower() for r in domain
                }:
                    wall_role = item["denied_role"]
            try:
                marked = client.update_role_handle_status(
                    project_id, [case_id], STATUS_ROLE_WALL,
                    detail=detail, role_id=wall_role,
                )
                report["totals"]["wall_marked"] += 1
                report["totals"]["roleid_backfilled"] += marked.get(
                    "role_id_backfilled", 0,
                )
                row["detail"] = (
                    f"role_wall marked (required_role="
                    f"{triage.required_role or '-'}, "
                    f"confidence={triage.confidence})"
                )
            except DriftApiError as exc:
                logger.error(
                    "[RoleRecovery] stage=wall_mark case=%d failed: %s",
                    case_id, exc,
                )
                row["detail"] = f"role_wall mark FAILED: {exc}"
            if rerun:
                wall_rerun_ids.append(case_id)

        # ── Privileged track (clone; enqueue high only) ───────────────────
        if triage.confidence in ("high", "medium") and triage.required_role:
            clone = build_privileged_clone_case(case, project)
            if clone:
                imported = import_privileged_clones([clone], project, project_id)
                clone_id = imported.get(clone["case_name"], 0)
                if clone_id > 0:
                    clone_rows[clone_id] = {
                        "origin": case_id,
                        "required_role": triage.required_role,
                        "confidence": triage.confidence,
                    }
                    report["totals"]["privileged_created"] += 1
                    try:
                        client.update_role_handle_status(
                            project_id, [clone_id], STATUS_ROLE_PRIVILEGED,
                            detail=detail, role_id=triage.required_role,
                        )
                    except DriftApiError as exc:
                        logger.error(
                            "[RoleRecovery] stage=clone_mark case=%d "
                            "failed: %s", clone_id, exc,
                        )
                    if triage.confidence == "high":
                        try:
                            client.enqueue_cases(
                                project_id, int(environment_id), [clone_id],
                            )
                            report["totals"]["privileged_enqueued"] += 1
                            enqueued_ids.append(clone_id)
                        except DriftApiError as exc:
                            logger.error(
                                "[RoleRecovery] stage=clone_enqueue "
                                "case=%d failed: %s", clone_id, exc,
                            )
                    else:
                        row["detail"] += (
                            " | privileged clone generated, NOT enqueued "
                            "(medium confidence — Library 待确认)"
                        )
                else:
                    row["detail"] += " | privileged clone import FAILED"
        elif triage.confidence == "low":
            try:
                client.update_role_handle_status(
                    project_id, [case_id], STATUS_NEEDS_HUMAN, detail=detail,
                )
            except DriftApiError as exc:
                logger.error(
                    "[RoleRecovery] stage=needs_human case=%d failed: %s",
                    case_id, exc,
                )
            report["totals"]["needs_human"] += 1
            row["action"] = "needs_human"
            row["detail"] = f"needs_human — {triage.reason}"

        report["cases"].append(row)

    # ── Step 4: poll enqueued ids → explicit verdicts ─────────────────────
    all_enqueued = enqueued_ids + wall_rerun_ids
    if all_enqueued and rerun:
        baseline = _baseline_history_ids(all_enqueued)
        logger.info(
            "[RoleRecovery] stage=poll polling %d case(s) every %ds "
            "(cap %ds per case)",
            len(all_enqueued), POLL_INTERVAL_SEC, POLL_TIMEOUT_SEC,
        )
        history = _poll_run_results(all_enqueued, baseline=baseline)
        actuals = fetch_latest_run_results(all_enqueued)

        # privileged rerun verdicts (clones) — confirmations first, so a
        # wall_broken ALARM is always the LAST stamped detail on the wall case
        for cid, meta in clone_rows.items():
            if cid not in enqueued_ids:
                continue
            hist = history.get(cid) or {}
            if hist.get("result") == "passed":
                report["totals"]["privileged_confirmed"] += 1
                try:
                    client.update_role_handle_status(
                        project_id, [cid], STATUS_ROLE_PRIVILEGED,
                        detail="confirmed",
                    )
                except DriftApiError as exc:
                    logger.error(
                        "[RoleRecovery] stage=privileged_confirm "
                        "case=%d failed: %s", cid, exc,
                    )
            for row in report["cases"]:
                if row["case_id"] == meta["origin"]:
                    row["detail"] += (
                        f" | privileged clone {cid} rerun="
                        f"{hist.get('result') or 'not_run'}"
                    )

        # wall rerun verdicts (original cases)
        for cid in wall_rerun_ids:
            verdict = classify_wall_outcome(actuals.get(cid, ""))
            hist = history.get(cid) or {}
            if verdict == "wall_held":
                report["totals"]["wall_held"] += 1
            elif verdict == "wall_broken":
                report["totals"]["wall_broken"] += 1
                detail = json.dumps({
                    "alarm": "wall_broken",
                    "evidence": actuals.get(cid, "")[:300],
                }, ensure_ascii=False)
                try:
                    client.update_role_handle_status(
                        project_id, [cid], STATUS_ROLE_WALL, detail=detail,
                    )
                except DriftApiError as exc:
                    logger.error(
                        "[RoleRecovery] stage=wall_broken_mark case=%d "
                        "failed: %s", cid, exc,
                    )
            for row in report["cases"]:
                if row["case_id"] == cid:
                    row["after"] = (
                        "passed" if verdict == "wall_held"
                        else "failed"
                    )
                    row["detail"] += f" | wall rerun verdict={verdict}"
                    if hist:
                        row["detail"] += (
                            f" (run result={hist.get('result')})"
                        )
                    if verdict == "wall_broken":
                        row["detail"] += " — 权限墙失效 ALARM"
    else:
        logger.info(
            "[RoleRecovery] stage=poll nothing enqueued / rerun disabled — "
            "skipping",
        )

    # ── Step 5: report + summary fetch (non-blocking) ─────────────────────
    try:
        report["backend_summary"] = client.get_role_handle_summary(project_id)
    except DriftApiError as exc:
        logger.warning(
            "[RoleRecovery] stage=summary fetch failed (non-blocking): %s", exc,
        )
    logger.info(
        "[RoleRecovery] DONE — totals=%s",
        json.dumps(report["totals"], ensure_ascii=False),
    )
    return _write_report(project, report)


def _write_report(project: str, report: Dict[str, Any]) -> Dict[str, Any]:
    """Write role_recovery_report.json (best-effort, never fails the run)."""
    try:
        harness_dir = ProjectConfig.load(project).output_dir
        harness_dir.mkdir(parents=True, exist_ok=True)
        path = harness_dir / REPORT_FILENAME
        path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        report["report_path"] = str(path)
    except Exception as exc:  # noqa: BLE001 — non-blocking artifact
        logger.warning(
            "[RoleRecovery] failed to write %s: %s (non-blocking)",
            REPORT_FILENAME, exc,
        )
    return report


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> int:
    """CLI entry point (see module docstring for usage)."""
    parser = argparse.ArgumentParser(
        description="One-click role-permission recovery — detect permission "
                    "denials, triage the required role via the "
                    "role-permission-triage skill, dispose dual-track "
                    "(role_wall + privileged clone), poll rerun outcomes and "
                    "write a recovery report.",
    )
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument(
        "--environment-id", default="",
        help="Backend EnvironmentId (required unless --dry-run; dealforce: "
             "1013449654450266112)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", default=False,
        help="Detection + triage only — print planned disposal, write the "
             "report with action='planned', NO side effects",
    )
    parser.add_argument(
        "--top", type=int, default=20,
        help="Max denied cases processed per run (default 20)",
    )
    parser.add_argument(
        "--no-rerun", action="store_true", default=False,
        help="Skip the post-disposal wall/privileged rerun + verdicts",
    )
    parser.add_argument(
        "--api-base", default="",
        help="Backend API base URL override "
             "(default: HARNESS_API_BASE_URL env → http://localhost:5001)",
    )
    args = parser.parse_args()

    if not args.dry_run and not args.environment_id:
        parser.error("--environment-id is required unless --dry-run")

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
        run_role_recovery(
            args.project,
            environment_id=args.environment_id,
            dry_run=args.dry_run,
            top=args.top,
            rerun=not args.no_rerun,
            api_base=args.api_base or None,
        )
    except (DriftApiError, RuntimeError, ValueError) as exc:
        logger.error("[RoleRecovery] run failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
