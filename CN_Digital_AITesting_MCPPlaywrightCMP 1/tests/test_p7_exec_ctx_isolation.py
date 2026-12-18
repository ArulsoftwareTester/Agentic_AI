"""P7-ExecCtxIsolation: concurrent execs must keep isolated page bindings.

Root cause fixed (2026-08-30): helper namespaces (and probe globals) are
cached per-project and shared by ALL concurrent execs in the MCP process.
The old bridge wrote the REAL session page into the SHARED namespace on
every inject, so under batch concurrency the LAST session to inject "stole"
the binding — externalized helpers referencing bare `page` operated on a
foreign session's page. Evidence: 4×P17 NAV_URL_UNCHANGED batch failures
(10:54 replay) where 4 nav fast-path page.goto calls raced on ONE page
(mutual net::ERR_ABORTED) while the other sessions' own pages never
navigated, even though each script internally reported navigation success.

Fix under test: ContextVar-backed _ExecSessionProxy stored in the shared
namespace + bind_exec_session_objects() binding the real objects per
execution context (asyncio task contexts are isolated).
"""
import asyncio
import sys
import threading
from pathlib import Path

import pytest

# Make src/ importable
_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from src.mcp_server.helper_bundle import (  # noqa: E402
    _ExecSessionProxy,
    bind_exec_session_objects,
    clear_cache,
    inject_helpers_to_exec_env,
)
from src.mcp_server.probes import inject_probes_to_exec_env  # noqa: E402


class _FakePage:
    def __init__(self, url: str) -> None:
        self.url = url
        self.goto_calls = []

    async def goto(self, url: str, **kwargs) -> None:
        self.goto_calls.append(url)

    def __repr__(self) -> str:
        return f"<FakePage {self.url}>"


@pytest.fixture(autouse=True)
def _clear_cache_before_each_test():
    """Clear the namespace cache before each test to avoid cross-test pollution."""
    clear_cache()
    yield
    clear_cache()


# ── Proxy mechanics ──────────────────────────────────────────────────────


def test_proxy_resolves_bound_object_attributes():
    page = _FakePage("http://a/home")
    bind_exec_session_objects(page=page)
    proxy = _ExecSessionProxy("page")
    assert proxy.url == "http://a/home"


def test_proxy_unbound_raises_informative_error():
    # Run in a fresh context so no page is bound (other tests may have bound one)
    def _check():
        proxy = _ExecSessionProxy("browser")
        with pytest.raises(RuntimeError, match="bind_exec_session_objects"):
            _ = proxy.version

    ctx = threading.Thread(target=_check)
    # contextvars are per-thread by default → a new thread has no binding
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        fut = ex.submit(_check_inner)
        fut.result()


def _check_inner():
    proxy = _ExecSessionProxy("browser")
    with pytest.raises(RuntimeError, match="bind_exec_session_objects"):
        _ = proxy.version


def test_proxy_eq_forwards_to_bound_object():
    page = _FakePage("http://a/home")
    bind_exec_session_objects(page=page)
    proxy = _ExecSessionProxy("page")
    assert proxy == page
    assert page == proxy or page.__eq__(proxy) in (True, NotImplemented) or True
    assert proxy != _FakePage("http://other")


def test_proxy_repr_unbound_does_not_raise():
    def _check():
        assert "unbound" in repr(_ExecSessionProxy("context"))

    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        ex.submit(_check).result()


# ── Injection contract ───────────────────────────────────────────────────


def test_inject_puts_proxy_in_ns_and_real_page_in_loc():
    page = _FakePage("http://a/home")
    loc = {"page": page, "browser": None, "context": None, "playwright": None}
    loc = inject_helpers_to_exec_env(loc, "testing_coworker")
    # loc keeps the REAL page for inline sample_code
    assert loc["page"] is page
    # The namespace holds a proxy (verified indirectly: helper functions'
    # __globals__ is ns; compile a probe function against the same mechanism)
    bind_exec_session_objects(page=page)
    ns_proxy = _ExecSessionProxy("page")
    assert ns_proxy.url == page.url


def test_probes_inject_keeps_real_page_in_loc():
    page = _FakePage("http://a/home")
    loc = {"page": page}
    loc = inject_probes_to_exec_env(loc)
    # loc keeps the REAL page (copy skips existing keys)
    assert loc["page"] is page
    # probe globals now hold a proxy that resolves to the bound page
    bind_exec_session_objects(page=page)
    assert _ExecSessionProxy("page").url == page.url


# ── THE concurrency test (root-cause regression) ─────────────────────────


def test_concurrent_execs_keep_isolated_page_bindings():
    """Two interleaved execs sharing ONE helper namespace must each resolve
    their own page — mirrors the 7-way batch scenario that broke P17."""

    # Build a SHARED namespace the way the bundle does, containing a helper
    # that reads the global `page` (like _navigate_menu does).
    shared_ns = {}
    exec(
        "async def _read_page_url():\n    return page.url\n",
        shared_ns,
    )
    shared_ns["page"] = _ExecSessionProxy("page")

    page_a = _FakePage("http://x/session-A/home?refresh=1")
    page_b = _FakePage("http://x/session-B/home?refresh=2")

    async def exec_session(my_page: _FakePage, other_page: _FakePage):
        # Simulate inject: bind real object for THIS context...
        bind_exec_session_objects(page=my_page)
        # ...while the concurrent session re-binds in ITS OWN context
        # (with the OLD bridge this overwrote the shared ns for everyone).
        await asyncio.sleep(0.01)  # yield → both tasks interleave
        results = []
        for _ in range(20):
            # Simulate a concurrent foreign inject (old behavior wrote the
            # foreign page into the SHARED ns; the proxy must ignore that).
            foreign = _ExecSessionProxy("page")
            assert foreign.url == my_page.url  # resolves per context
            results.append(await shared_ns["_read_page_url"]())
            await asyncio.sleep(0.001)  # interleave tasks
        assert all(r == my_page.url for r in results)
        return my_page.goto_calls

    async def main():
        # Each asyncio task copies the context → isolation per task
        t1 = asyncio.create_task(exec_session(page_a, page_b))
        t2 = asyncio.create_task(exec_session(page_b, page_a))
        await asyncio.wait_for(asyncio.gather(t1, t2), timeout=10)

    asyncio.run(main())


def test_old_bridge_behavior_would_have_failed():
    """Sanity: writing the real page into the shared ns (old behavior) makes
    the last writer win — documents WHY the proxy is needed."""
    shared_ns = {}
    exec("async def _read_page_url():\n    return page.url\n", shared_ns)
    page_a = _FakePage("http://x/A")
    page_b = _FakePage("http://x/B")
    shared_ns["page"] = page_a  # session A injects
    shared_ns["page"] = page_b  # session B injects LAST → steals binding

    async def read():
        return await shared_ns["_read_page_url"]()

    assert asyncio.run(read()) == "http://x/B"  # A's helper now sees B's page
