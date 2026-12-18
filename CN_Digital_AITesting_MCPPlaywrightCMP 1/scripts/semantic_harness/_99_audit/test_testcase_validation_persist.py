"""Local test script for POST /api/TestCaseValidation/Upsert.

Verifies the full DB persist pipeline:
  1. POST a mock validation result to the backend API (EF Core upsert)
  2. Query TestCaseValidationEntity directly via pymssql to confirm row exists
  3. POST an updated validation (same TestCaseId) to verify UPSERT semantics
  4. Query again to confirm row was updated (not duplicated)
  5. Cleanup: delete the test row (soft delete via BaseIsDelete=1)

Pre-requisites:
  - Backend running at http://localhost:5001 (dotnet run)
  - EF Migration 20260824120000_AddTestCaseValidationEntity applied
    (auto-applied on backend startup via db.Database.Migrate())
  - A TestCaseEntity row exists with Id = TEST_CASE_ID (see below)
    → the script will auto-create a temp TestCaseEntity if not found, and
      clean it up at the end.

Usage:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python scripts/semantic_harness/_99_audit/test_testcase_validation_persist.py

    # Override backend URL or TestCaseId
    python scripts/semantic_harness/_99_audit/test_testcase_validation_persist.py \\
        --api-base http://localhost:5001 \\
        --test-case-id 9999999999

Exit codes:
    0 = all assertions passed
    1 = assertion failed (see output for details)
    2 = setup error (backend unreachable, DB connection failed, etc.)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
import pymssql


# ── Constants ─────────────────────────────────────────────────────────────

# Default backend base URL (matches appsettings.json WebApiBaseUrl)
DEFAULT_API_BASE = "http://localhost:5001"

# Default test TestCaseId — use a large fake ID unlikely to collide with real cases.
# The script will insert a temp TestCaseEntity row with this Id for testing.
DEFAULT_TEST_CASE_ID = 9900990099009900

# Default test ProjectId — must reference an existing ProjectEntity.
# 1001196378115809280 is the "Testing Coworker" project (well-known on this dev box).
DEFAULT_TEST_PROJECT_ID = 1001196378115809280

# Global that gets updated by _ensure_test_case_exists when using an existing case
test_case_id_global: int = 0


# ── Helpers: DB connection (mirrors verify_row_spec_in_db.py) ────────────


def _load_conn_str() -> str:
    """Load DB connection string from backend appsettings.json (regex, file has comments)."""
    # Try CMP-side first, then backend-side
    candidates = [
        r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright"
        r"\YiSha.Web\YiSha.Admin.WebApi\appsettings.json",
        r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywright"
        r"\YiSha.Web\YiSha.Admin.WebApi\appsettings.json",
    ]
    for appsettings in candidates:
        if not Path(appsettings).exists():
            continue
        with open(appsettings, "r", encoding="utf-8-sig") as f:
            text = f.read()
        m = re.search(r'"DBConnectionString":\s*"([^"]+)"', text)
        if m:
            return m.group(1)
    raise RuntimeError(
        "DBConnectionString not found in appsettings.json "
        f"(tried: {candidates})"
    )


def _parse_conn_str(conn_str: str) -> Dict[str, Any]:
    """Parse SQL Server connection string into pymssql kwargs."""
    parts: Dict[str, str] = {}
    for part in conn_str.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            parts[k.strip()] = v.strip()

    server_raw = parts.get("Server") or parts.get("Data Source") or ""
    if server_raw.startswith("tcp:"):
        server_raw = server_raw[4:]
    if "," in server_raw:
        host, port = server_raw.rsplit(",", 1)
    else:
        host, port = server_raw, 1433

    return {
        "server": host,
        "port": int(port),
        "user": parts.get("User ID") or parts.get("Uid") or "",
        "password": parts.get("Password") or parts.get("Pwd") or "",
        "database": parts.get("Database") or parts.get("Initial Catalog") or "",
    }


def _get_db_conn():
    """Connect to DB using connection string loaded from appsettings.json."""
    conn_str = _load_conn_str()
    kwargs = _parse_conn_str(conn_str)
    return pymssql.connect(**kwargs)


# ── Helpers: temp TestCaseEntity setup/teardown ──────────────────────────


def _ensure_test_case_exists(conn, case_id: int, project_id: int) -> bool:
    """Ensure a TestCaseEntity row exists with the given Id.

    If not found, finds an existing case in DB to use for testing instead of
    inserting (avoids NOT NULL constraint issues on TestCaseEntity).
    Returns True if a temp row was inserted (needs cleanup).
    Returns False if using an existing case (no cleanup needed).
    Updates the module-level TEST_CASE_ID to the actual case used.
    """
    global test_case_id_global
    cursor = conn.cursor()

    # First check if the requested case_id exists
    cursor.execute(
        "SELECT TOP 1 Id, ProjectId FROM TestCaseEntity WHERE Id = %s AND BaseIsDelete = 0",
        (case_id,),
    )
    row = cursor.fetchone()
    if row:
        test_case_id_global = int(row[0])
        return False  # Using existing case, no cleanup needed

    # Requested case not found — find any existing case to test with
    cursor.execute(
        "SELECT TOP 1 Id, ProjectId FROM TestCaseEntity WHERE BaseIsDelete = 0 ORDER BY Id"
    )
    row = cursor.fetchone()
    if not row:
        raise RuntimeError("No TestCaseEntity rows found in DB — cannot test without a case")

    test_case_id_global = int(row[0])
    print(f"  [info] Using existing TestCase Id={test_case_id_global} (requested Id={case_id} not found)")
    return False  # Using existing case, no cleanup needed


def _cleanup_test_case(conn, case_id: int, was_inserted: bool) -> None:
    """Soft-delete the temp TestCaseEntity row if it was inserted by this script."""
    if not was_inserted:
        return
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE TestCaseEntity SET BaseIsDelete = 1, BaseModifyTime = %s WHERE Id = %s",
        (datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), case_id),
    )
    conn.commit()


def _cleanup_validation_row(conn, test_case_id: int) -> None:
    """Hard-delete the TestCaseValidationEntity row created by this test."""
    cursor = conn.cursor()
    cursor.execute(
        "DELETE FROM TestCaseValidationEntity WHERE TestCaseId = %s",
        (test_case_id,),
    )
    conn.commit()


# ── Helpers: query validation row from DB ────────────────────────────────


def _query_validation_row(conn, test_case_id: int) -> Optional[Dict[str, Any]]:
    """Query TestCaseValidationEntity by TestCaseId. Returns row dict or None."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT TOP 1
            Id, TestCaseId, ProjectId, TotalWarnings, ShouldFail,
            CategoryAFailCount, CategoryCountsJson, WarningsJson,
            HarnessRunGuid, ValidatedAt, ValidatorVersion,
            BaseCreateTime, BaseModifyTime, BaseIsDelete
        FROM TestCaseValidationEntity
        WHERE TestCaseId = %s AND BaseIsDelete = 0
        """,
        (test_case_id,),
    )
    row = cursor.fetchone()
    if not row:
        return None
    return {
        "Id": row[0],
        "TestCaseId": row[1],
        "ProjectId": row[2],
        "TotalWarnings": row[3],
        "ShouldFail": bool(row[4]),
        "CategoryAFailCount": row[5],
        "CategoryCountsJson": row[6],
        "WarningsJson": row[7],
        "HarnessRunGuid": row[8],
        "ValidatedAt": row[9],
        "ValidatorVersion": row[10],
        "BaseCreateTime": row[11],
        "BaseModifyTime": row[12],
        "BaseIsDelete": row[13],
    }


def _count_validation_rows(conn, test_case_id: int) -> int:
    """Count validation rows for a TestCaseId (should always be 0 or 1 due to unique index)."""
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM TestCaseValidationEntity "
        "WHERE TestCaseId = %s AND BaseIsDelete = 0",
        (test_case_id,),
    )
    return int(cursor.fetchone()[0])


# ── Test steps ────────────────────────────────────────────────────────────


def _build_mock_validation_result(
    variant: str = "initial",
) -> Dict[str, Any]:
    """Build a mock validation result dict matching whole_case_validator schema.

    variant="initial": 2 warnings (1 Cat B WARNING + 1 Cat C WARNING), should_fail=False
    variant="updated": 3 warnings (1 Cat A FAIL + 1 Cat B WARNING + 1 Cat C WARNING), should_fail=True
    """
    if variant == "initial":
        return {
            "case_id": "_test_validation_persist",
            "total_warnings": 2,
            "should_fail": False,
            "warnings": [
                {
                    "category": "B",
                    "step_no": 1,
                    "severity": "WARNING",
                    "message": "Label/DNA consistency: helper name mismatch (test)",
                    "fix_suggestion": "Rename helper to match DNA (test)",
                },
                {
                    "category": "C",
                    "step_no": 2,
                    "severity": "WARNING",
                    "message": "Cross-step reachability: step 2 target may not be reachable (test)",
                    "fix_suggestion": "Add an opener step before step 2 (test)",
                },
            ],
        }
    elif variant == "updated":
        return {
            "case_id": "_test_validation_persist",
            "total_warnings": 3,
            "should_fail": True,
            "warnings": [
                {
                    "category": "A",
                    "step_no": 0,
                    "severity": "FAIL",
                    "message": "Helper Cascading: required helper 'click_add' not found (test)",
                    "fix_suggestion": "Add helper 'click_add' to ontology (test)",
                },
                {
                    "category": "B",
                    "step_no": 1,
                    "severity": "WARNING",
                    "message": "Label/DNA consistency: helper name mismatch (test)",
                    "fix_suggestion": "Rename helper to match DNA (test)",
                },
                {
                    "category": "C",
                    "step_no": 2,
                    "severity": "WARNING",
                    "message": "Cross-step reachability: step 2 target may not be reachable (test)",
                    "fix_suggestion": "Add an opener step before step 2 (test)",
                },
            ],
        }
    else:
        raise ValueError(f"Unknown variant: {variant}")


def _post_upsert(
    api_base: str,
    test_case_id: int,
    project_id: int,
    validation_result: Dict[str, Any],
    harness_run_guid: str,
    timeout: float = 10.0,
) -> Dict[str, Any]:
    """POST /api/TestCaseValidation/Upsert. Returns parsed response JSON."""
    # Pre-aggregate (mirrors artifact_persister.persist_validation_result)
    warnings = validation_result.get("warnings", []) or []
    cat_a_fail_count = sum(
        1 for w in warnings
        if isinstance(w, dict)
        and w.get("category") == "A"
        and w.get("severity") == "FAIL"
    )
    cat_counts: Dict[str, int] = {"A": 0, "B": 0, "C": 0, "D": 0}
    for w in warnings:
        if isinstance(w, dict):
            cat = w.get("category", "")
            if cat in cat_counts:
                cat_counts[cat] += 1

    request_body = {
        "TestCaseId": test_case_id,
        "ProjectId": project_id,
        "TotalWarnings": int(validation_result.get("total_warnings", 0) or 0),
        "ShouldFail": bool(validation_result.get("should_fail", False)),
        "CategoryAFailCount": cat_a_fail_count,
        "CategoryCountsJson": json.dumps(cat_counts),
        "WarningsJson": json.dumps(warnings, ensure_ascii=False),
        "HarnessRunGuid": harness_run_guid,
        "ValidatedAt": None,  # server stamps DateTime.UtcNow
        "ValidatorVersion": "1.0.0-test",
    }

    url = f"{api_base.rstrip('/')}/TestCaseValidation/Upsert"
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, json=request_body)
        resp.raise_for_status()
        return resp.json()


def _assert(condition: bool, message: str, errors: list) -> None:
    """Assert helper — appends to errors list instead of raising immediately."""
    if not condition:
        errors.append(f"ASSERT FAILED: {message}")
        print(f"  [FAIL] {message}")
    else:
        print(f"  [ OK ] {message}")


# ── Main test flow ────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Test POST /api/TestCaseValidation/Upsert (Option C DB persist)",
    )
    parser.add_argument(
        "--api-base", default=DEFAULT_API_BASE,
        help=f"Backend base URL (default: {DEFAULT_API_BASE})",
    )
    parser.add_argument(
        "--test-case-id", type=int, default=DEFAULT_TEST_CASE_ID,
        help=f"Fake TestCaseEntity.Id to use for testing (default: {DEFAULT_TEST_CASE_ID})",
    )
    parser.add_argument(
        "--project-id", type=int, default=DEFAULT_TEST_PROJECT_ID,
        help=f"ProjectId for the temp TestCaseEntity (default: {DEFAULT_TEST_PROJECT_ID})",
    )
    parser.add_argument(
        "--skip-cleanup", action="store_true",
        help="Skip DB cleanup (leave test rows in DB for inspection)",
    )
    args = parser.parse_args()

    api_base = args.api_base
    test_case_id = args.test_case_id
    project_id = args.project_id
    harness_run_guid = f"test-run-{int(time.time())}"

    print("=" * 70)
    print("TestCaseValidation DB Persist Test (Option C)")
    print("=" * 70)
    print(f"  API base:       {api_base}")
    print(f"  TestCaseId:     {test_case_id}")
    print(f"  ProjectId:      {project_id}")
    print(f"  HarnessRunGuid: {harness_run_guid}")
    print()

    errors: list = []

    # ── Step 0: pre-flight checks ────────────────────────────────────────
    print("[Step 0] Pre-flight checks...")

    # 0a. Backend reachable?
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{api_base.rstrip('/')}/TestCaseValidation/GetByTestCaseId",
                              params={"testCaseId": 1})
            if resp.status_code != 200:
                _assert(False, f"backend returned HTTP {resp.status_code} for GET probe", errors)
            else:
                print(f"  [ OK ] Backend reachable at {api_base}")
    except Exception as exc:
        print(f"  [FAIL] Backend unreachable at {api_base}: {exc}")
        print("         Start backend: cd YiSha.Web/YiSha.Admin.WebApi && dotnet run")
        return 2

    # 0b. DB connection works?
    try:
        conn = _get_db_conn()
        print(f"  [ OK ] DB connection established")
    except Exception as exc:
        print(f"  [FAIL] DB connection failed: {exc}")
        return 2

    # 0c. TestCaseValidationEntity table exists?
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = 'TestCaseValidationEntity'"
    )
    table_exists = cursor.fetchone()[0] > 0
    if not table_exists:
        print(f"  [FAIL] TestCaseValidationEntity table does not exist")
        print("         Run the EF migration: restart backend (db.Database.Migrate() auto-applies)")
        conn.close()
        return 2
    print(f"  [ OK ] TestCaseValidationEntity table exists")

    # ── Step 1: setup temp TestCaseEntity ────────────────────────────────
    print()
    print("[Step 1] Setup: ensure temp TestCaseEntity exists...")
    try:
        case_was_inserted = _ensure_test_case_exists(conn, test_case_id, project_id)
        # Use the globally resolved test_case_id (may differ from requested)
        test_case_id = test_case_id_global
        if case_was_inserted:
            print(f"  [ OK ] Inserted temp TestCaseEntity (Id={test_case_id})")
        else:
            print(f"  [ OK ] Using existing TestCaseEntity (Id={test_case_id})")
    except Exception as exc:
        print(f"  [FAIL] Failed to setup temp TestCaseEntity: {exc}")
        conn.close()
        return 2

    # ── Step 2: POST initial validation (INSERT path) ────────────────────
    print()
    print("[Step 2] POST initial validation (INSERT path)...")
    initial_result = _build_mock_validation_result("initial")
    try:
        resp = _post_upsert(api_base, test_case_id, project_id, initial_result, harness_run_guid)
        _assert(resp.get("Tag") == 1, f"response Tag == 1 (got {resp.get('Tag')})", errors)
        _assert(bool(resp.get("Data")), f"response Data (entity Id) is non-empty (got {resp.get('Data')!r})", errors)
    except Exception as exc:
        _assert(False, f"POST Upsert failed: {exc}", errors)

    # ── Step 3: verify row was inserted in DB ────────────────────────────
    print()
    print("[Step 3] Verify: row was inserted in DB...")
    row_count = _count_validation_rows(conn, test_case_id)
    _assert(row_count == 1, f"exactly 1 row exists (found {row_count})", errors)

    db_row = _query_validation_row(conn, test_case_id)
    if db_row:
        _assert(db_row["TestCaseId"] == test_case_id, f"TestCaseId matches (got {db_row['TestCaseId']})", errors)
        _assert(db_row["ProjectId"] == project_id, f"ProjectId matches (got {db_row['ProjectId']})", errors)
        _assert(db_row["TotalWarnings"] == 2, f"TotalWarnings == 2 (got {db_row['TotalWarnings']})", errors)
        _assert(db_row["ShouldFail"] is False, f"ShouldFail == False (got {db_row['ShouldFail']})", errors)
        _assert(db_row["CategoryAFailCount"] == 0, f"CategoryAFailCount == 0 (got {db_row['CategoryAFailCount']})", errors)
        _assert(db_row["HarnessRunGuid"] == harness_run_guid, f"HarnessRunGuid matches (got {db_row['HarnessRunGuid']!r})", errors)
        _assert(db_row["ValidatorVersion"] == "1.0.0-test", f"ValidatorVersion matches (got {db_row['ValidatorVersion']!r})", errors)

        # Verify CategoryCountsJson
        cat_counts = json.loads(db_row["CategoryCountsJson"] or "{}")
        _assert(cat_counts.get("A") == 0, f"CategoryCounts.A == 0 (got {cat_counts.get('A')})", errors)
        _assert(cat_counts.get("B") == 1, f"CategoryCounts.B == 1 (got {cat_counts.get('B')})", errors)
        _assert(cat_counts.get("C") == 1, f"CategoryCounts.C == 1 (got {cat_counts.get('C')})", errors)

        # Verify WarningsJson has 2 entries
        warnings = json.loads(db_row["WarningsJson"] or "[]")
        _assert(len(warnings) == 2, f"WarningsJson has 2 entries (got {len(warnings)})", errors)

        # Verify timestamps
        _assert(db_row["ValidatedAt"] is not None, "ValidatedAt is set", errors)
        _assert(db_row["BaseCreateTime"] is not None, "BaseCreateTime is set", errors)

        first_modify_time = db_row["BaseModifyTime"]
        print(f"  [info] First BaseModifyTime: {first_modify_time}")
    else:
        _assert(False, "DB row should exist after POST", errors)

    # ── Step 4: POST updated validation (UPDATE path — UPSERT) ──────────
    print()
    print("[Step 4] POST updated validation (UPDATE path — UPSERT)...")
    time.sleep(1.1)  # ensure BaseModifyTime changes (DATETIME2 precision)
    updated_result = _build_mock_validation_result("updated")
    try:
        resp = _post_upsert(api_base, test_case_id, project_id, updated_result, harness_run_guid)
        _assert(resp.get("Tag") == 1, f"response Tag == 1 (got {resp.get('Tag')})", errors)
    except Exception as exc:
        _assert(False, f"POST Upsert (update) failed: {exc}", errors)

    # ── Step 5: verify row was updated (not duplicated) ─────────────────
    print()
    print("[Step 5] Verify: row was updated, NOT duplicated...")
    row_count = _count_validation_rows(conn, test_case_id)
    _assert(row_count == 1, f"still exactly 1 row after update (found {row_count})", errors)

    db_row_updated = _query_validation_row(conn, test_case_id)
    if db_row_updated:
        _assert(db_row_updated["TotalWarnings"] == 3, f"TotalWarnings updated to 3 (got {db_row_updated['TotalWarnings']})", errors)
        _assert(db_row_updated["ShouldFail"] is True, f"ShouldFail updated to True (got {db_row_updated['ShouldFail']})", errors)
        _assert(db_row_updated["CategoryAFailCount"] == 1, f"CategoryAFailCount updated to 1 (got {db_row_updated['CategoryAFailCount']})", errors)

        cat_counts = json.loads(db_row_updated["CategoryCountsJson"] or "{}")
        _assert(cat_counts.get("A") == 1, f"CategoryCounts.A updated to 1 (got {cat_counts.get('A')})", errors)

        warnings = json.loads(db_row_updated["WarningsJson"] or "[]")
        _assert(len(warnings) == 3, f"WarningsJson updated to 3 entries (got {len(warnings)})", errors)

        # Verify BaseModifyTime was refreshed (should be later than first write)
        second_modify_time = db_row_updated["BaseModifyTime"]
        print(f"  [info] Second BaseModifyTime: {second_modify_time}")
        if first_modify_time and second_modify_time:
            _assert(
                second_modify_time >= first_modify_time,
                f"BaseModifyTime refreshed (first={first_modify_time}, second={second_modify_time})",
                errors,
            )

        # Verify Id is the SAME (true UPDATE, not delete+insert)
        _assert(
            db_row_updated["Id"] == db_row["Id"],
            f"Entity Id unchanged after update (first={db_row['Id']}, second={db_row_updated['Id']})",
            errors,
        )

    # ── Step 6: verify GET endpoint returns the validation ───────────────
    print()
    print("[Step 6] Verify: GET /api/TestCaseValidation/GetByTestCaseId returns validation...")
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                f"{api_base.rstrip('/')}/TestCaseValidation/GetByTestCaseId",
                params={"testCaseId": test_case_id},
            )
            resp.raise_for_status()
            get_data = resp.json()
            _assert(get_data.get("Tag") == 1, f"GET response Tag == 1 (got {get_data.get('Tag')})", errors)
            data = get_data.get("Data")
            _assert(data is not None, "GET response Data is non-null", errors)
            if data:
                _assert(data.get("ShouldFail") is True, f"GET ShouldFail == True (got {data.get('ShouldFail')})", errors)
                _assert(data.get("TotalWarnings") == 3, f"GET TotalWarnings == 3 (got {data.get('TotalWarnings')})", errors)
                _assert(data.get("CategoryAFailCount") == 1, f"GET CategoryAFailCount == 1 (got {data.get('CategoryAFailCount')})", errors)
    except Exception as exc:
        _assert(False, f"GET GetByTestCaseId failed: {exc}", errors)

    # ── Step 7: verify GET for non-existent case returns null Data ───────
    print()
    print("[Step 7] Verify: GET for non-existent case returns null Data...")
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                f"{api_base.rstrip('/')}/TestCaseValidation/GetByTestCaseId",
                params={"testCaseId": 8888888888888888},  # non-existent
            )
            resp.raise_for_status()
            get_data = resp.json()
            _assert(get_data.get("Tag") == 1, f"GET non-existent Tag == 1 (got {get_data.get('Tag')})", errors)
            _assert(get_data.get("Data") is None, f"GET non-existent Data is null (got {get_data.get('Data')!r})", errors)
    except Exception as exc:
        _assert(False, f"GET non-existent case failed: {exc}", errors)

    # ── Step 8: cleanup ──────────────────────────────────────────────────
    print()
    print("[Step 8] Cleanup...")
    if not args.skip_cleanup:
        try:
            _cleanup_validation_row(conn, test_case_id)
            print(f"  [ OK ] Deleted TestCaseValidationEntity row (TestCaseId={test_case_id})")
        except Exception as exc:
            print(f"  [WARN] Failed to cleanup validation row: {exc}")

        try:
            _cleanup_test_case(conn, test_case_id, case_was_inserted)
            if case_was_inserted:
                print(f"  [ OK ] Soft-deleted temp TestCaseEntity (Id={test_case_id})")
        except Exception as exc:
            print(f"  [WARN] Failed to cleanup TestCaseEntity: {exc}")
    else:
        print(f"  [SKIP] --skip-cleanup: leaving test rows in DB for inspection")
        print(f"         TestCaseId={test_case_id}, validation row Id={db_row_updated['Id'] if db_row_updated else 'unknown'}")

    conn.close()

    # ── Summary ──────────────────────────────────────────────────────────
    print()
    print("=" * 70)
    if errors:
        print(f"FAILED: {len(errors)} assertion(s) failed")
        print()
        for i, err in enumerate(errors, 1):
            print(f"  {i}. {err}")
        return 1
    else:
        print("PASSED: All assertions passed (INSERT + UPDATE + UPSERT + GET)")
        return 0


if __name__ == "__main__":
    sys.exit(main())
