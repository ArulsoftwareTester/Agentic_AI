"""Appium page_source census probe — Stage 2 runtime_census (app platform branch).

Spec ``adapt-appium-to-harness`` Task 3 (design doc: 决策 1 + G8-B). The Web
census (``census_probe.py``) launches Playwright and probes the DOM; the app
platform has no browser, so this probe drives an Appium session instead:
per mobile page manifest entry → (optional) deep-link navigation →
``GET /session/{sid}/source`` dump → XML parse → census artifacts.

Isomorphic outputs (same field structure as the Web census writers —
``census_probe._write_inventory`` / ``_write_test_points``):
  - ``runtime_dom_inventory.json``:
    {project, probe_time, login_succeeded, pages, skipped, skip_reason,
     duration_sec, execution_engine}
  - ``test_points.json``:
    {project, probe_time, login_succeeded, total_test_points,
     test_points: [{page, label, selector, type, action_verb, container_type}],
     skipped, skip_reason, duration_sec, execution_engine}
The single documented difference: top-level ``execution_engine: "appium"``
(the Web census has no such key).

Failure philosophy: for an app project the census IS the Phase-1/2 semantic
input source (design doc 决策 1), so failures are LOUD — a missing
``mobile_pages.json`` or an unreachable Appium server raises
:class:`AppiumCensusError` (converted to StageError by run_pipeline). This
probe never silently writes an empty artifact.

No-device mode: point ``FAKE_APPIUM_URL`` at
``tests/appium_server/fake_appium_server.FakeAppiumServer`` (or any Appium
W3C-compatible stub) — server URL resolution order:
``FAKE_APPIUM_URL`` > ``APPIUM_SERVER_URL`` > ``http://127.0.0.1:4723``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._12_runtime_probe.census_probe import (
    _dedup_global_elements,
    _infer_action_verb,
)

logger = logging.getLogger(__name__)


class AppiumCensusError(Exception):
    """Raised when the Appium census cannot run (loud failure — no empty artifacts).

    Covers: mobile page manifest missing/empty, Appium server unreachable,
    session creation failure. Converted to StageError by run_pipeline.
    """


DEFAULT_APPIUM_SERVER_URL = "http://127.0.0.1:4723"
SESSION_TIMEOUT_SEC = 30.0
MOBILE_PAGES_FILENAME = "mobile_pages.json"


def resolve_appium_server_url() -> str:
    """Resolve the Appium server URL: FAKE_APPIUM_URL > APPIUM_SERVER_URL > default.

    FAKE_APPIUM_URL wins so the no-device fake-server mode is always
    reachable even when a real APPIUM_SERVER_URL is also configured.
    """
    return (
        os.environ.get("FAKE_APPIUM_URL", "").strip()
        or os.environ.get("APPIUM_SERVER_URL", "").strip()
        or DEFAULT_APPIUM_SERVER_URL
    )


def _default_capabilities(platform_num: int) -> Dict[str, Any]:
    """Default W3C capabilities, mirroring appium_manager._create_driver.

    platform_num: 1 = Android (uiautomator2, lowercase per hard constraint),
    2 = iOS (XCUITest). No ``app`` capability — the census drives an already
    installed app; fake-server mode ignores capabilities entirely.
    """
    if platform_num == 2:
        return {"platformName": "iOS", "automationName": "XCUITest"}
    return {"platformName": "Android", "automationName": "uiautomator2"}


def _load_mobile_pages(
    config: Any,
    pages: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Load the mobile page manifest (design doc 决策 1: notes/<p>/harness/mobile_pages.json).

    Accepts either ``{"pages": [...]}`` or a bare list. Each entry is
    normalized to ``{"page": str, "deep_link": str}`` — ``deep_link`` is
    optional (pages without one are censused at the launch state).
    """
    if pages is None:
        manifest_path = Path(config.output_dir) / MOBILE_PAGES_FILENAME
        if not manifest_path.exists():
            raise AppiumCensusError(
                f"app project census requires a page manifest at {manifest_path} "
                f"(missing — write {MOBILE_PAGES_FILENAME} as "
                '{"pages": [{"page": "Login", "deep_link": "app://login"}]})'
            )
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise AppiumCensusError(
                f"failed to read {manifest_path}: {exc}"
            ) from exc
    else:
        raw = pages

    entries_raw = raw.get("pages", []) if isinstance(raw, dict) else raw
    if not isinstance(entries_raw, list) or not entries_raw:
        raise AppiumCensusError(
            f"{MOBILE_PAGES_FILENAME} has no pages — refusing to produce an "
            "empty census artifact (app projects have no static source probe)"
        )

    normalized: List[Dict[str, Any]] = []
    for i, entry in enumerate(entries_raw):
        if not isinstance(entry, dict) or not str(entry.get("page") or "").strip():
            logger.warning(
                "[AppiumCensus] mobile page entry #%d has no 'page' name — skipped", i,
            )
            continue
        normalized.append({
            "page": str(entry.get("page")).strip(),
            "deep_link": str(entry.get("deep_link") or "").strip(),
        })
    if not normalized:
        raise AppiumCensusError(
            f"{MOBILE_PAGES_FILENAME} contains no usable page entries — "
            "refusing to produce an empty census artifact"
        )
    return normalized


# ── page_source XML parsing ─────────────────────────────────────────────────

# class attribute (lowercased substring) → test_point type. Mobile counterpart
# of census_probe.ELEMENT_TYPE_TO_TEST_POINT_TYPE; unmapped interactive nodes
# fall back to "input" (same default as the Web census).
_CLASS_TO_TEST_POINT_TYPE: List[Tuple[str, str]] = [
    ("button", "button"),
    ("edittext", "input"),
    ("textfield", "input"),
    ("searchview", "filter"),
    ("checkbox", "select"),
    ("radiobutton", "select"),
    ("switch", "select"),
    ("toggle", "select"),
    ("spinner", "select"),
    ("tab", "tab"),
]

# Classes always worth recording even without a label/resource-id.
_INTERACTIVE_CLASS_MARKERS = ("button", "edittext", "textfield", "checkbox",
                              "radiobutton", "switch", "toggle", "spinner", "tab")


def _classify_node_class(node_class: str) -> str:
    """Map a mobile widget class to a Web-census-compatible test_point type."""
    lc = (node_class or "").lower()
    for marker, tp_type in _CLASS_TO_TEST_POINT_TYPE:
        if marker in lc:
            return tp_type
    return "input"


def _build_mobile_selector(
    *, content_desc: str, resource_id: str, label: str,
) -> str:
    """Build a mobile locator hint (same 'strategy=value' hint role as the
    Web census's CSS hints — resolution happens at execution time).

    Strategy names follow appium_executor's locator vocabulary
    (accessibility_id / id); uiautomator2-related strategy stays lowercase.
    """
    if content_desc:
        return f'accessibility_id="{content_desc}"'
    if resource_id:
        return f'id="{resource_id}"'
    if label:
        return f'text="{label}"'
    return ""


def _parse_page_source(
    page: str,
    xml_text: str,
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Parse one page_source XML dump into (elements, test_points).

    Isomorphic with the Web census record shapes:
      - elements: {element_key: {label, visible, enabled, count, in_modal}}
        (page_source nodes exist in the hierarchy → visible=True; ``enabled``
        attr honored when present; mobile dumps carry no modal info).
      - test_points: [{page, label, selector, type, action_verb,
        container_type}] — same keys as census_probe._build_test_point.
    Duplicate (label, selector) pairs within a page (nested nodes repeating
    the parent's text) are collapsed.
    """
    elements: Dict[str, Dict[str, Any]] = {}
    test_points: List[Dict[str, Any]] = []
    seen: set = set()
    generic_seq = 0

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise AppiumCensusError(f"page_source XML parse failed: {exc}") from exc

    for node in root.iter():
        attrs = node.attrib
        if not attrs:
            continue
        text = (attrs.get("text") or "").strip()
        content_desc = (attrs.get("content-desc") or "").strip()
        resource_id = (attrs.get("resource-id") or "").strip()
        node_class = (attrs.get("class") or "").strip()
        label = text or content_desc
        lc_class = node_class.lower()
        interactive = any(m in lc_class for m in _INTERACTIVE_CLASS_MARKERS)
        # Keep labeled nodes + interactive widgets; drop bare containers.
        if not label and not resource_id and not interactive:
            continue

        if resource_id:
            element_key = resource_id
        elif label:
            element_key = f"{node_class or 'node'}#{len(elements)}::{label}"
        else:
            generic_seq += 1
            element_key = f"{node_class or 'node'}#{generic_seq}"

        if element_key in elements:
            continue

        enabled_attr = (attrs.get("enabled") or "").strip().lower()
        enabled = enabled_attr not in ("false", "0")
        elements[element_key] = {
            "label": label,
            "visible": True,
            "enabled": enabled,
            "count": 1,
            "in_modal": False,
        }

        tp_type = _classify_node_class(node_class)
        selector = _build_mobile_selector(
            content_desc=content_desc, resource_id=resource_id, label=label,
        )
        # test_points enumerate INTERACTIVE components only (same spirit as
        # the Web census's element_registry-driven enumeration) — bare
        # container nodes stay in the element records but produce no
        # test_point. Labeled/interactive-only, deduped per page.
        if not label and not interactive:
            continue
        dedup_key = (label, selector)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        test_points.append({
            "page": page,
            "label": label,
            "selector": selector,
            "type": tp_type,
            "action_verb": _infer_action_verb(label, tp_type),
            "container_type": "",
        })

    return elements, test_points


# ── Output writers (isomorphic with census_probe._write_inventory/_write_test_points) ──

def _write_json(payload: Dict[str, Any], output_dir: Path, filename: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


# ── Appium REST client import (src/ package, defensive path fallback) ──────

def _import_rest_client():
    """Import AppiumRestClient/AppiumRestError from src/appium_server.

    Primary: ``appium_server.appium_rest_client`` (src/ on sys.path — the
    normal case under pytest via tests/conftest.py and under the MCP server).
    Fallback: resolve ``<repo>/src`` relative to this file for pipeline runs
    that only put ``scripts/`` on sys.path.
    """
    try:
        from appium_server.appium_rest_client import AppiumRestClient, AppiumRestError
        return AppiumRestClient, AppiumRestError
    except ImportError:
        import sys
        src_root = Path(__file__).resolve().parents[3] / "src"
        if str(src_root) not in sys.path:
            sys.path.insert(0, str(src_root))
        from appium_server.appium_rest_client import AppiumRestClient, AppiumRestError
        return AppiumRestClient, AppiumRestError


async def _probe_all_pages(
    client: Any,
    page_list: List[Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Dump + parse page_source for every manifest entry (one Appium session).

    Deep-link navigation is best-effort: ``mobile: deepLink`` execute-script
    (real Appium navigates the app; the fake server accepts it as a no-op).
    A navigation error never aborts the census — the current screen's source
    is still dumped and the failure is logged.
    """
    pages: Dict[str, Dict[str, Any]] = {}
    all_test_points: List[Dict[str, Any]] = []
    for entry in page_list:
        page_name = entry["page"]
        deep_link = entry.get("deep_link", "")
        if deep_link:
            try:
                await client.execute_script(
                    "mobile: deepLink", {"url": deep_link},
                )
            except Exception as exc:  # noqa: BLE001 — best-effort navigation
                logger.warning(
                    "[AppiumCensus] deep_link %r failed on page %r (%s) — "
                    "dumping current screen",
                    deep_link, page_name, exc,
                )
        try:
            xml_text = await client.page_source()
        except Exception as exc:
            raise AppiumCensusError(
                f"page_source dump failed for page {page_name!r}: {exc}"
            ) from exc
        elements, page_test_points = _parse_page_source(page_name, xml_text)
        pages[page_name] = {
            "url": deep_link or "app://launch",
            "spa_url_after_nav": "",
            "loading_state": "ready",
            "elements": elements,
        }
        all_test_points.extend(page_test_points)
        logger.info(
            "[AppiumCensus] page %r — %d elements, %d test_points",
            page_name, len(elements), len(page_test_points),
        )
    return pages, all_test_points


def run_appium_census(
    config: Any,
    *,
    server_url: str = "",
    platform_num: int = 1,
    capabilities: Optional[Dict[str, Any]] = None,
    pages: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run the Appium page_source census for an app project (Stage 2 app branch).

    Per mobile page manifest entry: deep-link navigation (best-effort) →
    page_source dump → XML parse → census records.

    Args:
        config: ProjectConfig (uses ``project_name`` + ``output_dir``).
        server_url: Explicit Appium server URL; empty → resolve_appium_server_url().
        platform_num: 1 = Android, 2 = iOS (capability defaults mirror
            appium_manager._create_driver).
        capabilities: Extra W3C capabilities merged on top of the defaults.
        pages: Optional in-memory page manifest override (bypasses
            ``mobile_pages.json``; same normalization rules).

    Returns:
        runtime_dom_inventory dict (isomorphic with the Web census, plus
        ``execution_engine: "appium"``). Writes both artifact files into
        ``config.output_dir``.

    Raises:
        AppiumCensusError: Missing/empty page manifest, server unreachable,
            session creation failure, or page_source dump/parse failure —
            LOUD failures (run_pipeline converts them to StageError).
    """
    AppiumRestClient, _AppiumRestError = _import_rest_client()

    project = config.project_name
    output_dir = Path(config.output_dir)
    resolved_server = (server_url or "").strip() or resolve_appium_server_url()
    caps = {**_default_capabilities(platform_num), **(capabilities or {})}
    page_list = _load_mobile_pages(config, pages)

    started = datetime.now(timezone.utc).astimezone().isoformat()
    probe_start = time.time()

    async def _session() -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
        client = await AppiumRestClient.create_session(
            resolved_server, caps, timeout=SESSION_TIMEOUT_SEC,
        )
        try:
            return await _probe_all_pages(client, page_list)
        finally:
            try:
                await client.delete_session()
            except Exception as exc:  # noqa: BLE001 — cleanup best-effort
                logger.warning("[AppiumCensus] delete_session failed: %s", exc)

    try:
        pages_records, all_test_points = asyncio.run(_session())
    except AppiumCensusError:
        raise
    except Exception as exc:
        raise AppiumCensusError(
            f"Appium census failed against {resolved_server} "
            f"(set FAKE_APPIUM_URL to the fake server for no-device runs): {exc}"
        ) from exc

    duration = time.time() - probe_start

    # Isomorphic with census_probe._write_inventory's schema (+ execution_engine).
    inventory: Dict[str, Any] = {
        "project": project,
        "probe_time": started,
        "login_succeeded": True,  # mobile 登录态由 capabilities 承载（G12）——session 创建成功即入口可达
        "pages": pages_records,
        "skipped": False,
        "skip_reason": "",
        "duration_sec": round(duration, 2),
        "execution_engine": "appium",
    }
    _write_json(inventory, output_dir, "runtime_dom_inventory.json")

    # Isomorphic with census_probe._write_test_points's schema (+ execution_engine).
    all_test_points = _dedup_global_elements(all_test_points)
    test_points_data: Dict[str, Any] = {
        "project": project,
        "probe_time": started,
        "login_succeeded": True,
        "total_test_points": len(all_test_points),
        "test_points": all_test_points,
        "skipped": False,
        "skip_reason": "",
        "duration_sec": round(duration, 2),
        "execution_engine": "appium",
    }
    _write_json(test_points_data, output_dir, "test_points.json")

    logger.info(
        "[Stage 2] runtime_census — Appium census OK (%.1fs): server=%s, "
        "pages=%d, test_points=%d",
        duration, resolved_server, len(pages_records), len(all_test_points),
    )
    return inventory
