"""Harness login adapter — reuse the executor's login module.

Root-cause fix (2026-09-22, harness login reliability): the C# execution side
(SiteAwareBLL.SiteAwareAiFlow, userCredentials packing) reads
``Environment.TargetServerURL`` + ``AgentAccountSecret.{AccountName, Secret}``
from the DB and drives MCP ``login_to_site``, which routes via LoginRouter to
the project's login strategy (flow_login.py, oneforma_login.py, ...) including
already-logged-in session reuse. The harness (census Stage 1.7 / precheck)
previously ran its own divergent form-fill driven by
``HARNESS_LOGIN_USER``/``HARNESS_LOGIN_PASSWORD`` env vars — when those were
unset or the SUT login form drifted, census produced an empty
nav_menu_inventory.json (needs_manual_config=true) and generated cases lost
their runtime evidence.

This adapter gives the harness the SAME login path as the executor:

  1. Credentials — read-only DB lookup on ``Environment`` +
     ``AgentAccountSecret`` (the same tables the executor reads), with the
     same default-account selection semantics as
     AgentAccountSecretService priority 4: filter placeholder account names,
     prefer ``IsDefault=1``, else first row. The primary DB is
     ``HARNESS_DB_CONN_STR``; if the project has no Environment rows there,
     sibling ``AIMCPPlaywrightV2%`` databases on the same server are probed
     read-only (per-project deployment DBs, e.g. AIMCPPlaywrightV2_Flow_prod).
  2. Login flow — ``route()`` from ``src/playwright_server/login/`` picks the
     project's login strategy; ``do_login()`` runs with isMonitor=0 in one of
     two modes:
       - ``login_page(page, ...)`` — IN-CONTEXT login on the caller's own
         page (strongest parity, precheck case contexts). Some SUTs
         (flow_tms) never restore a storage_state session on a fresh page
         load — the SPA always mounts the login route — so a session cannot
         be handed off across contexts at all; only an in-context login
         authenticates them.
       - ``login_storage_state(...)`` — temporary async browser, returns
         ``context.storage_state()`` for callers that inject state into
         their own contexts (census_probe's sync API cannot run the async
         strategy in-context, so this is its best available mode).

HARNESS_LOGIN_* env vars remain a fallback in the callers when this adapter
returns None / False (no DB credentials, or the strategy login failed).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── DB credential lookup ────────────────────────────────────────────────────

# Mirrors CredentialValidator.PlaceholderExact / AgentAccountSecretService
# priority 4: placeholder accounts must never be selected as login credentials.
_PLACEHOLDER_ACCOUNT_NAMES = {
    "INVALID!@#$", "test", "test123", "password", "<placeholder>",
    "TODO", "TBD", "changeme", "your_password_here", "xxx", "yyy",
}

# Each C# backend deployment serves one project DB (appsettings*.json,
# SystemConfig.DBConnectionString). Azure SQL hides sibling databases from
# sys.databases for this login, so the harness discovers the per-project DB
# by probing these deployment connection strings (read-only) instead.
_DEPLOYMENT_WEBAPI_REL = (
    "..", "CN_Digital_AITesting_MCPPlaywright", "YiSha.Web", "YiSha.Admin.WebApi",
)
_DB_CONN_STR_RE = re.compile(r'"DBConnectionString"\s*:\s*"([^"]+)"')

_LOGIN_GOTO_TIMEOUT_SEC = 30
_ALREADY_LOGGED_IN_INDICATOR_TIMEOUT_MS = 1500


def _connect(conn_str: str):
    """Open a read-only-intent DB connection (pymssql first, then pyodbc).

    Same driver order as case_importer._get_connection; duplicated here (not
    imported) to avoid pulling the importer's heavy module graph into the
    census/precheck import path.
    """
    parts = dict(p.split("=", 1) for p in conn_str.split(";") if "=" in p)
    raw_server = parts.get("Server", "").replace("tcp:", "")
    if "," in raw_server:
        server, port_str = raw_server.split(",", 1)
        port = int(port_str.strip()) if port_str.strip().isdigit() else 1433
    else:
        server, port = raw_server, 1433
    database = parts.get("Database", "") or parts.get("Initial Catalog", "")

    try:
        import pymssql  # type: ignore
        return pymssql.connect(
            server=server,
            user=parts.get("User ID", ""),
            password=parts.get("Password", ""),
            database=database,
            tds_version="7.4",
            port=port,
        )
    except ImportError:
        pass
    try:
        import pyodbc  # type: ignore
        return pyodbc.connect(conn_str)
    except (ImportError, Exception) as e:  # noqa: BLE001 — report driver failure
        raise RuntimeError(f"Neither pymssql nor pyodbc works: {e}") from e


def _fetch_environment_rows(conn, project_id: int) -> List[tuple]:
    """Environment rows for the project, default environment first."""
    cur = conn.cursor()
    cur.execute(
        "SELECT Id, ProjectId, EnvironmentName, IsDefault, TargetServerURL, "
        "HomePageURL FROM Environment WHERE ProjectId = %s "
        "ORDER BY IsDefault DESC, Id ASC",
        (project_id,),
    )
    rows = cur.fetchall()
    cur.close()
    return rows


def _select_account_row(conn, environment_id: int) -> Optional[tuple]:
    """Pick the login account for the environment (executor priority 4).

    Same semantics as AgentAccountSecretService priority 4: non-placeholder
    accounts only; prefer IsDefault=1; else first row.
    """
    cur = conn.cursor()
    cur.execute(
        "SELECT Id, AccountName, IsDefault, Secret, ExtensionSecret, "
        "HomePageURL FROM AgentAccountSecret WHERE EnvironmentId = %s",
        (environment_id,),
    )
    rows = cur.fetchall()
    cur.close()

    real = [r for r in rows if (r[1] or "").strip() not in _PLACEHOLDER_ACCOUNT_NAMES]
    if not real:
        return None
    defaults = [r for r in real if r[2]]
    return (defaults or real)[0]


def _load_project_id(project: str) -> int:
    """project_id from the project's harness config (0 when unavailable)."""
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        return int(ProjectConfig.load(project).project_id or 0)
    except Exception as e:  # noqa: BLE001 — config absence is a handled case
        logger.warning("[HarnessLogin] project config load failed for %s: %s", project, e)
        return 0


def _resolve_credentials_from_conn(conn, project_id: int, db_label: str) -> Optional[Dict[str, str]]:
    """Build the executor-shaped credential dict from one connection, or None."""
    env_rows = _fetch_environment_rows(conn, project_id)
    if not env_rows:
        return None
    environment = env_rows[0]  # IsDefault DESC, Id ASC → default first
    account = _select_account_row(conn, environment[0])
    if account is None:
        logger.warning(
            "[HarnessLogin] DB %s: no usable AgentAccountSecret row for "
            "environment %s", db_label, environment[0],
        )
        return None
    home_page_url = (account[5] or "").strip() or (environment[5] or "").strip()
    creds = {
        "url": (environment[4] or "").strip(),
        "name": (account[1] or "").strip(),
        "password": (account[3] or "").strip(),
        "homePageUrl": home_page_url,
    }
    if not creds["url"] or not creds["name"] or not creds["password"]:
        logger.warning(
            "[HarnessLogin] DB %s: incomplete credential row (url/name/password "
            "missing) — refusing to use it", db_label,
        )
        return None
    logger.info(
        "[HarnessLogin] credentials resolved from DB %s (environment=%s, "
        "account=%s, url=%s)", db_label, environment[2], creds["name"], creds["url"],
    )
    return creds


def _deployment_conn_strs(webapi_dir: Optional[Path] = None) -> List[str]:
    """Connection strings of the C# backend deployments (appsettings*.json).

    Each deployment (YiSha.Admin.WebApi) serves one project's DB via
    ``SystemConfig.DBConnectionString``. The appsettings files contain
    ``//`` comments, so the values are extracted with a regex instead of a
    JSON parser. Returns [] when the backend repo is not a sibling of the
    CMP repo.
    """
    if webapi_dir is None:
        cmp_root = Path(__file__).resolve().parents[3]
        webapi_dir = cmp_root.joinpath(*_DEPLOYMENT_WEBAPI_REL).resolve()
    out: List[str] = []
    try:
        paths = sorted(webapi_dir.glob("appsettings*.json"))
    except OSError:
        return out
    for path in paths:
        try:
            match = _DB_CONN_STR_RE.search(path.read_text(encoding="utf-8"))
        except OSError:
            continue
        if match:
            cs = match.group(1).strip()
            if cs and cs not in out:
                out.append(cs)
    return out


def get_db_credentials(project_id: int, conn_str: str = "") -> Optional[Dict[str, str]]:
    """Read the executor's login credentials from the DB (read-only).

    Resolution order:
      1. Primary DB (``conn_str`` arg or ``HARNESS_DB_CONN_STR`` env var).
      2. If the project has no Environment rows there: the C# backend
         deployment DBs (appsettings*.json connection strings) are probed
         read-only — per-project deployment DBs, e.g. flow_tms lives in
         AIMCPPlaywrightV2_Flow_prod.

    Returns ``{"url", "name", "password", "homePageUrl"}`` — the exact shape
    the C# executor packs as userCredentials (+ homePageUrl) and the login
    strategies consume as ``config_data``. None when nothing usable is found.
    """
    conn_str = conn_str or os.environ.get("HARNESS_DB_CONN_STR", "")
    if not conn_str or not project_id:
        logger.info(
            "[HarnessLogin] DB credential lookup skipped (conn_str=%s, "
            "project_id=%s)", "set" if conn_str else "unset", project_id,
        )
        return None

    conn = _connect(conn_str)
    try:
        primary_db = _current_db_name(conn)
        creds = _resolve_credentials_from_conn(conn, project_id, primary_db)
        if creds:
            return creds
    finally:
        conn.close()

    # Primary DB has no Environment row for this project — probe the C#
    # backend deployment DBs (read-only SELECTs only).
    for candidate in _deployment_conn_strs():
        if candidate == conn_str:
            continue
        try:
            conn = _connect(candidate)
        except Exception as e:  # noqa: BLE001 — per-DB probe is best-effort
            logger.debug("[HarnessLogin] deployment DB probe failed: %s", e)
            continue
        try:
            creds = _resolve_credentials_from_conn(
                conn, project_id, _current_db_name(conn)
            )
            if creds:
                return creds
        finally:
            conn.close()

    logger.warning(
        "[HarnessLogin] no Environment/AgentAccountSecret rows found for "
        "project_id=%s in the primary DB or any deployment DB", project_id,
    )
    return None


def _current_db_name(conn) -> str:
    cur = conn.cursor()
    cur.execute("SELECT DB_NAME()")
    name = cur.fetchone()[0]
    cur.close()
    return str(name)


# ── Login flow (executor parity) ────────────────────────────────────────────

def _load_login_router():
    """Import the executor's LoginRouter (src/playwright_server/login/route)."""
    cmp_root = Path(__file__).resolve().parents[3]
    src_path = cmp_root / "src"
    for candidate in (str(cmp_root), str(src_path)):
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
    try:
        from playwright_server.login import route  # type: ignore
    except ImportError:
        from src.playwright_server.login import route  # type: ignore
    return route


async def _is_already_logged_in(page, strategy) -> bool:
    """Async mirror of PlaywrightManager._is_already_logged_in.

    Same priorities: URL stabilization wait → login-path rejection → strategy
    dashboard indicators → assume logged in when off any login path (parity
    with the executor; strategies tolerate the rare misfire via do_login).
    """
    indicators = list(strategy.get_dashboard_indicators())
    login_paths = ["/center/login", "/center/mfa"] + list(
        getattr(strategy, "LOGIN_PATHS", []) or []
    )

    def _on_login_url(url: str) -> bool:
        return any(path in (url or "") for path in login_paths)

    try:
        initial_url = page.url
        for _ in range(2):  # URL stabilization (redirects usually < 0.5s)
            await asyncio.sleep(0.4)
            if page.url != initial_url:
                initial_url = page.url
                continue
            break

        if _on_login_url(page.url):
            logger.info("[HarnessLogin] on login page (%s) — login required", page.url)
            return False

        for indicator in indicators:
            try:
                await page.wait_for_selector(
                    indicator, state="visible",
                    timeout=_ALREADY_LOGGED_IN_INDICATOR_TIMEOUT_MS,
                )
                if _on_login_url(page.url):
                    return False
                logger.info(
                    "[HarnessLogin] already logged in (indicator=%s, url=%s)",
                    indicator, page.url,
                )
                return True
            except Exception:  # noqa: BLE001 — per-indicator probe
                continue

        if _on_login_url(page.url):
            return False
        logger.info("[HarnessLogin] off login path, no indicator — assume logged in")
        return True
    except Exception as e:  # noqa: BLE001 — probe failure ⇒ attempt real login
        logger.warning("[HarnessLogin] already-logged-in probe failed: %s", e)
        return False


async def login_page(
    page: Any,
    project: str,
    project_id: int = 0,
) -> bool:
    """Run the executor's login INSIDE the caller's page/context.

    The strongest-parity mode: some SUTs (flow_tms) never restore a session
    from storage_state on a fresh page load — their SPA always mounts the
    login route — so a hand-off via ``context.storage_state()`` cannot carry
    the session across browser contexts. The executor never needs a hand-off:
    MCP login_to_site runs ``strategy.do_login`` in the very browser that
    executes the case. This does the same on the caller's page: route() →
    goto(target_url) → already-logged-in check → strategy.do_login.

    Args:
        page: the caller's Playwright page (async API) to log in on.
        project: harness project name (config lookup + LoginRouter hint).
        project_id: DB project id; 0 → resolved from the project config.

    Returns True when the page carries an authenticated session afterwards.
    """
    pid = project_id or _load_project_id(project)
    creds = get_db_credentials(pid)
    if creds is None:
        return False
    route = _load_login_router()
    strategy = route(creds["url"], project_name=project)
    logger.info(
        "[HarnessLogin] in-context strategy=%s for %s (project=%s)",
        strategy.get_name(), creds["url"], project,
    )
    return await _run_login_on_page(page, creds, strategy)


async def _run_login_on_page(page: Any, creds: Dict[str, str], strategy: Any) -> bool:
    """Shared login core: goto → already-logged-in check → do_login."""
    try:
        await page.goto(
            creds["url"], wait_until="domcontentloaded",
            timeout=_LOGIN_GOTO_TIMEOUT_SEC * 1000,
        )
    except Exception as e:  # noqa: BLE001 — evidence for the caller
        logger.warning("[HarnessLogin] goto(%s) failed: %s", creds["url"], e)
        return False

    skip_check = getattr(strategy, "SKIP_ALREADY_LOGGED_IN_CHECK", False)
    if not skip_check and await _is_already_logged_in(page, strategy):
        logger.info("[HarnessLogin] reusing existing session (no do_login)")
        return True

    # manager=None is safe: login strategies only touch
    # manager.safe_screenshot, and only when isMonitor == 1.
    browser_id = f"harness-login-{os.getpid()}-{int(time.time())}"
    try:
        await strategy.do_login(page, creds, 0, browser_id, [], None)
    except Exception as e:  # noqa: BLE001 — evidence for the caller
        logger.warning("[HarnessLogin] do_login failed: %s", e)
        return False
    logger.info(
        "[HarnessLogin] login succeeded via %s (url=%s)",
        strategy.get_name(), page.url,
    )
    return True


async def login_storage_state(
    project: str,
    project_id: int = 0,
    headless: bool = True,
) -> Optional[Dict[str, Any]]:
    """Log in with the executor's credentials + login strategy, return state.

    Runs the SAME login chain as the execution side: route(target_url) →
    strategy.do_login(page, config_data, isMonitor=0, ...) in a temporary
    async browser, then ``context.storage_state()``.

    Args:
        project: harness project name (config lookup + LoginRouter hint).
        project_id: DB project id; 0 → resolved from the project config.
        headless: run the temporary browser headless (default True).

    Returns:
        Playwright storage_state dict (cookies + origins) on success, None on
        failure (no DB credentials, navigation failure, strategy login error).
        Callers fall back to HARNESS_LOGIN_* env credentials.
    """
    pid = project_id or _load_project_id(project)
    creds = get_db_credentials(pid)
    if creds is None:
        return None

    route = _load_login_router()
    target_url = creds["url"]
    strategy = route(target_url, project_name=project)
    logger.info(
        "[HarnessLogin] strategy=%s for %s (project=%s)",
        strategy.get_name(), target_url, project,
    )

    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        # NOTE on launch flags: NEEDS_WEB_SECURITY strategies require web
        # security ON, which is chromium.launch's default here. The executor's
        # global --disable-web-security flag is not needed by these SUTs'
        # login flows (verified: flow login works in a stock context).
        browser = await p.chromium.launch(headless=headless)
        try:
            context = await browser.new_context(
                client_certificates=strategy.get_client_certificates() or None
            )
            page = await context.new_page()
            if not await _run_login_on_page(page, creds, strategy):
                return None
            state = await context.storage_state()
            logger.info(
                "[HarnessLogin] storage_state captured (%d cookies)",
                len(state.get("cookies", [])),
            )
            return state
        finally:
            await browser.close()


def login_storage_state_sync(
    project: str,
    project_id: int = 0,
    headless: bool = True,
) -> Optional[Dict[str, Any]]:
    """Sync wrapper for census_probe (sync Playwright API path).

    Runs the async impl on a PRIVATE thread + event loop instead of plain
    asyncio.run: the census sync path calls this from inside sync_playwright,
    whose greenlet loop occupies the calling thread ("asyncio.run() cannot be
    called from a running event loop"). A private thread is loop-context
    agnostic. Any failure inside the thread yields None (caller falls back).
    """
    result: Dict[str, Any] = {}

    def _runner() -> None:
        try:
            result["state"] = asyncio.run(
                login_storage_state(project, project_id=project_id, headless=headless)
            )
        except Exception as e:  # noqa: BLE001 — evidence for the caller
            logger.warning("[HarnessLogin] sync wrapper failed: %s", e)
            result["state"] = None

    thread = threading.Thread(target=_runner, daemon=True, name="harness-login")
    thread.start()
    thread.join()
    return result.get("state")
