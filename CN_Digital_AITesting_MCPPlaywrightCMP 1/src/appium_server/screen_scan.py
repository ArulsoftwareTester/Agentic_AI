"""Pixel-level screen scan: find tappable button rectangles in a raw screenshot.

Why this exists
---------------
Some screens cannot be described by accessibility at all:

* ``uiautomator dump`` returns an empty document for windows that belong to a
  **work profile** (user 11) - Appium's UiAutomator2 server runs as user 0, so
  ``/source`` is empty and ``mobile: clickGesture`` lands on user 0's hidden
  screen (a no-op).
* Some system UIs expose a single container with no text.

On those screens the screenshot is the only truth, and asking a model to
*estimate* coordinates is unreliable: it put Chrome's "Continue" at y=1765
when the real button was at y=2089, and it once reused stale bounds from a
previous screen 400 px away. Both taps hit nothing.

So the pixels are measured here instead: a button is a short, wide, uniformly
filled band. The resulting rectangles are exact, and ``adb shell input tap``
(shell uid) can inject into any user - including the work profile.

The scan is pure stdlib: ``adb exec-out screencap`` produces a 12-byte header
plus raw RGBA, which needs no PNG decoding.
"""
from __future__ import annotations

import asyncio
import logging
import struct
from collections import Counter
from typing import Any, Optional

logger = logging.getLogger(__name__)

_HEADER = 12
#: A button band is at least this share of the screen width.
_MIN_WIDTH_RATIO = 0.22
#: ...and between these pixel heights (a pill/button, not a card or a line).
_MIN_HEIGHT = 45
_MAX_HEIGHT = 260
#: Ignore the status bar / gesture bar areas.
_TOP_MARGIN = 0.02
_BOTTOM_MARGIN = 0.01
#: Two colours are "the same" when each channel differs by less than this.
_COLOR_TOL = 12
#: A pixel counts as "ink" when it differs from the background by more than this.
_BG_TOL = 26


def _adb_path() -> str:
    from .webview_cdp import _adb_path as adb_path

    return adb_path()


async def capture_raw(udid: str, *, timeout: float = 30.0) -> Optional[bytes]:
    """Raw screencap bytes (12-byte header + RGBA) for ``udid``."""
    if not udid:
        return None
    try:
        proc = await asyncio.create_subprocess_exec(
            _adb_path(), "-s", udid, "exec-out", "screencap",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - scanning is best-effort
        logger.debug("raw screencap failed: %s", exc)
        return None
    if proc.returncode != 0 or not out or len(out) < _HEADER + 16:
        logger.debug("raw screencap unusable (%s bytes)", len(out or b""))
        return None
    return out


def _dominant_color(px: bytes, width: int, height: int, channels: int) -> tuple[int, int, int]:
    """Background colour of the screen (most common sampled colour)."""
    counts: Counter[tuple[int, int, int]] = Counter()
    for y in range(0, height, 6):
        row = y * width * channels
        for x in range(0, width, 6):
            i = row + x * channels
            counts[(px[i] // 8, px[i + 1] // 8, px[i + 2] // 8)] += 1
    (qr, qg, qb), _ = counts.most_common(1)[0]
    return qr * 8 + 4, qg * 8 + 4, qb * 8 + 4


def _band_for_row(
    px: bytes, width: int, channels: int, y: int, bg: tuple[int, int, int],
) -> Optional[tuple[tuple[int, int, int], int, int]]:
    """Longest contiguous run of non-background colour in one row.

    A button is a *solid fill* wider than a fifth of the screen: it stands out
    from the background in one uninterrupted run. Text is also non-background
    but fragments into short runs, so it never qualifies.
    """
    row = y * width * channels
    best_run = 0
    best_span = (0, 0)
    best_sum = (0, 0, 0)
    run = 0
    start = 0
    acc = [0, 0, 0]
    for x in range(width):
        i = row + x * channels
        ink = (
            abs(px[i] - bg[0]) > _BG_TOL
            or abs(px[i + 1] - bg[1]) > _BG_TOL
            or abs(px[i + 2] - bg[2]) > _BG_TOL
        )
        if ink:
            if run == 0:
                start = x
                acc = [0, 0, 0]
            run += 1
            acc[0] += px[i]
            acc[1] += px[i + 1]
            acc[2] += px[i + 2]
            if run > best_run:
                best_run = run
                best_span = (start, x)
                best_sum = (acc[0] // run, acc[1] // run, acc[2] // run)
        else:
            run = 0
    if best_run < width * _MIN_WIDTH_RATIO:
        return None
    return best_sum, best_span[0], best_span[1]


def find_buttons(raw: bytes, *, max_buttons: int = 6) -> list[dict[str, Any]]:
    """Short, wide, uniformly filled rectangles - i.e. buttons and pills."""
    if not raw or len(raw) < _HEADER + 16:
        return []
    width, height, _fmt = struct.unpack("<iii", raw[:_HEADER])
    if width <= 0 or height <= 0:
        return []
    px = raw[_HEADER:]
    channels = len(px) // (width * height)
    if channels not in (3, 4):
        logger.debug("unexpected screencap channels: %s", channels)
        return []

    bg = _dominant_color(px, width, height, channels)
    y_from = int(height * _TOP_MARGIN)
    y_to = int(height * (1 - _BOTTOM_MARGIN))
    groups: list[dict[str, Any]] = []
    for y in range(y_from, y_to):
        band = _band_for_row(px, width, channels, y, bg)
        if band is None:
            continue
        color, x1, x2 = band
        last = groups[-1] if groups else None
        if (
            last is not None
            and y - last["y2"] <= 2
            and all(abs(a - b) <= _COLOR_TOL for a, b in zip(color, last["color"]))
            and abs(x1 - last["x1"]) <= 24
            and abs(x2 - last["x2"]) <= 24
        ):
            last["y2"] = y
            last["x1"] = min(last["x1"], x1)
            last["x2"] = max(last["x2"], x2)
        else:
            groups.append({"y1": y, "y2": y, "x1": x1, "x2": x2, "color": color})

    buttons = [
        g for g in groups
        if _MIN_HEIGHT <= g["y2"] - g["y1"] + 1 <= _MAX_HEIGHT
        and g["x2"] - g["x1"] >= width * _MIN_WIDTH_RATIO
    ]
    # Largest first: the primary action usually owns the most pixels.
    buttons.sort(key=lambda g: (g["y2"] - g["y1"] + 1) * (g["x2"] - g["x1"]), reverse=True)
    return [
        {
            "bounds": f"[{g['x1']},{g['y1']}][{g['x2']},{g['y2']}]",
            "x": (g["x1"] + g["x2"]) // 2,
            "y": (g["y1"] + g["y2"]) // 2,
            "width": g["x2"] - g["x1"] + 1,
            "height": g["y2"] - g["y1"] + 1,
        }
        for g in buttons[:max_buttons]
    ]


async def scan(udid: str, *, max_buttons: int = 6) -> list[dict[str, Any]]:
    """Capture + scan in one call (empty list when unavailable)."""
    raw = await capture_raw(udid)
    if not raw:
        return []
    try:
        return find_buttons(raw, max_buttons=max_buttons)
    except Exception:  # noqa: BLE001 - never break a step for a scan
        logger.debug("button scan failed", exc_info=True)
        return []


def format_for_prompt(buttons: list[dict[str, Any]]) -> str:
    if not buttons:
        return "(none detected)"
    return "\n".join(
        f"- {b['bounds']}  centre ({b['x']},{b['y']})  {b['width']}x{b['height']}px"
        for b in buttons
    )
