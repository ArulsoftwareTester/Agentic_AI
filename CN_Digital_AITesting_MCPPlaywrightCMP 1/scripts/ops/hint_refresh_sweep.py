"""Hint refresh sweep (role-aware-case-execution-matrix-v2, task9d rollout).

Purpose — the stale-hint rollout mechanism for ALL projects:

Every IntentHints/TestStepComplete column in TestCaseEntity is a snapshot of
the standardizer that ran when the case was written. After ANY standardizer
upgrade, existing cases keep their OLD hints until they are refreshed —
newly generated cases benefit automatically, existing ones never do
(task9d evidence: the 18 prestandardized cases still carried the
label="header menu" flatten because the guard fix came later).

This script re-runs the FIXED standardizer (incremental mode: load
TestCaseDetail from the backend API → LLM → hint gates → persist) over the
selected cases of one project (--project) or every registered project
(--all), so the fix propagates without per-project hand-written scripts.

Safety rails:
  - ``--case-ids`` targets exactly the given ids (recommended for surgical
    reruns; hand-fixed cases such as Teams P1/P19 must never be re-swept).
  - ``--status role_wall,role_privileged`` sweeps the role-matrix suite only.
  - ``--dry-run`` lists the selection without any LLM call.
  - Cases whose project has no config.yaml are skipped with a note.

Post-verify: re-reads the persisted hints and flags any menu step whose
label is still a generic menu phrase (_GENERIC_MENU_LABELS) — the exact
failure signature "Tab/menu 'header menu' not found".

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python scripts/ops/hint_refresh_sweep.py --project dealforce \
        --case-ids 1018173902523863040,1018173908253282304
    python scripts/ops/hint_refresh_sweep.py --project dealforce --dry-run
    python scripts/ops/hint_refresh_sweep.py --all --status role_wall,role_privileged
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from datetime import datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO_ROOT / "scripts"
for _p in (str(_SCRIPTS), str(_SCRIPTS / "ops")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from semantic_harness._00_config.project_config import (
    KNOWN_MCP_PROJECT_KEYS,
    ProjectConfig,
)
from semantic_harness._65_dryrun.batch_standardizer import (
    _GENERIC_MENU_LABELS,
    batch_standardize_cases,
)
from semantic_harness._90_pipeline import case_importer

DEFAULT_BACKEND = "http://localhost:5001"
DEFAULT_STATUS = "role_wall,role_privileged"


def _decode(raw: object) -> str:
    """Backend columns are base64 (some also NVARCHAR) — decode best-effort."""
    s = raw if isinstance(raw, str) else (raw or b"").decode("utf-8", "replace")
    try:
        return base64.b64decode(s).decode("utf-8", "replace")
    except Exception:
        return s


def _select_case_ids(
    project: str, case_ids: list[int], statuses: list[str],
) -> list[int]:
    """Explicit ids win; otherwise select non-deleted cases by status."""
    if case_ids:
        return case_ids
    project_id = int(ProjectConfig.load(project).project_id or 0)
    status_list = ",".join(f"N'{s}'" for s in statuses)
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cur = conn.cursor()
        case_importer._execute(
            cur,
            f"SELECT Id FROM TestCaseEntity WHERE ProjectId = %s "
            f"AND BaseIsDelete = 0 AND RoleHandleStatus IN ({status_list}) "
            f"ORDER BY Id",
            (project_id,),
            conn,
        )
        return [int(r[0]) for r in cur.fetchall()]
    finally:
        conn.close()


def _menu_label_check(ids: list[int]) -> list[dict]:
    """Post-verify: flag persisted menu steps with generic labels."""
    if not ids:
        return []
    id_list = ",".join(str(i) for i in ids)
    conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        cur = conn.cursor()
        case_importer._execute(
            cur,
            f"SELECT Id, IntentHints FROM TestCaseEntity "
            f"WHERE Id IN ({id_list}) AND BaseIsDelete = 0",
            (),
            conn,
        )
        rows = cur.fetchall()
    finally:
        conn.close()
    flagged: list[dict] = []
    for cid, raw in rows:
        try:
            hints = json.loads(_decode(raw))
        except Exception:
            continue
        for h in hints if isinstance(hints, list) else []:
            tgt = h.get("Target") if isinstance(h.get("Target"), dict) else h
            if str(tgt.get("target_type") or "") != "menu_item":
                continue
            label = str(tgt.get("label") or "").strip()
            if label.lower() in _GENERIC_MENU_LABELS:
                flagged.append({"id": int(cid), "step": h.get("StepNo"),
                                "label": label})
    return flagged


def _sweep_project(
    project: str, ids: list[int], backend: str, dry_run: bool,
) -> dict:
    entry: dict = {"project": project, "selected": len(ids)}
    # BEFORE-check: the current stale signature (generic menu labels) —
    # proves the sweep actually changed something when it drops to 0.
    entry["generic_menu_labels_before"] = _menu_label_check(ids)
    if dry_run:
        entry["mode"] = "dry_run"
        entry["case_ids"] = ids
        return entry
    result = batch_standardize_cases(
        project=project, case_ids=ids, backend_api_url=backend,
        # keyword-only required by the signature; unused in incremental
        # mode (cases come from TestCaseDetail via the backend API).
        cases_json_path="",
    )
    entry["mode"] = "standardize"
    entry["result"] = {
        k: v for k, v in result.items() if k != "standardized_cases"
    }
    entry["generic_menu_labels_left"] = _menu_label_check(ids)
    return entry


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--project", help="single project name (e.g. dealforce)")
    g.add_argument("--all", action="store_true",
                   help="sweep every registered project")
    ap.add_argument("--case-ids", default="",
                    help="comma-separated TestCaseEntity.Id list "
                         "(surgical mode, overrides --status)")
    ap.add_argument("--status", default=DEFAULT_STATUS,
                    help=f"status filter (default: {DEFAULT_STATUS})")
    ap.add_argument("--backend-api-url", default=DEFAULT_BACKEND)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    projects = (
        sorted(KNOWN_MCP_PROJECT_KEYS) if args.all else [args.project]
    )
    explicit_ids = [
        int(x) for x in args.case_ids.split(",") if x.strip()
    ] if args.case_ids else []
    statuses = [s.strip() for s in args.status.split(",") if s.strip()]

    report: dict = {
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "backend": args.backend_api_url,
        "dry_run": args.dry_run,
        "projects": [],
    }
    for name in projects:
        try:
            ids = _select_case_ids(name, explicit_ids, statuses)
        except FileNotFoundError as exc:
            print(f"[sweep] {name}: SKIP ({exc})")
            report["projects"].append(
                {"project": name, "skipped": "no config.yaml"})
            continue
        if not ids:
            print(f"[sweep] {name}: 0 cases selected — nothing to do")
            report["projects"].append(
                {"project": name, "selected": 0})
            continue
        print(f"[sweep] {name}: {len(ids)} cases")
        entry = _sweep_project(name, ids, args.backend_api_url, args.dry_run)
        before = entry.get("generic_menu_labels_before") or []
        left = entry.get("generic_menu_labels_left")
        print(f"[sweep] {name}: generic-menu-label before={len(before)} "
              f"after={len(left) if left is not None else 'n/a (dry-run)'}")
        for f in (left or [])[:10]:
            print(f"   !! case {f['id']} step {f['step']} label={f['label']!r}")
        report["projects"].append(entry)

    report["finished_at"] = datetime.now().isoformat(timespec="seconds")
    for name in projects:
        out = (
            _REPO_ROOT / "notes" / name / "harness"
            / "hint_refresh_sweep_report.json"
        )
        entry = next((e for e in report["projects"]
                      if e.get("project") == name), None)
        if entry is None:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(entry, indent=2, ensure_ascii=False),
            encoding="utf-8")
        print(f"[report] {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
