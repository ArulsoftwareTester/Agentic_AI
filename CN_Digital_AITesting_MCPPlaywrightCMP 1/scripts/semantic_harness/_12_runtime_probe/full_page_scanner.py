"""Full-page DOM scanner — UI drift auto-detection (harness scanner side).

Spec: ui-drift-auto-detection (Task 3). Unlike the census probe
(``semantic_harness._12_runtime_probe.census_probe``), which only probes
elements ALREADY KNOWN to element_registry.json, this scanner captures ALL
interactive elements on every page of a project's live web app —
so NEW online elements (labels the registry never knew) are discovered and
dead registry labels surface as missing.

Traversal: for each page in the project's nav menu (``nav_menu_config``
merged with ``live_ui_overrides`` nav_menu overrides; dead routes listed in
``page_remove`` are skipped), navigate by CLICKING the nav menu button
(direct-URL fallback via route_url overrides when the button cannot be
found), then collect:

  - buttons: all ``button`` elements — label = trimmed innerText
    (or aria-label when the text is empty)
  - links: ``a`` elements with non-empty innerText
  - inputs: ``input``/``textarea`` — label = placeholder, else aria-label,
    else associated ``<label for=id>`` text when trivially obtainable
    (antd Search/Input are plain ``input.ant-input`` elements, so their
    placeholder is picked up here)
  - selects: native ``select`` elements AND antd Select/Search widgets
    (``.ant-select``) — label = the ``.ant-select-selection-placeholder``
    child text (antd renders the placeholder as a span, NOT an input
    attribute), falling back to the selected value text
    (``.ant-select-selection-item``) and aria-label. The hidden search
    input inside ``.ant-select`` (``.ant-select-selection-search-input``)
    is skipped so the widget is not double-counted as an input.

Each element instance records its visibility, enabled state and whether it
lives inside a modal/dialog; :func:`summarize_elements` collapses identical
(page, label, type) rows into ONE entry with ``count`` (occurrences),
``visible`` (any instance visible), ``enabled`` (majority state) and
``in_modal`` (any instance in a modal). Garbage labels (empty/whitespace,
non-English letters, pure-symbol labels shorter than 2 chars) are skipped;
emoji-prefixed labels (e.g. "📊 Intelligence Hub") are real UI labels and
are KEPT. Nav-menu chrome buttons appear on every page — that is fine
(constant chrome cancels out in diffs).

Output artifact: ``notes/<project>/harness/full_dom_census.json`` —
runtime_dom_inventory.json-compatible overall shape (project / probe_time /
login_succeeded / pages keyed by page name with url + elements), with
``elements`` as a LIST (one entry per distinct label/type — simpler for DB
import than the dict-keyed-by-hash shape)::

    {
      "project": "dealforce",
      "probe_time": "2026-09-05T10:00:00+08:00",
      "login_succeeded": true,
      "pages": {
        "PipelinePage": {
          "url": "https://host/apps/dealforce-test?view=pipeline",
          "probe_time": "2026-09-05T10:00:03+08:00",
          "elements": [
            {"element_type": "button", "label": "＋ New", "count": 1,
             "visible": true, "enabled": true, "in_modal": false},
            ...
          ]
        }
      }
    }

Session: reuses the saved Playwright storage state at
``notes/<project>/harness/storage_state.json`` (same file as census_probe);
falls back to the shared census login helper (HARNESS_LOGIN_USER /
HARNESS_LOGIN_PASSWORD form flow, or the SSO round-trip) when the state
file is missing or expired.

BaselineVersion (spec: versioned-baseline-drift-triage, master-data
revision): the scan result is stamped with the project's stable VersionCode
from the backend's DriftVersionMasterEntity — NOT the raw package.json
version itself. At scan start the FE repo's package.json ``version`` is read
(may be empty) and resolved via POST /TestCase/ResolveDriftVersionMaster
(return-or-create), which allocates/returns a stable "V1"/"V2"/... proxy
key; census rows store THAT key, so the formal version name can be renamed
later by editing the single master row (whole-chain effect). The raw
package.json version may be empty (the project's draft master row is
reused); an UNREACHABLE master API fails the run before any scanning (never
falls back to the previous run's version — a wrong version pollutes the
version-pair diff); ``--baseline-version`` is a DEBUG-ONLY override that
stamps the census directly and never touches the master table.

Robustness: per-page failures (nav timeout, scan error) are logged and the
scan CONTINUES to the next page — the run never aborts mid-way. Each page
is additionally bounded by a 2-minute time budget (user requirement): the
navigation + wait + scan of one page must not exceed
:data:`PAGE_TIME_BUDGET_SEC`. A summary (pages scanned, elements found,
failures) is logged at the end.

The scanning logic is a pure function over a Playwright-Page-like object
(:func:`scan_page`) so it is unit-testable without a real browser — see
``test_full_page_scanner.py``.

Usage:
    python -m semantic_harness._12_runtime_probe.full_page_scanner --project dealforce
    python -m semantic_harness._12_runtime_probe.full_page_scanner --project dealforce \
        --pages PipelinePage,TeamsView
    python -m semantic_harness._12_runtime_probe.full_page_scanner --project dealforce \
        --out notes/dealforce/harness/full_dom_census.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from semantic_harness._00_config import nav_menu_config
from semantic_harness._00_config.live_ui_overrides import (
    apply_nav_overrides,
    apply_route_url_overrides,
)
from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe.census_probe import (
    _login,
    _wait_for_content_ready,
)
from semantic_harness._12_runtime_probe.save_sso_session import _resolve_base_url

logger = logging.getLogger(__name__)

# Shared garbage-label helper (skips labels with non-English letters).
# Import-guarded so the scanner keeps working if label_lint moves away.
try:
    from semantic_harness._00_common.label_lint import has_non_english_letters
except ImportError:  # pragma: no cover — defensive
    has_non_english_letters = None  # type: ignore[assignment]

# Playwright availability (same guard as census_probe).
PLAYWRIGHT_AVAILABLE = False
try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    async_playwright = None  # type: ignore[assignment]


# ── Constants ───────────────────────────────────────────────────────────────

# Output artifact file name (written into notes/<project>/harness/).
OUTPUT_FILENAME = "full_dom_census.json"

# ── BaselineVersion source of truth (spec: versioned-baseline-drift-triage) ──
# The BaselineVersion stamped onto every census snapshot row is the DealForce
# FE repo's package.json ``version`` (the check-in baseline — breaking changes
# are gated on it too). Override the path for other checkouts via the
# HARNESS_FE_PACKAGE_JSON env var.
FE_PACKAGE_JSON_PATH = Path(
    r"D:\EDGE\AI\codenew\DealForce\apps\web\package.json"
)
FE_PACKAGE_JSON_ENV = "HARNESS_FE_PACKAGE_JSON"

# Overall per-page time budget (user requirement: 2 minutes per page).
# Navigation (menu click + URL fallback), content-ready wait AND the scan
# itself must all fit inside this budget; a page that overruns is recorded
# as failed and the scan continues with the next page.
PAGE_TIME_BUDGET_SEC = 120

# Navigation timeout (spec: 60s) — applies to direct-URL page.goto.
NAV_TIMEOUT_MS = 60_000

# Per-selector nav-menu click timeout. Shorter than NAV_TIMEOUT_MS so a page
# whose menu button exists but is not clickable fails fast and falls through
# to the URL fallback instead of burning the full budget on each of the 8
# candidate selectors.
NAV_CLICK_TIMEOUT_MS = 8_000

# Content-ready wait after navigation (networkidle + skeleton/spinner poll —
# reuses census_probe._wait_for_content_ready).
WAIT_READY_TIMEOUT_SEC = 15

# Fixed settle wait after a nav-menu click — SPA view switches do not always
# trigger a navigation event, so networkidle alone can resolve too early
# (mirrors the manual probes' post-navigation sleep).
SETTLE_AFTER_NAV_MS = 1200

# Candidate selectors for the nav-menu button click, most specific first
# (nav/aside containers, then role/menu classes, then any button/anchor —
# Tailwind apps like dealforce render the sidebar as plain <button>s).
NAV_CLICK_SELECTORS = [
    "nav button",
    "nav a",
    "aside button",
    "aside a",
    "[role=menuitem]",
    ".ant-menu-item",
    "button",
    "a",
]

# antd Select/Search widget root selector. The placeholder lives in a child
# span (NOT an input attribute), so these widgets need dedicated handling.
ANT_SELECT_SELECTOR = ".ant-select"
ANT_SELECT_PLACEHOLDER_CHILD = ".ant-select-selection-placeholder"
ANT_SELECT_SELECTED_CHILD = ".ant-select-selection-item"
# Hidden search input inside antd Select — skipped in the plain-input scan
# so the widget is not double-counted (its placeholder is on the wrapper).
ANT_SELECT_INPUT_CLASS_MARKER = "ant-select-selection-search-input"

# Ancestor selector deciding whether an element lives inside a modal /
# dialog / drawer (antd Modal/Drawer + generic role=dialog markup).
MODAL_ANCESTOR_SELECTOR = (
    "xpath=ancestor-or-self::*[contains(@class,'modal') or "
    "contains(@class,'dialog') or contains(@class,'drawer') or "
    "@role='dialog']"
)

# Safety cap per selector — pathological pages (virtual lists, huge hidden
# option trees) must not blow up the scan.
MAX_ELEMENTS_PER_SELECTOR = 200

_WHITESPACE_RE = re.compile(r"\s+")


# ── Label helpers ───────────────────────────────────────────────────────────

def _clean_label(raw: Optional[str]) -> str:
    """Normalize a label: collapse whitespace runs (incl. newlines) to single
    spaces and trim — innerText of styled buttons is often multi-line."""
    if not raw:
        return ""
    return _WHITESPACE_RE.sub(" ", str(raw)).strip()


def is_garbage_label(label: str) -> bool:
    """Garbage-label filter for full-page scan results.

    Rules:
      - empty / whitespace-only labels
      - labels containing non-English letters (shared helper
        ``has_non_english_letters`` from ``_00_common.label_lint``, when
        importable) — e.g. CJK text
      - pure-symbol labels shorter than 2 chars (e.g. '✕', '—', '＋')

    Emoji-prefixed labels with real text (e.g. '📊 Intelligence Hub') are
    real live UI labels and are KEPT.
    """
    cleaned = _clean_label(label)
    if not cleaned:
        return True
    if has_non_english_letters is not None and has_non_english_letters(cleaned):
        return True
    if len(cleaned) < 2 and not any(ch.isalnum() for ch in cleaned):
        return True
    return False


async def _safe(fn, *args, default=None, **kwargs):
    """Call ``fn(*args, **kwargs)`` swallowing any error.

    A failing single element (detached node, stale locator, timing race)
    must never abort the page scan — unknown states fall back to
    ``default``.
    """
    try:
        return await fn(*args, **kwargs)
    except Exception:
        return default


# ── Element collection (pure over a Playwright-Page-like object) ────────────

async def _iter_elements(page, selector: str):
    """Yield per-element locators for a CSS selector (best-effort, capped)."""
    try:
        locator = page.locator(selector)
        count = int(await locator.count())
    except Exception:
        return
    for index in range(min(count, MAX_ELEMENTS_PER_SELECTOR)):
        try:
            yield locator.nth(index)
        except Exception:
            continue


async def _button_label(item) -> str:
    """Button label: trimmed innerText, falling back to aria-label when the
    text is empty."""
    label = _clean_label(await _safe(item.inner_text, default="") or "")
    if label:
        return label
    return _clean_label(await _safe(item.get_attribute, "aria-label", default="") or "")


async def _child_text(item, child_selector: str) -> str:
    """Best-effort inner text of a child element matched by ``child_selector``
    (used for antd Select placeholder / selected-value spans)."""
    try:
        child = item.locator(child_selector).first
        if await child.count() > 0:
            return _clean_label(await _safe(child.inner_text, default="") or "")
    except Exception:
        pass
    return ""


async def _input_label(page, item) -> str:
    """Input label resolution: placeholder → aria-label → associated label.

    The associated label is only the trivial ``<label for=id>`` lookup —
    wrapping-label and aria-labelledby walks are deliberately out of scope
    for a scanner pass.
    """
    label = _clean_label(await _safe(item.get_attribute, "placeholder", default="") or "")
    if label:
        return label
    label = _clean_label(await _safe(item.get_attribute, "aria-label", default="") or "")
    if label:
        return label
    elem_id = await _safe(item.get_attribute, "id", default="") or ""
    if elem_id:
        try:
            label_loc = page.locator(f'label[for="{elem_id}"]').first
            if await label_loc.count() > 0:
                return _clean_label(await _safe(label_loc.inner_text, default="") or "")
        except Exception:
            pass
    return ""


async def _ant_select_label(item) -> str:
    """antd Select/Search label: placeholder span → selected-value span →
    aria-label (antd renders the placeholder as a span, not an attribute)."""
    label = await _child_text(item, ANT_SELECT_PLACEHOLDER_CHILD)
    if label:
        return label
    label = await _child_text(item, ANT_SELECT_SELECTED_CHILD)
    if label:
        return label
    return _clean_label(await _safe(item.get_attribute, "aria-label", default="") or "")


async def _element_in_modal(item) -> bool:
    """Whether the element lives inside a modal/dialog/drawer container."""
    try:
        return await item.locator(MODAL_ANCESTOR_SELECTOR).count() > 0
    except Exception:
        return False


async def collect_raw_elements(page) -> List[Dict[str, Any]]:
    """Collect every interactive element on the current page state.

    Both VISIBLE and INVISIBLE instances are recorded (``visible`` flag per
    instance) so the aggregated census can express visibility flips in the
    drift diff; the aggregation rule "visible = any instance visible" comes
    from the spec. Accepts any Playwright-Page-like object (``locator``
    returning locators with ``count``/``nth``/``is_visible``/``is_enabled``/
    ``inner_text``/``get_attribute``) so the collection is unit-testable
    without a browser.

    Returns raw per-element records — no dedupe, no garbage filtering (that
    happens in :func:`summarize_elements`):
    ``{"element_type": "button"|"link"|"input"|"select",
        "label": str, "visible": bool, "enabled": bool, "in_modal": bool}``.
    """
    records: List[Dict[str, Any]] = []

    async def _record(element_type: str, label: str, item) -> None:
        records.append({
            "element_type": element_type,
            "label": label,
            "visible": bool(await _safe(item.is_visible, default=False)),
            "enabled": bool(await _safe(item.is_enabled, default=True)),
            "in_modal": await _element_in_modal(item),
        })

    # Buttons — all <button> elements.
    async for item in _iter_elements(page, "button"):
        await _record("button", await _button_label(item), item)

    # Links — <a> elements (label from innerText only; no aria fallback —
    # icon-only links are not actionable by label).
    async for item in _iter_elements(page, "a"):
        await _record(
            "link",
            _clean_label(await _safe(item.inner_text, default="") or ""),
            item,
        )

    # Inputs / textareas — element_type is normalized to the spec's closed
    # set {button, input, link, select}: textarea → input. The hidden search
    # input inside antd Select widgets is skipped (the widget is captured
    # via its .ant-select root below).
    for tag in ("input", "textarea"):
        async for item in _iter_elements(page, tag):
            css_class = await _safe(item.get_attribute, "class", default="") or ""
            if ANT_SELECT_INPUT_CLASS_MARKER in css_class:
                continue
            await _record("input", await _input_label(page, item), item)

    # Native <select> elements.
    async for item in _iter_elements(page, "select"):
        await _record(
            "select",
            _clean_label(await _safe(item.get_attribute, "aria-label", default="") or ""),
            item,
        )

    # antd Select / Search widgets — the placeholder lives in a child span.
    async for item in _iter_elements(page, ANT_SELECT_SELECTOR):
        await _record("select", await _ant_select_label(item), item)

    return records


def summarize_elements(raw_records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collapse raw records into one entry per distinct (element_type, label).

    Aggregation rules (spec: dedup identical (page, label, type) rows):
      - ``count``   = number of occurrences
      - ``visible`` = ANY instance visible
      - ``enabled`` = the majority enabled state (a tie counts as disabled)
      - ``in_modal``= ANY instance inside a modal/dialog
    Labels failing the garbage filter are dropped. Output preserves
    first-seen order.
    """
    stats: Dict[Tuple[str, str], Dict[str, int]] = {}
    for record in raw_records:
        element_type = str(record.get("element_type") or "")
        label = _clean_label(str(record.get("label") or ""))
        if not element_type or is_garbage_label(label):
            continue
        entry = stats.setdefault(
            (element_type, label),
            {"count": 0, "visible_count": 0, "enabled_count": 0,
             "modal_count": 0},
        )
        entry["count"] += 1
        if record.get("visible"):
            entry["visible_count"] += 1
        if record.get("enabled"):
            entry["enabled_count"] += 1
        if record.get("in_modal"):
            entry["modal_count"] += 1
    return [
        {
            "element_type": element_type,
            "label": label,
            "count": entry["count"],
            "visible": entry["visible_count"] > 0,
            "enabled": entry["enabled_count"] * 2 > entry["count"],
            "in_modal": entry["modal_count"] > 0,
        }
        for (element_type, label), entry in stats.items()
    ]


async def scan_page(page) -> List[Dict[str, Any]]:
    """Pure scanning function: current page state → deduped element list.

    Takes any Playwright-Page-like object (see :func:`collect_raw_elements`)
    — unit-testable without a real browser.
    """
    return summarize_elements(await collect_raw_elements(page))


# ── Navigation (nav-menu click first, direct URL fallback) ──────────────────

def _css_text_escape(text: str) -> str:
    """Escape a label for embedding in a CSS ``:has-text("...")`` selector."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


async def click_nav_menu(
    page, menu_label: str,
    timeout_ms: int = NAV_CLICK_TIMEOUT_MS,
    deadline: Optional[float] = None,
) -> bool:
    """Click the nav menu button whose visible text matches ``menu_label``.

    Mirrors how the existing runtime probes navigate (census_probe's
    ``_navigate_via_menu`` menu-click strategy, widened for Tailwind apps
    whose sidebar buttons are plain ``<button>`` elements outside
    nav/aside/AntD containers). Container-scoped selectors are tried first
    so page-content buttons carrying the same text cannot shadow the real
    nav entry.

    ``deadline`` (unix seconds, optional) caps the whole click phase: once
    passed, no further candidate selectors are tried. Each individual click
    timeout is additionally capped by the remaining time.

    Returns True when a click was performed.
    """
    escaped = _css_text_escape(menu_label)
    for base in NAV_CLICK_SELECTORS:
        if deadline is not None and time.time() >= deadline:
            logger.debug(
                "[FullScan] nav click — budget exhausted before %s", base,
            )
            return False
        click_timeout = timeout_ms
        if deadline is not None:
            click_timeout = min(
                timeout_ms, max(1000, int((deadline - time.time()) * 1000)),
            )
        try:
            locator = page.locator(f'{base}:visible:has-text("{escaped}")').first
            if await locator.count() > 0:
                await locator.click(timeout=click_timeout)
                logger.debug("[FullScan] nav click — %r via %s", menu_label, base)
                return True
        except Exception:
            continue
    return False


async def goto_page_url(
    page, target_url: str,
    timeout_ms: int = NAV_TIMEOUT_MS,
    deadline: Optional[float] = None,
) -> bool:
    """Direct-URL navigation fallback (census nav strategy 3)."""
    if deadline is not None:
        remaining_ms = int((deadline - time.time()) * 1000)
        if remaining_ms <= 0:
            logger.warning(
                "[FullScan] nav — page budget exhausted before goto(%s)",
                target_url,
            )
            return False
        timeout_ms = min(timeout_ms, remaining_ms)
    try:
        await page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
        return True
    except Exception as exc:
        logger.warning("[FullScan] nav — page.goto(%s) failed: %s", target_url, exc)
        return False


async def _settle(page) -> None:
    """Short fixed settle wait after navigation.

    SPA view switches may not trigger a load event, so networkidle alone can
    resolve before the new view renders — mirrors the manual probes'
    post-navigation sleep.
    """
    try:
        await page.wait_for_timeout(SETTLE_AFTER_NAV_MS)
    except Exception:
        pass


async def _wait_ready_capped(page, deadline: Optional[float]) -> None:
    """Content-ready wait capped by the remaining page budget."""
    timeout = WAIT_READY_TIMEOUT_SEC
    if deadline is not None:
        timeout = min(
            timeout, max(1, int(deadline - time.time())),
        )
    try:
        await _wait_for_content_ready(page, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 — wait is best-effort
        logger.debug("[FullScan] content-ready wait failed (non-blocking): %s", exc)


async def navigate_to_page(
    page,
    page_name: str,
    menu_label: str,
    base_url: str,
    route_urls: Dict[str, str],
    deadline: Optional[float] = None,
) -> Tuple[bool, str]:
    """Navigate to one page: nav-menu button click first, direct URL fallback.

    ``deadline`` (unix seconds) bounds every phase by the per-page time
    budget. Returns ``(success, url_after_navigation)``.
    """
    if menu_label and await click_nav_menu(page, menu_label, deadline=deadline):
        await _settle(page)
        await _wait_ready_capped(page, deadline)
        return True, page.url or ""

    path = route_urls.get(page_name, "")
    if path:
        target_url = f"{base_url}{path}"
        if await goto_page_url(page, target_url, deadline=deadline):
            await _settle(page)
            await _wait_ready_capped(page, deadline)
            return True, page.url or ""

    logger.warning(
        "[FullScan] nav — no clickable menu button and no route URL for %s (label=%r)",
        page_name, menu_label,
    )
    return False, page.url or ""


# ── Target resolution (nav_menu_config + live_ui_overrides) ─────────────────

def resolve_scan_targets(
    project: str, route_to_menu: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Resolve the ``{page_name: nav menu label}`` scan targets for a project.

    ``route_to_menu`` defaults to ``nav_menu_config.load_route_to_menu(project)``
    (route_to_menu.json — which already merges live nav overrides when the
    JSON artifact exists). ``apply_nav_overrides`` then re-applies live truth
    (idempotent) so live nav labels win even when the artifact is missing or
    stale, and dead pages (``page_remove``) are dropped either way.
    """
    if route_to_menu is None:
        try:
            route_to_menu = nav_menu_config.load_route_to_menu(project)
        except Exception as exc:
            logger.warning(
                "[FullScan] load_route_to_menu failed for %s (%s) — starting empty",
                project, exc,
            )
            route_to_menu = {}
    targets: Dict[str, str] = dict(route_to_menu or {})
    try:
        apply_nav_overrides(targets, project)
    except Exception as exc:
        logger.warning(
            "[FullScan] apply_nav_overrides failed (non-blocking): %s", exc,
        )
    return targets


def resolve_route_urls(
    project: str, route_to_url: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Resolve ``{page_name: URL path}`` for the direct-URL navigation fallback.

    ``route_to_url`` defaults to the module-level ``nav_menu_config.ROUTE_TO_URL``
    (project-scoped once ``configure_for_project`` has run —
    :func:`run_full_scan` calls it first). ``apply_route_url_overrides`` then
    merges live canonical URLs (deployed-app view redirects) and drops dead
    pages.
    """
    if route_to_url is None:
        route_to_url = dict(nav_menu_config.ROUTE_TO_URL)
    urls: Dict[str, str] = dict(route_to_url or {})
    try:
        apply_route_url_overrides(urls, project)
    except Exception as exc:
        logger.warning(
            "[FullScan] apply_route_url_overrides failed (non-blocking): %s", exc,
        )
    return urls


# ── Per-page scan loop (robust: one page failing never aborts the run) ──────

async def scan_all_pages(
    page,
    targets: Dict[str, str],
    base_url: str,
    route_urls: Dict[str, str],
    page_filter: Optional[Set[str]] = None,
    page_time_budget_sec: float = PAGE_TIME_BUDGET_SEC,
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, str]]]:
    """Scan every target page on an already-authenticated page object.

    Per-page failures (nav timeout, scan error, budget exhaustion) are
    logged and the scan CONTINUES to the next page — the run never aborts
    mid-way. Each page is bounded by ``page_time_budget_sec`` (default:
    :data:`PAGE_TIME_BUDGET_SEC`, 2 minutes — user requirement).

    Returns:
        ``(pages_result, failures)`` where
        ``pages_result`` is ``{page_name: {"url": str, "probe_time": str,
        "elements": [...]}}`` (failed pages are omitted) and ``failures``
        is a list of ``{"page": str, "error": str}`` records.
    """
    pages_result: Dict[str, Dict[str, Any]] = {}
    failures: List[Dict[str, str]] = []
    for page_name, menu_label in targets.items():
        if page_filter is not None and page_name not in page_filter:
            logger.info("[FullScan] page filter — skipping %s", page_name)
            continue
        deadline = time.time() + page_time_budget_sec
        try:
            if time.time() >= deadline:
                raise TimeoutError(
                    f"per-page time budget ({page_time_budget_sec:.0f}s) "
                    "exhausted before navigation"
                )
            nav_ok, url_after = await navigate_to_page(
                page, page_name, menu_label, base_url, route_urls,
                deadline=deadline,
            )
            if not nav_ok:
                raise RuntimeError(
                    f"navigation failed (menu label {menu_label!r}, "
                    f"route URL {route_urls.get(page_name, '')!r})"
                )
            if time.time() > deadline:
                raise TimeoutError(
                    f"per-page time budget ({page_time_budget_sec:.0f}s) "
                    "exhausted before scan"
                )
            elements = await scan_page(page)
            pages_result[page_name] = {
                "url": url_after,
                "probe_time": _now_iso(),
                "elements": elements,
            }
            logger.info(
                "[FullScan] %s — %d distinct element(s) at %s (%.1fs)",
                page_name, len(elements), url_after,
                page_time_budget_sec - (deadline - time.time()),
            )
        except Exception as exc:
            failures.append({"page": page_name, "error": str(exc)[:200]})
            logger.warning(
                "[FullScan] %s — scan failed, continuing with next page: %s",
                page_name, exc,
            )
    return pages_result, failures


# ── BaselineVersion resolution (fail-fast) ──────────────────────────────────

def _fe_package_json_path() -> Path:
    """Resolve the FE package.json path (env override → default)."""
    return Path(os.environ.get(FE_PACKAGE_JSON_ENV) or FE_PACKAGE_JSON_PATH)


def read_baseline_version(package_json_path=None) -> str:
    """Read the FE repo's package.json ``version`` → BaselineVersion.

    Returns "" on ANY failure (missing file, unreadable JSON, empty/absent
    version) — callers MUST fail fast on an empty result: silently reusing
    the previous run's version would stamp census rows with a WRONG baseline
    and pollute every subsequent version-pair diff (spec: no stale-version
    fallback, no silent guessing).
    """
    path = Path(package_json_path) if package_json_path else _fe_package_json_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        version = str(data.get("version") or "").strip()
    except (OSError, ValueError) as exc:
        logger.error(
            "[FullScan] cannot read BaselineVersion from %s: %s", path, exc,
        )
        return ""
    if not version:
        logger.error(
            "[FullScan] %s has an empty 'version' field — falling through to "
            "the draft master row (a stable VersionCode is still allocated)",
            path,
        )
    return version


# ── Version master resolution (stable VersionCode stamp) ────────────────────

def resolve_version_code(
    project: str,
    raw_version: str,
    api_base: Optional[str] = None,
    client=None,
) -> str:
    """Resolve the stable BaselineVersion stamp via the version master table.

    Spec: versioned-baseline-drift-triage (master-data revision). Calls
    POST /TestCase/ResolveDriftVersionMaster with the raw version text (the
    FE package.json ``version`` — MAY be empty, in which case the project's
    draft master row is reused/created) and returns the master row's stable
    VersionCode ("V1"/"V2"/...). Census rows store THAT proxy key so the
    formal version name (DisplayName) can be renamed later by editing the
    single master row — no census row is ever rewritten.

    Fail-fast: ANY resolution failure (backend unreachable, Tag != 1, empty
    VersionCode, unresolvable project_id) raises RuntimeError — the caller
    must not scan, must not write the census artifact and must not import
    anything (an unstamped/unverifiable snapshot would pollute every
    version-pair diff; silently reusing the previous run's version is
    equally forbidden).
    """
    if client is None:
        from semantic_harness._12_runtime_probe.drift_api_client import (
            DriftApiClient,
        )
        client = DriftApiClient(api_base=api_base)

    # The master API is project-scoped — resolve the DB project id with the
    # same chain the drift detector uses (ProjectConfig → HARNESS_PROJECT_ID).
    # Lazy import: drift_detector imports this module lazily too, so a
    # module-level import would risk an import-order cycle.
    from semantic_harness._12_runtime_probe.drift_detector import (
        _resolve_project_id,
    )
    project_id = _resolve_project_id(project)
    if project_id <= 0:
        raise RuntimeError(
            "cannot resolve project_id for "
            f"'{project}' — the version master stamp needs it (set "
            "project_id in the project config or the HARNESS_PROJECT_ID "
            "env var). Refusing to scan without a stable VersionCode stamp."
        )
    try:
        master = client.resolve_drift_version_master(
            project_id, raw_version=str(raw_version or ""),
        )
    except Exception as exc:  # noqa: BLE001 — fail-fast on ANY master failure
        raise RuntimeError(
            "ResolveDriftVersionMaster failed — cannot determine the stable "
            f"BaselineVersion stamp for project '{project}' ({exc}). "
            "Refusing to scan: an unverified version stamp would pollute "
            "the version-pair drift diff. Check the backend service."
        ) from exc
    version_code = str((master or {}).get("VersionCode") or "").strip()
    if not version_code:
        raise RuntimeError(
            "ResolveDriftVersionMaster returned no VersionCode for project "
            f"'{project}' — refusing to scan without a stable stamp."
        )
    logger.info(
        "[FullScan] version master resolved — project_id=%d raw=%r "
        "code=%s display=%r source=%s",
        project_id, raw_version, version_code,
        (master or {}).get("DisplayName") or "",
        (master or {}).get("Source") or "",
    )
    return version_code


# ── Artifact + run driver ───────────────────────────────────────────────────

def _now_iso() -> str:
    """ISO-8601 local timestamp (same format as census probe_time)."""
    return datetime.now(timezone.utc).astimezone().isoformat()


def write_census(result: Dict[str, Any], output_path: Path) -> Path:
    """Write the full_dom_census artifact (UTF-8, indent=2)."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    logger.info("[FullScan] census written to %s", output_path)
    return output_path


async def run_full_scan(
    project: str,
    pages_filter: Optional[List[str]] = None,
    output_path: Optional[Path] = None,
    baseline_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the full-page scan for a project's live web app.

    Args:
        project: Project name (e.g. "dealforce").
        pages_filter: Optional list of page names to scan (default: every
            nav-menu page).
        output_path: Optional artifact path override (default:
            ``notes/<project>/harness/full_dom_census.json``).
        baseline_version: DEBUG-ONLY BaselineVersion override (CLI
            ``--baseline-version``). Production runs must leave this unset —
            the stamp is the stable VersionCode resolved automatically from
            the FE package.json version via the version master table.

    Returns:
        The census structure (identical to the written artifact), stamped
        with ``baseline_version`` (the master table's stable VersionCode on
        production runs). The artifact is written only when the
        scan actually ran (login succeeded) — a failed login writes
        nothing, so an empty file can never be mistaken for "the app has
        no UI".

    Raises:
        RuntimeError: when the version master cannot be resolved
            (ResolveDriftVersionMaster unreachable/failed, no VersionCode
            returned, or project_id unresolvable), or Playwright is not
            installed. Fail-fast by design — an unverifiable stamp would
            silently pollute every version-pair drift diff, so no artifact
            is produced and no DB import can happen.
    """
    if not PLAYWRIGHT_AVAILABLE:
        raise RuntimeError(
            "Playwright not installed — run: "
            "pip install playwright && playwright install chromium"
        )

    # BaselineVersion resolution (master-data revision).
    # DEBUG-ONLY explicit override: stamp the census directly — no master
    # write (a debug run must not pollute the master table with a fake
    # version row). Production path: read the FE package.json version (MAY
    # be empty → the project's draft master row) and resolve it against the
    # version master table → the STABLE VersionCode census rows store.
    # FAIL FAST: an unreachable master API or an unresolvable project id
    # aborts the run BEFORE any scanning / artifact write — never fall back
    # to the previous run's version (a wrong/stale stamp pollutes every
    # version-pair diff).
    if (baseline_version or "").strip():
        resolved_version = baseline_version.strip()
        logger.info(
            "[FullScan] baseline_version=%s (source: %s)", resolved_version,
            "CLI override (DEBUG ONLY — stamps directly, master table "
            "untouched)",
        )
    else:
        raw_version = read_baseline_version()
        resolved_version = resolve_version_code(project, raw_version)
        logger.info(
            "[FullScan] baseline_version=%s (stable VersionCode via the "
            "version master table; raw package.json version=%r)",
            resolved_version, raw_version,
        )

    config = ProjectConfig.load(project)
    harness_dir = config.output_dir  # notes/<project>/harness
    base_url = _resolve_base_url(config)

    # Scope the nav-menu config to this project (rebuilds ROUTE_TO_URL from
    # the project's route inventory + live overrides — the same call the
    # pipeline makes before case generation).
    try:
        nav_menu_config.configure_for_project(project)
    except Exception as exc:
        logger.warning(
            "[FullScan] configure_for_project failed (non-blocking): %s", exc,
        )

    targets = resolve_scan_targets(project)
    route_urls = resolve_route_urls(project)
    page_filter = set(pages_filter) if pages_filter else None
    if page_filter:
        unknown = page_filter - set(targets)
        if unknown:
            logger.warning(
                "[FullScan] --pages includes unknown page(s): %s (known: %s)",
                sorted(unknown), sorted(targets),
            )
    if not targets:
        logger.error(
            "[FullScan] no nav-menu pages to scan for project %s "
            "(run source_probe to generate route_to_menu.json, or add "
            "live_ui_overrides nav_menu entries)", project,
        )
        return {
            "project": project, "probe_time": _now_iso(),
            "login_succeeded": False,
            "baseline_version": resolved_version, "pages": {},
        }

    result: Dict[str, Any] = {
        "project": project,
        "probe_time": _now_iso(),
        "login_succeeded": False,
        # BaselineVersion stamp — flows into every DB snapshot row via
        # drift_detector.build_snapshot_items and into the version-pair diff.
        "baseline_version": resolved_version,
        "pages": {},
    }
    logger.info(
        "[FullScan] starting — project=%s base_url=%s pages=%d",
        project, base_url, len(targets),
    )

    start = time.time()
    storage_state_path = harness_dir / "storage_state.json"
    static_probe_results: Dict[str, Any] = {}
    static_probe_path = harness_dir / "static_probe_results.json"
    if static_probe_path.exists():
        try:
            static_probe_results = json.loads(
                static_probe_path.read_text(encoding="utf-8")
            )
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "[FullScan] static_probe_results.json unreadable: %s", exc,
            )

    pages_result: Dict[str, Dict[str, Any]] = {}
    failures: List[Dict[str, str]] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            ctx_kwargs: Dict[str, Any] = {}
            if storage_state_path.exists():
                ctx_kwargs["storage_state"] = str(storage_state_path)
                logger.info(
                    "[FullScan] reusing saved storage state: %s", storage_state_path,
                )
            context = await browser.new_context(**ctx_kwargs)
            page = await context.new_page()

            # Login: the saved storage state when still valid, else the
            # shared census login helper (HARNESS_LOGIN_USER/
            # HARNESS_LOGIN_PASSWORD form flow / SSO round-trip — same
            # pattern as census_probe).
            login_ok = await _login(page, base_url, static_probe_results)
            if login_ok:
                result["login_succeeded"] = True
                try:
                    await context.storage_state(path=str(storage_state_path))
                    logger.info(
                        "[FullScan] storage state saved to %s", storage_state_path,
                    )
                except Exception as exc:
                    logger.warning(
                        "[FullScan] storage state save failed: %s", exc,
                    )
            if not login_ok:
                logger.error(
                    "[FullScan] login failed — nothing scanned. Fix by (a) "
                    "re-running save_sso_session --project %s (SSO apps), or "
                    "(b) setting HARNESS_LOGIN_USER/HARNESS_LOGIN_PASSWORD.",
                    project,
                )
                return result

            pages_result, failures = await scan_all_pages(
                page, targets, base_url, route_urls, page_filter=page_filter,
            )
            result["pages"] = pages_result
        finally:
            try:
                await browser.close()
            except Exception:
                pass

    duration = time.time() - start
    out_path = Path(output_path) if output_path else harness_dir / OUTPUT_FILENAME
    write_census(result, out_path)

    total_elements = sum(
        len(p.get("elements", [])) for p in result["pages"].values()
    )
    logger.info(
        "[FullScan] DONE — project=%s pages_scanned=%d/%d elements=%d "
        "failures=%d duration=%.1fs artifact=%s",
        project, len(result["pages"]), len(targets), total_elements,
        len(failures), duration, out_path,
    )
    for failure in failures:
        logger.warning(
            "[FullScan] FAILED page=%s error=%s",
            failure["page"], failure["error"],
        )
    return result


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> int:
    """CLI entry point (see module docstring for usage)."""
    parser = argparse.ArgumentParser(
        description="Full-page DOM scanner (UI drift auto-detection) — captures "
                    "ALL interactive elements on every nav-menu page of a "
                    "project's live web app into full_dom_census.json.",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. dealforce)",
    )
    parser.add_argument(
        "--pages", default="",
        help="Comma-separated page names to scan (default: all nav-menu pages)",
    )
    parser.add_argument(
        "--out", "--output", dest="out", default="",
        help="Output JSON path override "
             "(default: notes/<project>/harness/full_dom_census.json)",
    )
    parser.add_argument(
        "--baseline-version", default="",
        help="DEBUG ONLY — stamp the census with this version directly, "
             "bypassing the version master table (production runs must NOT "
             "pass this: the stamp is normally the stable VersionCode "
             "resolved via POST /TestCase/ResolveDriftVersionMaster, so the "
             "formal version name can be renamed later by editing the one "
             "master row). A wrong/stale debug stamp pollutes the "
             "version-pair drift diff.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    pages_filter = [p.strip() for p in args.pages.split(",") if p.strip()] or None
    output_path = Path(args.out) if args.out else None

    try:
        result = asyncio.run(run_full_scan(
            args.project, pages_filter=pages_filter, output_path=output_path,
            baseline_version=args.baseline_version or None,
        ))
    except Exception as exc:
        logger.error("[FullScan] run failed: %s", exc)
        return 2

    if not result.get("pages"):
        logger.error("[FullScan] no pages scanned — see warnings above")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
