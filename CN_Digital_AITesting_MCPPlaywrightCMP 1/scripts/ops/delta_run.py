#!/usr/bin/env python
"""Delta run thin orchestrator (spec: reflect-ontology-ai-first-dimensions Task 4).

Wraps exactly two VERIFIED existing paths — no new mechanisms:

  A) rerun-affected
       change_impact_report.json (notes/<project>/harness/) .affected_case_ids
       -> ids-file notes/<project>/harness/_delta_affected_case_ids.json
          (shape accepted by rerun_with_canary: dict with "case_ids")
       -> scripts/ops/rerun_with_canary.py --project <p> --ids-file <f>
          --canary N (default 3)

  B) regen-delta
       python -m semantic_harness._90_pipeline.run_pipeline --project <p>
           --from-stage case_generator --import-mode incremental
       -> then path A.
       Verified flags (run_pipeline argparse): STAGE_ORDER has NO "generate"
       stage — the real stage name is "case_generator"; --import-mode
       incremental is a real choice (insert/upsert/delete/incremental).
       Known behavior: --from-stage case_generator skips source_probe, so the
       in-pipeline change_impact_report is not reloaded and incremental import
       degrades to upsert-without-delete (safe, logged by case_importer).

DEFAULT IS DRY-RUN: prints the plan (mode / affected case count / report
as-of / exact commands) and exits 0 without touching anything.
Pass --execute to actually run.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def load_impact_report(project: str) -> tuple[Path, dict]:
    path = REPO / "notes" / project / "harness" / "change_impact_report.json"
    if not path.exists():
        raise SystemExit(
            f"ERROR: change_impact_report.json not found: {path}\n"
            "  It is written by the pipeline source_probe stage "
            "(run_pipeline) or by: python -m "
            "semantic_harness._90_pipeline.change_detector --old <prev.json> "
            "--new <static_probe_results.json>"
        )
    return path, json.loads(path.read_text(encoding="utf-8"))


def report_as_of(path: Path, report: dict) -> tuple[str, str]:
    """Return (as_of_string, source) — report field if present, else mtime."""
    for key in ("as_of", "generated_at", "timestamp", "created_at"):
        if report.get(key):
            return str(report[key]), f"report field '{key}'"
    return (time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(path.stat().st_mtime)),
            "file mtime")


def build_steps(project: str, mode: str, canary: int,
                ids_file: Path) -> list[tuple[str, list[str], Path]]:
    """The exact (label, command, cwd) chain for the selected mode."""
    steps: list[tuple[str, list[str], Path]] = []
    if mode == "regen-delta":
        steps.append((
            "regen-delta pipeline",
            [sys.executable, "-m", "semantic_harness._90_pipeline.run_pipeline",
             "--project", project,
             "--from-stage", "case_generator",
             "--import-mode", "incremental"],
            REPO / "scripts",
        ))
    steps.append((
        f"rerun-affected canary(canary={canary})",
        [sys.executable, str(REPO / "scripts" / "ops" / "rerun_with_canary.py"),
         "--project", project,
         "--ids-file", str(ids_file),
         "--canary", str(canary)],
        REPO,
    ))
    return steps


def run_step(label: str, cmd: list[str], cwd: Path) -> int:
    print(f"\n=== [{label}] cwd={cwd}")
    print(f"    $ {cmd[0]} {' '.join(cmd[1:])}")
    proc = subprocess.run(cmd, cwd=str(cwd))
    if proc.returncode != 0:
        print(f"[{label}] FAILED exit={proc.returncode} — chain stopped.")
    return proc.returncode


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(
        description="Delta run thin orchestrator (default: dry-run plan)")
    ap.add_argument("--project", required=True, help="e.g. dealforce")
    ap.add_argument("--mode", choices=["rerun-affected", "regen-delta"],
                    default="rerun-affected")
    ap.add_argument("--canary", type=int, default=3)
    ap.add_argument("--execute", action="store_true",
                    help="actually run (default: dry-run plan only)")
    args = ap.parse_args()

    report_path, report = load_impact_report(args.project)
    try:
        ids = [int(i) for i in report.get("affected_case_ids", [])]
    except (TypeError, ValueError) as exc:
        raise SystemExit(f"ERROR: malformed affected_case_ids in "
                         f"{report_path}: {exc}")
    as_of, as_of_src = report_as_of(report_path, report)
    ids_file = REPO / "notes" / args.project / "harness" / \
        "_delta_affected_case_ids.json"
    steps = build_steps(args.project, args.mode, args.canary, ids_file)

    print("=" * 72)
    print("DELTA RUN PLAN" + ("" if args.execute else
                             "  (DRY-RUN — nothing will be touched)"))
    print("=" * 72)
    print(f"mode:            {args.mode}")
    print(f"project:         {args.project}")
    print(f"impact report:   {report_path}")
    print(f"report as-of:    {as_of}  ({as_of_src})")
    print(f"affected cases:  {len(ids)}")
    if ids:
        preview = ", ".join(str(i) for i in ids[:10])
        print(f"affected ids:    {preview}{' …' if len(ids) > 10 else ''}")
    else:
        print("affected ids:    (empty — rerun step will be a no-op)")
    print(f"ids-file:        {ids_file} "
          f"({'will be written' if args.execute else 'WOULD be written'})")
    for i, (label, cmd, cwd) in enumerate(steps, 1):
        print(f"\nstep {i}: {label}")
        print(f"  cwd: {cwd}")
        print(f"  $ {' '.join(cmd)}")
    if args.mode == "regen-delta":
        print("\nnote: --from-stage case_generator skips source_probe, so the")
        print("      in-pipeline change_impact_report is not reloaded;")
        print("      incremental import then upserts WITHOUT deleting")
        print("      (verified safe behavior in case_importer).")

    if not args.execute:
        print("\nDRY-RUN complete — re-run with --execute to actually run.")
        return 0

    if not ids:
        print("\naffected_case_ids is EMPTY — nothing to rerun. Exit 0.")
        return 0

    ids_file.parent.mkdir(parents=True, exist_ok=True)
    payload = {"source": "change_impact_report.json", "as_of": as_of,
               "case_ids": ids}
    ids_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"\nids-file written: {ids_file} ({len(ids)} ids)")

    for label, cmd, cwd in steps:
        rc = run_step(label, cmd, cwd)
        if rc:
            return rc
    print("\nDELTA RUN complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
