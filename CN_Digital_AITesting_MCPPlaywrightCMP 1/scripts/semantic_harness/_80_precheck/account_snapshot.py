"""Account Snapshot Protection (Task 5 of harness-runtime-executability-precheck spec).

CONTEXT
-------
49 test cases fail because concurrent cases modify ``AgentAccountSecret.AccountName``
(e.g., admin -> something else), causing subsequent cases to fail login. This
module provides a protector that snapshots the account row before a case runs
and restores it after using a B2 optimistic lock pattern.

B2 OPTIMISTIC LOCK
------------------
After a case completes, for each snapshotted row the protector re-reads the
current ``AccountName``. If it differs from the snapshot, it issues::

    UPDATE AgentAccountSecret
    SET AccountName = @snapshot_name
    WHERE Id = @id AND AccountName = @current_name

If ``affected_rows == 0`` (the current value no longer matches what we just
read because another case modified it concurrently between our SELECT and
UPDATE), the protector logs a warning and does NOT retry — to avoid
overwriting the concurrent case's legitimate change.

USAGE
-----
    protector = AccountSnapshotProtector()
    protector.snapshot()          # capture pre-case state (reads appsettings.json)
    # ... case runs, may modify AccountName ...
    restored = protector.restore()  # restore changed rows, returns count

The connection-string loader mirrors ``find_suite_info.py`` (reads
``DBConnectionString`` from ``YiSha.Admin.WebApi/appsettings.json``).
"""
from __future__ import annotations

import re
from typing import Dict, Optional

import pymssql


# Path to appsettings.json — same as find_suite_info.py (Windows is case-insensitive).
_APPSETTINGS_PATH = (
    r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright"
    r"\YiSha.Web\YiSha.Admin.WebApi\appsettings.json"
)

# Standard log prefix used by the orchestrator account snapshot feature so that
# C# (OrchestratorEngine) and Python (harness precheck) log lines are greppable
# together.
_LOG_PREFIX = "[Orchestrator-AccountSnapshot]"


def _load_conn_str() -> str:
    """Read ``DBConnectionString`` from ``appsettings.json``.

    Mirrors ``find_suite_info._load_conn_str`` — kept local to avoid a cross-stage
    import dependency (find_suite_info lives in ``_90_pipeline``).
    """
    with open(_APPSETTINGS_PATH, "r", encoding="utf-8-sig") as f:
        text = f.read()
    m = re.search(r'"DBConnectionString":\s*"([^"]+)"', text)
    if not m:
        raise RuntimeError("DBConnectionString not found in appsettings.json")
    return m.group(1)


def _parse_conn_str(conn_str: str) -> Dict[str, object]:
    """Parse a SQL Server connection string into ``pymssql.connect`` kwargs.

    Handles the ``tcp:`` prefix and ``host,port`` form used by Azure SQL.
    Mirrors ``find_suite_info._parse_conn_str``.
    """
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
        host, port = server_raw, "1433"
    return {
        "server": host,
        "port": int(port),
        "user": parts.get("User ID") or parts.get("Uid") or "",
        "password": parts.get("Password") or parts.get("Pwd") or "",
        "database": parts.get("Database") or parts.get("Initial Catalog") or "",
    }


def _connect(conn_str: Optional[str] = None):
    """Build a pymssql connection from either an explicit conn_str or appsettings.json."""
    if conn_str is None:
        conn_str = _load_conn_str()
    kwargs = _parse_conn_str(conn_str)
    return pymssql.connect(**kwargs)


class AccountSnapshotProtector:
    """Snapshots and restores ``AgentAccountSecret`` rows using a B2 optimistic lock.

    The protector reads (Id, AccountName, Secret, BaseModifyTime) for every
    account row into memory on :meth:`snapshot`. After the protected operation
    runs (e.g., a harness precheck case that may rename the account), call
    :meth:`restore` to revert any changed ``AccountName`` to its snapshot value
    — but only if no concurrent case has touched the row in the meantime
    (detected via the ``WHERE AccountName = @current`` optimistic-lock check).
    """

    def __init__(self) -> None:
        # Snapshot keyed by AgentAccountSecret.Id -> dict(AccountName, Secret, BaseModifyTime).
        # Id is the primary key and scopes the optimistic-lock UPDATE so that
        # environments with the same default account name do not collide.
        self._snapshot: Dict[int, Dict[str, object]] = {}

    # ------------------------------------------------------------------
    # snapshot
    # ------------------------------------------------------------------
    def snapshot(self, conn_str: Optional[str] = None) -> None:
        """Read ``AgentAccountSecret`` (Id, AccountName, Secret, BaseModifyTime) into memory."""
        conn = _connect(conn_str)
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT Id, AccountName, Secret, BaseModifyTime "
                "FROM AgentAccountSecret"
            )
            rows = cursor.fetchall()
        finally:
            conn.close()

        self._snapshot = {
            int(row[0]): {
                "AccountName": row[1],
                "Secret": row[2],
                "BaseModifyTime": row[3],
            }
            for row in rows
        }
        print(
            f"{_LOG_PREFIX} action=snapshot rows={len(self._snapshot)}",
            flush=True,
        )

    # ------------------------------------------------------------------
    # restore
    # ------------------------------------------------------------------
    def restore(self, conn_str: Optional[str] = None) -> int:
        """Restore ``AccountName`` using the B2 optimistic lock pattern.

        For each snapshotted row:
          1. Re-read the current ``AccountName`` by Id.
          2. If it matches the snapshot value -> nothing to do (unchanged).
          3. If it differs -> issue::

                 UPDATE AgentAccountSecret
                 SET AccountName = @snapshot_name
                 WHERE Id = @id AND AccountName = @current_name

             - ``affected_rows == 1``: restore succeeded, log ``action=restore``.
             - ``affected_rows == 0``: a concurrent case modified the row
               between our SELECT and UPDATE -> log ``action=skip_restore
               reason=concurrent_modification`` and do NOT retry (avoid
               overwriting the concurrent case's legitimate change).

        Returns the number of rows actually restored (0 = nothing changed or
        all restores were skipped due to concurrent modification).
        """
        if not self._snapshot:
            return 0
        conn = _connect(conn_str)
        restored = 0
        try:
            cursor = conn.cursor()
            for account_id, snap in self._snapshot.items():
                cursor.execute(
                    "SELECT AccountName FROM AgentAccountSecret WHERE Id = %s",
                    (account_id,),
                )
                row = cursor.fetchone()
                if row is None:
                    # Row was deleted between snapshot and restore — nothing to restore.
                    print(
                        f"{_LOG_PREFIX} action=skip_restore reason=row_missing "
                        f"accountId={account_id}",
                        flush=True,
                    )
                    continue

                current_name = row[0]
                snapshot_name = snap["AccountName"]
                if current_name == snapshot_name:
                    # Unchanged since snapshot — nothing to restore.
                    continue

                # B2 optimistic lock: the WHERE clause re-checks the current
                # AccountName. If another case changed it between our SELECT
                # above and this UPDATE, affected_rows will be 0.
                cursor.execute(
                    "UPDATE AgentAccountSecret "
                    "SET AccountName = %s "
                    "WHERE Id = %s AND AccountName = %s",
                    (snapshot_name, account_id, current_name),
                )
                affected = cursor.rowcount
                conn.commit()

                if affected == 0:
                    # Concurrent modification: the @current_name we just read is
                    # no longer the on-disk value. Skip to avoid clobbering the
                    # other case's legitimate change.
                    print(
                        f"{_LOG_PREFIX} action=skip_restore "
                        f"reason=concurrent_modification accountId={account_id} "
                        f"snapshot={snapshot_name} current={current_name}",
                        flush=True,
                    )
                else:
                    restored += 1
                    print(
                        f"{_LOG_PREFIX} action=restore accountId={account_id} "
                        f"accountName={current_name}->{snapshot_name}",
                        flush=True,
                    )
        finally:
            conn.close()
        return restored

    # ------------------------------------------------------------------
    # introspection helpers (useful for tests / debugging)
    # ------------------------------------------------------------------
    @property
    def snapshot_size(self) -> int:
        """Number of account rows currently held in the snapshot."""
        return len(self._snapshot)

    def get_snapshot(self, account_id: int) -> Optional[Dict[str, object]]:
        """Return the snapshotted fields for a given account Id, or None."""
        return self._snapshot.get(account_id)


if __name__ == "__main__":
    # Standalone CLI: snapshot then immediately restore. Useful as a smoke test
    # that the DB connection and SQL are valid (no-op when nothing changed
    # between snapshot and restore).
    protector = AccountSnapshotProtector()
    protector.snapshot()
    restored_count = protector.restore()
    print(
        f"{_LOG_PREFIX} action=cli_done restored={restored_count} "
        f"snapshot_size={protector.snapshot_size}",
        flush=True,
    )
