"""Task 3 (Phase P3) real-config dry-run for the P56-P59 fault templates.

Drives the PRODUCTION channel end-to-end — real project config
(``configure_for_project(project)``), real element registry, real router
(``_auto_route``), real SCENARIO_REGISTRY dispatch — and archives at least
one resolved skeleton (or the recorded self-skip reason) per fault family
to ``notes/<project>/harness/fault_injection_dry_run_samples.json``.

Usage (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python scripts/ops/task3_fault_dry_run.py [--project dealforce]

Idempotent artifact overwrite (a snapshot, not a ledger). Task 6 batch
re-runs can re-invoke this to re-verify the fault families before
enqueueing.
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in __import__("sys").path:
    __import__("sys").path.insert(0, str(_SCRIPTS))

from semantic_harness._00_config.nav_menu_config import configure_for_project
from semantic_harness._50_scenarios.scenario_router import (
    _auto_route,
    _extract_elements_by_page,
)
from semantic_harness._50_scenarios.scenario_templates import SCENARIO_REGISTRY

FAULT_SIDS = ("P56", "P57", "P58", "P59")


class _SkipReasonCapture(logging.Handler):
    """Capture INFO records (template self-skip reasons) for the report."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.records: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.records.append(record.getMessage())
        except Exception:
            pass


def _registry_by_page(registry: list) -> dict:
    pages: dict = {}
    for element in registry:
        pages.setdefault(element.get("page"), []).append(element)
    return pages


def run(project: str) -> int:
    configure_for_project(project)
    registry_path = _REPO_ROOT / "notes" / project / "harness" / (
        "element_registry.json"
    )
    registry = json.loads(registry_path.read_text(encoding="utf-8"))

    capture = _SkipReasonCapture()
    root_logger = logging.getLogger()
    previous_level = root_logger.level
    # Templates self-skip via logger.info — with the default WARNING root
    # level the record never reaches the handler, so widen it for the run.
    # Root-only attachment: child records propagate here (a second handler
    # on a namespace logger would capture every record twice).
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(capture)

    samples: list[dict] = []
    for page, _elements in _registry_by_page(registry).items():
        elements = _extract_elements_by_page(registry, page)
        for assignment in _auto_route(page, elements):
            sid = assignment.scenario_id
            if sid not in FAULT_SIDS:
                continue
            capture.records.clear()
            builder = SCENARIO_REGISTRY[sid]
            steps = builder(
                page, [], rules=None, locators=None,
                search_inventory=None, params=assignment.params,
            )
            samples.append({
                "scenario_id": sid,
                "page": page,
                "params": assignment.params,
                "resolved": bool(steps),
                "step_count": len(steps),
                "skip_reasons": list(capture.records),
                "skeleton_actions": [s.get("action") for s in steps],
                "guard_precondition": next(
                    (
                        s.get("action") for s in steps
                        if "at least 1 row containing" in str(s.get("action"))
                    ),
                    None,
                ),
                "negative_verify": next(
                    (
                        s.get("action") for s in steps
                        if str(s.get("action")).startswith("Verify no new row")
                    ),
                    None,
                ),
            })
    root_logger.removeHandler(capture)
    root_logger.setLevel(previous_level)

    by_sid: dict = {}
    for sample in samples:
        by_sid.setdefault(sample["scenario_id"], []).append(sample)

    payload = {
        "purpose": (
            "Task 3 Phase P3 — real-config dry-run of the P56-P59 "
            "fault-injection templates through the production router"
        ),
        "project": project,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "route_summary": {
            sid: {
                "pages_routed": sorted(s["page"] for s in entries),
                "resolved": sum(1 for s in entries if s["resolved"]),
                "skipped": sum(1 for s in entries if not s["resolved"]),
            }
            for sid, entries in sorted(by_sid.items())
        },
        "samples": samples,
    }
    out_path = (
        _REPO_ROOT / "notes" / project / "harness"
        / "fault_injection_dry_run_samples.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )

    print(f"[fault-dry-run] {out_path}")
    for sid, info in payload["route_summary"].items():
        print(f"  {sid}: routed={info['pages_routed']} "
              f"resolved={info['resolved']} skipped={info['skipped']}")
    missing = [sid for sid in FAULT_SIDS if sid not in by_sid]
    if missing:
        print(f"  NOT ROUTED on any page: {missing}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="dealforce")
    return run(parser.parse_args().project)


if __name__ == "__main__":
    raise SystemExit(main())
