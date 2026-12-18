"""Runtime Census Probe — Stage 1.7.

Test-point enumerator (spec harness-ontology-driven-breakthrough §2.2 B2):
For each page, classifies every interactive component (button, link, input,
select, table column, modal trigger, tab, filter) into a test_point with
metadata {page, label, selector, type, action_verb, container_type}.

Outputs:
  - ``test_points.json`` (PRIMARY — one entry per interactive component,
    NOT per DOM node). Consumed by case_generator_v2 (Task 6).
  - ``runtime_dom_inventory.json`` (backward-compat — per-element runtime
    state for element_registry_builder / case_generator_v2 / dna_handshake
    until they migrate to test_points.json).

Per spec ``pipeline-execution-bugs-from-log-analysis`` §8:
  - Static source code analysis (fe_probe) determines what elements EXIST in
    source. Runtime Census Probe determines what elements are VISIBLE at
    runtime (React conditional rendering, modal open state, async data
    loading, SPA navigation).
  - Census is NOT case execution: no MCP action_codegen, no OrchestratorEngine.
    Only navigation + DOM probing (page.locator + isVisible).

Fallback (spec §8 Scenario "Fallback when runtime probe unavailable"):
  - Playwright not installed → skip + WARNING
  - Backend/frontend not running → skip + WARNING
  - Login credentials missing → skip + operator TODO prompt
  - All failures are non-fatal — partial inventory is still useful

Timeouts:
  - Total probe: 5 minutes max
  - Per-page: 10 seconds
  - Per-element: 2 seconds
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
from urllib.parse import urlparse
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Playwright availability ─────────────────────────────────────────────────
# Wrap import in try/except so environments without Playwright can still
# import this module (the probe will skip with a WARNING per spec §8
# "Fallback when runtime probe unavailable").
PLAYWRIGHT_AVAILABLE = False
try:
    from playwright.async_api import async_playwright
    from playwright.async_api import Error as PlaywrightError
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PlaywrightError = Exception  # type: ignore[assignment,misc]


# ── Auth seam (spec migrate-census-probe-async Task 4) ──────────────────────
# Config-driven census auth dispatch (resolve_provider). census_auth imports
# census_probe only LAZILY (inside ensure_authenticated), so this module-level
# import is cycle-free and survives the fake-playwright module reload in tests.
from semantic_harness._12_runtime_probe.census_auth import (
    LegacyAuthProvider,
    census_skip_reason,
    resolve_provider,
)


# ── Constants ───────────────────────────────────────────────────────────────

# Frontend base URL (per spec §8 + project config).
DEFAULT_BASE_URL = "http://localhost:5173"

# Timeouts (per spec §8 — "Important Notes").
TOTAL_PROBE_TIMEOUT_SEC = 5 * 60      # 5 minutes max for full probe
PER_PAGE_TIMEOUT_SEC = 10             # 10s per page
PER_ELEMENT_TIMEOUT_MS = 2000         # 2s per element (passed to Playwright)

# Login flow max wait (spec §8.1 — "等待 URL 跳转到 /home... max 5s").
# Increased from 5s to 15s: react-query mutation + remote API (159.27.51.86)
# can take >5s on first call (cold start). Local backend (5001) is faster
# but frontend VITE_API_BASE_URL points to remote by default.
LOGIN_REDIRECT_WAIT_SEC = 15

# Login page.goto timeout (2026-09-17): the login entry is a one-time remote
# navigation (trust proxy + IdP + SPA boot) — live recheck measured 21-45s to
# domcontentloaded during a slow period. The per-page 10s budget times out
# before the login page renders, so the whole census aborts with
# "login failed" and OVERWRITES the previous inventory with an empty skip.
# 30s keeps the same retry design but survives slow remote frontends.
LOGIN_GOTO_TIMEOUT_SEC = 30

# Modal open wait (spec §8.5 — "Click trigger → wait for modal (max 3s)").
MODAL_OPEN_WAIT_SEC = 3

# Global-element dedup thresholds (B1 fix, 2026-09-02). The app sidebar /
# header is rendered on every page, so its 16-18 nav buttons (emoji labels)
# are copied into every page's test_points. They are global navigation, not
# page functionality — a (label, type) pair present on >= 80% of pages is
# treated as global chrome and removed from the per-page test_points.
GLOBAL_ELEMENT_PAGE_RATIO = 0.8
GLOBAL_ELEMENT_MIN_PAGES = 3

# Dedup candidates are NAV-CHROME types only (B1 evidence: sidebar nav
# buttons, footer links, tab bars). Data-view types (table_column, input,
# filter, select) legitimately repeat across pages that share a list
# layout — flow_tms 2026-09-22: 4 project pages share identical table
# columns and date filters; treating them as chrome left those pages with
# 0 test_points and the census reliability audit flagged them UNRELIABLE.
NAV_CHROME_TEST_POINT_TYPES = {"button", "link", "tab"}

# Skeleton/spinner selectors (spec §8.2 — AntD + MUI + generic).
SKELETON_SELECTORS = ".ant-skeleton, .MuiSkeleton-root, [class*=skeleton]"
SPINNER_SELECTORS = ".ant-spin-spinning, [class*=loading][class*=spinner]"

# Menu selectors (spec §8.2 — AntD + MUI + Bootstrap).
# NOTE: .ant-menu-submenu-title is required to CLICK a parent group open —
# flow_tms evidence (2026-09-23 live DOM probe): group triggers are
# li.ant-menu-submenu (role=none), their title carries the group text; leaf
# items are li.ant-menu-item but render INVISIBLE until the inline submenu
# is expanded, so .first on a hidden leaf makes click() time out.
MENU_ITEM_SELECTORS = (
    ".ant-menu-item, .ant-menu-submenu-title, .MuiMenuItem-root, .nav-item"
)
DROPDOWN_SUBMENU_SELECTORS = ".ant-menu-submenu"

# Sidebar menu discovery (root-cause fix, census page-coverage lock-in):
# AntD inline menus render ALL items in DOM even when visually collapsed,
# so a single DOM sweep catches submenu pages without hover-expansion.
# a[href] fallbacks cover custom sidebars outside the known menu classes.
NAV_SIDEBAR_DISCOVERY_SELECTORS = (
    ".ant-menu-item, .ant-menu-submenu-title, .MuiMenuItem-root, .nav-item, "
    "aside a[href], nav a[href], [class*='sider'] a[href], "
    "[class*='sidebar'] a[href]"
)

# Username field selectors in priority order (spec §8.1).
USERNAME_SELECTORS = [
    "input[name=userName]",
    "input[name=username]",
    "input[name=email]",
    "input[type=email]",
    "input[placeholder*=Account]",
    "input[placeholder*=account]",
]

# Password field selector (spec §8.1).
PASSWORD_SELECTOR = "input[type=password]"

# Submit button selectors in priority order (spec §8.1).
SUBMIT_SELECTORS = [
    "button[type=submit]",
    "button:has-text(\"Login\")",
    "button:has-text(\"Sign in\")",
    "button:has-text(\"登录\")",
    "input[type=submit]",
]

# SSO redirect button selectors (DealForce fix, 2026-09-01). Apps behind a
# trust proxy (e.g. DealForce via trustproxy.oneforma2.com) render a login
# page with NO username/password form — only a single "Sign in with … SSO"
# button that navigates to the IdP. When the IdP already remembers the
# session (operator logged in once), the redirect round-trip completes
# without any credential entry and lands back in the app authenticated.
SSO_BUTTON_SELECTORS = [
    "button:has-text(\"Sign in with\")",
    "a:has-text(\"Sign in with\")",
    "button:has-text(\"SSO\")",
    "a:has-text(\"SSO\")",
]

# Modal trigger button text patterns (spec §8.5 — "scan for Add/Edit/New buttons").
MODAL_TRIGGER_TEXTS = ["Add", "Edit", "New", "Create", "添加", "编辑", "新建"]


# ── Test-point classification constants (spec §2.2 B2) ──────────────────────
# Per spec harness-ontology-driven-breakthrough §2.2: census must classify each
# interactive component by type (button/link/input/select/table_column/
# modal_trigger/tab/filter) and infer action_verb (Create/Edit/Delete/Search/
# Filter/Export/Navigate).

# Maps element_registry element_type → test_point type.
# form_field is refined by FIELD_TYPE_TO_TEST_POINT_TYPE below.
ELEMENT_TYPE_TO_TEST_POINT_TYPE: Dict[str, str] = {
    "form_field": "input",       # default; refined by field_type
    "button": "button",
    "modal_trigger": "modal_trigger",
    "table_column": "table_column",
    "tab": "tab",
    "search_input": "filter",
    "dropdown": "select",
    "radio": "input",
    "checkbox": "input",
}

# Refines form_field elements by field_type → test_point type.
FIELD_TYPE_TO_TEST_POINT_TYPE: Dict[str, str] = {
    "select": "select",
    "switch": "select",
    "text": "input",
    "number": "input",
    "email": "input",
    "password": "input",
    "url": "input",
    "date": "input",
    "textarea": "input",
    "file": "input",
}

# Action verb inference: checked in priority order (first match wins).
# Each tuple: (list of label substrings, action_verb).
ACTION_VERB_PATTERNS: List[tuple] = [
    (["create", "add", "new", "新建", "添加"], "Create"),
    (["edit", "update", "modify", "编辑", "修改"], "Edit"),
    (["delete", "remove", "del", "删除", "移除"], "Delete"),
    (["search", "find", "query", "搜索", "查找"], "Search"),
    (["filter", "筛选"], "Filter"),
    (["export", "download", "导出", "下载"], "Export"),
]

# Default action_verb by test_point type (used when label has no pattern match).
DEFAULT_ACTION_VERB_BY_TYPE: Dict[str, str] = {
    "button": "Create",        # buttons without clear verb → assume Create
    "link": "Navigate",
    "input": "Create",         # form fields → Create/Edit context
    "select": "Filter",        # selects often filter data
    "table_column": "Filter",  # columns can be sorted/filtered
    "modal_trigger": "Create", # modal triggers usually create/edit
    "tab": "Navigate",
    "filter": "Filter",
}

# Labels that indicate an unexecutable test point (empty-state / read-only).
SKIP_LABEL_PATTERNS: List[str] = [
    "no data", "empty", "暂无数据", "no results", "nothing to show",
    "no records", "无数据",
]


# ── Output schema helpers ───────────────────────────────────────────────────

def _empty_inventory(project: str, login_succeeded: bool = False) -> Dict[str, Any]:
    """Build an empty runtime_dom_inventory dict (for skip / fallback paths)."""
    return {
        "project": project,
        "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
        "login_succeeded": login_succeeded,
        "pages": {},
        "skipped": True,
        "skip_reason": "",
    }


def _normalize_text(text: str) -> str:
    """Normalize text for label comparison (case + whitespace).

    Per spec §8.6 ``label_match``: compare element_registry label with
    runtime DOM innerText after case/whitespace normalization.
    """
    if not text:
        return ""
    # Collapse all whitespace (spaces, tabs, newlines) and lowercase.
    return " ".join(text.split()).lower()


# ── Test-point enumeration (spec §2.2 B2 — harness-ontology-driven-breakthrough) ──
# Per spec: census transforms from "DOM recorder" to "test-point enumerator".
# For each page, classify every interactive component by type + infer
# action_verb. Output test_points.json (one entry per component, NOT per DOM node).

def _classify_component_type(element: Dict[str, Any]) -> str:
    """Classify an element_registry entry into a test_point type.

    Per spec §2.2: button / link / input / select / table_column /
    modal_trigger / tab / filter.

    form_field elements are refined by field_type (select/switch → select,
    others → input).
    """
    element_type = element.get("element_type", "")
    if element_type == "form_field":
        field_type = element.get("field_type", "")
        return FIELD_TYPE_TO_TEST_POINT_TYPE.get(field_type, "input")
    return ELEMENT_TYPE_TO_TEST_POINT_TYPE.get(element_type, "input")


def _infer_action_verb(label: str, component_type: str) -> str:
    """Infer the action_verb for a test point from its label.

    Per spec §2.2: Create / Edit / Delete / Search / Filter / Export / Navigate.
    Checks ACTION_VERB_PATTERNS in priority order (first match wins). Falls
    back to DEFAULT_ACTION_VERB_BY_TYPE when no pattern matches.
    """
    label_lower = (label or "").lower()
    for patterns, verb in ACTION_VERB_PATTERNS:
        for pattern in patterns:
            if pattern in label_lower:
                return verb
    return DEFAULT_ACTION_VERB_BY_TYPE.get(component_type, "Navigate")


def _build_test_point_selector(label: str, component_type: str, element: Dict[str, Any]) -> str:
    """Build a CSS selector hint for a test point.

    This is NOT a precise locator — it's a hint for case_generator to know
    what kind of element to target. The actual locator is resolved at
    execution time by the MCP server's locator_engine.
    """
    if component_type == "button":
        return f'button:has-text("{label}")'
    if component_type == "link":
        return "a[href]"
    if component_type == "input":
        field_name = element.get("field_name", "")
        if field_name:
            return f'input[name="{field_name}"], textarea[name="{field_name}"]'
        return "input, textarea"
    if component_type == "select":
        field_name = element.get("field_name", "")
        if field_name:
            return f'select[name="{field_name}"]'
        return "select"
    if component_type == "table_column":
        return f'th:has-text("{label}")'
    if component_type == "modal_trigger":
        return f'button:has-text("{label}")'
    if component_type == "tab":
        return f'[role=tab]:has-text("{label}")'
    if component_type == "filter":
        return 'input[placeholder*="search" i], input[type=search]'
    return ""


def _infer_container_type(element: Dict[str, Any]) -> str:
    """Infer the container_type for a test point.

    Returns: "table" / "form" / "modal" / "tab" / "" (page-level).
    """
    container = (element.get("container") or "").lower()
    container_anchor = (element.get("container_anchor") or "").lower()
    for source in [container, container_anchor]:
        if "table" in source:
            return "table"
        if "form" in source:
            return "form"
        if "modal" in source or "dialog" in source:
            return "modal"
        if "tab" in source:
            return "tab"
    element_type = element.get("element_type", "")
    if element_type == "table_column":
        return "table"
    if element_type == "modal_trigger":
        return "modal"
    return ""


def _build_test_point(
    page: str,
    element: Dict[str, Any],
    runtime_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a test_point dict from an element_registry entry + runtime state.

    Per spec §2.2 B2: each entry has {page, label, selector, type,
    action_verb, container_type}. Runtime state (visible/enabled/in_modal)
    is attached for skip logic + downstream traceability.

    P-LabelLiveWriteback: when the probe captured a LIVE label that differs
    from the static registry label, the LIVE label is the truth — generated
    cases must assert what the app actually renders. The drifted test point
    carries ``label_source="live"`` + ``label_drift_from`` for traceability.
    """
    registry_label = element.get("label", "")
    live_label = str((runtime_state or {}).get("live_label") or "").strip()
    drifted = _label_match_result(registry_label, live_label) is False
    label = live_label if drifted else registry_label
    component_type = _classify_component_type(element)
    action_verb = _infer_action_verb(label, component_type)
    selector = _build_test_point_selector(label, component_type, element)
    container_type = _infer_container_type(element)
    test_point: Dict[str, Any] = {
        "page": page,
        "label": label,
        "selector": selector,
        "type": component_type,
        "action_verb": action_verb,
        "container_type": container_type,
    }
    if drifted:
        test_point["label_source"] = "live"
        test_point["label_drift_from"] = registry_label
    if runtime_state:
        test_point["runtime_visible"] = runtime_state.get("visible", False)
        test_point["runtime_enabled"] = runtime_state.get("enabled", False)
        test_point["runtime_in_modal"] = runtime_state.get("in_modal", False)
    return test_point


def _skip_unexecutable(test_point: Dict[str, Any]) -> bool:
    """Check if a test point should be skipped (best-effort, not fatal).

    Skip criteria (spec §2.2 — "Skip unexecutable test points gracefully"):
    - Empty-state components (label matches SKIP_LABEL_PATTERNS)
    - Permission-gated buttons (runtime_enabled=False for button/modal_trigger/link)
    """
    label_lower = (test_point.get("label") or "").lower()
    for pattern in SKIP_LABEL_PATTERNS:
        if pattern in label_lower:
            return True
    # Skip disabled interactive elements (permission-gated / not actionable).
    if test_point.get("type") in ("button", "modal_trigger", "link"):
        if test_point.get("runtime_enabled") is False:
            return True
    return False


def _enumerate_test_points_from_registry(
    page: str,
    elements_for_page: List[Dict[str, Any]],
    probed_states: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Transform element_registry entries + runtime states into test_points.

    This is the core "test-point enumerator" logic (spec §2.2 B2):
    - Classify each element by type (button/input/select/table_column/...)
    - Infer action_verb (Create/Edit/Delete/Search/Filter/Export/Navigate)
    - Build selector + container_type
    - Skip unexecutable test points (best-effort, not fatal)
    """
    states_by_id = {s["element_id"]: s for s in probed_states}
    test_points: List[Dict[str, Any]] = []
    skipped = 0
    for element in elements_for_page:
        element_id = element.get("element_id", "")
        runtime_state = states_by_id.get(element_id, {})
        test_point = _build_test_point(page, element, runtime_state)
        if _skip_unexecutable(test_point):
            skipped += 1
            continue
        test_points.append(test_point)
    if skipped:
        logger.debug(
            "[Census] test_points — %s: %d entries, %d skipped (unexecutable)",
            page, len(test_points), skipped,
        )
    return test_points


def _dedup_global_elements(
    test_points: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Remove global chrome elements from the per-page test_points (B1 fix).

    The app sidebar / header is part of the shared page layout, so the same
    (label, type) pairs — e.g. DealForce's 16-18 emoji nav buttons like
    '📊\\nIntelligence Hub' — are enumerated on EVERY page. They are global
    navigation, not page functionality, so they are removed entirely from the
    per-page test_points (sidebar navigation belongs to navigation-edge
    probing, not to page functional cases).

    Conservative judgment (avoid false removals):
      - Only NAV-CHROME types (button/link/tab) are candidates — data-view
        types (table_column, input, filter, select) repeat legitimately
        across pages sharing a list layout and are never removed.
      - Only applies when at least ``GLOBAL_ELEMENT_MIN_PAGES`` pages were
        probed (with 1-2 pages, "appears on all pages" is coincidence).
      - A (label, type) key is global only when it appears on >= 80% of the
        probed pages.
      - Every removal is logged as a WARNING — never silent.
      - Post-check: warns when a page is left with 0 test_points.

    Args:
        test_points: The full cross-page test_points list.

    Returns:
        Filtered test_points list (global chrome removed).
    """
    pages = {tp.get("page", "") for tp in test_points if tp.get("page")}
    total_pages = len(pages)
    if total_pages < GLOBAL_ELEMENT_MIN_PAGES:
        return test_points

    key_pages: Dict[Tuple[str, str], set] = {}
    for tp in test_points:
        label = (tp.get("label") or "").strip()
        if not label:
            continue
        tp_type = tp.get("type") or ""
        if tp_type not in NAV_CHROME_TEST_POINT_TYPES:
            continue  # data-view type: page functionality, never chrome
        key = (label, tp_type)
        key_pages.setdefault(key, set()).add(tp.get("page", ""))

    threshold = max(
        GLOBAL_ELEMENT_MIN_PAGES,
        math.ceil(total_pages * GLOBAL_ELEMENT_PAGE_RATIO),
    )
    global_keys = {
        key for key, pgs in key_pages.items() if len(pgs) >= threshold
    }
    if not global_keys:
        return test_points

    for key in sorted(global_keys):
        logger.warning(
            "[Census] global-element dedup: removing %r (%s) — present on "
            "%d/%d pages (global chrome, not page functionality)",
            key[0], key[1], len(key_pages[key]), total_pages,
        )
    result = [
        tp for tp in test_points
        if (
            not (tp.get("label") or "").strip()
            or ((tp.get("label") or "").strip(), tp.get("type") or "")
            not in global_keys
        )
    ]

    # Post-check: a page left with 0 test_points means the dedup was too
    # aggressive for it — surface it loudly instead of failing silently.
    remaining_pages = {tp.get("page", "") for tp in result if tp.get("page")}
    for page in sorted(pages - remaining_pages):
        logger.warning(
            "[Census] global-element dedup: page %r has 0 test_points left "
            "after dedup — review GLOBAL_ELEMENT_PAGE_RATIO", page,
        )
    return result


async def _enumerate_runtime_components(page) -> List[Dict[str, Any]]:
    """Probe the page DOM for interactive components not in element_registry.

    Per spec §2.2: "enumerate EVERY interactive component" — this scans the
    runtime DOM for buttons, links, and tabs that may not have been detected
    by static analysis. Best-effort: if Playwright errors occur, returns an
    empty list (element_registry-based enumeration is the primary path).
    """
    additional: List[Dict[str, Any]] = []
    # (selector, component_type, default_action_verb)
    component_probes = [
        ("button", "button", None),
        ("a[href]", "link", "Navigate"),
        ("[role=tab]", "tab", "Navigate"),
    ]
    for selector, component_type, default_verb in component_probes:
        try:
            loc = page.locator(selector)
            count = await loc.count()
            for i in range(count):
                try:
                    item = loc.nth(i)
                    label = ""
                    try:
                        label = (await item.inner_text(timeout=PER_ELEMENT_TIMEOUT_MS)).strip()
                    except PlaywrightError:
                        pass
                    if not label:
                        continue
                    action_verb = default_verb or _infer_action_verb(label, component_type)
                    additional.append({
                        "page": "",  # filled by caller
                        "label": label,
                        "selector": selector,
                        "type": component_type,
                        "action_verb": action_verb,
                        "container_type": "",
                        "runtime_discovered": True,
                    })
                except PlaywrightError:
                    continue
        except PlaywrightError:
            continue
    return additional


# Deep-enumeration JS (Phase 1, ADR census deep enumeration —
# adr_case_path_draft_20260923.md). One atomic, READ-ONLY DOM sweep for the
# structural elements the element_registry lacks on the thin-discovered
# pages: search-input placeholders, table column headers, icon-only
# button/link aria-labels, and AntD select placeholders. No clicks, no
# typing, no SUT data writes. Only VISIBLE elements are captured
# (checkVisibility) so hidden DOM (collapsed AntD submenu items) is not
# reported as live evidence.
_DEEP_ENUM_JS = """
() => {
  const out = [];
  const visible = (el) => {
    try { return el.checkVisibility ? el.checkVisibility() : true; }
    catch (e) { return true; }
  };
  const push = (el, label, kind) => {
    const text = String(label || "").trim();
    if (text && visible(el)) out.push({ label: text, kind });
  };
  document.querySelectorAll("input[placeholder], textarea[placeholder]").forEach((el) => {
    push(el, el.getAttribute("placeholder"), "input");
  });
  document.querySelectorAll("th").forEach((el) => push(el, el.innerText, "table_column"));
  document.querySelectorAll(
    "button[aria-label], a[aria-label], [role=button][aria-label], "
    + "button [aria-label], a [aria-label]"
  ).forEach((el) => {
    const owner = el.closest("a") || el;
    push(el, el.getAttribute("aria-label"), owner.tagName === "A" ? "link" : "button");
  });
  document.querySelectorAll(".ant-select-selection-placeholder").forEach((el) => {
    push(el, el.textContent, "select");
  });
  return out;
}
"""


def _dedup_deep_elements(
    elements: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Dedup deep-enumeration captures by (label, kind) within one page.

    A control matched by several probes (e.g. a button whose inner span and
    the button itself both carry the aria-label) yields one record.
    """
    seen: set = set()
    result: List[Dict[str, Any]] = []
    for el in elements:
        key = (el.get("label", ""), el.get("kind", ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(el)
    return result


async def _enumerate_runtime_deep_elements(page) -> List[Dict[str, Any]]:
    """Read-only deep sweep for structural elements not in element_registry.

    Phase 1 of the ADR hybrid case-path: the precheck identity gate resolves
    label/text/title against runtime_dom_inventory.json confirmed labels —
    today only element_registry entries (flow_tms: 66 elements / 5 pages).
    The pool's dominant first-identity misses ('Search Project / Source
    File', 'Source Status', 'ellipsis', ...) are REAL SUT elements on pages
    with no registry coverage. This sweep captures them without any
    interaction; every capture carries visible=True evidence for the gate.
    Best-effort: Playwright errors return an empty list.
    """
    try:
        raw = await page.evaluate(_DEEP_ENUM_JS)
        if not isinstance(raw, list):
            return []
        elements = [
            {"label": str(item.get("label", "")), "kind": str(item.get("kind", ""))}
            for item in raw
            if isinstance(item, dict) and str(item.get("label", "")).strip()
        ]
    except PlaywrightError:
        return []
    for el in elements:
        el["source"] = "deep_enum"
        el["visible"] = True
    return _dedup_deep_elements(elements)


def _empty_test_points(project: str, login_succeeded: bool = False) -> Dict[str, Any]:
    """Build an empty test_points data structure (for skip / fallback paths)."""
    return {
        "project": project,
        "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
        "login_succeeded": login_succeeded,
        "total_test_points": 0,
        "test_points": [],
        "skipped": True,
        "skip_reason": "",
    }


def _write_test_points(test_points_data: Dict[str, Any], output_dir: Path) -> None:
    """Write test_points.json to ``<output_dir>`` (primary output — spec §2.2 B2)."""
    if not output_dir:
        return
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "test_points.json"
    output_path.write_text(
        json.dumps(test_points_data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "[Stage 1.7] test_points — written to %s (%d entries)",
        output_path, test_points_data.get("total_test_points", 0),
    )


# ── Login flow (spec §8.1) ──────────────────────────────────────────────────

def _find_login_route(static_probe_results: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Find the Login route entry from route_inventory.

    Returns the route dict whose ``path`` contains "login" (case-insensitive),
    or None if not found.
    """
    # route_inventory may live at top-level (ProbeResults) or under "frontend".
    route_inventory = static_probe_results.get("route_inventory", [])
    if not route_inventory:
        frontend = static_probe_results.get("frontend", {})
        route_inventory = frontend.get("route_inventory", [])
    for route in route_inventory:
        path = (route.get("path") or "").lower()
        if "login" in path:
            return route
    return None


def _find_login_credentials() -> Tuple[str, str]:
    """Read login credentials from env vars ``HARNESS_LOGIN_USER`` / ``HARNESS_LOGIN_PASSWORD``.

    Per spec §8.1: returns ("", "") when either env var is unset/empty —
    the caller logs the operator TODO prompt and skips Stage 1.7.

    Env var name note: the canonical name is ``HARNESS_LOGIN_PASSWORD`` (full
    word). The C# backend (HarnessBLL.cs) sets this name. The legacy short
    form ``HARNESS_LOGIN_PASS`` is accepted as a fallback for backward
    compatibility with old shell sessions, but new code should use
    ``HARNESS_LOGIN_PASSWORD``.
    """
    user = os.environ.get("HARNESS_LOGIN_USER", "").strip()
    # Canonical: HARNESS_LOGIN_PASSWORD. Legacy fallback: HARNESS_LOGIN_PASS
    # (kept so operators with old shell sessions don't have to re-set the var).
    password = os.environ.get("HARNESS_LOGIN_PASSWORD", "").strip()
    if not password:
        password = os.environ.get("HARNESS_LOGIN_PASS", "").strip()
    return user, password


def _print_missing_credentials_todo(project: str) -> str:
    """Build + log the operator TODO prompt for missing credentials.

    Per spec §8.1 — returns the prompt text (also logged via WARNING).
    """
    prompt = (
        "⚠️  TODO (Operator Action Required):\n"
        "Runtime Census Probe was skipped because login credentials are not configured.\n"
        "To enable runtime DOM census:\n"
        "  1. Set environment variables:\n"
        "     $env:HARNESS_LOGIN_USER = \"admin@your-domain.com\"\n"
        "     $env:HARNESS_LOGIN_PASSWORD = \"your-password\"\n"
        "  2. Ensure backend (localhost:5001) + frontend (localhost:5173) are running\n"
        f"  3. Re-run pipeline: python -m semantic_harness._90_pipeline.run_pipeline"
        f" --project {project} --full"
    )
    logger.warning(prompt)
    return prompt


async def _detect_login_state(page) -> str:
    """Classify the current page's authentication state (DealForce fix).

    Returns one of:
      - "authenticated": no login form, no SSO button, URL not on a login
        route → the app rendered its shell; the (remembered) session is valid.
      - "form": a login form is present → classic form login.
      - "sso": only an SSO redirect button is present (e.g. DealForce
        "Sign in with OneForma SSO") → click it and let the IdP round-trip.
      - "unknown": on a login URL but no recognizable elements.

    False-positive guard (DealForce fix #2, 2026-09-01): a single username
    selector match is NOT enough to declare "form" — the DealForce
    dashboard's search box placeholder "Account, project or client…"
    matches ``input[placeholder*=Account]`` while the app is fully
    authenticated, which made census misclassify the app shell as a login
    form and fail. A real login form requires stronger evidence:
      - username AND password fields (classic login page), or
      - a username field on a login URL (IdP email step), or
      - a password field on a login URL (IdP password / OTP step).
    """
    username_matched = False
    for selector in USERNAME_SELECTORS:
        try:
            if await page.locator(selector).first.count() > 0:
                username_matched = True
                break
        except PlaywrightError:
            continue
    password_matched = False
    try:
        if await page.locator(PASSWORD_SELECTOR).first.count() > 0:
            password_matched = True
    except PlaywrightError:
        pass
    on_login_url = "login" in (page.url or "").lower()

    if username_matched and password_matched:
        return "form"
    if username_matched and on_login_url:
        return "form"
    if password_matched and on_login_url:
        return "form"

    for selector in SSO_BUTTON_SELECTORS:
        try:
            if await page.locator(selector).first.count() > 0:
                return "sso"
        except PlaywrightError:
            continue
    if not on_login_url:
        return "authenticated"
    return "unknown"


async def _wait_for_authenticated(page, timeout_sec: float) -> bool:
    """Poll until the page reaches the authenticated state (SSO round-trip)."""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            if await _detect_login_state(page) == "authenticated":
                logger.info(
                    "[Census] login — SSO round-trip completed (now at %s)", page.url,
                )
                return True
        except PlaywrightError:
            pass  # page may be mid-navigation during the IdP redirect
        await page.wait_for_timeout(300)
    logger.warning(
        "[Census] login — timed out waiting for SSO round-trip (still at %s)", page.url,
    )
    return False


async def _login_attempt(page, base_url: str, static_probe_results: Dict[str, Any]) -> bool:
    """Single login attempt — detect auth state, then form-fill / SSO click.

    Factored out from :func:`_login` so the caller can retry once on failure
    (§15 Defensive Measure m9). Per spec §8.1 (classic form flow): navigates
    to the login page, fills the username + password fields (trying multiple
    selectors in priority order), clicks submit, and waits for the URL to
    leave /login.

    DealForce fix (2026-09-01) — SSO apps behind a trust proxy have NO
    username/password form. New flow:
      1. Navigate to the app root first (SPAs with state-based routing have
         no /login route; the app itself renders the login screen when
         unauthenticated).
      2. Detect the auth state:
         - "authenticated" (session remembered / storage_state reused):
           done immediately — no credential entry needed.
         - "sso": click the SSO button; if the IdP remembers the session,
           the redirect round-trip lands back authenticated.
         - "form"/"unknown": fall through to the classic form flow below
           (platform AntD login page).

    Args:
        page: Playwright Page (already created).
        base_url: Frontend base URL (e.g. http://localhost:5173).
        static_probe_results: Static probe output (for route_inventory lookup).

    Returns:
        True if login succeeded (URL changed away from /login); False otherwise.
    """
    # ── Step 1: app root + auth-state detection ─────────────────────────
    # wait_until="commit" (2026-09-17): the trust proxy + SPA can take
    # >30s to reach domcontentloaded during slow remote periods, but the
    # response commits within seconds. Waiting for commit (request body
    # sent) lets the SPA boot on the page while we poll auth state via
    # _detect_login_state + _wait_for_authenticated, instead of blocking
    # on HTML parsing that may never settle under a slow network.
    try:
        await page.goto(base_url, wait_until="commit",
                        timeout=LOGIN_GOTO_TIMEOUT_SEC * 1000)
        # Give SPA boot + auth check (e.g. DealForce /api/v1/auth/me) time
        # to render either the app shell or the login screen.
        try:
            await page.wait_for_load_state("networkidle", timeout=5000)
        except PlaywrightError:
            pass
    except PlaywrightError as exc:
        logger.warning("[Census] login — page.goto(%s) failed: %s", base_url, exc)
        return False

    state = await _detect_login_state(page)
    logger.info("[Census] login — auth state after goto(%s): %s", base_url, state)

    if state == "authenticated":
        logger.info("[Census] login — already authenticated (session remembered), skipping credential entry")
        return True

    if state == "sso":
        for selector in SSO_BUTTON_SELECTORS:
            try:
                loc = page.locator(selector).first
                if await loc.count() > 0:
                    logger.info("[Census] login — clicking SSO button via %s", selector)
                    await loc.click(timeout=PER_ELEMENT_TIMEOUT_MS)
                    # IdP redirect round-trip: if the server remembers the
                    # session it completes without credential entry.
                    if await _wait_for_authenticated(page, LOGIN_REDIRECT_WAIT_SEC):
                        return True
                    break
            except PlaywrightError:
                continue
        # SSO click did not complete in time — fall through to the form
        # flow below (the IdP may have landed on its own username page).
        logger.warning("[Census] login — SSO round-trip incomplete, trying form flow")

    # ── Step 2: classic form flow (platform AntD login page) ────────────
    login_route = _find_login_route(static_probe_results)
    if login_route:
        login_path = login_route.get("path", "/login")
    else:
        login_path = "/login"
    login_url = f"{base_url}{login_path}"

    try:
        await page.goto(login_url, wait_until="domcontentloaded",
                        timeout=LOGIN_GOTO_TIMEOUT_SEC * 1000)
    except PlaywrightError as exc:
        logger.warning("[Census] login — page.goto(%s) failed: %s", login_url, exc)
        return False
    # Re-detect after navigating to the login route — SSO apps often don't
    # have that route, so the SPA may have just rendered the app shell.
    if await _detect_login_state(page) == "authenticated":
        logger.info("[Census] login — already authenticated at %s", page.url)
        return True

    # Fill username — try each selector in priority order.
    user_filled = False
    for selector in USERNAME_SELECTORS:
        try:
            loc = page.locator(selector).first
            if await loc.count() > 0:
                await loc.fill(os.environ.get("HARNESS_LOGIN_USER", ""), timeout=PER_ELEMENT_TIMEOUT_MS)
                # Ant Design Form.Item uses validateTrigger="onBlur"; without
                # an explicit blur, the required-rule never fires and submit
                # is blocked (onFinish never called). Force blur so validation
                # runs and the form collects the value.
                try:
                    await loc.blur(timeout=1000)
                except PlaywrightError:
                    pass
                user_filled = True
                logger.debug("[Census] login — username filled via %s", selector)
                break
        except PlaywrightError:
            continue
    if not user_filled:
        logger.warning("[Census] login — no username field matched (tried %d selectors)",
                       len(USERNAME_SELECTORS))
        return False

    # Fill password.
    try:
        pw_loc = page.locator(PASSWORD_SELECTOR).first
        if await pw_loc.count() == 0:
            logger.warning("[Census] login — no password field found")
            return False
        # Read password — prefer canonical HARNESS_LOGIN_PASSWORD, fall back
        # to legacy HARNESS_LOGIN_PASS for operators with old shell sessions.
        # _find_login_credentials() above already does this fallback, but we
        # inline it here too so the value is read at the moment of fill.
        _pw = os.environ.get("HARNESS_LOGIN_PASSWORD", "") or os.environ.get("HARNESS_LOGIN_PASS", "")
        await pw_loc.fill(_pw, timeout=PER_ELEMENT_TIMEOUT_MS)
        # Same blur rationale as username — trigger Ant Design onBlur validation.
        try:
            await pw_loc.blur(timeout=1000)
        except PlaywrightError:
            pass
    except PlaywrightError as exc:
        logger.warning("[Census] login — password fill failed: %s", exc)
        return False

    # Click submit.
    submit_clicked = False
    for selector in SUBMIT_SELECTORS:
        try:
            loc = page.locator(selector).first
            if await loc.count() > 0:
                await loc.click(timeout=PER_ELEMENT_TIMEOUT_MS)
                submit_clicked = True
                logger.debug("[Census] login — submit clicked via %s", selector)
                break
        except PlaywrightError:
            continue
    if not submit_clicked:
        logger.warning("[Census] login — no submit button matched")
        return False

    # Wait for login success — check URL change OR localStorage token.
    # Primary: URL leaves /login (react-router navigate('/home')).
    # Fallback: localStorage has auth token (login succeeded but /home
    # page's session-keepalive or AUTH.EXPIRED interceptor may redirect
    # back to /login; the token is still valid for census page visits).
    # Poll every 200ms; react-query mutation + API may take >5s.
    deadline = time.time() + LOGIN_REDIRECT_WAIT_SEC
    while time.time() < deadline:
        current_url = page.url or ""
        if "login" not in current_url.lower():
            logger.info("[Census] login — succeeded (redirected to %s)", current_url)
            return True
        # Check localStorage for auth token (frontend stores token on
        # successful login even if URL bounces back to /login).
        try:
            token = await page.evaluate("localStorage.getItem('ai-testing-user-token')")
            if token:
                logger.info("[Census] login — succeeded (token in localStorage, URL still %s)",
                           current_url)
                return True
        except PlaywrightError:
            pass
        await page.wait_for_timeout(200)  # poll every 200ms
    logger.warning("[Census] login — timed out waiting for redirect from /login (still at %s)",
                   page.url)
    return False


async def _login(page, base_url: str, static_probe_results: Dict[str, Any]) -> bool:
    """Log in to the app so census can access business pages.

    Per spec §8.1: navigates to the login page, fills the username + password
    fields (trying multiple selectors in priority order), clicks submit, and
    waits for the URL to leave /login (max 5s).

    §15 Defensive Measure m9 (Task 35.3/35.4): if the first attempt fails,
    wait 5s and retry once. Root cause: when the frontend is briefly slow
    to serve /login (Vite cold start), the single-attempt login times out
    and census drops from 256 to 30 cases. The retry absorbs the cold-start
    window. The existing per-step logging is preserved for each attempt.

    Args:
        page: Playwright Page (already created).
        base_url: Frontend base URL (e.g. http://localhost:5173).
        static_probe_results: Static probe output (for route_inventory lookup).

    Returns:
        True if login succeeded (URL changed away from /login); False otherwise.
    """
    if await _login_attempt(page, base_url, static_probe_results):
        return True
    logger.warning("[Census-LoginRetry] attempt=2 (waiting 5s)")
    await asyncio.sleep(5)
    return await _login_attempt(page, base_url, static_probe_results)


# ── Page navigation (spec §8.2) ─────────────────────────────────────────────

def _normalize_page_name(name: str) -> str:
    """Normalize a page name for fuzzy route matching.

    Strips a single trailing ``Page``/``View`` suffix (case-insensitive) and
    lowercases the result, e.g. ``"ClientProfilesPage"`` → ``"clientprofiles"``,
    ``"PipelinePage"`` → ``"pipeline"``.
    """
    normalized = (name or "").strip()
    for suffix in ("page", "view"):
        if (
            len(normalized) > len(suffix)
            and normalized.lower().endswith(suffix)
        ):
            normalized = normalized[: -len(suffix)]
            break
    return normalized.lower()


def _page_name_matches(page_name: str, route_page_name: str) -> bool:
    """Pure predicate: does an element_registry page name match a route name?

    Matching order (DealForce fix, 2026-09-02 — registry names like
    ``"PipelineSimulatorPage"`` / ``"ClientProfilesPage"`` vs route names
    like ``"PipelinePage"`` / ``"ClientProfilesView"``):

      1. Exact match.
      2. Case-insensitive match.
      3. Normalized match — strip a trailing ``Page``/``View`` suffix from
         both sides, then compare case-insensitively.
      4. Token containment — one normalized name is a substring of the
         other (e.g. ``"pipeline"`` in ``"pipelinesimulator"``).

    Empty/None names never match.
    """
    if not page_name or not route_page_name:
        return False
    if page_name == route_page_name:
        return True
    if page_name.lower() == route_page_name.lower():
        return True
    norm_page = _normalize_page_name(page_name)
    norm_route = _normalize_page_name(route_page_name)
    if not norm_page or not norm_route:
        return False
    if norm_page == norm_route:
        return True
    return norm_page in norm_route or norm_route in norm_page


def _find_route_for_page(
    page_name: str,
    static_probe_results: Dict[str, Any],
    project: str = "",
) -> Optional[Dict[str, Any]]:
    """Find the route entry whose ``page_name`` matches.

    Matches the route's ``page_name`` field exactly, case-insensitively, or
    (fallback) via normalized matching — see :func:`_page_name_matches`.

    Live-UI overrides first (``project`` given): ``route_url`` overrides
    carry the LIVE canonical URL for a page (dealforce evidence: the
    deployed SPA redirects view=dashboard → view=historical, and live-only
    pages TaskBoardPage/DictionaryPage have no source route at all —
    census log 2026-09-04: ``nav — no route found for page TaskBoardPage,
    skipping``). The override beats the stale source route so census
    navigates straight to the live URL.
    """
    if project:
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                load_overrides,
            )
            live_url = (load_overrides(project).get("route_url") or {}).get(page_name)
            if live_url:
                return {
                    "page_name": page_name,
                    "path": live_url,
                    "source": "live_ui_overrides",
                }
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning(
                "[Census] nav — live_ui_overrides route lookup failed for "
                "%s (%s) — falling back to static routes",
                project, exc,
            )
    route_inventory = static_probe_results.get("route_inventory", [])
    if not route_inventory:
        frontend = static_probe_results.get("frontend", {})
        route_inventory = frontend.get("route_inventory", [])
    for route in route_inventory:
        route_page = route.get("page_name") or ""
        if route_page == page_name:
            return route
        # Fallback: case-insensitive match.
        if route_page and route_page.lower() == page_name.lower():
            return route
    # Fallback: normalized / containment matching (DealForce fix,
    # 2026-09-02). Exact and case-insensitive already failed above, so a
    # hit here is always a normalized or containment match.
    for route in route_inventory:
        route_page = route.get("page_name") or ""
        if route_page and _page_name_matches(page_name, route_page):
            logger.info(
                "[Census] nav — page %s matched route %s (%s) via normalized matching",
                page_name, route_page, route.get("path", ""),
            )
            return route
    return None


def _navigation_edges_index(static_probe_results: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Build a target_page → [edges] index from navigation_edges.

    Per spec §8.2: pages that appear as a navigation_edges target are
    navigated FROM their parent page (not direct URL) to preserve context
    (useParams/selectedRow).
    """
    data_flow_graph = static_probe_results.get("data_flow_graph", {}) or {}
    edges = data_flow_graph.get("navigation_edges", []) or []
    index: Dict[str, List[Dict[str, Any]]] = {}
    for edge in edges:
        to_page = edge.get("to_page", "")
        if to_page:
            index.setdefault(to_page, []).append(edge)
    return index


def _menu_item_by_text(page, text: str):
    """Locate a nav menu item by visible text across all menu selector classes.

    P-Fix-MenuSelectorListBinding (2026-09-23, spec
    assess-harness-strategic-goal-gap Task 2.1): MENU_ITEM_SELECTORS is a CSS
    selector LIST. Appending ``:has-text("X")`` to the list binds the pseudo
    to the LAST compound selector only (``.nav-item:has-text(...)``) while
    ``.ant-menu-item`` / ``.MuiMenuItem-root`` stay UNFILTERED — ``.first``
    then always resolved to the first sidebar item ("Dashboard") regardless of
    the requested page, so every census navigation silently landed on the
    dashboard (0 visible elements on all pages). ``locator.filter(has_text=)``
    applies the text match to every element in the list (same substring,
    case-insensitive semantics as :has-text()).
    """
    return page.locator(MENU_ITEM_SELECTORS).filter(has_text=text).first


async def _discover_sidebar_menu(page) -> Dict[str, Any]:
    """Discover nav pages from the logged-in sidebar DOM (runtime truth).

    Root-cause fix for the census page-coverage lock-in (spec
    assess-harness-strategic-goal-gap, Task 3 gating): flow_tms is an
    external SUT — the static probe chain is permanently empty and the
    live_ui_overrides nav_menu/route_url are a ONE-OFF manual probe
    (evidence: "_probe_nav_full.py ... no BFS"), so the census page set was
    frozen at the 5 top-level pages that probe happened to record. Sidebar
    menu groups below the fold (Skills & Tools / Assets / Users / Settings)
    were never captured, while ~60% of the 825 generated cases navigate to
    pages there (Term Base ×130, Video Translation Projects ×64, Style
    Guides ×57, Users ×36, Translation Memories ×14 ...).

    Discovery runs ONCE per census right after login: a single DOM sweep
    collects menu texts + hrefs. Items that still fail navigation surface
    as context_missing records (honest failure, no silent skip).

    Returns {"pages": [text...], "href_map": {text: path},
    "dropdown_children": {child: parent}} — best-effort, empty on failure.
    """
    js = """
    () => {
      const sels = %s;
      const out = [];
      document.querySelectorAll(sels).forEach((el) => {
        const text = (el.innerText || el.textContent || "").trim();
        if (!text) return;
        out.push({ text, href: el.getAttribute("href") || "" });
      });
      // AntD inline submenu grouping: leaf items are nested inside their
      // li.ant-menu-submenu ancestor; record child → parent so navigation
      // can expand the group before clicking the leaf. Group triggers are
      // NOT pages: clicking only expands (no route change), so they are
      // reported separately and excluded from the probe plan.
      const children = {};
      const triggers = [];
      document.querySelectorAll("li.ant-menu-submenu").forEach((sub) => {
        const titleEl = sub.querySelector(".ant-menu-submenu-title");
        const parent = ((titleEl && (titleEl.innerText || titleEl.textContent)) || "")
          .trim().split("\\n")[0].trim();
        if (!parent) return;
        if (!triggers.includes(parent)) triggers.push(parent);
        sub.querySelectorAll("li.ant-menu-item").forEach((item) => {
          const child = (item.innerText || "").trim().split("\\n")[0].trim();
          if (child && !(child in children)) children[child] = parent;
        });
      });
      return { items: out, dropdown_children: children, dropdown_menus: triggers };
    }
    """ % json.dumps(NAV_SIDEBAR_DISCOVERY_SELECTORS)
    try:
        raw = await page.evaluate(js)
    except PlaywrightError as exc:
        logger.warning("[Census] sidebar menu discovery failed: %s", exc)
        return {
            "pages": [], "href_map": {}, "dropdown_children": {}, "dropdown_menus": [],
        }
    items = (raw or {}).get("items") or []
    dropdown_children = dict((raw or {}).get("dropdown_children") or {})
    dropdown_menus = list((raw or {}).get("dropdown_menus") or [])
    pages: List[str] = []
    href_map: Dict[str, str] = {}
    for item in items:
        raw_text = str(item.get("text", "")).strip()
        href = str(item.get("href", "")).strip()
        if not raw_text:
            continue
        text = raw_text.split("\n")[0].strip()   # first line only
        if not text or len(text) > 60:           # containers, not items
            continue
        if text in pages:                        # first occurrence wins
            continue
        # Group triggers expand-only — not navigable pages.
        if text in dropdown_menus:
            continue
        # Cross-origin links are chrome (footer legal links), not SUT pages —
        # they pollute the page list and their runtime component enumeration
        # produces noise test points (evidence: Terms of use / Privacy Policy
        # / Cookie Policy contributed 231 junk test points, 2026-09-23).
        if href.startswith("http"):
            parsed = urlparse(href)
            base_parsed = urlparse(page.url or "")
            if parsed.netloc and base_parsed.netloc and parsed.netloc != base_parsed.netloc:
                continue
        pages.append(text)
        if href:
            href_map[text] = href
    logger.info(
        "[Census] sidebar discovery: %d menu page(s), %d with href, "
        "%d dropdown child(ren), trigger(s) %s: %s",
        len(pages), len(href_map), len(dropdown_children), dropdown_menus, pages,
    )
    return {
        "pages": pages,
        "href_map": href_map,
        "dropdown_children": dropdown_children,
        "dropdown_menus": dropdown_menus,
    }


async def _navigate_via_menu(page, page_name: str, nav_menu_inventory: Dict[str, Any]) -> bool:
    """Navigate by clicking the nav menu item (AntD/MUI/Bootstrap).

    Per spec §8.2:
      - If page label is in ``dropdown_children`` → hover parent then click child.
      - If page label is in ``dropdown_menus`` → it's a dropdown trigger, skip.
      - Otherwise → direct menu click.

    Returns True if navigation was attempted via menu click.
    """
    dropdown_menus = set(nav_menu_inventory.get("dropdown_menus", []) or [])
    dropdown_children = nav_menu_inventory.get("dropdown_children", {}) or {}

    # Dropdown trigger itself — not a real page, caller should skip.
    if page_name in dropdown_menus:
        return False

    try:
        if page_name in dropdown_children:
            # Expand parent group, wait for the leaf to become visible, then
            # click it. AntD INLINE submenus expand on TITLE CLICK (not
            # hover — hover is for popup menus), and their leaf items render
            # in DOM but invisible while collapsed, so a blind click times
            # out (flow_tms evidence, 2026-09-23: all 18 discovered pages
            # failed nav with the previous hover-then-click).
            parent_label = dropdown_children[page_name]
            parent_loc = _menu_item_by_text(page, parent_label)
            if await parent_loc.count() == 0:
                return False
            try:
                await parent_loc.click(timeout=PER_ELEMENT_TIMEOUT_MS)
            except PlaywrightError:
                pass
            # Wait for the submenu to appear (AntD).
            try:
                await page.wait_for_selector(DROPDOWN_SUBMENU_SELECTORS, timeout=1000)
            except PlaywrightError:
                pass
            child_loc = _menu_item_by_text(page, page_name)
            if await child_loc.count() == 0:
                return False
            try:
                await child_loc.first.wait_for(state="visible", timeout=2000)
            except PlaywrightError:
                return False
            await child_loc.click(timeout=PER_ELEMENT_TIMEOUT_MS)
            return True
        else:
            # Top-level menu item — direct click.
            item_loc = _menu_item_by_text(page, page_name)
            if await item_loc.count() == 0:
                return False
            await item_loc.click(timeout=PER_ELEMENT_TIMEOUT_MS)
            return True
    except PlaywrightError as exc:
        logger.debug("[Census] nav_via_menu — %s failed: %s", page_name, exc)
        return False


async def _navigate_via_parent(page, edge: Dict[str, Any], base_url: str) -> bool:
    """Navigate to a child page by clicking a link on the parent page.

    Per spec §8.2: for pages reachable via navigation_edges, navigate from
    the parent page (click link) rather than direct URL — preserves
    useParams/selectedRow context.

    Returns True if a link click was attempted.
    """
    from_page = edge.get("from_page", "")
    to_path = edge.get("to_path", "")
    if not from_page or not to_path:
        return False
    try:
        # Look for a <Link to="to_path"> or anchor with href matching to_path.
        # Try exact path first, then path template prefix.
        path_template = edge.get("path_template", to_path)
        # Strip query string for href matching.
        path_only = path_template.split("?")[0]
        link_loc = page.locator(f"a[href*=\"{path_only}\"]").first
        if await link_loc.count() == 0:
            # Fallback: try the raw to_path (may contain template literal chars).
            link_loc = page.locator(f"a[href*=\"{to_path}\"]").first
        if await link_loc.count() == 0:
            return False
        await link_loc.click(timeout=PER_ELEMENT_TIMEOUT_MS)
        return True
    except PlaywrightError as exc:
        logger.debug("[Census] nav_via_parent — from %s to %s failed: %s",
                     from_page, to_path, exc)
        return False


async def _navigate_to_page(
    page,
    page_name: str,
    nav_menu_inventory: Dict[str, Any],
    navigation_edges_index: Dict[str, List[Dict[str, Any]]],
    static_probe_results: Dict[str, Any],
    base_url: str,
    project: str = "",
    runtime_routes: Optional[Dict[str, str]] = None,
) -> Tuple[bool, str]:
    """Navigate to a page using the mixed strategy (spec §8.2).

    Order:
      1. If page is a dropdown_menus trigger → skip (return False).
      2. If page label in dropdown_children → hover parent + click child.
      3. If page is a navigation_edges target → navigate from parent.
      4. Otherwise → direct URL ``page.goto`` + networkidle wait
         (runtime-discovered sidebar hrefs first, then live_ui_overrides
         ``route_url`` when ``project`` is given, then static routes).

    Returns:
        (success, url_after_nav) — success is False if navigation failed or
        the page returned 404. url_after_nav is the SPA URL after navigation
        (may differ from the goto URL for SPA routes).
    """
    dropdown_menus = set(nav_menu_inventory.get("dropdown_menus", []) or [])
    if page_name in dropdown_menus:
        # Dropdown trigger is not a real page.
        logger.info("[Census] nav — skipping %s (dropdown trigger, not a page)", page_name)
        return False, page.url or ""

    # Strategy 1: nav menu click (top-level or dropdown child).
    if await _navigate_via_menu(page, page_name, nav_menu_inventory):
        # P-Fix-NavUrlSettle (2026-09-23, spec assess-harness-strategic-goal-gap
        # Task 2.1): _wait_for_content_ready can pass on networkidle BEFORE the
        # SPA router commits the clicked route, so page.url captured below lagged
        # one page behind (round-3 evidence: every record held the PREVIOUS
        # page's route). Wait briefly for the URL to change; a same-page click
        # legitimately never changes it — swallow that timeout.
        url_before = page.url or ""
        try:
            await page.wait_for_url(lambda u: (u or "") != url_before, timeout=3000)
        except PlaywrightError:
            pass
        await _wait_for_content_ready(page, timeout=PER_PAGE_TIMEOUT_SEC)
        return True, page.url or ""

    # Strategy 2: navigate from parent page (navigation_edges target).
    edges = navigation_edges_index.get(page_name, [])
    if edges:
        # Navigate to the first parent first, then click the link.
        edge = edges[0]
        from_page = edge.get("from_page", "")
        if from_page:
            # Recursively navigate to parent (could be nav_menu or another edge target).
            parent_ok, _ = await _navigate_to_page(
                page, from_page, nav_menu_inventory, navigation_edges_index,
                static_probe_results, base_url, project,
            )
            if parent_ok and await _navigate_via_parent(page, edge, base_url):
                await _wait_for_content_ready(page, timeout=PER_PAGE_TIMEOUT_SEC)
                return True, page.url or ""

    # Strategy 3: direct URL navigation (last resort).
    # Runtime-discovered sidebar hrefs beat override/static routes: they were
    # read from the LIVE DOM seconds ago, while route_inventory is permanently
    # empty for external SUTs (flow_tms) and live_ui_overrides route_url is a
    # stale one-off manual bootstrap (5 pages, no BFS).
    runtime_path = (runtime_routes or {}).get(page_name, "")
    if runtime_path:
        route = {
            "page_name": page_name,
            "path": runtime_path,
            "source": "runtime_sidebar_discovery",
        }
    else:
        route = _find_route_for_page(page_name, static_probe_results, project)
    if not route:
        logger.warning("[Census] nav — no route found for page %s, skipping", page_name)
        return False, page.url or ""
    path = route.get("path", "")
    if not path:
        return False, page.url or ""
    target_url = path if path.startswith("http") else f"{base_url}{path}"
    try:
        await page.goto(target_url, wait_until="domcontentloaded", timeout=PER_PAGE_TIMEOUT_SEC * 1000)
    except PlaywrightError as exc:
        logger.warning("[Census] nav — page.goto(%s) failed: %s", target_url, exc)
        return False, page.url or ""

    # 404 detection (spec §8.2 — "page.title() contains 404 → skip + WARNING").
    try:
        title = await page.title() or ""
    except PlaywrightError:
        title = ""
    if "404" in title:
        logger.warning("[Census] nav — page %s returned 404 (title=%r), skipping",
                       page_name, title)
        return False, page.url or ""

    await _wait_for_content_ready(page, timeout=PER_PAGE_TIMEOUT_SEC)
    return True, page.url or ""


# ── Loading timeout handling (spec §8.3) ────────────────────────────────────

async def _wait_for_content_ready(page, timeout: int = PER_PAGE_TIMEOUT_SEC) -> str:
    """Wait for the page to finish loading.

    Per spec §8.3 — three terminal states:
      - "ready" — networkidle + no skeleton + no spinner
      - "loading_timeout" — timeout reached, element state uncertain
      - "context_missing" — page shows empty/error state (best-effort)

    Returns the state string. On "loading_timeout", callers record
    ``loading_timeout=true`` for downstream elements (not ``visible=false``).
    """
    deadline = time.time() + timeout
    try:
        # networkidle wait — capped at the remaining time.
        remaining_ms = max(100, int((deadline - time.time()) * 1000))
        await page.wait_for_load_state("networkidle", timeout=remaining_ms)
    except PlaywrightError:
        # networkidle timeout — fall through to skeleton check.
        pass

    # Wait for skeleton + spinner to disappear (poll).
    while time.time() < deadline:
        try:
            skeleton_count = await page.locator(SKELETON_SELECTORS).count()
            spinner_count = await page.locator(SPINNER_SELECTORS).count()
        except PlaywrightError:
            return "context_missing"
        if skeleton_count == 0 and spinner_count == 0:
            return "ready"
        await page.wait_for_timeout(200)
    return "loading_timeout"


# ── Element probing (spec §8.4) ─────────────────────────────────────────────

def _build_element_locator(page, element: Dict[str, Any]):
    """Build a Playwright locator for an element_registry entry.

    Uses the element's ``label`` + ``element_type`` to construct a CSS/role
    selector. This is a best-effort heuristic — Census is not case execution,
    so exact locator strategies are not required.
    """
    label = (element.get("label") or "").strip()
    element_type = element.get("element_type", "")

    # Build candidate selectors by element_type.
    if element_type == "form_field":
        # Form field — try label-based input/select/textarea match.
        if not label:
            return page.locator("input, select, textarea").first
        # P-Fix-CensusLocatorLibraries (2026-09-03): the locator was
        # AntD-only (.ant-form-item-label). DealForce is a Tailwind app —
        # the AntD selector matched nothing, so EVERY form field was probed
        # as count=0/visible=False (ReferencePage 0/21, NewDealPage 1/18),
        # which the case generator's runtime filter then used to drop all
        # form elements for those pages. Keep the AntD clause (platform
        # testing_coworker uses AntD) and ADD library-neutral fallbacks:
        # sibling/label-wrapped inputs (Tailwind/HTML), aria-label, and
        # placeholder text.
        return page.locator(
            f".ant-form-item-label:has-text(\"{label}\") ~ .ant-form-item-control input,"
            f".ant-form-item-label:has-text(\"{label}\") ~ .ant-form-item-control select,"
            f".ant-form-item-label:has-text(\"{label}\") ~ .ant-form-item-control textarea,"
            f"label:has-text(\"{label}\") ~ input, label:has-text(\"{label}\") ~ select,"
            f"label:has-text(\"{label}\") ~ textarea,"
            f"label:has-text(\"{label}\") input, label:has-text(\"{label}\") select,"
            f"label:has-text(\"{label}\") textarea,"
            f"input[aria-label*=\"{label}\" i], select[aria-label*=\"{label}\" i],"
            f"textarea[aria-label*=\"{label}\" i],"
            f"input[placeholder*=\"{label}\" i], textarea[placeholder*=\"{label}\" i]"
        ).first
    if element_type == "table_column":
        # Table column — match <th> by text.
        return page.locator(f"th:has-text(\"{label}\")").first
    if element_type == "button":
        return page.locator(f"button:has-text(\"{label}\")").first
    if element_type == "search_input":
        return page.locator("input[placeholder*=search i], input[type=search]").first
    if element_type in ("tab",):
        return page.locator(f"[role=tab]:has-text(\"{label}\")").first
    if element_type in ("radio",):
        return page.locator(f"input[type=radio][aria-label*=\"{label}\" i]").first
    if element_type in ("checkbox",):
        return page.locator(f"input[type=checkbox][aria-label*=\"{label}\" i]").first
    if element_type == "modal_trigger":
        return page.locator(f"button:has-text(\"{label}\")").first
    # Fallback: try label text match anywhere.
    if label:
        return page.locator(f":has-text(\"{label}\")").first
    return page.locator("body").first


# ── Guard-screen detection (guarded_ui_noaccess, 2026-09-17) ────────────────

async def _detect_guard_screen(
    page,
    page_name: str,
    guarded_pages: Dict[str, Dict[str, str]],
) -> Dict[str, Any]:
    """Detect a client-side access-guard screen rendered instead of the page UI.

    DealForce evidence (_guard_shape_probe_20260914.json + live recheck
    2026-09-17): for the test account the deployed app renders "No access to
    Configuration" INSTEAD of the DictionaryPage UI — inputs=0, tables=0, so
    every registered element is genuinely absent from the DOM. The census
    must record this TRUTHFUL state; otherwise the reliability audit
    misclassifies a guard screen as broken probe evidence ("unreliable").

    ``guarded_pages`` comes from live_ui_overrides ``guarded_pages``:
    {page_name: {guard_title: ...}}. Detection is text-presence of the
    probed guard_title in the body (no writes, no clicks). Returns
    {"guarded": True, "guard_title": <title>} when detected, else {}.
    """
    spec = guarded_pages.get(page_name) or {}
    title = str(spec.get("guard_title") or "").strip()
    if not title:
        return {}
    try:
        body_text = await page.locator("body").inner_text(timeout=PER_ELEMENT_TIMEOUT_MS)
    except PlaywrightError:
        return {}
    if title in (body_text or ""):
        return {"guarded": True, "guard_title": title}
    return {}


# ── Live-label writeback (P-LabelLiveWriteback, 2026-09-18) ─────────────────
# Registry labels are statically scanned from the app source tree. When the
# deployed app drifts (placeholder/aria-label/text changed), the fuzzy census
# selector still MATCHES (e.g. input[placeholder*="search" i] hits the new
# box) so the census reports confirmed=true while the label — and every
# generated assertion built from it — is stale. DealForce evidence: registry
# label "Search RFP name…" (stale source copy) vs deployed "Search RFP Name,
# ppportunity Name or deal ID…"; 60/99 batch failures were label /
# ghost-element mismatches rooted in this gap.

# JS: extract the element's LIVE label text. Input-like elements expose
# placeholder / aria-label / value; text-bearing elements expose innerText.
_LIVE_LABEL_INPUT_JS = (
    "el => (el.placeholder || el.getAttribute('aria-label')"
    " || el.value || '').trim()"
)
_LIVE_LABEL_TEXT_JS = (
    "el => (el.innerText || el.textContent ||"
    " el.getAttribute('aria-label') || '').trim()"
)
_INPUT_LIKE_ELEMENT_TYPES = {"form_field", "search_input", "radio", "checkbox"}

# Cap on label_drift_history entries kept per registry element.
_LABEL_DRIFT_HISTORY_CAP = 5


async def _extract_live_label(locator_first, element_type: str) -> str:
    """Best-effort: read the element's LIVE label text from the DOM.

    Returns "" when the element exposes no readable label — that is UNKNOWN,
    not evidence of drift; callers must treat "" as ``label_match=None``.
    """
    js = (
        _LIVE_LABEL_INPUT_JS
        if element_type in _INPUT_LIKE_ELEMENT_TYPES
        else _LIVE_LABEL_TEXT_JS
    )
    try:
        return str(await locator_first.evaluate(js) or "").strip()
    except PlaywrightError:
        return ""


def _label_match_result(registry_label: str, live_label: str) -> Optional[bool]:
    """Compare registry vs live label (case/whitespace-normalized).

    Returns None when the live label is unreadable (undeterminable), else
    True/False for match/drift.
    """
    if not live_label:
        return None
    return _normalize_text(live_label) == _normalize_text(registry_label)


async def _probe_elements(page, elements_for_page: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Probe each element's runtime state (spec §8.4).

    For each element in element_registry for the current page:
      - Build a Playwright locator from label + element_type.
      - Probe: ``locator.count()``, ``locator.first.is_visible()``,
        ``locator.first.is_enabled()``.
      - Record: ``{element_id, label, visible, enabled, count, in_modal}``.
      - P-LabelLiveWriteback: also read the LIVE label text from the DOM
        (``live_label``) and compare it with the registry label
        (``label_match``: True/False/None-unknown).

    All failures are non-fatal — a per-element PlaywrightError is caught and
    recorded as ``visible=False, count=0`` so the rest of the page's elements
    can still be probed.
    """
    results: List[Dict[str, Any]] = []
    for element in elements_for_page:
        element_id = element.get("element_id", "")
        label = element.get("label", "")
        record: Dict[str, Any] = {
            "element_id": element_id,
            "label": label,
            "visible": False,
            "enabled": False,
            "count": 0,
            "in_modal": False,
        }
        try:
            locator = _build_element_locator(page, element)
            count = await locator.count()
            record["count"] = count
            if count > 0:
                first = locator.first
                try:
                    record["visible"] = bool(await first.is_visible(timeout=PER_ELEMENT_TIMEOUT_MS))
                except PlaywrightError:
                    record["visible"] = False
                try:
                    record["enabled"] = bool(await first.is_enabled(timeout=PER_ELEMENT_TIMEOUT_MS))
                except PlaywrightError:
                    record["enabled"] = False
                # in_modal: is the element inside a [role=dialog] / .ant-modal?
                try:
                    in_modal = await first.evaluate(
                        "el => !!el.closest('[role=dialog], .ant-modal, .MuiDialog-root')"
                    )
                    record["in_modal"] = bool(in_modal)
                except PlaywrightError:
                    record["in_modal"] = False
                # P-LabelLiveWriteback: capture the LIVE label so drift
                # between the static registry and the deployed app is
                # detected (and healed downstream) instead of masked by the
                # fuzzy locator that matched anyway.
                live_label = await _extract_live_label(
                    first, element.get("element_type", ""),
                )
                record["live_label"] = live_label
                record["label_match"] = _label_match_result(label, live_label)
        except PlaywrightError as exc:
            logger.debug("[Census] probe — element %s (%s) failed: %s",
                         element_id, label, exc)
        results.append(record)
    return results


# ── Modal interaction probing (spec §8.5) ───────────────────────────────────

async def _probe_modal_elements(
    page,
    elements_for_page: List[Dict[str, Any]],
    nav_menu_inventory: Dict[str, Any],
    probed: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Re-probe elements inside an opened modal (spec §8.5).

    For elements with ``requires_interaction=True``:
      - Find a modal trigger button (scan for Add/Edit/New buttons).
      - Click trigger → wait for modal (max 3s).
      - Re-probe elements inside the modal.
      - Record: ``{visible_after_interaction, modal_opened, modal_trigger_label}``.
      - Close modal (Esc key).

    P-Fix-ModalCensusFallback (2026-09-03): the candidate set is extended
    beyond the static ``requires_interaction`` flag — the DealForce registry
    marks NO element requires_interaction (the static heuristic never fires
    for Tailwind apps), which made this whole modal probe dead code and let
    the case generator's runtime filter SKIP every invisible form field
    (RfpAnalyzerPage: 16 wizard fields → 0 cases; the wizard fields live in
    an in-page view switched by '+ New Analysis', not a [role=dialog] modal).
    Candidates now also include form_field elements whose first-pass census
    probe returned visible=False. The "modal opened" check is likewise
    relaxed: a modal selector OR any candidate field becoming visible after
    the trigger click both count as interaction-confirmed — the semantic
    contract (field reachable after interaction, modal_trigger_label usable
    by the generator's form-open step injection) is what matters, not the
    literal dialog role attribute.
    """
    results: List[Dict[str, Any]] = []
    requires_interaction_elements = [
        e for e in elements_for_page if e.get("requires_interaction", False)
    ]
    # P-Fix-ModalCensusFallback: form_field elements invisible in the
    # first-pass probe are modal/wizard candidates even without the static
    # requires_interaction flag.
    invisible_form_fields: List[Dict[str, Any]] = []
    if probed:
        probed_invisible_ids = {
            r.get("element_id") for r in probed
            if isinstance(r, dict) and not r.get("visible")
        }
        seen_ids = {e.get("element_id") for e in requires_interaction_elements}
        for e in elements_for_page:
            if (
                (e.get("type") or e.get("element_type")) == "form_field"
                and e.get("element_id") in probed_invisible_ids
                and e.get("element_id") not in seen_ids
            ):
                invisible_form_fields.append(e)
    candidates = requires_interaction_elements + invisible_form_fields
    if not candidates:
        return results

    # Find a modal trigger button.
    trigger_label = ""
    trigger_clicked = False
    for text in MODAL_TRIGGER_TEXTS:
        try:
            btn = page.locator(f"button:has-text(\"{text}\")").first
            if await btn.count() > 0 and await btn.is_visible(timeout=PER_ELEMENT_TIMEOUT_MS):
                await btn.click(timeout=PER_ELEMENT_TIMEOUT_MS)
                trigger_label = text
                trigger_clicked = True
                break
        except PlaywrightError:
            continue

    if not trigger_clicked:
        # No trigger found — record all candidates as "modal not openable"
        # with visible_after_interaction=False.
        for element in candidates:
            results.append({
                "element_id": element.get("element_id", ""),
                "label": element.get("label", ""),
                "visible_after_interaction": False,
                "modal_opened": False,
                "modal_trigger_label": "",
            })
        return results

    # Wait for modal to open (max 3s).
    modal_opened = False
    try:
        await page.wait_for_selector(
            "[role=dialog], .ant-modal, .MuiDialog-root",
            timeout=MODAL_OPEN_WAIT_SEC * 1000,
        )
        modal_opened = True
    except PlaywrightError:
        modal_opened = False

    # P-Fix-ModalCensusFallback: in-page wizard views (Tailwind apps render
    # mode switches, not dialogs) never match the modal selectors above.
    # Interaction is confirmed if ANY candidate field becomes visible after
    # the trigger click — probe candidates regardless of modal_opened.
    if not modal_opened:
        await page.wait_for_timeout(500)

    # Re-probe candidate elements.
    for element in candidates:
        record: Dict[str, Any] = {
            "element_id": element.get("element_id", ""),
            "label": element.get("label", ""),
            "visible_after_interaction": False,
            "modal_opened": modal_opened,
            "modal_trigger_label": trigger_label,
        }
        try:
            locator = _build_element_locator(page, element)
            if await locator.count() > 0:
                record["visible_after_interaction"] = bool(
                    await locator.first.is_visible(timeout=PER_ELEMENT_TIMEOUT_MS)
                )
        except PlaywrightError:
            pass
        # A field visible after the trigger click confirms interaction even
        # when no dialog role was found (in-page wizard view).
        if record["visible_after_interaction"]:
            record["modal_opened"] = True
        results.append(record)

    # Close the modal (Esc key) — best-effort.
    try:
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(300)
    except PlaywrightError:
        pass

    return results


# ── DNA validation (spec §8.6) ──────────────────────────────────────────────

async def _validate_dna(page, elements_for_page: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Validate element_registry entries against runtime DOM (spec §8.6).

    For each element:
      - ``label_match`` — compare registry label with runtime DOM innerText
        (normalized). Mismatch indicates the registry label is stale.
      - ``element_type_match`` — verify form_field is actually
        ``<input>/<select>/<textarea>``.
      - ``table_column_match`` — query ``page.locator("th").all_inner_texts()``
        and compare with the page's table_column labels.

    Returns a list of DNA validation records (one per element with a mismatch).
    Elements that pass validation are NOT included (cleaner output).
    """
    # Pre-fetch runtime table headers for table_column_match (once per page).
    runtime_th_texts: List[str] = []
    try:
        th_locators = page.locator("th")
        if await th_locators.count() > 0:
            runtime_th_texts = await th_locators.all_inner_texts()
    except PlaywrightError:
        runtime_th_texts = []

    runtime_th_normalized = {_normalize_text(t) for t in runtime_th_texts if t.strip()}

    results: List[Dict[str, Any]] = []
    for element in elements_for_page:
        element_id = element.get("element_id", "")
        label = element.get("label", "")
        element_type = element.get("element_type", "")
        mismatch_detail: List[str] = []

        # label_match + element_type_match (only if element is reachable).
        try:
            locator = _build_element_locator(page, element)
            if await locator.count() > 0:
                first = locator.first
                # label_match
                try:
                    runtime_text = await first.inner_text(timeout=PER_ELEMENT_TIMEOUT_MS)
                    if _normalize_text(runtime_text) != _normalize_text(label) and label:
                        # Only flag mismatch if runtime text is non-empty and
                        # does not contain the label (some locators match
                        # containers whose innerText includes the label).
                        if _normalize_text(label) not in _normalize_text(runtime_text):
                            mismatch_detail.append(
                                f"label_match: registry={label!r} runtime={runtime_text[:80]!r}"
                            )
                except PlaywrightError:
                    pass
                # element_type_match (form_field only)
                if element_type == "form_field":
                    try:
                        tag = await first.evaluate("el => el.tagName.toLowerCase()")
                        if tag not in ("input", "select", "textarea"):
                            mismatch_detail.append(
                                f"element_type_match: registry=form_field runtime_tag={tag}"
                            )
                    except PlaywrightError:
                        pass
        except PlaywrightError:
            pass

        # table_column_match
        if element_type == "table_column" and label:
            if _normalize_text(label) not in runtime_th_normalized and runtime_th_normalized:
                mismatch_detail.append(
                    f"table_column_match: registry={label!r} not in runtime th={list(runtime_th_normalized)[:5]}"
                )

        if mismatch_detail:
            results.append({
                "element_id": element_id,
                "label": label,
                "dna_mismatch": True,
                "mismatch_detail": "; ".join(mismatch_detail),
                "runtime_columns_missing": [label] if element_type == "table_column" else [],
                "missing_columns": [label] if element_type == "table_column" else [],
            })
    return results


# ── Element registry grouping ───────────────────────────────────────────────

def _group_elements_by_page(element_registry: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Group element_registry entries by their ``page`` field.

    Returns a dict {page_name: [element_entry, ...]}.
    """
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for entry in element_registry:
        page_name = entry.get("page", "")
        if not page_name:
            continue
        groups.setdefault(page_name, []).append(entry)
    return groups


# ── Main entry point ────────────────────────────────────────────────────────

def _apply_live_label_writeback(output_dir: Path, inventory: Dict[str, Any]) -> int:
    """Heal stale registry labels from live DOM evidence (P-LabelLiveWriteback).

    For every probe record with ``label_match=False`` and a non-empty
    ``live_label``, rewrite the element_registry.json entry:
    ``label <- live_label`` and append a ``label_drift_history`` entry
    (kept capped at ``_LABEL_DRIFT_HISTORY_CAP``). Best-effort — a missing
    or unreadable registry yields 0 and never breaks the census.

    Runs AFTER the probe loop and BEFORE ``apply_census_refresh`` so the
    freshness gate diffs the HEALED registry against census confirmation
    keys built from the same live labels (see
    ``ontology_freshness_audit.census_confirmed_keys``).

    Returns:
        Number of healed registry entries (0 when nothing drifted).
    """
    registry_path = Path(output_dir) / "element_registry.json"
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("[Census] label writeback — registry read failed: %s", exc)
        return 0
    entries = registry.get("elements", []) if isinstance(registry, dict) else registry
    if not isinstance(entries, list):
        return 0
    by_id = {
        str(e.get("element_id") or ""): e
        for e in entries
        if isinstance(e, dict) and e.get("element_id")
    }
    probe_time = str((inventory or {}).get("probe_time") or "")
    healed = 0
    for page_rec in (inventory or {}).get("pages", {}).values():
        if not isinstance(page_rec, dict):
            continue
        elements = page_rec.get("elements")
        if not isinstance(elements, dict):
            continue
        for element_id, record in elements.items():
            if not isinstance(record, dict):
                continue
            if record.get("label_match") is not False:
                continue
            live_label = str(record.get("live_label") or "").strip()
            # NOTE: element_id is the KEY of the merged records dict — the
            # record payload itself does not carry an element_id field.
            entry = by_id.get(str(element_id or ""))
            if not live_label or entry is None:
                continue
            old_label = str(entry.get("label") or "")
            history = entry.setdefault("label_drift_history", [])
            history.append({"from": old_label, "to": live_label, "at": probe_time})
            del history[:-_LABEL_DRIFT_HISTORY_CAP]
            entry["label"] = live_label
            healed += 1
    if healed:
        try:
            registry_path.write_text(
                json.dumps(registry, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            logger.info(
                "[Census] label writeback — healed %d stale registry label(s) "
                "from live DOM evidence", healed,
            )
        except OSError as exc:
            logger.warning("[Census] label writeback — registry save failed: %s", exc)
            return 0
    return healed


async def run_census(
    config,
    element_registry: List[Dict[str, Any]],
    static_probe_results: Dict[str, Any],
    nav_menu_inventory: Dict[str, Any],
) -> Dict[str, Any]:
    """Run the Runtime Census Probe (Stage 1.7) — test-point enumerator.

    Launches a single Playwright browser session, logs in, and for each page:
    1. Enumerates interactive components as test_points (PRIMARY output —
       ``test_points.json``).
    2. Probes element visibility/enabled/modal state (backward-compat output
       — ``runtime_dom_inventory.json``).

    Both files are written to ``<output_dir>``. The return value is the
    runtime_dom_inventory dict (for backward compat with run_pipeline.py).
    The test_points.json is a side effect consumed by case_generator_v2.

    Args:
        config: ProjectConfig (uses ``project_name``, ``output_dir``, ``dashboard_url``).
        element_registry: List of element_registry entries (from Stage 1.6).
        static_probe_results: static_probe_results.json contents (for
            route_inventory + navigation_edges).
        nav_menu_inventory: nav_menu_inventory.json contents (for menu clicks).

    Returns:
        runtime_dom_inventory dict. If the probe was skipped (Playwright
        unavailable / credentials missing / login failed), returns an
        inventory with ``skipped=True`` and a ``skip_reason``.
    """
    project = config.project_name
    output_dir = config.output_dir

    # ── Fallback: Playwright not installed ────────────────────────────────
    if not PLAYWRIGHT_AVAILABLE:
        logger.warning(
            "[Stage 1.7] runtime_census — SKIPPED: Playwright not installed. "
            "Install with: pip install playwright && playwright install chromium"
        )
        inv = _empty_inventory(project, login_succeeded=False)
        inv["skip_reason"] = "playwright_not_installed"
        _write_inventory(inv, output_dir)
        tp = _empty_test_points(project, login_succeeded=False)
        tp["skip_reason"] = "playwright_not_installed"
        _write_test_points(tp, output_dir)
        return inv

    # ── Fallback: credentials missing ────────────────────────────────────
    # DealForce fix (2026-09-01): SSO apps behind a trust proxy don't need
    # HARNESS_LOGIN_USER/PASSWORD — either a saved storage_state.json (from
    # a previous successful login) or the IdP's remembered session carries
    # the authentication. Only skip when BOTH credentials are missing AND
    # no saved session exists.
    # ── Auth provider dispatch (spec migrate-census-probe-async Task 4.3) ──
    # Config-driven: "legacy" (default) keeps the historical behavior below;
    # "adapter_login" fetches DB credentials inside the harness login
    # strategy, so the env-credentials precheck must NOT gate it.
    provider = resolve_provider(project, int(getattr(config, "project_id", 0) or 0))
    legacy_auth = isinstance(provider, LegacyAuthProvider)
    user, password = _find_login_credentials()
    saved_session = (output_dir / "storage_state.json").exists()
    if legacy_auth and (not user or not password) and not saved_session:
        _print_missing_credentials_todo(project)
        inv = _empty_inventory(project, login_succeeded=False)
        inv["skip_reason"] = "credentials_missing"
        _write_inventory(inv, output_dir)
        tp = _empty_test_points(project, login_succeeded=False)
        tp["skip_reason"] = "credentials_missing"
        _write_test_points(tp, output_dir)
        return inv
    if legacy_auth and (not user or not password):
        logger.info(
            "[Census] credentials not set — relying on saved session/SSO "
            "(storage_state.json present)"
        )

    base_url = (config.dashboard_url or DEFAULT_BASE_URL).rstrip("/")
    # If dashboard_url is set, derive base_url from it (strip the /home path).
    if "/home" in base_url:
        base_url = base_url.split("/home")[0].rstrip("/")
    elif "/login" in base_url:
        base_url = base_url.split("/login")[0].rstrip("/")
    # login_url is a full URL — derive base from it if dashboard_url is empty.
    if config.login_url and not config.dashboard_url:
        base_url = config.login_url.split("/login")[0].rstrip("/")
    # Strip the query string (DealForce fix #2, 2026-09-01): dashboard_url
    # may carry view params (e.g. "…/dealforce-test/?view=dashboard"); keeping
    # them makes login_url = base + "/login" produce a nonsense URL
    # ("…?view=dashboard/login") and breaks direct-URL page navigation.
    base_url = base_url.split("?")[0].rstrip("/")

    elements_by_page = _group_elements_by_page(element_registry)
    navigation_edges_index = _navigation_edges_index(static_probe_results)

    # Guarded pages (live_ui_overrides): the deployed app may render a
    # client-side access guard instead of the page UI for the test account
    # (dealforce DictionaryPage/TeamsView/UsersView/RolesView). Detection is
    # best-effort — a load failure just disables guard-screen recording.
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            get_guarded_pages,
        )
        guarded_pages = get_guarded_pages(project)
    except Exception as exc:  # noqa: BLE001 — detection is observability only
        logger.debug("[Census] guarded_pages load failed: %s", exc)
        guarded_pages = {}

    # Matrix-only pages (permission matrix pages with NO registered
    # elements) are never probed by the registry-driven loop below — no
    # census record → no test points → no cases → a permanent page_coverage
    # gap (dealforce ExecSummaryView/GovernancePage/WinLossView had 0
    # registered elements, 2026-09-17). Probe them with an empty element
    # list: navigation + runtime-component enumeration still run, and the
    # discovered components give case_generator anchors. Sourcing from the
    # permission matrix (the same union scope the packager uses for its
    # coverage denominator) keeps overlay tools outside the pipeline scope
    # (e.g. CopilotPage) out of the census.
    try:
        from semantic_harness._00_config.permission_matrix.loader import (
            load_matrix,
        )
        _matrix = load_matrix(project)
        matrix_pages = [cell.page for cell in (_matrix.pages if _matrix else [])]
    except Exception as exc:  # noqa: BLE001 — probing is best-effort
        logger.debug("[Census] permission matrix load failed: {}", exc)
        matrix_pages = []
    extra_pages = [p for p in matrix_pages if p not in elements_by_page]
    if extra_pages:
        logger.info(
            "[Census] {} matrix page(s) without registered elements will be "
            "probed via runtime components: {}", len(extra_pages), extra_pages,
        )

    inventory: Dict[str, Any] = {
        "project": project,
        "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
        "login_succeeded": False,
        "pages": {},
        "skipped": False,
        "skip_reason": "",
    }
    # Test points collected across all pages (spec §2.2 B2 — test_points.json).
    all_test_points: List[Dict[str, Any]] = []

    probe_start = time.time()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            # Context storage-state injection comes from the auth seam
            # (spec Task 4.3): legacy mode returns the harness_login adapter
            # session or the saved storage_state.json; adapter_login mode
            # injects nothing (the in-context login owns authentication).
            provider.configure(
                base_url=base_url,
                static_probe_results=static_probe_results,
                output_dir=output_dir,
            )
            ctx_kwargs: Dict[str, Any] = {}
            storage_injection = provider.context_storage_state()
            if storage_injection:
                ctx_kwargs["storage_state"] = storage_injection
            context = await browser.new_context(**ctx_kwargs)
            page = await context.new_page()

            # ── Login (auth seam — spec migrate-census-probe-async) ─────
            # Legacy provider delegates to census_probe._login and saves the
            # storage state itself; adapter provider runs harness_login on
            # this page/context. Failure feeds the existing skip semantics
            # (artifacts still written, pipeline never interrupted).
            outcome = await provider.ensure_authenticated(page, context)
            login_ok = outcome.ok
            inventory["login_succeeded"] = login_ok
            if not login_ok:
                logger.warning(
                    "[Stage 1.7] runtime_census — SKIPPED: login failed "
                    "(check HARNESS_LOGIN_USER/HARNESS_LOGIN_PASSWORD + backend/frontend running)"
                )
                inventory["skipped"] = True
                inventory["skip_reason"] = census_skip_reason(outcome)
                tp = _empty_test_points(project, login_succeeded=False)
                tp["skip_reason"] = inventory["skip_reason"]
                _write_skip_artifacts(inventory, tp, output_dir)
                await browser.close()
                return inventory

            # ── Sidebar menu discovery (root-cause fix, census page-coverage
            # lock-in): the probe plan was registry ∪ permission-matrix only;
            # for external SUTs (flow_tms) both sources freeze at the one-off
            # manual bootstrap (5 top-level pages, no BFS). Discover the LIVE
            # sidebar menu once after login and merge it into the probe plan
            # so submenu pages (Term Base, Style Guides, Users, ...) get
            # probed instead of staying a permanent coverage gap.
            discovered_nav = await _discover_sidebar_menu(page)
            runtime_routes: Dict[str, str] = dict(discovered_nav["href_map"])
            # Merge discovered submenu grouping into the nav inventory used
            # for THIS run only (the input file stays untouched) so
            # _navigate_via_menu can expand parent groups before clicking.
            nav_menu_runtime = dict(nav_menu_inventory or {})
            if discovered_nav["dropdown_children"]:
                merged_children = dict(nav_menu_runtime.get("dropdown_children") or {})
                merged_children.update(discovered_nav["dropdown_children"])
                nav_menu_runtime["dropdown_children"] = merged_children
            if discovered_nav["dropdown_menus"]:
                merged_menus = list(nav_menu_runtime.get("dropdown_menus") or [])
                for _t in discovered_nav["dropdown_menus"]:
                    if _t not in merged_menus:
                        merged_menus.append(_t)
                nav_menu_runtime["dropdown_menus"] = merged_menus
            discovered_extra = [
                p for p in discovered_nav["pages"]
                if p not in elements_by_page and p not in extra_pages
            ]
            if discovered_extra:
                logger.info(
                    "[Census] %d discovered sidebar page(s) not in registry "
                    "will be probed: %s", len(discovered_extra), discovered_extra,
                )
            inventory["discovered_nav_menu"] = {
                "pages": discovered_nav["pages"],
                "href_map": runtime_routes,
                "dropdown_children": discovered_nav["dropdown_children"],
                "dropdown_menus": discovered_nav["dropdown_menus"],
            }

            # ── Probe each page ─────────────────────────────────────────
            # Probe plan: registry pages (with their registered elements)
            # first, then matrix-only pages and runtime-discovered sidebar
            # pages with an empty element list — for those, navigation +
            # runtime-component enumeration are the only evidence sources
            # (see extra_pages above).
            probe_plan: List[Any] = list(elements_by_page.items())
            probe_plan.extend((page_name, []) for page_name in extra_pages)
            probe_plan.extend((page_name, []) for page_name in discovered_extra)
            for page_name, elements_for_page in probe_plan:
                # Total probe timeout guard (spec — 5 min max).
                if time.time() - probe_start > TOTAL_PROBE_TIMEOUT_SEC:
                    logger.warning(
                        "[Stage 1.7] runtime_census — total probe timeout reached (%ds), "
                        "stopping early (partial inventory saved)",
                        TOTAL_PROBE_TIMEOUT_SEC,
                    )
                    break

                nav_ok, url_after_nav = await _navigate_to_page(
                    page, page_name, nav_menu_runtime,
                    navigation_edges_index, static_probe_results, base_url,
                    project, runtime_routes,
                )
                # Record the REAL navigation URL (DealForce fix, 2026-09-02):
                # prefer the URL captured right after navigation (page.url
                # post-nav — SPA routes may differ from the goto URL); fall
                # back to the page's current URL. The previous fake
                # concatenation f"{base_url}/{page_name.lower()}" never
                # corresponded to an actual route.
                page_record: Dict[str, Any] = {
                    "url": url_after_nav or (page.url or ""),
                    "spa_url_after_nav": url_after_nav,
                    "loading_state": "ready",
                    "elements": {},
                }
                if not nav_ok:
                    page_record["loading_state"] = "context_missing"
                    inventory["pages"][page_name] = page_record
                    # Still enumerate test_points from static registry (no
                    # runtime state) so case_generator knows they exist.
                    page_test_points = _enumerate_test_points_from_registry(
                        page_name, elements_for_page, [],
                    )
                    all_test_points.extend(page_test_points)
                    continue

                loading_state = await _wait_for_content_ready(page, timeout=PER_PAGE_TIMEOUT_SEC)
                page_record["loading_state"] = loading_state
                if loading_state == "loading_timeout":
                    # Per spec §8.3 — record loading_timeout, skip element
                    # probing. EXCEPTION (guarded_ui_noaccess, 2026-09-17):
                    # a client-side guard screen keeps the network busy
                    # (app long-poll) so networkidle never settles — the
                    # guard is a TERMINAL client-side state, not page
                    # loading (dealforce DictionaryPage live recheck:
                    # guard visible, inputs=0, networkidle times out).
                    # Detect the guard before giving up on the page.
                    timeout_guard = await _detect_guard_screen(
                        page, page_name, guarded_pages)
                    if timeout_guard:
                        page_record.update(timeout_guard)
                        logger.info(
                            "[Census] page %r renders guard screen %r after "
                            "loading_timeout — recording guarded state "
                            "(probe account cannot see the page UI)",
                            page_name, timeout_guard["guard_title"],
                        )
                        inventory["pages"][page_name] = page_record
                        page_test_points = _enumerate_test_points_from_registry(
                            page_name, elements_for_page, [],
                        )
                        all_test_points.extend(page_test_points)
                        continue
                    inventory["pages"][page_name] = page_record
                    # Still enumerate test_points from static registry (no
                    # runtime state) — page state is uncertain, not absent.
                    page_test_points = _enumerate_test_points_from_registry(
                        page_name, elements_for_page, [],
                    )
                    all_test_points.extend(page_test_points)
                    continue

                # Guard-screen detection (guarded_ui_noaccess): when the app
                # renders "No access to …" instead of the page UI, record the
                # guarded state on the page record. Element probing still
                # runs (truthful count=0 records) so the reliability audit's
                # math stays consistent; the audit classifies the page as
                # ``guarded`` (truthful zero) instead of ``unreliable``.
                guard = await _detect_guard_screen(page, page_name, guarded_pages)
                if guard:
                    page_record.update(guard)
                    logger.info(
                        "[Census] page %r renders guard screen %r — recording "
                        "guarded state (probe account cannot see the page UI)",
                        page_name, guard["guard_title"],
                    )

                # Probe elements (visible/enabled/count/in_modal).
                probed = await _probe_elements(page, elements_for_page)
                # Probe modal-interaction elements (visible_after_interaction).
                # P-Fix-ModalCensusFallback: pass first-pass results so
                # invisible form_fields are re-probed after the trigger click.
                modal_probed = await _probe_modal_elements(
                    page, elements_for_page, nav_menu_inventory, probed=probed,
                )
                # DNA validation (label/type/column match).
                dna_records = await _validate_dna(page, elements_for_page)
                dna_by_id = {r["element_id"]: r for r in dna_records}

                # Merge into page_record.elements keyed by element_id.
                # Build a quick lookup for modal records by element_id.
                modal_by_id = {r["element_id"]: r for r in modal_probed}
                for rec in probed:
                    element_id = rec["element_id"]
                    merged: Dict[str, Any] = {
                        "label": rec["label"],
                        "visible": rec["visible"],
                        "enabled": rec["enabled"],
                        "count": rec["count"],
                        "in_modal": rec["in_modal"],
                        "dna_mismatch": False,
                        "mismatch_detail": "",
                    }
                    # P-LabelLiveWriteback: keep the live-label evidence in
                    # the inventory so the freshness gate + writeback can
                    # consume it.
                    merged["live_label"] = rec.get("live_label", "")
                    merged["label_match"] = rec.get("label_match")
                    if element_id in modal_by_id:
                        modal_rec = modal_by_id[element_id]
                        merged["visible_after_interaction"] = modal_rec.get(
                            "visible_after_interaction", False
                        )
                        merged["modal_opened"] = modal_rec.get("modal_opened", False)
                        merged["modal_trigger_label"] = modal_rec.get("modal_trigger_label", "")
                    if element_id in dna_by_id:
                        dna_rec = dna_by_id[element_id]
                        merged["dna_mismatch"] = True
                        merged["mismatch_detail"] = dna_rec.get("mismatch_detail", "")
                        merged["runtime_columns_missing"] = dna_rec.get("missing_columns", [])
                    page_record["elements"][element_id] = merged

                # ── Test-point enumeration (spec §2.2 B2) ─────────────────
                # Transform element_registry entries + probed runtime states
                # into test_points with {page, label, selector, type,
                # action_verb, container_type}. Skip unexecutable test points
                # best-effort (empty-state / permission-gated / read-only).
                page_test_points = _enumerate_test_points_from_registry(
                    page_name, elements_for_page, probed,
                )
                # Best-effort: probe for additional interactive components on
                # the page DOM not in element_registry (buttons, links, tabs).
                runtime_components = await _enumerate_runtime_components(page)
                for rc in runtime_components:
                    rc["page"] = page_name
                page_test_points.extend(runtime_components)
                # Phase 1 deep enumeration (ADR hybrid case-path): read-only
                # sweep for structural elements the registry lacks. Stored on
                # the page record (consumed by the precheck identity gate via
                # load_trusted_sources) AND merged into test_points with a
                # per-page (label, type) dedup against the inner-text sweep.
                deep_elements = await _enumerate_runtime_deep_elements(page)
                page_record["runtime_elements"] = deep_elements
                seen_tp = {
                    ((tp.get("label") or "").strip(), tp.get("type") or "")
                    for tp in page_test_points
                }
                for de in deep_elements:
                    key = (de["label"], de["kind"])
                    if key in seen_tp:
                        continue
                    seen_tp.add(key)
                    page_test_points.append({
                        "page": page_name,
                        "label": de["label"],
                        "selector": "",
                        "type": de["kind"],
                        "action_verb": _infer_action_verb(de["label"], de["kind"]),
                        "container_type": "",
                        "runtime_discovered": True,
                    })
                all_test_points.extend(page_test_points)

                inventory["pages"][page_name] = page_record

            await browser.close()
    except PlaywrightError as exc:
        logger.warning("[Stage 1.7] runtime_census — Playwright error: %s. "
                       "Saving partial inventory.", exc)
        inventory["skipped"] = True
        inventory["skip_reason"] = f"playwright_error: {exc}"

    duration = time.time() - probe_start
    inventory["duration_sec"] = round(duration, 2)
    _write_inventory(inventory, output_dir)

    # ── P2-A ontology freshness: last_seen_census maintenance (spec 5.1) ──
    # Stamp registry elements this census CONFIRMED with last_seen_census so
    # the ontology_audit gate (pipeline stage before case_generator) can
    # detect registry staleness. Best-effort — never breaks the census; the
    # audit stage refreshes again on the pass path (idempotent, same
    # probe_time).
    if not inventory.get("skipped") and inventory.get("login_succeeded"):
        # P-LabelLiveWriteback: heal drifted registry labels FIRST so the
        # freshness gate below diffs the healed registry against census
        # confirmation keys built from the same live labels.
        try:
            _healed = _apply_live_label_writeback(output_dir, inventory)
            if _healed:
                logger.info(
                    "[Census] label writeback — %d registry label(s) updated "
                    "from live DOM", _healed,
                )
        except Exception as _lw_exc:  # noqa: BLE001 — observability only
            logger.debug("[Census] label writeback skipped: %s", _lw_exc)
        try:
            from semantic_harness._35_audit.ontology_freshness_audit import (
                apply_census_refresh,
            )
            _refreshed = apply_census_refresh(output_dir, inventory)
            if _refreshed:
                logger.info(
                    "[Census] last_seen_census refreshed on %d confirmed "
                    "element(s)", _refreshed,
                )
        except Exception as _ls_exc:  # noqa: BLE001 — observability only
            logger.debug(
                "[Census] last_seen_census refresh skipped: %s", _ls_exc,
            )

    # ── Write test_points.json (PRIMARY output — spec §2.2 B2) ────────────
    # test_points.json is the primary output of the rewritten census. It's
    # consumed by case_generator_v2 (Task 6) as the primary input. When the
    # probe is skipped or partial, test_points may be empty — case_generator
    # falls back to route_inventory (backward compat).
    # B1 fix (2026-09-02): drop global chrome elements (sidebar/header nav
    # present on >= 80% of pages) before writing — they are navigation, not
    # page functionality, and previously duplicated 16-18x across pages.
    all_test_points = _dedup_global_elements(all_test_points)
    test_points_data = _empty_test_points(
        project, login_succeeded=inventory["login_succeeded"],
    )
    test_points_data["test_points"] = all_test_points
    test_points_data["total_test_points"] = len(all_test_points)
    test_points_data["skipped"] = inventory["skipped"]
    test_points_data["skip_reason"] = inventory["skip_reason"]
    test_points_data["duration_sec"] = round(duration, 2)
    _write_test_points(test_points_data, output_dir)

    pages_probed = sum(1 for p in inventory["pages"].values() if p.get("elements"))
    logger.info(
        "[Stage 1.7] runtime_census — OK (%.1fs): login=%s, pages=%d, pages_with_elements=%d, "
        "test_points=%d",
        duration, inventory["login_succeeded"], len(inventory["pages"]),
        pages_probed, len(all_test_points),
    )
    return inventory


def _write_inventory(inventory: Dict[str, Any], output_dir: Path) -> None:
    """Write runtime_dom_inventory.json to ``<output_dir>``."""
    if not output_dir:
        return
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "runtime_dom_inventory.json"
    output_path.write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("[Stage 1.7] runtime_census — inventory written to %s", output_path)


def _write_skip_artifacts(
    inventory: Dict[str, Any],
    test_points_data: Dict[str, Any],
    output_dir: Path,
) -> None:
    """Write skip-state artifacts WITHOUT clobbering a previous good census.

    Transient probe failures (remote frontend slow / login timeout) must not
    overwrite a previous good runtime_dom_inventory.json / test_points.json
    with empty files (2026-09-17: two dealforce runs clobbered a good census
    during a network slow period — the reliability audit and packager then
    read an empty census and silently change element_coverage semantics).
    """
    if inventory.get("pages"):
        _write_inventory(inventory, output_dir)
        _write_test_points(test_points_data, output_dir)
        return
    inv_path = Path(output_dir) / "runtime_dom_inventory.json"
    keep = False
    try:
        old = json.loads(inv_path.read_text(encoding="utf-8"))
        keep = bool((old or {}).get("pages"))
    except (OSError, json.JSONDecodeError):
        pass
    if keep:
        logger.warning(
            "[Census] run probed 0 pages (skip_reason=%r) — KEEPING previous "
            "census artifacts at %s", inventory.get("skip_reason"), inv_path,
        )
        return
    _write_inventory(inventory, output_dir)
    _write_test_points(test_points_data, output_dir)


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> None:
    """CLI entry point: run the census probe standalone for a project."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Runtime Census Probe (Stage 1.7) — lightweight DOM census",
    )
    parser.add_argument("--project", required=True, help="Project name (e.g. testing_coworker)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    # Load inputs (produced by upstream stages).
    element_registry_path = config.output_dir / "element_registry.json"
    static_probe_path = config.output_dir / "static_probe_results.json"
    nav_menu_path = config.output_dir / "nav_menu_inventory.json"

    if not static_probe_path.exists():
        raise FileNotFoundError(f"static_probe_results.json not found: {static_probe_path}")
    if not nav_menu_path.exists():
        raise FileNotFoundError(f"nav_menu_inventory.json not found: {nav_menu_path}")

    # element_registry.json may be either a list or a dict with "elements" key.
    # Tolerate a missing file (parity with the run_pipeline census stage):
    # external-SUT projects (e.g. flow_tms) never produce one — the census
    # then runs login + navigation census only.
    element_registry: List[Dict[str, Any]] = []
    if element_registry_path.exists():
        element_registry = json.loads(element_registry_path.read_text(encoding="utf-8"))
        if isinstance(element_registry, dict):
            element_registry = element_registry.get("elements", [])
    else:
        logger.info(
            "element_registry.json not found (%s) — census will run "
            "login + navigation only", element_registry_path,
        )
    static_probe_results = json.loads(static_probe_path.read_text(encoding="utf-8"))
    nav_menu_inventory = json.loads(nav_menu_path.read_text(encoding="utf-8"))

    asyncio.run(run_census(config, element_registry, static_probe_results, nav_menu_inventory))


if __name__ == "__main__":
    main()
