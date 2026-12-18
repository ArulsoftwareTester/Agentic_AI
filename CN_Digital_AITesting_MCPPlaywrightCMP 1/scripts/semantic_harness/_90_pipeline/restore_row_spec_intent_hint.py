"""Restore harness-written intent_hint with row_spec for cases where LLM
StandardizeViaOpenAi reverted row_spec back to label="first row".

This is a one-shot repair script. After running it, the proper fix is:
1. Strengthen Standardize prompt (already done — rule is at line 286 of
   01-StandardizeTestSteps-System.txt)
2. Add post-standardize normalizer in OrchestratorEngine.StandardizeViaOpenAiAsync
   that detects positional phrases in label and rewrites to row_spec

Affected cases: 9 cases with row_spec="first" that were overwritten when
IsRunFromStart=true triggered StandardizeViaOpenAi.

Usage:
    $env:HARNESS_DB_CONN_STR = "..."
    python -m semantic_harness._90_pipeline.restore_row_spec_intent_hint
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

# Add scripts/ to sys.path so we can import semantic_harness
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
    """Restore a single step's intent_hint to use row_spec.

    Returns True if the step was modified.
    """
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


def restore_case(conn, case_id: int) -> tuple[bool, str]:
    """Restore a single case's TestStepComplete.

    Returns (success, message).
    """
    cursor = conn.cursor()
    _execute(cursor, "SELECT TestStepComplete FROM TestCaseEntity WHERE Id = %s",
             (case_id,), conn)
    row = cursor.fetchone()
    if not row:
        return False, f"Case Id={case_id} not found"

    b64 = row[0]
    if not b64:
        return False, f"Case Id={case_id} has empty TestStepComplete"

    decoded = base64.b64decode(b64).decode("utf-8")
    data = json.loads(decoded)

    modified_count = 0
    for step in data.get("steps", []):
        if _restore_step_intent_hint(step):
            modified_count += 1

    if modified_count == 0:
        return True, f"Case Id={case_id} — no changes needed (already correct)"

    new_json = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    new_b64 = base64.b64encode(new_json.encode("utf-8")).decode("ascii")

    _execute(cursor, "UPDATE TestCaseEntity SET TestStepComplete = %s WHERE Id = %s",
             (new_b64, case_id), conn)
    conn.commit()
    return True, f"Case Id={case_id} — restored {modified_count} step(s) with row_spec"


def main() -> int:
    conn_str = os.environ.get("HARNESS_DB_CONN_STR") or DEFAULT_CONN_STR
    if not conn_str:
        print("ERROR: Set $env:HARNESS_DB_CONN_STR first", file=sys.stderr)
        return 1

    print(f"Restoring {len(AFFECTED_CASE_IDS)} affected cases...")
    conn = _get_connection(conn_str)
    success_count = 0
    for cid in AFFECTED_CASE_IDS:
        try:
            ok, msg = restore_case(conn, cid)
            print(f"  {msg}")
            if ok:
                success_count += 1
        except Exception as e:
            print(f"  Case Id={cid} — ERROR: {e}")

    conn.close()
    print(f"\nDone. Restored {success_count}/{len(AFFECTED_CASE_IDS)} cases.")
    return 0 if success_count == len(AFFECTED_CASE_IDS) else 1


if __name__ == "__main__":
    sys.exit(main())
