"""Migrate long TestIds to <=30 chars (one-off, safe to delete after run).

User reported TestIds like
  TC-CAPABILITYINSIGHTS_SEARCH_SPECIALCHAR_SEARCH_ACTION_OR_SELECTOR_OR_TARGET_SEARCH_INPUTSE_28D7C130
are too long for the Library UI. generate_meaningful_test_id now caps at 30
chars, but existing DB rows still hold the old long values.

This script re-generates TestId for every row with LEN(TestId) > 30 using
the new short generator, ensuring uniqueness by appending a hash suffix when
a collision occurs.

Run once. Safe to re-run (idempotent — only touches rows still > 30 chars).
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from semantic_harness._75_import.import_pre_sediment import _get_connection
from semantic_harness._90_pipeline.case_importer import (
    DEFAULT_CONN_STR,
    generate_meaningful_test_id,
)


def _unique_test_id(case_name: str, existing: set[str]) -> str:
    """Generate a short TestId, guaranteeing uniqueness against `existing`.

    If the generated id collides, append a short hash of the original case_name
    until unique.
    """
    new_id = generate_meaningful_test_id(case_name)
    if new_id not in existing:
        return new_id
    # Collision — append hash suffix until unique (keeps <=30 chars)
    h = hashlib.md5(case_name.encode("utf-8")).hexdigest()[:6].upper()
    base = new_id
    # Trim base to fit: TC-{base(19)}_{hash6} = 3+19+1+6 = 29
    max_base = 30 - 1 - 6  # underscore + hash
    if len(base) > max_base:
        base = base[:max_base]
    candidate = f"{base}_{h}"
    # Last-resort: if still colliding, increment hash length
    while candidate in existing:
        h = hashlib.md5((case_name + candidate).encode("utf-8")).hexdigest()[:6].upper()
        candidate = f"{base}_{h}"
    return candidate


def main() -> None:
    conn = _get_connection(DEFAULT_CONN_STR)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT Id, TestId FROM TestCaseEntity WHERE LEN(TestId) > 30 ORDER BY Id"
    )
    rows = cursor.fetchall()
    print(f"Found {len(rows)} rows with TestId > 30 chars")

    # Load all existing TestIds for collision detection
    cursor.execute("SELECT TestId FROM TestCaseEntity WHERE TestId IS NOT NULL")
    existing = {r[0] for r in cursor.fetchall() if r[0]}
    # Remove the ones we're about to update (so they can be re-used if short)
    updating_ids = {r[1] for r in rows}
    existing -= updating_ids

    updated = 0
    skipped = 0
    for row_id, old_test_id in rows:
        # Use the old TestId as the "case_name" source — generate_meaningful_test_id
        # strips TC- prefix naturally via the cleaning step.
        case_name_for_gen = old_test_id[3:] if old_test_id.startswith("TC-") else old_test_id
        new_id = _unique_test_id(case_name_for_gen, existing)
        if new_id == old_test_id:
            skipped += 1
            continue
        cursor.execute(
            "UPDATE TestCaseEntity SET TestId = %s WHERE Id = %s",
            (new_id, row_id),
        )
        existing.add(new_id)
        updated += 1
        print(f"  {old_test_id[:50]}... -> {new_id}")

    conn.commit()
    conn.close()
    print(f"\nDone: updated={updated}, skipped={skipped}")


if __name__ == "__main__":
    main()
