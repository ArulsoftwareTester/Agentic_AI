#!/usr/bin/env python
"""Re-generate IntentHints for all cases via backend API (2026-08-18 fix).

Root cause: import_pre_sediment.py's _build_intent_hint_entries_for_case did
not prepend the project navigator step entry nor shift StepNo +1, causing
IntentHints StepNo to mismatch TestStepComplete step_no (pass rate=0%).

This script loads the standardized cases from generated_cases_v2_standardized.json
and calls persist_intent_hints_via_api to re-write IntentHints via the backend
API (/TestCase/UpdateIntentHints), now with the project navigator step fix applied.

Usage:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python scripts/semantic_harness/_90_pipeline/regen_intenthints.py
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

# Ensure semantic_harness is importable — scripts/ is the package root
_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent.parent))  # scripts/

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._75_import.import_pre_sediment import (
    persist_intent_hints_via_api,
)
from semantic_harness._90_pipeline.case_importer import DEFAULT_CONN_STR

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("regen_intenthints")


def main() -> int:
    project_name = "testing_coworker"
    config = ProjectConfig.load(project_name)
    if not config.project_id:
        logger.error("project_id is 0 in config — aborting")
        return 1

    cases_path = config.output_dir / "generated_cases_v2_standardized.json"
    if not cases_path.exists():
        # Fallback to generated_cases_v2.json (pre-standardize)
        cases_path = config.output_dir / "generated_cases_v2.json"
    if not cases_path.exists():
        logger.error("No cases file found at %s — run pipeline first", cases_path)
        return 1

    logger.info("Loading cases from %s", cases_path)
    raw = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = raw.get("cases", []) if isinstance(raw, dict) else raw
    logger.info("Loaded %d cases", len(cases))

    conn_str = DEFAULT_CONN_STR
    if not conn_str:
        logger.error("HARNESS_DB_CONN_STR env var not set — aborting")
        return 1

    backend_api_url = "http://localhost:5001"
    logger.info(
        "Re-persisting IntentHints via API (project_id=%d, api=%s)...",
        config.project_id, backend_api_url,
    )

    results = persist_intent_hints_via_api(
        cases=cases,
        project_id=config.project_id,
        conn_str=conn_str,
        backend_api_url=backend_api_url,
    )

    persisted = sum(1 for r in results if r.persisted)
    failed = sum(1 for r in results if not r.persisted)
    total_steps = sum(r.steps_persisted for r in results if r.persisted)
    logger.info(
        "Done: %d cases persisted (%d steps), %d failed/skipped",
        persisted, total_steps, failed,
    )
    # Print first few failures for diagnostics
    for r in results[:5]:
        if not r.persisted:
            logger.info("  FAILED: %s — %s", r.case_name, r.reason)
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
