"""Chrome DevTools Protocol bridge for browsers / hybrid WebViews on Android.

Edge and Chrome on Android may expose their page through a generic or
process-specific DevTools socket. Appium's ``WEBVIEW_*`` context cannot be used with
them: ``UiAutomator2`` requires ``webview_devtools_remote_<pid>`` and a
chromedriver matching the embedded Chromium build, which Microsoft Edge does
not provide (verified on Edge 158: ``setContext('WEBVIEW_chrome')`` fails with
``Failed to get sockets matching: @webview_devtools_remote_.*``).

The native UiAutomator hierarchy of a browser only contains the toolbar (URL
bar, tab counter) - zero page nodes. So *both* Appium selector strategies and
``/source`` are blind to the page. This module fixes that at the harness level:

* ``adb forward`` exposes the foreground browser's process-specific DevTools
  socket on localhost, falling back to the generic socket when necessary.
* Playwright connects over CDP and gives us the real DOM: page text, numbered
  interactive elements, clicks and typing - the exact primitives the step
  executor and the LLM recovery agent need.

Everything is best-effort: when the device has no browser in the foreground,
no forwarding is possible or Playwright cannot attach, the helpers return
``None`` and the caller keeps using plain UiAutomator.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import time
import zlib
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Optional

import httpx

logger = logging.getLogger(__name__)

_SOCKET = "localabstract:chrome_devtools_remote"
_SNAPSHOT_LIMIT = 120
_TEXT_LIMIT = 6000
_WEB_URL_RE = re.compile(r"^https?://", re.I)


def is_web_url(url: str) -> bool:
    """True for a real page URL (not chrome-native://, about:blank, devtools)."""
    return bool(_WEB_URL_RE.match(str(url or "").strip()))

#: Interactive elements worth giving to the agent, in DOM order.
_ELEMENT_SELECTOR = (
    "input:not([type=hidden]),button,a[href],[role=button],[role=link],"
    "[role=tab],[role=menuitem],[role=checkbox],[role=switch],"
    "select,textarea,[contenteditable=true],[tabindex]:not([tabindex='-1'])"
)

_TAG_JS = """
(args) => {
  const sel = args.sel;
  document.querySelectorAll('[data-mcprec]').forEach(
    (e) => e.removeAttribute('data-mcprec')
  );
  const nodes = Array.from(document.querySelectorAll(sel));
  const out = [];
  for (const el of nodes) {
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    if (
      style.display === 'none' || style.visibility === 'hidden' ||
      parseFloat(style.opacity || '1') === 0 ||
      rect.width < 2 || rect.height < 2
    ) {
      continue;
    }
    const tag = el.tagName.toLowerCase();
    const role =
      el.getAttribute('role') ||
      (tag === 'a' ? 'link' : tag === 'button' ? 'button' :
       tag === 'select' ? 'combobox' : tag === 'textarea' ? 'textbox' :
       tag === 'input'
        ? ({ submit: 'button', button: 'button', checkbox: 'checkbox',
             radio: 'radio', text: 'textbox', password: 'textbox',
             email: 'textbox', tel: 'textbox', search: 'textbox',
             number: 'textbox', url: 'textbox' }[el.type] || 'textbox')
        : '');
    const text = (el.innerText ||
                  (typeof el.value === 'string' ? el.value : '') ||
                  el.textContent || '').trim().replace(/\\s+/g, ' ');
    const name =
      el.getAttribute('aria-label') || text ||
      el.getAttribute('placeholder') || el.id || el.getAttribute('name') || '';
    if (!name) continue;
    const idx = out.length;
    el.setAttribute('data-mcprec', String(idx));
    out.push({
      index: idx,
      tag: tag,
      role: role,
      name: name.slice(0, 160),
      text: text.slice(0, 160),
      rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
      type: el.type || '',
      placeholder: el.getAttribute('placeholder') || '',
      aria: el.getAttribute('aria-label') || '',
      id: el.id || '',
      disabled: !!el.disabled,
      checked: !!el.checked,
    });
    if (out.length >= args.limit) break;
  }
  return out;
}
"""


# ---------------------------------------------------------------------------
# adb forwarding
# ---------------------------------------------------------------------------

def _adb_path() -> str:
    found = shutil.which("adb")
    if found:
        return found
    for root in (os.getenv("ANDROID_HOME"), os.getenv("ANDROID_SDK_ROOT")):
        if root:
            candidate = os.path.join(root, "platform-tools", "adb.exe")
            if os.path.isfile(candidate):
                return candidate
    return "adb"


def _local_port(udid: str) -> int:
    # Stable per device so repeated calls reuse the same forward instead of
    # leaking a new localhost port every step.
    return 9300 + zlib.crc32((udid or "default").encode("utf-8")) % 200


async def foreground_package(udid: str) -> Optional[str]:
    """Package of the app currently in the foreground (None if unknown)."""
    if not udid:
        return None
    adb = _adb_path()
    try:
        proc = await asyncio.create_subprocess_exec(
            adb, "-s", udid, "shell", "dumpsys", "window",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
    except Exception as exc:
        logger.debug("foreground package probe failed: %s", exc)
        return None
    text = (out or b"").decode("utf-8", "replace")
    for line in text.splitlines():
        if "mCurrentFocus" not in line and "mFocusedApp" not in line:
            continue
        match = re.search(r"\b([a-zA-Z][\w.]*)/[\w.$]+", line)
        if match:
            return match.group(1)
    return None


async def foreground_user(udid: str) -> Optional[int]:
    """Android user id that owns the focused window (0 = owner, 11 = work...).

    Work-profile windows live in another user. Appium's UiAutomator2 server is
    started in the owner user, so it can neither see (``/source`` is empty) nor
    click them; ``adb shell input`` runs as shell and can. Callers use this to
    pick the right input path instead of tapping into a void.
    """
    if not udid:
        return None
    adb = _adb_path()
    try:
        proc = await asyncio.create_subprocess_exec(
            adb, "-s", udid, "shell", "dumpsys", "window",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
    except Exception as exc:  # noqa: BLE001 - probe only
        logger.debug("foreground user probe failed: %s", exc)
        return None
    text = (out or b"").decode("utf-8", "replace")
    for line in text.splitlines():
        if "mCurrentFocus" not in line:
            continue
        match = re.search(r"Window\{\w+\s+u(\d+)\s", line)
        if match:
            return int(match.group(1))
    return None


async def _foreground_browser_socket(
    udid: str, package: str, user: int,
) -> tuple[Optional[str], bool]:
    """Find the foreground socket and whether the package has exactly one process."""
    adb = _adb_path()
    try:
        proc = await asyncio.create_subprocess_exec(
            adb, "-s", udid, "shell", "ps", "-A", "-o", "USER,PID,NAME",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
        if proc.returncode != 0:
            logger.warning("Cannot discover foreground browser process")
            return None, False
        pids = []
        package_processes = 0
        for line in (out or b"").decode("utf-8", "replace").splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[2] == package and fields[1].isdigit():
                package_processes += 1
                if re.match(rf"^u{user}_[ais]\d+$", fields[0]):
                    pids.append(fields[1])
        if len(pids) != 1:
            logger.warning("Foreground browser process was not uniquely identified")
            return None, False
        generic_safe = package_processes == 1
        proc = await asyncio.create_subprocess_exec(
            adb, "-s", udid, "shell", "cat", "/proc/net/unix",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
        if proc.returncode != 0:
            logger.warning("Cannot inspect browser DevTools sockets")
            return None, generic_safe
        name = f"@chrome_devtools_remote_{pids[0]}"
        for line in (out or b"").decode("utf-8", "replace").splitlines():
            fields = line.split()
            if len(fields) >= 8 and fields[3] == "00010000" and fields[5] == "01" and fields[7] == name:
                return f"localabstract:{name[1:]}", generic_safe
        return None, generic_safe
    except (OSError, asyncio.TimeoutError) as exc:
        logger.warning("Foreground browser socket discovery failed: %s", type(exc).__name__)
    return None, False


async def ensure_endpoint(udid: str, *, timeout: float = 5.0) -> Optional[str]:
    """Forward + verify the DevTools endpoint for ``udid``'s foreground browser.

    Returns ``http://127.0.0.1:<port>`` or None when the device has no
    reachable Chromium DevTools socket. The browser must be the foreground app:
    a backgrounded Edge keeps its socket alive, and reading (or clicking) its
    hidden tab while another app is on screen would corrupt the flow.
    """
    if not udid:
        return None
    foreground = await foreground_package(udid)
    if not foreground:
        logger.warning("Cannot identify the foreground app for the DevTools connection")
        return None
    user = await foreground_user(udid)
    specific_socket, generic_safe = (
        await _foreground_browser_socket(udid, foreground, user)
        if user is not None else (None, False)
    )
    sockets = ([specific_socket] if specific_socket else []) + ([_SOCKET] if generic_safe else [])
    if not sockets:
        logger.warning("Cannot safely identify a foreground DevTools socket")
        return None
    port = _local_port(udid)
    adb = _adb_path()
    endpoint = f"http://127.0.0.1:{port}"
    for socket in sockets:
        try:
            proc = await asyncio.create_subprocess_exec(
                adb, "-s", udid, "forward", f"tcp:{port}", socket,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            await asyncio.wait_for(proc.communicate(), timeout=10)
            if proc.returncode != 0:
                logger.warning("ADB DevTools forwarding failed")
                continue
            async with httpx.AsyncClient(timeout=timeout) as http:
                resp = await http.get(f"{endpoint}/json/version")
                if resp.status_code != 200:
                    logger.warning("DevTools endpoint returned HTTP %s", resp.status_code)
                    continue
                info = resp.json()
        except (OSError, asyncio.TimeoutError, httpx.HTTPError, ValueError) as exc:
            logger.warning("DevTools endpoint unavailable for foreground app (%s)", type(exc).__name__)
            continue
        browser = str(info.get("Browser") or "")
        if not re.search(r"(edg|chrome|chromium|webview)", browser, re.I):
            logger.warning("DevTools endpoint is not a supported browser")
            continue
        devtools_pkg = str(info.get("Android-Package") or "")
        if socket == _SOCKET and not devtools_pkg:
            logger.warning("Generic DevTools endpoint did not identify its package")
            continue
        if devtools_pkg and devtools_pkg != foreground:
            logger.warning(
                "DevTools socket belongs to %s but foreground is %s - skipping page",
                devtools_pkg, foreground,
            )
            continue
        if await foreground_package(udid) != foreground or (
            user is not None and await foreground_user(udid) != user
        ):
            logger.warning("Foreground app changed during DevTools connection")
            return None
        return endpoint
    return None


# ---------------------------------------------------------------------------
# Playwright over CDP (lazy singleton)
# ---------------------------------------------------------------------------

_pw: Any = None
_pw_lock = asyncio.Lock()


async def _playwright() -> Any:
    global _pw
    async with _pw_lock:
        if _pw is None:
            from playwright.async_api import async_playwright
            _pw = await async_playwright().start()
        return _pw


async def _pick_page(browser: Any) -> Any:
    """Choose the page the user is actually looking at.

    Browser chrome tabs (``chrome-native://newtab``, ``about:blank``,
    ``devtools://``) are not pages: returning one makes every caller believe a
    WebView context exists while text and elements are empty. Only a real
    http(s) document is a page; when there is none the caller must fall back to
    native or load the step URL.
    """
    pages = [p for ctx in browser.contexts for p in ctx.pages]
    for page in reversed(pages):
        try:
            visible = await page.evaluate("() => document.visibilityState === 'visible'")
        except Exception as exc:
            logger.debug("Cannot inspect tab visibility: %s", exc)
            continue
        if visible:
            return page if is_web_url(page.url) else None
    return None


@asynccontextmanager
async def _page(udid: str) -> AsyncIterator[Any]:
    endpoint = await ensure_endpoint(udid)
    if endpoint is None:
        yield None
        return
    browser = None
    try:
        pw = await _playwright()
        browser = await pw.chromium.connect_over_cdp(endpoint, timeout=8000)
        page = await _pick_page(browser)
        yield page
    except Exception as exc:
        logger.debug("CDP attach failed for %s: %s", udid, exc)
        yield None
    finally:
        if browser is not None:
            try:
                await browser.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

async def contains_text(udid: str, needle: str) -> Optional[bool]:
    """True/False when the current browser page could be read, else None."""
    needle = (needle or "").strip().lower()
    if not needle:
        return None
    async with _page(udid) as page:
        if page is None:
            return None
        try:
            body = await page.evaluate(
                "() => (document.body ? document.body.innerText : '')"
            )
        except Exception:
            return None
    return needle in (body or "").lower()


async def page_text(udid: str) -> Optional[str]:
    async with _page(udid) as page:
        if page is None:
            return None
        try:
            return await page.evaluate(
                "() => (document.body ? document.body.innerText : '')"
            )
        except Exception:
            return None


async def snapshot(udid: str) -> Optional[dict]:
    """Readable snapshot of the live page for the LLM agent.

    Returns ``{"url", "title", "text", "elements": [{index, role, name, ...}]}``
    with elements tagged in the DOM so ``act_on_index`` can address them.
    ``None`` when the foreground browser has no real http(s) page (blank new
    tab, browser chrome, non-browser app) - a "page" with zero text is not
    context and must not be treated as one.
    """
    async with _page(udid) as page:
        if page is None or not is_web_url(page.url):
            return None
        try:
            title = await page.title()
            text = await page.evaluate(
                "() => (document.body ? document.body.innerText : '')"
            )
            elements = await page.evaluate(
                _TAG_JS, {"sel": _ELEMENT_SELECTOR, "limit": _SNAPSHOT_LIMIT}
            )
            viewport = await page.evaluate(
                "() => ({width: window.innerWidth, height: window.innerHeight, "
                "devicePixelRatio: window.devicePixelRatio || 1})"
            )
            return {
                "url": page.url,
                "title": title,
                "text": (text or "")[:_TEXT_LIMIT],
                "elements": elements or [],
                "viewport": viewport,
            }
        except Exception as exc:
            logger.debug("CDP snapshot failed: %s", exc)
            return None


async def wait_for_web_page(
    udid: str, *, url_contains: str = "", timeout: float = 12.0,
) -> Optional[dict]:
    """Poll until the foreground browser shows a real page with content.

    Used after a deep link / navigate: the intent command can be accepted
    seconds before the document exists (redirect chain, sign-in handoff).
    Returns the last snapshot seen, or ``None`` when no readable page appeared.
    """
    if not udid:
        return None
    deadline = time.monotonic() + max(0.5, timeout)
    last: Optional[dict] = None
    needle = (url_contains or "").lower()
    while True:
        snap = await snapshot(udid)
        if snap is not None:
            last = snap
            has_content = bool(
                (snap.get("text") or "").strip() or (snap.get("elements") or [])
            )
            url_ok = not needle or needle in str(snap.get("url") or "").lower()
            if has_content and url_ok:
                return snap
        if time.monotonic() >= deadline:
            return last
        await asyncio.sleep(0.4)


def _match_element(elements: list[dict], needle: str) -> Optional[dict]:
    """Best interactive element for a label (exact > startswith > contains)."""
    needle_l = (needle or "").strip().lower()
    if not needle_l:
        return None
    scored: list[tuple[int, dict]] = []
    for el in elements or []:
        fields = [
            str(el.get("aria") or ""), str(el.get("text") or ""),
            str(el.get("name") or ""), str(el.get("placeholder") or ""),
            str(el.get("id") or ""),
        ]
        lowered = [f.lower().strip() for f in fields if f]
        if not lowered:
            continue
        if any(f == needle_l for f in lowered):
            scored.append((0, el))
        elif any(f.startswith(needle_l) for f in lowered):
            scored.append((1, el))
        elif any(needle_l in f for f in lowered):
            scored.append((2, el))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0])
    return scored[0][1]


async def find_element_by_label(udid: str, label: str) -> Optional[dict]:
    snap = await snapshot(udid)
    if not snap:
        return None
    return _match_element(snap.get("elements") or [], label)


async def act_on_index(
    udid: str,
    index: int,
    action: str,
    text: str = "",
    *,
    expected_label: Optional[str] = None,
    expected_origin: Optional[str] = None,
    expected_headings: Optional[tuple[str, ...]] = None,
    expected_package: Optional[str] = None,
    expected_user: Optional[int] = None,
) -> dict:
    """Click / fill the element tagged with ``index`` in a fresh snapshot."""
    async with _page(udid) as page:
        if page is None:
            return {"success": False, "error": "no CDP page"}
        try:
            elements = await page.evaluate(
                _TAG_JS, {"sel": _ELEMENT_SELECTOR, "limit": _SNAPSHOT_LIMIT}
            )
            if expected_origin is not None:
                from urllib.parse import urlsplit

                url = urlsplit(page.url)
                origin = f"{url.scheme}://{url.netloc}"
                if origin != expected_origin:
                    return {"success": False, "error": "CDP page origin changed"}
            if expected_headings is not None:
                body = await page.locator("body").inner_text(timeout=5000)
                if not any(heading.casefold() in body.casefold() for heading in expected_headings):
                    return {"success": False, "error": "CDP page heading changed"}
            if expected_label is not None:
                matches = [
                    item for item in elements
                    if " ".join(str(item.get("name") or "").split()).casefold()
                    == expected_label.casefold()
                ]
                if (len(matches) != 1 or matches[0].get("index") != index
                        or matches[0].get("disabled")
                        or matches[0].get("role") not in ("button", "link")):
                    return {"success": False, "error": "CDP target changed or is ambiguous"}
            if expected_package is not None and await foreground_package(udid) != expected_package:
                return {"success": False, "error": "Foreground package changed"}
            if expected_user is not None and await foreground_user(udid) != expected_user:
                return {"success": False, "error": "Foreground Android user changed"}
            locator = page.locator(f'[data-mcprec="{int(index)}"]').first
            await locator.wait_for(state="attached", timeout=5000)
            if action == "click":
                try:
                    await locator.click(timeout=8000)
                except Exception:
                    await locator.evaluate("(e) => e.click()")
                return {"success": True, "action": "click", "index": int(index)}
            if action == "fill":
                try:
                    await locator.click(timeout=8000)
                    await locator.fill(text, timeout=8000)
                except Exception:
                    await locator.evaluate(
                        "(e, v) => { e.focus(); e.value = v;"
                        " e.dispatchEvent(new Event('input', {bubbles:true}));"
                        " e.dispatchEvent(new Event('change', {bubbles:true})); }",
                        text,
                    )
                return {"success": True, "action": "fill", "index": int(index)}
            return {"success": False, "error": f"unsupported action {action}"}
        except Exception as exc:
            return {"success": False, "error": f"{type(exc).__name__}: {exc}"}


async def tap_label(udid: str, label: str) -> Optional[dict]:
    """Click the interactive element whose visible text matches ``label``."""
    el = await find_element_by_label(udid, label)
    if el is None:
        return None
    return await act_on_index(udid, int(el["index"]), "click")


async def fill_label(udid: str, label: str, text: str) -> Optional[dict]:
    el = await find_element_by_label(udid, label)
    if el is None:
        return None
    return await act_on_index(udid, int(el["index"]), "fill", text)


async def press_enter(udid: str) -> bool:
    async with _page(udid) as page:
        if page is None:
            return False
        try:
            await page.keyboard.press("Enter")
            return True
        except Exception:
            return False
