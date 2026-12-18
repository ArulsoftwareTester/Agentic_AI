"""Read Chromium browser/WebView content on Android without Appium contexts.

Appium's ``WEBVIEW_*`` context is unusable for Microsoft Edge on Android:
UiAutomator2 looks for ``webview_devtools_remote_<pid>`` while Edge only
publishes ``@chrome_devtools_remote``, and it would additionally need a
chromedriver build matching Edge's embedded Chromium. The native UiAutomator
hierarchy of a browser contains only the toolbar, so page text is invisible to
every Appium selector and to ``/source``.

This module therefore reads web content over the DevTools protocol (see
:mod:`webview_cdp`) and keeps the small helpers the executor needs:

* :func:`label_needle` - turn a harness label into on-screen text
  (``"Are you signing into [AppName]?"`` → ``"Are you signing into"``).
* :func:`webview_contains_text` - does the live page contain the text?
* :func:`webview_snapshot` - page text + numbered interactive elements.
* :func:`native_contains_text` - same question for the native hierarchy
  (needed by negative verifies, where the absence must be proven everywhere).
* :func:`native_has_content` - True when the native tree carries real content
  (i.e. this is not a browser page hidden behind a WebView).
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from . import webview_cdp

logger = logging.getLogger(__name__)

_TEXT_ATTR = re.compile(r'text="([^"]{2,})"')
_DESC_ATTR = re.compile(r'content-desc="([^"]{2,})"')
#: Placeholders the harness leaves in labels, e.g. "Are you signing into [AppName]?"
_PLACEHOLDER_RE = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>")

# Tokens that only ever come from the browser toolbar, never the page.
_CHROME_ONLY_TOKENS = frozenset({
    "view site information", "reload this page", "switch tabs",
    "open tabs", "close tab", "tab switcher",
})
MIN_NATIVE_TEXTS = 6
MIN_NATIVE_CHARS = 40


def label_needle(label: str) -> str:
    """Turn a harness label into a substring that can appear on screen."""
    text = _PLACEHOLDER_RE.sub(" ", str(label or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip(' \t\r\n?？.!！:：;；"\'“”')


def _native_texts(xml: str) -> list[str]:
    seen: list[str] = []
    for pattern in (_TEXT_ATTR, _DESC_ATTR):
        for match in pattern.finditer(xml or ""):
            text = match.group(1).strip()
            if text and text not in seen:
                seen.append(text)
    return seen


def native_has_content(xml: str) -> bool:
    """True when the native hierarchy carries real page/app content."""
    texts = [t for t in _native_texts(xml) if t.lower() not in _CHROME_ONLY_TOKENS]
    if not texts:
        return False
    meaningful = [
        t for t in texts
        if not re.fullmatch(r"[\d\s:./,%-]+", t)  # clock / battery / progress
    ]
    return (
        len(meaningful) >= MIN_NATIVE_TEXTS
        or sum(len(t) for t in meaningful) >= MIN_NATIVE_CHARS
    )


def native_contains_text(xml: str, text: str) -> bool:
    needle = label_needle(text).lower()
    if not needle:
        return False
    return any(needle in t.lower() for t in _native_texts(xml))


async def webview_snapshot(udid: str) -> Optional[dict]:
    """Live page snapshot (None when the device is not showing a browser)."""
    if not udid:
        return None
    return await webview_cdp.snapshot(udid)


async def webview_contains_text(udid: str, text: str) -> Optional[bool]:
    """Does the live browser page contain ``text``?

    ``None`` when no page could be read (native screen, CDP unavailable), so
    callers can fall back to UiAutomator instead of treating it as False.
    """
    if not udid:
        return None
    needle = label_needle(text)
    if not needle:
        return None
    return await webview_cdp.contains_text(udid, needle)
