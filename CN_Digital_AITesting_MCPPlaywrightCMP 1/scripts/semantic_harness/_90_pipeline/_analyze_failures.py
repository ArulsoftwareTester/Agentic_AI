"""Detailed failure analysis for current batch run."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._90_pipeline.case_importer import DEFAULT_CONN_STR, _get_connection

conn = _get_connection(DEFAULT_CONN_STR)
cur = conn.cursor()

# Get failure category breakdown
cur.execute("""
    SELECT FailureCategory, COUNT(*) as cnt
    FROM TestCaseRunHistoryEntity
    WHERE ProjectId = '1001196378115809280' AND RunResult IN (2, 3)
    GROUP BY FailureCategory
    ORDER BY cnt DESC
""")
print("=== Failure Categories ===")
for cat, cnt in cur.fetchall():
    print(f"  {cat or '(none)'}: {cnt}")

# Get recent failures with error messages
cur.execute("""
    SELECT TOP 10 TestCaseId, TestName, RunResult, FailureCategory,
           TestStepComplete, PostResult
    FROM TestCaseRunHistoryEntity
    WHERE ProjectId = '1001196378115809280' AND RunResult IN (2, 3)
    ORDER BY BaseModifyTime DESC
""")
print("\n=== Recent 10 Failures ===")
for row in cur.fetchall():
    case_id, name, result, cat, step, post = row
    result_str = {2: "FAIL", 3: "ERROR"}.get(result, str(result))
    print(f"  [{result_str}] {name}")
    print(f"    category={cat}, step={step}")

conn.close()
