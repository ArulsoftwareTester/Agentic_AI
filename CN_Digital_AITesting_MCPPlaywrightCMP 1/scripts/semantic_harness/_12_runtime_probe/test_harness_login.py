"""Unit tests for the harness login adapter (harness_login.py).

Covers — NO real DB and NO real browser:

  - account selection semantics (executor AgentAccountSecretService priority
    4 parity): placeholder filtering, IsDefault preference, first-row
    fallback, all-placeholder → None
  - credential dict shape: executor-shaped {url, name, password, homePageUrl}
    with account HomePageURL overriding the environment's, and refusal on
    incomplete rows
  - deployment connection-string extraction (appsettings*.json with //
    comments, deduped; missing dir tolerated)
  - get_db_credentials: primary-DB hit, deployment-DB fallback, miss → None
  - login_storage_state: no-DB-credentials short-circuit, strategy do_login
    invocation shape (isMonitor=0, manager=None, config_data == creds),
    already-logged-in reuse (do_login skipped)
  - login_storage_state_sync wrapper
  - login_page (in-context): executor-shaped do_login on the caller's page,
    goto/do_login failure → False, already-logged-in reuse, no-credentials
    short-circuit (router never loaded), explicit project_id honored

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m pytest semantic_harness/_12_runtime_probe/test_harness_login.py -q
    python -m semantic_harness._12_runtime_probe.test_harness_login
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import semantic_harness._12_runtime_probe.harness_login as hl


# ── Fakes ───────────────────────────────────────────────────────────────────

class FakeCursor:
    def __init__(self, provider):
        self._provider = provider  # callable(sql) -> rows
        self._results = []

    def execute(self, sql, *_args, **_kwargs):
        self._results = self._provider(sql)

    def fetchall(self):
        return self._results

    def fetchone(self):
        return self._results[0] if self._results else None

    def close(self):
        pass


class FakeConn:
    """Stand-in for a DB connection; result sets dispatch on the SQL text."""

    def __init__(self, env_rows=None, account_rows=None, db_name="PRIMARY_DB"):
        self.env_rows = env_rows or []
        self.account_rows = account_rows or []
        self.db_name = db_name

    def cursor(self):
        conn = self

        def provider(sql):
            text = (sql or "").upper()
            if "FROM ENVIRONMENT" in text:
                return conn.env_rows
            if "FROM AGENTACCOUNTSECRET" in text:
                return conn.account_rows
            if "DB_NAME()" in text:
                return [(conn.db_name,)]
            return []

        return FakeCursor(provider)

    def close(self):
        pass


ENV_ROW = (
    939194302788018176,  # Id
    939193856824451072,  # ProjectId
    "TMS",               # EnvironmentName
    True,                # IsDefault
    "https://flow-qa.centific.com/tms",          # TargetServerURL
    "https://flow-qa.centific.com/tms/projects", # HomePageURL
)


def _acct(aid, name, is_default, secret="s3cret", home=""):
    # Column order mirrors the adapter's SELECT: Id, AccountName, IsDefault,
    # Secret, ExtensionSecret, HomePageURL.
    return (aid, name, is_default, secret, None, home)


# ── Account selection (executor priority-4 parity) ──────────────────────────

class SelectAccountRowTests(unittest.TestCase):
    def _pick(self, rows):
        conn = FakeConn(account_rows=rows)
        return hl._select_account_row(conn, ENV_ROW[0])

    def test_placeholder_accounts_filtered_out(self):
        row = self._pick([
            _acct(1, "INVALID!@#$", True),
            _acct(2, "real@centific.com", False),
        ])
        self.assertEqual(row[1], "real@centific.com")

    def test_default_preferred_over_non_default(self):
        row = self._pick([
            _acct(1, "first@centific.com", False),
            _acct(2, "admin@centific.com", True),
        ])
        self.assertEqual(row[1], "admin@centific.com")

    def test_first_row_fallback_without_default(self):
        row = self._pick([
            _acct(1, "a@centific.com", False),
            _acct(2, "b@centific.com", False),
        ])
        self.assertEqual(row[1], "a@centific.com")

    def test_all_placeholders_returns_none(self):
        self.assertIsNone(self._pick([_acct(1, "test", True), _acct(2, "xxx", True)]))

    def test_no_rows_returns_none(self):
        self.assertIsNone(self._pick([]))


# ── Credential dict shape ───────────────────────────────────────────────────

class ResolveCredentialsTests(unittest.TestCase):
    def test_executor_shaped_dict_with_account_homepage_override(self):
        conn = FakeConn(
            env_rows=[ENV_ROW],
            account_rows=[_acct(1, "admin@centific.com", True,
                                home="https://flow-qa.centific.com/tms/home")],
        )
        creds = hl._resolve_credentials_from_conn(conn, ENV_ROW[1], "FLOW_DB")
        self.assertEqual(
            creds,
            {
                "url": "https://flow-qa.centific.com/tms",
                "name": "admin@centific.com",
                "password": "s3cret",
                "homePageUrl": "https://flow-qa.centific.com/tms/home",
            },
        )

    def test_environment_homepage_used_when_account_homepage_empty(self):
        conn = FakeConn(
            env_rows=[ENV_ROW], account_rows=[_acct(1, "a@x.com", True, home="")],
        )
        creds = hl._resolve_credentials_from_conn(conn, ENV_ROW[1], "FLOW_DB")
        self.assertEqual(creds["homePageUrl"], ENV_ROW[5])

    def test_missing_password_refused(self):
        conn = FakeConn(env_rows=[ENV_ROW], account_rows=[_acct(1, "a@x.com", True, secret="")])
        self.assertIsNone(hl._resolve_credentials_from_conn(conn, ENV_ROW[1], "FLOW_DB"))

    def test_no_environment_rows_returns_none(self):
        conn = FakeConn(env_rows=[], account_rows=[_acct(1, "a@x.com", True)])
        self.assertIsNone(hl._resolve_credentials_from_conn(conn, ENV_ROW[1], "FLOW_DB"))

    def test_default_environment_wins(self):
        # Row order simulates the adapter's SQL: ORDER BY IsDefault DESC →
        # the default environment row arrives first.
        other = (1, ENV_ROW[1], "OTHER", False, "https://other.example.com", "")
        conn = FakeConn(
            env_rows=[ENV_ROW, other], account_rows=[_acct(1, "a@x.com", True)],
        )
        creds = hl._resolve_credentials_from_conn(conn, ENV_ROW[1], "FLOW_DB")
        self.assertEqual(creds["url"], ENV_ROW[4])


# ── Deployment connection-string extraction ─────────────────────────────────

class DeploymentConnStrsTests(unittest.TestCase):
    def test_extracts_despite_json_comments_and_dedupes(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        webapi = Path(tmp.name)
        conn = "Server=tcp:srv,1433;Initial Catalog=FLOW_DB;User ID=u;Password=p"
        # UAT file: a // comment line precedes the value (appsettings files
        # are not strict JSON — hence the regex extraction).
        (webapi / "appsettings.UAT_FLOW.json").write_text(
            '{\n  "SystemConfig": {\n'
            '    // test & prod environment (temporary)\n'
            f'    "DBConnectionString": "{conn}"\n'
            '  }\n}\n',
            encoding="utf-8",
        )
        (webapi / "appsettings.PROD.json").write_text(
            f'{{"SystemConfig": {{"DBConnectionString": "{conn}"}}}}',
            encoding="utf-8",
        )
        self.assertEqual(hl._deployment_conn_strs(webapi_dir=webapi), [conn])

    def test_missing_or_unreadable_dir_returns_empty(self):
        self.assertEqual(
            hl._deployment_conn_strs(webapi_dir=Path("Z:/no/such/dir")), []
        )


# ── get_db_credentials orchestration ────────────────────────────────────────

class GetDbCredentialsTests(unittest.TestCase):
    def test_primary_db_hit(self):
        conn = FakeConn(
            env_rows=[ENV_ROW], account_rows=[_acct(1, "admin@x.com", True)],
            db_name="PRIMARY",
        )
        with mock.patch.object(hl, "_connect", return_value=conn), \
             mock.patch.object(hl, "_current_db_name", return_value="PRIMARY"), \
             mock.patch.dict("os.environ", {"HARNESS_DB_CONN_STR": "Server=x;Database=PRIMARY"}):
            creds = hl.get_db_credentials(ENV_ROW[1])
        self.assertEqual(creds["name"], "admin@x.com")
        self.assertEqual(creds["url"], ENV_ROW[4])

    def test_sibling_db_fallback(self):
        # Primary DB lacks Environment rows → the adapter probes the C#
        # backend deployment connection strings (appsettings*.json).
        primary = FakeConn(env_rows=[], account_rows=[], db_name="PRIMARY")
        sibling = FakeConn(
            env_rows=[ENV_ROW], account_rows=[_acct(2, "flow@x.com", True)],
            db_name="FLOW",
        )

        def fake_connect(conn_str):
            if "Database=FLOW" in conn_str:
                return sibling
            return primary

        with mock.patch.object(hl, "_connect", side_effect=fake_connect), \
             mock.patch.object(
                 hl, "_current_db_name",
                 side_effect=lambda conn: conn.db_name), \
             mock.patch.object(
                 hl, "_deployment_conn_strs",
                 return_value=["Server=y;Database=FLOW;User ID=u;Password=p"]), \
             mock.patch.dict("os.environ", {"HARNESS_DB_CONN_STR": "Server=x;Database=PRIMARY"}):
            creds = hl.get_db_credentials(ENV_ROW[1])
        self.assertEqual(creds["name"], "flow@x.com")

    def test_miss_returns_none(self):
        primary = FakeConn(env_rows=[], account_rows=[], db_name="PRIMARY")
        with mock.patch.object(hl, "_connect", return_value=primary), \
             mock.patch.object(hl, "_current_db_name", return_value="PRIMARY"), \
             mock.patch.object(hl, "_deployment_conn_strs", return_value=[]), \
             mock.patch.dict("os.environ", {"HARNESS_DB_CONN_STR": "Server=x;Database=PRIMARY"}):
            self.assertIsNone(hl.get_db_credentials(ENV_ROW[1]))

    def test_no_conn_str_returns_none(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(hl.get_db_credentials(ENV_ROW[1]))
        self.assertIsNone(hl.get_db_credentials(0, conn_str="Server=x"))


# ── login_storage_state wiring ──────────────────────────────────────────────

class FakePage:
    def __init__(self, url="https://flow-qa.centific.com/tms"):
        self.url = url

    async def goto(self, *_a, **_kw):
        pass


class FakeContext:
    def __init__(self, page):
        self._page = page
        self.storage_state_calls = 0

    async def new_page(self):
        return self._page

    async def storage_state(self):
        self.storage_state_calls += 1
        return {"cookies": [{"name": "sid", "value": "1"}], "origins": []}


class FakeBrowser:
    def __init__(self, context):
        self._context = context
        self.closed = False

    async def new_context(self, client_certificates=None):
        assert client_certificates is None
        return self._context

    async def close(self):
        self.closed = True


class FakeStrategy:
    SKIP_ALREADY_LOGGED_IN_CHECK = False

    def __init__(self):
        self.do_login_calls = []

    def get_name(self):
        return "FakeStrategy"

    def get_dashboard_indicators(self):
        return [".fake-dashboard"]

    def get_client_certificates(self):
        return []

    async def do_login(self, page, config_data, isMonitor, browser_id, img_urls, manager):
        self.do_login_calls.append(
            {"config_data": config_data, "isMonitor": isMonitor, "manager": manager}
        )


FAKE_CREDS = {
    "url": "https://flow-qa.centific.com/tms",
    "name": "admin@x.com",
    "password": "s3cret",
    "homePageUrl": "https://flow-qa.centific.com/tms/projects",
}


class _FakeAsyncPlaywright:
    """Context-manager stand-in for playwright.async_api.async_playwright."""

    def __init__(self, browser):
        self._browser = browser

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    @property
    def chromium(self):
        outer = self

        class _Chromium:
            @staticmethod
            async def launch(**_kw):
                return outer._browser

        return _Chromium()


class LoginStorageStateTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_db_credentials_short_circuits_without_browser(self):
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=None) as gdc, \
             mock.patch("playwright.async_api.async_playwright") as apw:
            state = await hl.login_storage_state("flow_tms")
        self.assertIsNone(state)
        gdc.assert_called_once_with(123)
        apw.assert_not_called()

    async def test_do_login_invoked_with_executor_shape(self):
        strategy = FakeStrategy()
        page = FakePage()
        context = FakeContext(page)
        browser = FakeBrowser(context)
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)), \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=False), \
             mock.patch("playwright.async_api.async_playwright",
                        return_value=_FakeAsyncPlaywright(browser)):
            state = await hl.login_storage_state("flow_tms")
        self.assertEqual(state["cookies"][0]["name"], "sid")
        self.assertEqual(len(strategy.do_login_calls), 1)
        call = strategy.do_login_calls[0]
        self.assertEqual(call["config_data"], FAKE_CREDS)
        self.assertEqual(call["isMonitor"], 0)
        self.assertIsNone(call["manager"])
        self.assertTrue(browser.closed)

    async def test_already_logged_in_skips_do_login(self):
        strategy = FakeStrategy()
        context = FakeContext(FakePage())
        browser = FakeBrowser(context)
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)), \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=True), \
             mock.patch("playwright.async_api.async_playwright",
                        return_value=_FakeAsyncPlaywright(browser)):
            state = await hl.login_storage_state("flow_tms")
        self.assertEqual(state["cookies"][0]["name"], "sid")
        self.assertEqual(strategy.do_login_calls, [])

    async def test_goto_failure_returns_none(self):
        strategy = FakeStrategy()
        page = FakePage()

        async def boom(*_a, **_kw):
            raise RuntimeError("net down")

        page.goto = boom
        context = FakeContext(page)
        browser = FakeBrowser(context)
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)), \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=False), \
             mock.patch("playwright.async_api.async_playwright",
                        return_value=_FakeAsyncPlaywright(browser)):
            state = await hl.login_storage_state("flow_tms")
        self.assertIsNone(state)
        self.assertEqual(strategy.do_login_calls, [])
        self.assertTrue(browser.closed)


class IsAlreadyLoggedInTests(unittest.IsolatedAsyncioTestCase):
    def _strategy(self, indicators=(".fake-dashboard",), login_paths=("/lds/login",)):
        s = FakeStrategy()
        s._indicators = list(indicators)
        s._login_paths = list(login_paths)
        s.get_dashboard_indicators = lambda: s._indicators
        s.LOGIN_PATHS = s._login_paths
        return s

    async def test_login_path_url_rejected(self):
        page = FakePage(url="https://flow-qa.centific.com/lds/login")
        self.assertFalse(await hl._is_already_logged_in(page, self._strategy()))

    async def test_indicator_visible_accepted(self):
        page = FakePage(url="https://flow-qa.centific.com/tms/projects")

        async def wait_for_selector(selector, **_kw):
            return None

        page.wait_for_selector = wait_for_selector
        self.assertTrue(await hl._is_already_logged_in(page, self._strategy()))

    async def test_off_login_path_without_indicator_assumes_logged_in(self):
        # Executor parity: playwright_manager Priority 4 assumes logged in.
        page = FakePage(url="https://flow-qa.centific.com/tms/projects")

        async def wait_for_selector(selector, **_kw):
            raise RuntimeError("not found")

        page.wait_for_selector = wait_for_selector
        self.assertTrue(await hl._is_already_logged_in(page, self._strategy()))


class SyncWrapperTests(unittest.TestCase):
    def test_sync_wrapper_runs_async_impl(self):
        sentinel = {"cookies": []}
        async def fake_async(project, project_id=0, headless=True):
            self.assertEqual(project, "flow_tms")
            self.assertEqual(project_id, 123)
            return sentinel

        with mock.patch.object(hl, "login_storage_state", side_effect=fake_async):
            self.assertIs(hl.login_storage_state_sync("flow_tms", project_id=123), sentinel)

    def test_asyncio_run_really_drives_the_loop(self):
        # AsyncMock (auto-created for the async original) returns an awaitable;
        # login_storage_state_sync must drive it to completion via asyncio.run.
        with mock.patch.object(hl, "login_storage_state", return_value={"ok": True}):
            self.assertEqual(hl.login_storage_state_sync("flow_tms"), {"ok": True})

    def test_works_inside_a_running_event_loop(self):
        # Regression (2026-09-22): census calls the sync wrapper from inside
        # sync_playwright, whose greenlet loop occupies the calling thread —
        # a plain asyncio.run() there raises "cannot be called from a running
        # event loop". The private-thread wrapper must tolerate it.
        async def _outer():
            return hl.login_storage_state_sync("flow_tms", project_id=1)

        with mock.patch.object(hl, "login_storage_state", return_value={"ok": True}):
            self.assertEqual(asyncio.run(_outer()), {"ok": True})

    def test_async_failure_yields_none(self):
        async def _boom(*_a, **_kw):
            raise RuntimeError("no browser")

        with mock.patch.object(hl, "login_storage_state", side_effect=_boom):
            self.assertIsNone(hl.login_storage_state_sync("flow_tms"))


# ── login_page (in-context) wiring ──────────────────────────────────────────

class LoginPageTests(unittest.IsolatedAsyncioTestCase):
    async def test_success_invokes_do_login_with_executor_shape(self):
        strategy = FakeStrategy()
        page = FakePage()
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)), \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=False):
            ok = await hl.login_page(page, "flow_tms")
        self.assertTrue(ok)
        self.assertEqual(len(strategy.do_login_calls), 1)
        call = strategy.do_login_calls[0]
        self.assertEqual(call["config_data"], FAKE_CREDS)
        self.assertEqual(call["isMonitor"], 0)
        self.assertIsNone(call["manager"])

    async def test_goto_failure_returns_false(self):
        strategy = FakeStrategy()
        page = FakePage()

        async def boom(*_a, **_kw):
            raise RuntimeError("net down")

        page.goto = boom
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)), \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=False):
            ok = await hl.login_page(page, "flow_tms")
        self.assertFalse(ok)
        self.assertEqual(strategy.do_login_calls, [])

    async def test_do_login_exception_returns_false(self):
        strategy = FakeStrategy()

        async def boom(*_a, **_kw):
            raise RuntimeError("selector gone")

        strategy.do_login = boom
        page = FakePage()
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)), \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=False):
            ok = await hl.login_page(page, "flow_tms")
        self.assertFalse(ok)

    async def test_already_logged_in_skips_do_login(self):
        strategy = FakeStrategy()
        page = FakePage()
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)), \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=True):
            ok = await hl.login_page(page, "flow_tms")
        self.assertTrue(ok)
        self.assertEqual(strategy.do_login_calls, [])

    async def test_no_db_credentials_returns_false_without_router(self):
        with mock.patch.object(hl, "_load_project_id", return_value=123), \
             mock.patch.object(hl, "get_db_credentials", return_value=None) as gdc, \
             mock.patch.object(hl, "_load_login_router") as load_router:
            ok = await hl.login_page(FakePage(), "flow_tms")
        self.assertFalse(ok)
        gdc.assert_called_once_with(123)
        load_router.assert_not_called()

    async def test_explicit_project_id_skips_config_lookup(self):
        strategy = FakeStrategy()
        page = FakePage()
        with mock.patch.object(hl, "_load_project_id", return_value=999) as lpid, \
             mock.patch.object(hl, "get_db_credentials", return_value=dict(FAKE_CREDS)) as gdc, \
             mock.patch.object(hl, "_load_login_router",
                               return_value=lambda url, project_name=None: strategy), \
             mock.patch.object(hl, "_is_already_logged_in", return_value=True):
            ok = await hl.login_page(page, "flow_tms", project_id=123)
        self.assertTrue(ok)
        lpid.assert_not_called()
        gdc.assert_called_once_with(123)


if __name__ == "__main__":
    unittest.main(verbosity=2)
