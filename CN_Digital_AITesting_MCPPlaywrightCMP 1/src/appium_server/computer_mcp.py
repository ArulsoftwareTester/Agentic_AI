"""Small Windows computer-use MCP, restricted to the foreground browser window.

Playwright owns normal web interactions. These tools are for browser chrome and
native dialogs which do not expose DOM controls. They never enumerate files,
run commands, inspect other windows, or send input outside Edge/Chrome.
"""
from __future__ import annotations

import ctypes
import struct
import zlib
import uuid
from typing import Any
from ctypes import wintypes

import win32api
import win32con
import win32gui
import win32process
import win32ui
from mcp.server.fastmcp import FastMCP, Image

computer_mcp = FastMCP("computer-use", stateless_http=True)
_ALLOWED_PROCESSES = {"chrome.exe", "msedge.exe"}
_LAST_SNAPSHOT: dict[str, Any] | None = None
_VIRTUAL_KEYS = {
    "ENTER": win32con.VK_RETURN, "TAB": win32con.VK_TAB,
    "ESC": win32con.VK_ESCAPE, "HOME": win32con.VK_HOME,
    "END": win32con.VK_END, "UP": win32con.VK_UP,
    "DOWN": win32con.VK_DOWN, "LEFT": win32con.VK_LEFT,
    "RIGHT": win32con.VK_RIGHT, "PAGEUP": win32con.VK_PRIOR,
    "PAGEDOWN": win32con.VK_NEXT, "BACKSPACE": win32con.VK_BACK,
    "DELETE": win32con.VK_DELETE, "F5": win32con.VK_F5,
    "SPACE": win32con.VK_SPACE,
}


def _active_browser() -> tuple[int, str, str, tuple[int, int, int, int]]:
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd or not win32gui.IsWindowVisible(hwnd):
        raise ValueError("No visible foreground browser window")
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    process = ctypes.WinDLL("kernel32", use_last_error=True)
    process.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    process.OpenProcess.restype = wintypes.HANDLE
    process.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    process.QueryFullProcessImageNameW.restype = wintypes.BOOL
    process.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = process.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise ValueError("Cannot identify the foreground window process")
    try:
        image = ctypes.create_unicode_buffer(32768)
        size = ctypes.c_uint32(len(image))
        if not process.QueryFullProcessImageNameW(handle, 0, image, ctypes.byref(size)):
            raise ValueError("Cannot identify the foreground window process")
        process_name = image.value.rsplit("\\", 1)[-1].casefold()
    finally:
        process.CloseHandle(handle)
    if process_name not in _ALLOWED_PROCESSES:
        raise ValueError("Computer MCP input is limited to a foreground Chrome or Edge window")
    rect = win32gui.GetWindowRect(hwnd)
    if rect[2] <= rect[0] or rect[3] <= rect[1]:
        raise ValueError("Foreground browser window has invalid bounds")
    return hwnd, process_name, win32gui.GetWindowText(hwnd)[:240], rect


def _png_window(hwnd: int, bounds: tuple[int, int, int, int]) -> bytes:
    left, top, right, bottom = bounds
    width, height = right - left, bottom - top
    source = win32gui.GetWindowDC(hwnd)
    source_dc = memory_dc = bitmap = None
    try:
        source_dc = win32ui.CreateDCFromHandle(source)
        memory_dc = source_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source_dc, width, height)
        previous_bitmap = memory_dc.SelectObject(bitmap)
        memory_dc.BitBlt((0, 0), (width, height), source_dc, (0, 0), win32con.SRCCOPY)
        pixels = bitmap.GetBitmapBits(True)
        if len(pixels) != width * height * 4:
            raise RuntimeError("Unexpected Windows screenshot format")
        return _png_from_bgra(pixels, width, height)
    finally:
        if memory_dc is not None and "previous_bitmap" in locals():
            memory_dc.SelectObject(previous_bitmap)
        if bitmap is not None:
            win32gui.DeleteObject(bitmap.GetHandle())
        if memory_dc is not None:
            memory_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, source)


def _png_from_bgra(pixels: bytes, width: int, height: int) -> bytes:
    """Encode the Win32 bottom-up BGRA capture as PNG using only stdlib."""
    row_size = width * 4
    scanlines = []
    for row in range(height - 1, -1, -1):
        bgra = pixels[row * row_size:(row + 1) * row_size]
        rgba = bytearray(row_size)
        rgba[0::4] = bgra[2::4]
        rgba[1::4] = bgra[1::4]
        rgba[2::4] = bgra[0::4]
        rgba[3::4] = b"\xff" * width
        scanlines.append(b"\x00" + bytes(rgba))

    def chunk(kind: bytes, content: bytes) -> bytes:
        payload = kind + content
        return struct.pack(">I", len(content)) + payload + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(
        b"IDAT", zlib.compress(b"".join(scanlines), level=3),
    ) + chunk(b"IEND", b"")


def _check_xy(x: int, y: int, bounds: tuple[int, int, int, int]) -> tuple[int, int]:
    left, top, right, bottom = bounds
    if not (0 <= x < right - left and 0 <= y < bottom - top):
        raise ValueError("Coordinates must be relative to and inside the current browser-window screenshot")
    return left + x, top + y


def _consume_snapshot(snapshot_id: str) -> tuple[int, tuple[int, int, int, int]]:
    global _LAST_SNAPSHOT
    current = _LAST_SNAPSHOT
    if not current or snapshot_id != current["id"]:
        raise ValueError("Take a fresh computer_screenshot and use its snapshot_id before acting")
    hwnd, _, _, bounds = _active_browser()
    if hwnd != current["hwnd"] or bounds != current["bounds"]:
        _LAST_SNAPSHOT = None
        raise ValueError("The browser window changed after the screenshot; inspect a fresh screenshot before acting")
    _LAST_SNAPSHOT = None
    return hwnd, bounds


@computer_mcp.tool()
def computer_get_foreground_window() -> dict[str, Any]:
    """Read the active Edge/Chrome window title and screen bounds."""
    _, process_name, title, bounds = _active_browser()
    return {"process": process_name, "title": title, "bounds": list(bounds)}


@computer_mcp.tool()
def computer_screenshot() -> list[Any]:
    """Capture only the current foreground Edge/Chrome window for visual inspection."""
    global _LAST_SNAPSHOT
    hwnd, process_name, title, bounds = _active_browser()
    snapshot_id = uuid.uuid4().hex
    _LAST_SNAPSHOT = {"id": snapshot_id, "hwnd": hwnd, "bounds": bounds}
    return [
        f"snapshot_id={snapshot_id}; foreground {process_name} window: {title}; bounds={bounds}. Coordinates for computer_click/computer_scroll are relative to this image. Use this snapshot_id once for the next computer action.",
        Image(data=_png_window(hwnd, bounds), format="png"),
    ]


@computer_mcp.tool()
def computer_click(snapshot_id: str, x: int, y: int) -> str:
    """Click a point in the current foreground browser-window screenshot; never clicks outside that window."""
    _, bounds = _consume_snapshot(snapshot_id)
    screen_x, screen_y = _check_xy(x, y, bounds)
    win32api.SetCursorPos((screen_x, screen_y))
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    return "Clicked inside the current foreground browser window. Take a fresh screenshot or browser snapshot before the next action."


@computer_mcp.tool()
def computer_type_text(snapshot_id: str, text: str) -> str:
    """Type text into the focused control of the current foreground Edge/Chrome window."""
    _consume_snapshot(snapshot_id)
    if len(text) > 4096:
        raise ValueError("Text input exceeds 4096 characters")
    keybd_event = ctypes.windll.user32.keybd_event
    encoded = text.encode("utf-16-le")
    for offset in range(0, len(encoded), 2):
        code_unit = encoded[offset] | (encoded[offset + 1] << 8)
        keybd_event(0, code_unit, 0x0004, 0)  # KEYEVENTF_UNICODE
        keybd_event(0, code_unit, 0x0004 | 0x0002, 0)
    return "Typed into the currently focused browser control. Inspect the UI before submitting."


@computer_mcp.tool()
def computer_press_key(snapshot_id: str, key: str) -> str:
    """Press a browser key (Enter, Tab/Shift+Tab, Esc, arrows, paging, Space, F5, Ctrl+A/F/L/R, Alt+Left)."""
    _consume_snapshot(snapshot_id)
    normalized = key.strip().upper().replace(" ", "")
    if normalized in _VIRTUAL_KEYS:
        win32api.keybd_event(_VIRTUAL_KEYS[normalized], 0, 0, 0)
        win32api.keybd_event(_VIRTUAL_KEYS[normalized], 0, win32con.KEYEVENTF_KEYUP, 0)
    elif normalized == "SHIFT+TAB":
        win32api.keybd_event(win32con.VK_SHIFT, 0, 0, 0)
        win32api.keybd_event(win32con.VK_TAB, 0, 0, 0)
        win32api.keybd_event(win32con.VK_TAB, 0, win32con.KEYEVENTF_KEYUP, 0)
        win32api.keybd_event(win32con.VK_SHIFT, 0, win32con.KEYEVENTF_KEYUP, 0)
    elif normalized in ("CTRL+A", "CTRL+F", "CTRL+L", "CTRL+R"):
        win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
        key_code = ord(normalized[-1])
        win32api.keybd_event(key_code, 0, 0, 0)
        win32api.keybd_event(key_code, 0, win32con.KEYEVENTF_KEYUP, 0)
        win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
    elif normalized == "ALT+LEFT":
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_LEFT, 0, 0, 0)
        win32api.keybd_event(win32con.VK_LEFT, 0, win32con.KEYEVENTF_KEYUP, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
    else:
        raise ValueError("Unsupported key; use one of the documented browser navigation keys")
    return f"Pressed {normalized}; inspect the refreshed browser UI before acting again."


@computer_mcp.tool()
def computer_scroll(snapshot_id: str, x: int, y: int, delta: int) -> str:
    """Scroll within the current foreground browser window at screenshot-relative coordinates."""
    _, bounds = _consume_snapshot(snapshot_id)
    screen_x, screen_y = _check_xy(x, y, bounds)
    if delta == 0 or abs(delta) > 2400:
        raise ValueError("Scroll delta must be between -2400 and 2400 and nonzero")
    win32api.SetCursorPos((screen_x, screen_y))
    win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, int(delta), 0)
    return "Scrolled inside the current foreground browser window. Take a fresh screenshot or browser snapshot."


@computer_mcp.tool()
def computer_drag(snapshot_id: str, x1: int, y1: int, x2: int, y2: int) -> str:
    """Drag between two points in the current foreground browser-window screenshot."""
    _, bounds = _consume_snapshot(snapshot_id)
    start = _check_xy(x1, y1, bounds)
    end = _check_xy(x2, y2, bounds)
    win32api.SetCursorPos(start)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    try:
        # Send intermediate motion so the browser receives a real drag path.
        for fraction in (0.25, 0.5, 0.75, 1.0):
            point = (
                round(start[0] + (end[0] - start[0]) * fraction),
                round(start[1] + (end[1] - start[1]) * fraction),
            )
            win32api.SetCursorPos(point)
    finally:
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    return "Dragged inside the current foreground browser window. Take a fresh screenshot or browser snapshot."


if __name__ == "__main__":
    computer_mcp.run(transport="stdio")
