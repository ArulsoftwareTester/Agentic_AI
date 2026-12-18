"""Restore RunHistory.TestStepComplete to match TestCaseEntity.TestStepComplete
for affected row_spec cases.

When StandardizeViaOpenAi runs, it overwrites BOTH TestCaseEntity.TestStepComplete
AND TestCaseRunHistoryEntity.TestStepComplete. After restore_row_spec_intent_hint
fixes TestCaseEntity, RunHistory also needs the same fix to prevent stale data
being read by PhaseExecutor.

Usage:
    $env:HARNESS_DB_CONN_STR = "..."
    python -m semantic_harness._90_pipeline.restore_runhistory_row_spec
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._90_pipeline.case_importer import (
    DEFAULT_CONN_STR,
    _execute,
    _get_connection,
)


AFFECTED_CASE_IDS = [
    1006599344905916416,
    1006599345484730368,
    1006599346067738624,
    1006599350148796416,
    1006599350735998976,
    1006599351323201536,
    1006599371371974656,
    1006599372311498752,
    1006599372970004480,
]


def _restore_step_intent_hint(step: dict) -> bool:
    action = step.get("action", "")
    if "first row" not in action:
        return False

    hint = step.get("intent_hint")
    if not hint or not isinstance(hint, dict):
        return False

    if hint.get("row_spec") == "first":
        return False

    hint["target_type"] = "row"
    hint["label"] = None
    hint["row"] = None
    hint["row_spec"] = "first"
    hint["container_anchor"] = {"heading": "Test Case ID"}
    return True


def restore_runhistory(conn, case_id: int) -> tuple[int, int]:
    """Restore all RunHistory rows for a case. Returns (rows_scanned, rows_modified)."""
    cursor = conn.cursor()
    _execute(cursor,
             "SELECT Id, TestStepComplete FROM TestCaseRunHistoryEntity WHERE TestCaseId = %s",
             (case_id,), conn)
    rows = cursor.fetchall()
    if not rows:
        return 0, 0

    modified_count = 0
    for row in rows:
        rh_id = row[0]
        b64 = row[1]
        if not b64:
            continue

        decoded = base64.b64decode(b64).decode("utf-8")
        data = json.loads(decoded)

        step_modified = 0
        for step in data.get("steps", []):
            if _restore_step_intent_hint(step):
                step_modified += 1

        if step_modified == 0:
            continue

        new_json = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        new_b64 = base64.b64encode(new_json.encode("utf-8")).decode("ascii")
        _execute(cursor,
                 "UPDATE TestCaseRunHistoryEntity SET TestStepComplete = %s WHERE Id = %s",
                 (new_b64, rh_id), conn)
        modified_count += 1

    conn.commit()
    return len(rows), modified_count


def main() -> int:
    conn_str = os.environ.get("HARNESS_DB_CONN_STR") or DEFAULT_CONN_STR
    if not conn_str:
        print("ERROR: Set $env:HARNESS_DB_CONN_STR first", file=sys.stderr)
        return 1

    print(f"Restoring RunHistory.TestStepComplete for {len(AFFECTED_CASE_IDS)} cases...")
    conn = _get_connection(conn_str)
    total_modified = 0
    for cid in AFFECTED_CASE_IDS:
        scanned, modified = restore_runhistory(conn, cid)
        print(f"  Case Id={cid} — scanned {scanned} run-history rows, modified {modified}")
        total_modified += modified

    conn.close()
    print(f"\nDone. Restored {total_modified} run-history row(s) total.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
