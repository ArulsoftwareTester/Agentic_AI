"""Shared API builder for the per-case verdict annotations endpoint.

GET /api2/verdict-annotations?project={slug}&project_id={numeric}

Read-only join of the ops-side verdict report ledger
(``notes/{project}/harness/task6_final_ledger.json`` full-project ledger,
falling back to ``task9_final_ledger.json`` role-batch ledger) against the
DB's latest run row per case. The join key is ``(caseId, history_id)``: a
case is annotated ONLY when the report entry's history_id equals the DB
TestCaseRunHistoryEntity latest row's Id. Batch re-runs reuse history rows
in place, so a stale report must never annotate — history mismatch, report
missing, or no run yet all yield ``annotated: false`` with NO fabricated
verdict. Zero DB schema changes (spec: Task 1 Phase P1).

This module is intentionally framework-agnostic — it returns a plain dict
that can be served by Starlette (``main.py`` port 8002, alongside the MCP
mounts) or FastAPI (``src.fast_api.playwright_api.py``).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

REPORT_FILE_NAME = "task9_final_ledger.json"
FULL_REPORT_FILE_NAME = "task6_final_ledger.json"
_SLUG_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def _repo_root() -> Path:
    """CMP repo root (src/mcp_server/verdict_annotations/api.py → parents[3])."""
    return Path(__file__).resolve().parents[3]


def _ensure_scripts_on_sys_path() -> None:
    """Expose ``semantic_harness`` (scripts/) + ``task9_batch_validate``
    (scripts/ops/) as importable packages/modules for the lazy imports below.
    Same pattern as main.py's routing_fix_endpoint."""
    import sys

    root = _repo_root()
    for p in (str(root / "scripts"), str(root / "scripts" / "ops")):
        if p not in sys.path:
            sys.path.insert(0, p)


def _is_functional_pass(verdict: Any) -> bool:
    """verdict → genuine functional pass? Source of truth is
    ``scripts/ops/task9_batch_validate.is_functional_pass`` (v1 mapping:
    ONLY ``ok_pass``). Lazy-imported; the inline fallback pins the same
    mapping so the endpoint still answers if the ops module moves."""
    try:
        _ensure_scripts_on_sys_path()
        from task9_batch_validate import is_functional_pass as _fn

        return bool(_fn(verdict))
    except Exception as e:  # noqa: BLE001 — keep serving with pinned mapping
        logger.warning(f"[VerdictAnnotations] ops mapping import failed, "
                       f"using pinned v1 mapping: {e}")
        return verdict in ("ok_pass",)


def _read_project_configs() -> List[Tuple[str, int]]:
    """(slug, project_id) pairs parsed from _00_config/projects/*/config.yaml.

    Lightweight regex parse (module load must not require PyYAML); the
    config files are flat ``key: value`` docs where project_id is top-level.
    """
    root = _repo_root()
    configs_dir = root / "scripts" / "semantic_harness" / "_00_config" / "projects"
    out: List[Tuple[str, int]] = []
    if not configs_dir.is_dir():
        return out
    id_re = re.compile(r"^project_id:\s*(\d+)\s*$", re.MULTILINE)
    for cfg in sorted(configs_dir.glob("*/config.yaml")):
        try:
            m = id_re.search(cfg.read_text(encoding="utf-8"))
        except OSError:
            continue
        if m:
            out.append((cfg.parent.name, int(m.group(1))))
    return out


def _resolve_project(
    project: Optional[str],
    project_id: Optional[int],
    errors: List[str],
) -> Tuple[Optional[str], Optional[int]]:
    """Normalize (slug, numeric id) — fill the missing side from the
    _00_config project registry."""
    slug = project.strip() if project else ""
    if slug and not _SLUG_RE.match(slug):
        errors.append(f"invalid project slug: {slug!r}")
        return None, None

    if slug and project_id:
        return slug, int(project_id)
    if slug:
        for s, pid in _read_project_configs():
            if s == slug:
                return slug, pid
        errors.append(
            f"no project config found for slug {slug!r} "
            f"(scripts/semantic_harness/_00_config/projects/{slug}/config.yaml)"
        )
        return slug, None
    if project_id:
        for s, pid in _read_project_configs():
            if pid == int(project_id):
                return s, int(project_id)
        errors.append(f"no project config found for project_id={project_id}")
        return None, int(project_id)
    return None, None


def _repo_relative(path: Optional[Path]) -> Optional[str]:
    """Absolute ledger path → repo-relative posix string (``notes/x/harness/
    y.json``); falls back to the posix-ified input when the marker is absent."""
    if not path:
        return None
    s = str(path).replace("\\", "/")
    marker = "/notes/"
    if marker in s:
        return "notes/" + s.split(marker, 1)[1]
    return s


def _load_report(
    slug: Optional[str], errors: List[str]
) -> Tuple[Optional[Path], Optional[dict]]:
    """Load the project's verdict ledger — full-project ledger first
    (``task6_final_ledger.json``: all non-deleted cases, verdict taxonomy
    v2), falling back to the role-batch ledger (``task9_final_ledger.json``:
    task9 role batch only). Returns (path, payload); (path, None) when both
    are missing/unparseable (report_found stays false — the UI shows the
    no-annotation state, never fabricates)."""
    if not slug:
        return None, None
    for file_name in (FULL_REPORT_FILE_NAME, REPORT_FILE_NAME):
        report_path = _repo_root() / "notes" / slug / "harness" / file_name
        if not report_path.exists():
            continue
        try:
            return report_path, json.loads(report_path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 — malformed report = no annotation
            errors.append(f"report unreadable ({report_path}): {e}")
            return report_path, None
    report_path = _repo_root() / "notes" / slug / "harness" / FULL_REPORT_FILE_NAME
    errors.append(f"report not found: {report_path}")
    return report_path, None


def _fetch_latest_history_ids(
    project_id: int, errors: List[str]
) -> Dict[int, int]:
    """Latest TestCaseRunHistoryEntity row Id per case for the project.

    Single correlated query — same connection layer as
    drift_recovery/_fetch_run_results_once (case_importer helpers; no schema
    change). Returns {case_id: history_id}; missing case = never run.
    """
    if project_id <= 0:
        return {}
    _ensure_scripts_on_sys_path()
    from semantic_harness._90_pipeline import case_importer

    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT h.TestCaseId, h.Id FROM TestCaseRunHistoryEntity h "
            "INNER JOIN TestCaseEntity t ON t.Id = h.TestCaseId "
            "WHERE t.ProjectId = %s AND t.BaseIsDelete = 0 "
            "AND h.Id = (SELECT MAX(x.Id) FROM TestCaseRunHistoryEntity x "
            "            WHERE x.TestCaseId = h.TestCaseId)",
            (project_id,),
            conn,
        )
        out: Dict[int, int] = {}
        for tc_id, hid in cursor.fetchall():
            try:
                out[int(tc_id)] = int(hid)
            except (TypeError, ValueError):
                continue
        return out
    except Exception as e:  # noqa: BLE001 — DB failure = annotate nothing
        errors.append(f"DB latest-history query failed: {e}")
        return {}
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def _fetch_project_case_ids(
    project_id: int, errors: List[str]
) -> List[int]:
    """Current (non-deleted) case list for the project, from the DB."""
    if project_id <= 0:
        return []
    _ensure_scripts_on_sys_path()
    from semantic_harness._90_pipeline import case_importer

    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "SELECT Id FROM TestCaseEntity "
            "WHERE ProjectId = %s AND BaseIsDelete = 0 ORDER BY Id",
            (project_id,),
            conn,
        )
        out: List[int] = []
        for row in cursor.fetchall():
            try:
                out.append(int(row[0]))
            except (TypeError, ValueError):
                continue
        return out
    except Exception as e:  # noqa: BLE001
        errors.append(f"DB case-list query failed: {e}")
        return []
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def _report_case_index(report: Optional[dict]) -> Dict[int, dict]:
    """Index report case rows by numeric case id, keeping the LAST entry
    for a duplicated id (re-runs append; last = freshest judgment)."""
    idx: Dict[int, dict] = {}
    if not isinstance(report, dict):
        return idx
    for entry in report.get("cases") or []:
        if not isinstance(entry, dict):
            continue
        try:
            cid = int(entry.get("id"))
        except (TypeError, ValueError):
            continue
        idx[cid] = entry
    return idx


def _entry_history_id(entry: dict) -> Optional[int]:
    """Report entry's history id — task9_final_ledger uses
    ``latest_history_id``; batch-report rows carry ``history_id``. Accept
    both so a regenerated report of either shape joins correctly."""
    for key in ("latest_history_id", "history_id"):
        raw = entry.get(key)
        if raw is None:
            continue
        try:
            hid = int(raw)
        except (TypeError, ValueError):
            continue
        if hid > 0:
            return hid
    return None


def build_verdict_annotations_response(
    project: Optional[str] = None,
    project_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Build the per-case verdict annotation payload for one project.

    Response shape::

        {
          "status": "ok" | "partial",
          "project_id": 1013446403617202176,
          "project": "dealforce",
          "report_path": "notes/dealforce/harness/task6_final_ledger.json",
          "report_found": true,
          "report_generated_at": "2026-09-11T13:13:26",
          "join_summary": {"matched": 115, "mismatched": 0, "missing": 0},
          "verdicts": {
            "1018172109341462528": {
              "verdict": "wall_held",
              "is_functional_pass": false,
              "history_id": 1018189266938765313,
              "annotated": true
            },
            "...": {"verdict": null, "is_functional_pass": null,
                    "history_id": null, "annotated": false}
          },
          "generated_at": "<UTC ISO>",
          "errors": []
        }

    Join semantics (spec Task 1 P1 — join key = (caseId, history_id)):
      - matched:    report entry + verdict + history_id == DB latest row →
                    annotated: true
      - mismatched: both sides exist but history_id differs (stale report —
                    batch re-runs reuse history rows) → annotated: false
      - missing:    no report entry / no verdict in entry / case never ran →
                    annotated: false
    """
    errors: List[str] = []
    slug, resolved_pid = _resolve_project(project, project_id, errors)

    report_path, report = _load_report(slug, errors)
    report_found = report is not None
    case_index = _report_case_index(report) if report_found else {}

    case_ids: List[int] = []
    latest_history: Dict[int, int] = {}
    if resolved_pid:
        case_ids = _fetch_project_case_ids(resolved_pid, errors)
        latest_history = _fetch_latest_history_ids(resolved_pid, errors)
    else:
        errors.append("project_id unresolved — DB join skipped, "
                      "no annotation possible")

    verdicts: Dict[str, Dict[str, Any]] = {}
    matched = mismatched = missing = 0
    for cid in case_ids:
        entry = case_index.get(cid)
        entry_verdict = entry.get("verdict") if entry else None
        entry_hid = _entry_history_id(entry) if entry else None
        db_hid = latest_history.get(cid)

        if entry and entry_verdict and entry_hid and db_hid \
                and entry_hid == db_hid:
            matched += 1
            verdicts[str(cid)] = {
                "verdict": entry_verdict,
                "is_functional_pass": _is_functional_pass(entry_verdict),
                "history_id": db_hid,
                "annotated": True,
            }
        else:
            if entry and entry_verdict and entry_hid and not db_hid:
                # Report claims a run, DB has no history row → stale join.
                mismatched += 1
            elif entry and entry_verdict and entry_hid and db_hid \
                    and entry_hid != db_hid:
                mismatched += 1
            else:
                missing += 1
            verdicts[str(cid)] = {
                "verdict": None,
                "is_functional_pass": None,
                "history_id": db_hid,
                "annotated": False,
            }

    status = "ok" if not errors and case_ids else "partial"
    return {
        "status": status,
        "project_id": resolved_pid,
        "project": slug,
        "report_path": (
            # Actual ledger file the join used (full-project ledger preferred
            # over the role-batch ledger); falls back to the conventional
            # name when no file was resolved.
            _repo_relative(report_path)
            or (f"notes/{slug}/harness/{REPORT_FILE_NAME}" if slug else None)
        ),
        "report_found": report_found,
        "report_generated_at": (
            report.get("generated_at")
            if isinstance(report, dict) else None
        ),
        "join_summary": {
            "matched": matched,
            "mismatched": mismatched,
            "missing": missing,
        },
        "verdicts": verdicts,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "errors": errors,
    }
