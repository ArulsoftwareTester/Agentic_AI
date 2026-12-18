"""Quick batch run status checker."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._90_pipeline.case_importer import DEFAULT_CONN_STR, _get_connection

conn = _get_connection(DEFAULT_CONN_STR)
cur = conn.cursor()
cur.execute("""
    SELECT
        COUNT(*) as total,
        SUM(CASE WHEN RunResult = 1 THEN 1 ELSE 0 END) as success,
        SUM(CASE WHEN RunResult = 2 THEN 1 ELSE 0 END) as failure,
        SUM(CASE WHEN RunResult = 3 THEN 1 ELSE 0 END) as error,
        SUM(CASE WHEN RunResult = 0 THEN 1 ELSE 0 END) as not_run,
        SUM(CASE WHEN RunStatus = 2 THEN 1 ELSE 0 END) as running,
        SUM(CASE WHEN RunStatus = 1 THEN 1 ELSE 0 END) as no_start
    FROM TestCaseRunHistoryEntity
    WHERE ProjectId = '1001196378115809280'
""")
row = cur.fetchone()
conn.close()

total, success, failure, error, not_run, running, no_start = row
finished = (success or 0) + (failure or 0) + (error or 0)
print(f"Total: {total}")
print(f"Finished: {finished} (success={success} failure={failure} error={error})")
print(f"Running: {running}")
print(f"NoStart: {no_start}")
print(f"NotRun: {not_run}")
