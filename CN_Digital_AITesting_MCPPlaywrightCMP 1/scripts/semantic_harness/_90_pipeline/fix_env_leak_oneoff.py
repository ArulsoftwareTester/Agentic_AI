# Data fix: correct EnvironmentId leak for dealforce RunHistory (run6 batch)
# 89 records were bound to Testing Coworker Local Dev (1001196424391565312)
# instead of DealForce DEV (1013449654450266112).
import pyodbc

CONN = (
    "Driver={ODBC Driver 18 for SQL Server};"
    "Server=tcp:centificaitestingazuresqlserver.database.chinacloudapi.cn,1433;"
    "Database=AIMCPPlaywrightV2_prod;"
    "UID=centific;PWD=1qaz@WSX123456;Encrypt=yes;TrustServerCertificate=yes;"
)

PROJECT_ID = 1013446403617202176
WRONG_ENV = 1001196424391565312
RIGHT_ENV = 1013449654450266112

def main() -> None:
    conn = pyodbc.connect(CONN, timeout=30, autocommit=False)
    cur = conn.cursor()

    # Safety: verify target environment belongs to this project
    cur.execute(
        "SELECT COUNT(*) FROM Environment WHERE Id = ? AND ProjectId = ?",
        RIGHT_ENV, PROJECT_ID,
    )
    ok = cur.fetchone()[0]
    if not ok:
        raise SystemExit(f"ABORT: env {RIGHT_ENV} does not belong to project {PROJECT_ID}")

    cur.execute(
        "SELECT COUNT(*) FROM TestCaseRunHistoryEntity "
        "WHERE ProjectId = ? AND EnvironmentId = ?",
        PROJECT_ID, WRONG_ENV,
    )
    before = cur.fetchone()[0]
    print(f"records to fix: {before}")

    cur.execute(
        "UPDATE TestCaseRunHistoryEntity SET EnvironmentId = ? "
        "WHERE ProjectId = ? AND EnvironmentId = ?",
        RIGHT_ENV, PROJECT_ID, WRONG_ENV,
    )
    print(f"updated rows: {cur.rowcount}")
    conn.commit()

    cur.execute(
        "SELECT EnvironmentId, COUNT(*) FROM TestCaseRunHistoryEntity "
        "WHERE ProjectId = ? GROUP BY EnvironmentId",
        PROJECT_ID,
    )
    print("post-fix distribution:")
    for r in cur.fetchall():
        print(f"  EnvId={r[0]}: {r[1]}")
    conn.close()

if __name__ == "__main__":
    main()
