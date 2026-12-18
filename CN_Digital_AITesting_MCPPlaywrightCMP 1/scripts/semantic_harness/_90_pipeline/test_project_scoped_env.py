"""Unit tests for project-scoped EnvironmentId resolution
(P-Fix-ProjectScopedEnvironment, 2026-09-02).

Covers the DealForce EnvironmentId cross-project leak: auto_execute
forwarded the ``--env-id`` CLI default — the platform (testing_coworker)
"Local Dev" environment 1001196424391565312 — for EVERY project, so
DealForce RunHistory rows (project 1013446403617202176) were bound to the
platform environment instead of DealForce's own DEV environment
1013449654450266112 (two-layer isolation: Project → Environment).

Tests (DB access mocked with fake conn/cursor — no real database):
  1. resolve_project_environment_id returns the project's OWN environment
     (DealForce → 1013449654450266112, NOT the platform Local Dev env).
  2. resolve_project_environment_id returns 0 when the project has no
     environment (no global fallback).
  3. environment_owner_project_id maps env → owning project (0 unknown).
  4. _resolve_project_scoped_env_id auto-resolves the DealForce env when
     --env-id is empty.
  5. _resolve_project_scoped_env_id raises StageError when the project has
     NO environment (explicit abort, no global default).
  6. _resolve_project_scoped_env_id raises StageError when the passed env
     belongs to ANOTHER project (the reported leak scenario).
  7. _resolve_project_scoped_env_id accepts an env owned by the project.
  8. _resolve_project_scoped_env_id rejects non-numeric env ids.
  9. run_pipeline no longer hardcodes the platform env as --env-id default.
 10. _run_auto_execute wires the scoped resolver (source-level wiring check).

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._90_pipeline.test_project_scoped_env
"""
from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._90_pipeline import case_importer as ci
from semantic_harness._90_pipeline import run_pipeline as rp


# ── Fixture constants (real IDs from the 2026-09-02 incident) ───────────────

PLATFORM_PROJECT_ID = 1001196378115809280     # testing_coworker
PLATFORM_ENV_ID = 1001196424391565312         # platform "Local Dev"
DEALFORCE_PROJECT_ID = 1013446403617202176    # dealforce
DEALFORCE_ENV_ID = 1013449654450266112        # dealforce DEV

# Environment table rows: Environment.Id -> Environment.ProjectId
_ENV_ROWS: Dict[int, int] = {
    PLATFORM_ENV_ID: PLATFORM_PROJECT_ID,
    DEALFORCE_ENV_ID: DEALFORCE_PROJECT_ID,
}

_DEALFORCE_CONFIG = ProjectConfig(
    project_name="dealforce", project_id=DEALFORCE_PROJECT_ID,
)

_RUN_PIPELINE_PATH = (
    Path(__file__).resolve().parent / "run_pipeline.py"
)


# ── Fake DB objects ─────────────────────────────────────────────────────────


class _FakeCursor:
    """Fake cursor answering the two Environment-table queries.

    ``ci._execute`` converts ``%s`` → ``?`` for pyodbc-style drivers, so the
    matching below normalizes placeholders back before inspecting the SQL.
    """

    def __init__(self, env_rows: Dict[int, int]) -> None:
        self._env_rows = env_rows
        self._row: Optional[Tuple] = None

    def execute(self, sql: str, params: tuple = ()) -> None:
        norm = sql.replace("?", "%s")
        if (
            "SELECT TOP 1 Id FROM Environment" in norm
            and "ProjectId = %s" in norm
        ):
            project_id = int(params[0])
            env_ids = sorted(
                eid for eid, pid in self._env_rows.items()
                if pid == project_id
            )
            self._row = (env_ids[0],) if env_ids else None
        elif (
            "SELECT TOP 1 ProjectId FROM Environment" in norm
            and "Id = %s" in norm
        ):
            env_id = int(params[0])
            owner = self._env_rows.get(env_id)
            self._row = (owner,) if owner is not None else None
        else:
            raise AssertionError(
                f"Unexpected SQL in env resolution: {sql!r}"
            )

    def fetchone(self) -> Optional[Tuple]:
        return self._row


class _FakeConn:
    """Fake DB connection exposing the Environment table rows."""

    def __init__(self, env_rows: Dict[int, int]) -> None:
        self._env_rows = env_rows
        self.closed = False

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._env_rows)

    def close(self) -> None:
        self.closed = True


@contextlib.contextmanager
def _patched_case_importer_conn(fake_conn: _FakeConn):
    """Patch case_importer._get_connection for the duration of the block.

    ``_resolve_project_scoped_env_id`` imports ``_get_connection`` from
    case_importer at CALL time, so patching the module attribute works.
    """
    original = ci._get_connection
    ci._get_connection = lambda conn_str: fake_conn
    try:
        yield fake_conn
    finally:
        ci._get_connection = original


# ── case_importer helpers ───────────────────────────────────────────────────


def test_resolve_project_environment_id_returns_dealforce_env() -> None:
    """DealForce resolution must return its OWN DEV env, not Local Dev."""
    got = ci.resolve_project_environment_id(
        _FakeConn(_ENV_ROWS), DEALFORCE_PROJECT_ID,
    )
    assert got == DEALFORCE_ENV_ID, (
        f"expected DealForce env {DEALFORCE_ENV_ID}, got {got} — "
        f"cross-project environment leak"
    )


def test_resolve_project_environment_id_returns_platform_env() -> None:
    got = ci.resolve_project_environment_id(
        _FakeConn(_ENV_ROWS), PLATFORM_PROJECT_ID,
    )
    assert got == PLATFORM_ENV_ID


def test_resolve_project_environment_id_no_env_returns_zero() -> None:
    """A project with no Environment row returns 0 (caller must abort)."""
    got = ci.resolve_project_environment_id(_FakeConn(_ENV_ROWS), 999)
    assert got == 0, "expected 0 (no env) — a global fallback would leak"


def test_environment_owner_project_id() -> None:
    conn = _FakeConn(_ENV_ROWS)
    assert ci.environment_owner_project_id(conn, PLATFORM_ENV_ID) == (
        PLATFORM_PROJECT_ID
    )
    assert ci.environment_owner_project_id(conn, DEALFORCE_ENV_ID) == (
        DEALFORCE_PROJECT_ID
    )


def test_environment_owner_project_id_unknown_env() -> None:
    assert ci.environment_owner_project_id(
        _FakeConn(_ENV_ROWS), 42,
    ) == 0


# ── run_pipeline._resolve_project_scoped_env_id ─────────────────────────────


def test_scoped_env_auto_resolves_dealforce_env() -> None:
    """Empty --env-id → auto-resolve DealForce's OWN environment."""
    with _patched_case_importer_conn(_FakeConn(_ENV_ROWS)) as conn:
        got = rp._resolve_project_scoped_env_id(_DEALFORCE_CONFIG, "")
        assert conn.closed, "resolver must close its DB connection"
    assert got == str(DEALFORCE_ENV_ID), (
        f"expected DealForce env {DEALFORCE_ENV_ID}, got {got}"
    )


def test_scoped_env_raises_when_project_has_no_env() -> None:
    """Project without its own environment → StageError (no fallback)."""
    config = ProjectConfig(project_name="no_env", project_id=999)
    with _patched_case_importer_conn(_FakeConn(_ENV_ROWS)):
        try:
            rp._resolve_project_scoped_env_id(config, "")
        except rp.StageError as exc:
            assert "no Environment row" in str(exc), str(exc)
        else:
            raise AssertionError(
                "expected StageError for project without environments — "
                "a global default fallback would leak across projects"
            )


def test_scoped_env_rejects_cross_project_env() -> None:
    """THE reported leak: platform Local Dev env passed for DealForce."""
    with _patched_case_importer_conn(_FakeConn(_ENV_ROWS)):
        try:
            rp._resolve_project_scoped_env_id(
                _DEALFORCE_CONFIG, str(PLATFORM_ENV_ID),
            )
        except rp.StageError as exc:
            assert "cross-project environment leak" in str(exc), str(exc)
        else:
            raise AssertionError(
                "expected StageError: platform env must be rejected for "
                "DealForce (cross-project environment leak)"
            )


def test_scoped_env_accepts_project_owned_env() -> None:
    with _patched_case_importer_conn(_FakeConn(_ENV_ROWS)):
        got = rp._resolve_project_scoped_env_id(
            _DEALFORCE_CONFIG, str(DEALFORCE_ENV_ID),
        )
    assert got == str(DEALFORCE_ENV_ID)


def test_scoped_env_rejects_non_numeric_env() -> None:
    with _patched_case_importer_conn(_FakeConn(_ENV_ROWS)):
        try:
            rp._resolve_project_scoped_env_id(_DEALFORCE_CONFIG, "abc")
        except rp.StageError:
            pass
        else:
            raise AssertionError("expected StageError for non-numeric env id")


def test_scoped_env_db_failure_raises_stage_error() -> None:
    """DB connection failure → StageError (fail-safe, not fail-open)."""
    original = ci._get_connection
    ci._get_connection = lambda conn_str: (_ for _ in ()).throw(
        RuntimeError("db down")
    )
    try:
        try:
            rp._resolve_project_scoped_env_id(_DEALFORCE_CONFIG, "")
        except rp.StageError:
            pass
        else:
            raise AssertionError("expected StageError when DB is unreachable")
    finally:
        ci._get_connection = original


# ── Wiring guards (prevent reintroducing the hardcoded default) ─────────────


def test_run_pipeline_env_id_default_is_empty() -> None:
    """run_pipeline() must not default env_id to the platform env."""
    kwdefaults = rp.run_pipeline.__kwdefaults__ or {}
    assert kwdefaults.get("env_id") == "", (
        "run_pipeline(env_id=...) must default to '' (auto-resolve), "
        "not the platform Local Dev environment"
    )


def test_auto_execute_wiring_uses_project_scoped_resolution() -> None:
    """_run_auto_execute must resolve the env via the scoped helper."""
    src = _RUN_PIPELINE_PATH.read_text(encoding="utf-8")
    assert "_resolve_project_scoped_env_id(" in src, (
        "run_pipeline.py must call _resolve_project_scoped_env_id"
    )
    # The legacy hardcoded platform-env default must be gone from code.
    assert 'env_id: str = "1001196424391565312"' not in src
    assert 'default="1001196424391565312"' not in src


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {t.__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
