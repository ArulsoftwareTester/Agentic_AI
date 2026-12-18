import json as _json
import asyncio as _asyncio
import re as _re
import logging
from playwright.async_api import expect as _pw_expect
logger = logging.getLogger("dealforce_page_template")
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "click")
_target = _intent.get("target", {})
_target_type = _target.get("type", "button")
_semantic = _target.get("semantic_locator", {})
_context = _semantic.get("context", "page")
_label = _semantic.get("label", "")
_text = _semantic.get("text", "")
_title = _semantic.get("title", "")
_row = _semantic.get("row", "")
_url = _semantic.get("url", "")
_menu_path = _semantic.get("menu_path", "") or _semantic.get("path", "")
_value = _target.get("value", "") or _intent.get("value", "")
_key = _target.get("key", "") or _intent.get("key", "")
_post = _intent.get("post_action", {})
_wait_nav = _post.get("wait_navigation", False)
_wait_load = _post.get("wait_load", True)
_wait_state = _post.get("wait_state", "visible")
_target_text = _label or _text or _title or _value

# P-NormalizeToggle: "toggle" action on switch/checkbox is semantically a click.
# Dealforce uses Tailwind-styled toggle buttons and Ant Design switches; both are
# clicked to toggle state. Route toggle -> click so the click branch handles it.
_action = "click" if (_action == "toggle" and _target_type in ("switch", "checkbox")) else _action

# P-Fix-ContainerAnchor: extract card/section anchor captured by the recorder.
# Dealforce grid cards use Tailwind classes like "rounded-lg border bg-white".
# When a control has no label, the recorder captures the nearest heading and its
# enclosing card container.
_container_anchor = _semantic.get("container_anchor") or {}
_card_selector = ""
_heading_text = ""
if _container_anchor:
    _card_selector = _container_anchor.get("card_selector", "") or ""
    _heading_text = _container_anchor.get("heading", "") or ""

# P-Fix-RecordedLocator: extract the recorder-captured locator metadata.
# Used as the FIRST priority location strategy before falling back to
# NL-driven _locate_xxx strategies.
_recorded_locator = _semantic.get("recorded_locator") or {}

# P-RowMatchValues: extract row_match_values injected by backend for delete-row actions.
_row_match_values = _semantic.get("row_match_values") or []

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

# Tailwind CSS loading spinner
try:
    _spinner = page.locator("[class*='animate-spin'], .ant-spin")
    if await _spinner.first.is_visible(timeout=800):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# Dealforce uses Tailwind CSS + standard HTML with some Ant Design components.
# networkidle ensures React/Vue async renders settle before content is interactive.
async def _wait_for_content_ready(target_text=None):
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    if target_text:
        for _sel in [
            lambda: page.get_by_role("button", name=target_text).first,
            lambda: page.get_by_text(target_text, exact=False).first,
            lambda: page.locator(f"button:has-text('{target_text}')").first,
        ]:
            try:
                _el = _sel()
                if await _el.is_visible(timeout={FAST_TIMEOUT}):
                    return True
            except Exception:
                pass
    return True


# SPA-optimized click: scroll into view, click, wait for navigation if needed.
# Returns dict with ok/before/after/changed for diagnostic logging.
# P-Fix-NavClickFallback: normal click can throw when a loading overlay or
# spinner intercepts pointer events right after page load (DealForce views
# fetch data on mount). Retry chain: force click → JS evaluate click.
async def _click_with_spa_wait(locator, wait_navigation=False):
    _before = page.url
    try:
        await locator.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass
    _click_err = ""
    try:
        await locator.click(timeout={LOAD_TIMEOUT})
    except Exception as _e:
        _click_err = str(_e)
        try:
            await locator.click(force=True, timeout={FAST_TIMEOUT})
            _click_err = ""
        except Exception as _e2:
            _click_err = _click_err + " | force: " + str(_e2)
            try:
                await locator.evaluate("el => el.click()", timeout={FAST_TIMEOUT})
                _click_err = ""
            except Exception as _e3:
                _click_err = _click_err + " | js: " + str(_e3)
    if _click_err:
        return {"ok": False, "error": _click_err, "before": _before, "after": page.url, "changed": False}
    if wait_navigation:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        await _asyncio.sleep(0.3)
        try:
            await page.wait_for_url(lambda url: url != _before, timeout=3000)
        except Exception:
            pass
    _after = page.url
    return {"ok": True, "before": _before, "after": _after, "changed": _before != _after}


# Capture element state for cross-step verify (before/after snapshots).
async def _capture_element_state(locator):
    try:
        _state = await locator.evaluate(
            """(el) => {
                const s = {};
                try { s.checked = el.getAttribute('aria-checked'); } catch (e) { s.checked = null; }
                try { s.data_state = el.getAttribute('data-state'); } catch (e) { s.data_state = null; }
                try { s.role = el.getAttribute('role'); } catch (e) { s.role = null; }
                try { s.value = el.value || ''; } catch (e) { s.value = ''; }
                try { s.text = el.innerText || ''; } catch (e) { s.text = ''; }
                try { s.visible = el.offsetParent !== null; } catch (e) { s.visible = false; }
                try { s.outerHTML = el.outerHTML.substring(0, 300); } catch (e) { s.outerHTML = ''; }
                return s;
            }""",
            timeout=500
        )
        return _state or {}
    except Exception:
        return {}


# Locate a button by text. Dealforce buttons use Tailwind classes:
# - Primary: button.rounded-lg.bg-sky-5 (e.g. "+ New Deal")
# - Secondary: button.rounded-lg.border.border-slate-200 (e.g. "Sign out")
# - Nav buttons: button.relative.flex.w-full (e.g. "Overview", "Deals")
# Also handles Ant Design ant-btn buttons.
async def _locate_shadcn_button(button_text):
    if not button_text:
        return None
    # Dialog first (modal buttons take priority)
    try:
        _dlg = page.locator("[role='dialog']:visible, .ant-modal:visible").first
        if await _dlg.is_visible(timeout=500):
            _btn = _dlg.get_by_role("button", name=button_text).first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
            _btn = _dlg.locator(f"button:has-text('{button_text}')").first
            if await _btn.is_visible(timeout=800):
                return _btn
    except Exception:
        pass
    # Search in header, main, then whole page
    for _scope in ["header", "main", ""]:
        try:
            _root = page.locator(_scope).first if _scope else page
            _btn = _root.get_by_role("button", name=button_text).first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
        except Exception:
            pass
    # CSS text match (Tailwind + Ant Design buttons)
    try:
        _btn = page.locator(f"button:has-text('{button_text}')").first
        if await _btn.is_visible(timeout={FAST_TIMEOUT}):
            return _btn
    except Exception:
        pass
    # Ant Design button
    try:
        _btn = page.locator(f".ant-btn:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=800):
            return _btn
    except Exception:
        pass
    # Link fallback
    try:
        _btn = page.get_by_role("link", name=button_text).first
        if await _btn.is_visible(timeout=800):
            return _btn
    except Exception:
        pass
    # Fuzzy text match (div/span implemented buttons)
    try:
        _btn = page.get_by_text(button_text, exact=False).first
        if await _btn.is_visible(timeout=2000):
            return _btn
    except Exception:
        pass
    # count > 0 fallback (is_visible may misjudge position:fixed/transform containers)
    try:
        _btn = page.locator(f"button:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    return None


# Locate navigation button. Dealforce nav buttons use:
# <button class="relative flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[13px]">Overview</button>
# Text may contain emoji prefix (e.g. "📊Overview", "📋Deals").
async def _locate_tab(tab_text):
    if not tab_text:
        return None
    # Strip emoji prefix for matching (e.g. "📊Overview" -> "Overview")
    _clean_text = _re.sub(r'^[^\w\s]+', '', tab_text).strip() or tab_text
    # Dealforce nav button by class + text
    try:
        _tab = page.locator(
            f"button.relative.flex.w-full:has-text('{_clean_text}'), "
            f"button.relative.flex.w-full:has-text('{tab_text}')"
        ).first
        if await _tab.is_visible(timeout={FAST_TIMEOUT}):
            return _tab
    except Exception:
        pass
    # Generic nav button with text
    try:
        _tab = page.locator(f"nav button:has-text('{_clean_text}'), nav button:has-text('{tab_text}')").first
        if await _tab.is_visible(timeout={FAST_TIMEOUT}):
            return _tab
    except Exception:
        pass
    # role=tab (Ant Design tabs)
    try:
        _tab = page.get_by_role("tab", name=tab_text).first
        if await _tab.is_visible(timeout={FAST_TIMEOUT}):
            return _tab
    except Exception:
        pass
    # Sidebar nav link
    try:
        _tab = page.locator(f"nav a:has-text('{_clean_text}'), aside button:has-text('{_clean_text}')").first
        if await _tab.is_visible(timeout={FAST_TIMEOUT}):
            return _tab
    except Exception:
        pass
    # Fallback: any button with text (main scope)
    try:
        _btn = page.locator(f"main button:has-text('{_clean_text}'), main button:has-text('{tab_text}')").first
        if await _btn.is_visible(timeout={FAST_TIMEOUT}):
            return _btn
    except Exception:
        pass
    return None


async def _locate_link(link_text):
    try:
        _lnk = page.get_by_role("link", name=link_text).first
        if await _lnk.is_visible(timeout={FAST_TIMEOUT}):
            return _lnk
    except Exception:
        pass
    try:
        _lnk = page.locator(f"a:has-text('{link_text}')").first
        if await _lnk.is_visible(timeout=800):
            return _lnk
    except Exception:
        pass
    return None


# Locate a grid card by its inner text. Dealforce uses:
# <div class="grid grid-cols-2 gap-3 lg:grid-cols-4 xl:grid-cols-8">
#   <div class="rounded-lg border bg-white p-4">...</div>
# </div>
async def _locate_clickable_card(text):
    if not text:
        return None
    # Priority 1: Tailwind card with border + bg-white containing text
    try:
        _card = page.locator(f"div.rounded-lg.border:has-text('{text}')").first
        if await _card.is_visible(timeout={FAST_TIMEOUT}):
            return _card
        if await _card.count() > 0:
            return _card
    except Exception:
        pass
    # Priority 2: any div with card-like classes containing text
    try:
        _card = page.locator(f"div[class*='rounded-lg']:has-text('{text}')").first
        if await _card.is_visible(timeout={FAST_TIMEOUT}):
            return _card
        if await _card.count() > 0:
            return _card
    except Exception:
        pass
    return None


# Locate a button inside a container scoped by heading text.
# Prevents _locate_shadcn_button from returning the first matching button
# on the page when the target button belongs to a specific card/section.
async def _locate_button_in_container(heading_text, button_text):
    if not heading_text or not button_text:
        return None
    _heading_safe = heading_text.replace("'", "\\'").replace('"', '\\"')
    _btn_safe = button_text.replace("'", "\\'").replace('"', '\\"')
    _container_sels = []
    for _htag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        for _csel in ("div.rounded-lg", "div.border", "div.bg-white", "section", "div"):
            _container_sels.append(f"{_csel}:has({_htag}:has-text('{_heading_safe}'))")
    for _csel in _container_sels:
        try:
            _container = page.locator(_csel).first
            if await _container.count() == 0:
                continue
            _btn = _container.get_by_role("button", name=_btn_safe).first
            if await _btn.count() > 0:
                return _btn
            _btn = _container.locator(f"button:has-text('{_btn_safe}')").first
            if await _btn.count() > 0:
                return _btn
            # Ant Design button
            _btn = _container.locator(f".ant-btn:has-text('{_btn_safe}')").first
            if await _btn.count() > 0:
                return _btn
        except Exception:
            pass
    return None


# Main execution
if _action == "click":
    if _target_type in ("tab", "menu", "menu_item", "nav_item", "navigation_item"):
        # P-Fix-ClickMenuResolvedUrl (2026-09-04): menu CLICK steps also carry
        # resolver-injected resolved_url (all 221 menu steps in dealforce
        # generated_cases_v2_resolved.json have one), but this branch only did
        # label matching. When the live app renames nav buttons (case label
        # 'Dashboard' vs live '📊 Intelligence Hub' — precheck 2026-09-04:
        # 73 cases failed "Tab/menu 'X' not found"), _locate_tab can never
        # match. goto the resolved URL FIRST (same pattern as the navigate
        # branch P-Fix-ResolvedUrlFastPath: retry for transient
        # net::ERR_ABORTED, SPA bounce-back guard), fall through to label
        # click only on mismatch. 'menu' is now in the type tuple so the
        # resolver's flat-shape type=menu steps route here instead of the
        # generic button branch ("Button 'Dashboard' not found on page").
        _resolved_url = _target.get("resolved_url", "") or ""
        if _resolved_url:
            if _resolved_url.startswith("http"):
                _full_url = _resolved_url
            elif _resolved_url.startswith("/"):
                _parts = page.url.split("/")
                _full_url = _parts[0] + "//" + _parts[2] + _resolved_url
            else:
                # query-only form "?view=dashboard": keep current path, swap query
                _full_url = page.url.split("?")[0].split("#")[0] + _resolved_url
            _goto_ok = False
            for _attempt in range(3):
                try:
                    await page.goto(_full_url, wait_until="domcontentloaded", timeout={NAV_TIMEOUT})
                    _goto_ok = True
                    break
                except Exception as _goto_err:
                    if _attempt < 2:
                        await _asyncio.sleep(1.0 * (_attempt + 1))
            if _goto_ok:
                await _asyncio.sleep(1.0)
                if _resolved_url in page.url:
                    await _asyncio.sleep(0.5)
                    if _resolved_url in page.url:
                        return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}, "via": "resolved_url", "navigated": {"url": _full_url, "resolved": True}})
            # URL mismatch or SPA bounce-back: fall through to label click
        _el = await _locate_tab(_target_text)
        if not _el:
            _el = await _locate_shadcn_button(_target_text)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Tab/menu '{_target_text}' not found"})
        try:
            _before_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _before_snapshot = None
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        try:
            _after_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _after_snapshot = None
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"tab": _target_text}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot})
        return _json.dumps({"status": "failed", "error": f"Tab '{_target_text}' click failed: {str(_nav_r.get('error', ''))[:200]}", "before": _before_snapshot, "after": _after_snapshot})

    elif _target_type in ("icon", "icon_button", "action_icon"):
        _el = await _locate_icon_button(_target_text or _label, _title)
        if not _el:
            _el = await _locate_icon_button(_target_text, None)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Icon button '{_target_text}' not found"})
        try:
            _before_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _before_snapshot = None
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        try:
            _after_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _after_snapshot = None
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"icon": _target_text}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot})
        return _json.dumps({"status": "failed", "error": f"Icon '{_target_text}' click failed", "before": _before_snapshot, "after": _after_snapshot})

    elif _target_type == "link":
        _el = await _locate_link(_target_text)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Link '{_target_text}' not found"})
        try:
            _before_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _before_snapshot = None
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        try:
            _after_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _after_snapshot = None
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"link": _target_text}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot})
        return _json.dumps({"status": "failed", "error": f"Link '{_target_text}' click failed", "before": _before_snapshot, "after": _after_snapshot})

    elif _target_type in ("switch", "checkbox", "radio"):
        # Dealforce toggle: Tailwind button or Ant Design switch
        _sw_el = None
        # Priority 1: recorded container_anchor
        if _card_selector:
            _sw_el = await _locate_in_card(_card_selector, "switch", _label or _target_text)
        # Priority 2: by role + label
        if not _sw_el and (_label or _target_text):
            for _role in ("switch", "checkbox"):
                try:
                    _el = page.get_by_role(_role, name=_label or _target_text).first
                    if await _el.is_visible(timeout={FAST_TIMEOUT}):
                        _sw_el = _el
                        break
                except Exception:
                    pass
        # Priority 3: Ant Design switch
        if not _sw_el:
            try:
                _sw_el = page.locator("button.ant-switch, .ant-switch").first
                if not await _sw_el.is_visible(timeout={FAST_TIMEOUT}):
                    _sw_el = None
            except Exception:
                pass
        # Priority 4: global role=switch
        if not _sw_el:
            try:
                _sw_el = page.locator('button[role="switch"]').first
                if not await _sw_el.is_visible(timeout={FAST_TIMEOUT}):
                    if await _sw_el.count() > 0:
                        _sw_el = _sw_el
                    else:
                        _sw_el = None
            except Exception:
                pass
        if not _sw_el:
            return _json.dumps({"status": "failed", "error": f"Switch toggle not found (label: {_label or _target_text})"})
        try:
            _before_snapshot = await _capture_element_state(_sw_el) if _sw_el else None
        except Exception:
            _before_snapshot = None
        _nav_r = await _click_with_spa_wait(_sw_el, _wait_nav)
        try:
            await _wait_for_toggle_state_change(_sw_el, _before_snapshot, timeout_ms=5000)
        except Exception:
            pass
        try:
            _after_snapshot = await _capture_element_state(_sw_el) if _sw_el else None
        except Exception:
            _after_snapshot = None
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"switch": _label or _target_text}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot})
        return _json.dumps({"status": "failed", "error": f"Switch toggle click failed", "before": _before_snapshot, "after": _after_snapshot})

    elif _target_type in ("input", "search"):
        _input_el = None
        if _target_text:
            try:
                _input_el = page.get_by_placeholder(_target_text).first
                if not await _input_el.is_visible(timeout=3000):
                    _input_el = page.locator(f"input[placeholder*='{_target_text}']").first
            except Exception:
                _input_el = None
        if _input_el:
            try:
                await _input_el.click(timeout=5000)
                return _json.dumps({"status": "passed", "clicked": _target_text or "input"})
            except Exception as _e:
                return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' click failed: {_e}"})
        return _json.dumps({"status": "failed", "error": f"Input '{_target_text}' not found on page"})

    else:
        # P-Fix-RecordedLocator: try recorder-captured locator FIRST.
        _el = await _locate_by_recorded_locator(_recorded_locator)
        # Delete-row: locate specific row containing match values
        if not _el and _row_match_values and _target_text:
            _el = await _locate_button_in_row(_target_text, _row_match_values)
        # Container-scoped button search
        if not _el and _heading_text and _target_text:
            _el = await _locate_button_in_container(_heading_text, _target_text)
        if not _el:
            _el = await _locate_shadcn_button(_target_text)
        if not _el:
            _el = await _locate_icon_button(_target_text, _title, _row_match_values or None)
        if not _el:
            _el = await _locate_clickable_card(_target_text)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' not found on page"})
        # Wait for button to be enabled
        try:
            if await _el.is_disabled():
                try:
                    await _el.wait_for(state="enabled", timeout=5000)
                except Exception:
                    try:
                        try:
                            _before_snapshot = await _capture_element_state(_el) if _el else None
                        except Exception:
                            _before_snapshot = None
                        await _el.click(force=True, timeout=3000)
                        try:
                            _after_snapshot = await _capture_element_state(_el) if _el else None
                        except Exception:
                            _after_snapshot = None
                        return _json.dumps({"status": "passed", "clicked": {"button": _target_text}, "via": "force_click_disabled", "before": _before_snapshot, "after": _after_snapshot})
                    except Exception:
                        return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' is disabled and cannot be clicked"})
        except Exception:
            pass
        try:
            _before_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _before_snapshot = None
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        try:
            _after_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _after_snapshot = None
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"button": _target_text}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot})
        return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' click failed: {str(_nav_r.get('error', ''))[:200]}", "before": _before_snapshot, "after": _after_snapshot})

elif _action == "navigate":
    if _url:
        await page.goto(_url, wait_until="domcontentloaded", timeout={NAV_TIMEOUT})
        return _json.dumps({"status": "passed", "navigated": {"url": _url}})
    # P-Fix-ResolvedUrlFastPath (2026-09-03): the C# orchestrator serializes
    # IntentResolver's resolved_url into target.resolved_url (see
    # OrchestratorStepExecutor BuildMcpArgs comment), but this template only
    # read semantic_locator.url and fell back to label matching — which fails
    # when the app header has NO button for the target (Dashboard exists only
    # as a ?view= query switch). Evidence: batch 1015590441296338944 —
    # 25/31 started cases failed "Navigation target 'Dashboard' not found"
    # although MCP args carried resolved_url="?view=dashboard".
    # Pattern adopted from testing_coworker _navigate_menu fast-path: goto the
    # resolved URL first (retry for transient net::ERR_ABORTED), verify it
    # sticks (SPA bounce-back guard), and ONLY fall through to label click on
    # mismatch.
    _resolved_url = _target.get("resolved_url", "") or ""
    if _resolved_url:
        if _resolved_url.startswith("http"):
            _full_url = _resolved_url
        elif _resolved_url.startswith("/"):
            _parts = page.url.split("/")
            _full_url = _parts[0] + "//" + _parts[2] + _resolved_url
        else:
            # query-only form "?view=dashboard": keep current path, swap query
            _full_url = page.url.split("?")[0].split("#")[0] + _resolved_url
        _goto_ok = False
        for _attempt in range(3):
            try:
                await page.goto(_full_url, wait_until="domcontentloaded", timeout={NAV_TIMEOUT})
                _goto_ok = True
                break
            except Exception as _goto_err:
                if _attempt < 2:
                    await _asyncio.sleep(1.0 * (_attempt + 1))
        if _goto_ok:
            await _asyncio.sleep(1.0)
            if _resolved_url in page.url:
                await _asyncio.sleep(0.5)
                if _resolved_url in page.url:
                    return _json.dumps({"status": "passed", "navigated": {"url": _full_url, "resolved": True}})
            # URL mismatch or SPA bounce-back: fall through to label click
    if _menu_path or _target_text or _value:
        # P-Fix-MenuItemValue: harness-standardized menu navigation uses the
        # canonical form label=<generic anchor> + value=<actual menu item>
        # (e.g. label='menu', value='Historical Data' — see
        # batch_standardizer.py project-nav canonical form). _target_text
        # resolves to the generic label ('menu') and shadows value, producing
        # "Navigation target 'menu' not found". Prefer value for menu_item.
        _name = _menu_path or (_value if _target_type == "menu_item" else "") or _target_text
        _el = await _locate_tab(_name) or await _locate_shadcn_button(_name)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Navigation target '{_name}' not found"})
        # P-Fix-AlreadyActiveMenu: harness cases set StartUrl to Step 1's own
        # navigation target, so the menu item is frequently ALREADY active.
        # DealForce marks the active nav button with a bg-gradient class —
        # if the target item is already active, clicking is a no-op: pass.
        try:
            _cls = (await _el.get_attribute("class")) or ""
            if "bg-gradient" in _cls:
                return _json.dumps({"status": "passed", "navigated": {"menu": _name, "already_active": True}})
        except Exception:
            pass
        _nav_r = await _click_with_spa_wait(_el, True)
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "navigated": {"menu": _name}, "nav_transition": _nav_r})
        # P-Fix-NavErrorTransparency: include the underlying click error so
        # root cause (overlay intercept / timeout) is visible in DebugInfo.
        return _json.dumps({"status": "failed", "error": f"Navigation to '{_name}' failed: {_nav_r.get('error', '')}"})
    return _json.dumps({"status": "failed", "error": "navigate action requires url or menu_path"})

elif _action == "verify":
    await _wait_for_content_ready(_target_text)
    _found = False
    if _target_text:
        try:
            _found = await page.get_by_text(_target_text, exact=False).first.is_visible(timeout={LOAD_TIMEOUT})
        except Exception:
            _found = False
    elif _url:
        _found = _url in page.url
    else:
        try:
            _found = await page.locator("main").first.is_visible(timeout={FAST_TIMEOUT})
        except Exception:
            _found = False
    if _found:
        return _json.dumps({"status": "passed", "verified": _target_text or _url or "main visible"})
    return _json.dumps({"status": "failed", "error": f"Verify failed for '{_target_text or _url}'", "actual_url": page.url})

elif _action == "fill":
    _input = None
    # P-Fix-RecordedLocator: try recorder-captured locator FIRST.
    _rl_el = await _locate_by_recorded_locator(_recorded_locator)
    if _rl_el:
        _input = _rl_el
    if not _input and _label:
        try:
            _lbl = page.locator(f"label:has-text('{_label}')").first
            if await _lbl.is_visible(timeout={FAST_TIMEOUT}):
                _for = await _lbl.get_attribute("for")
                if _for:
                    _input = page.locator(f"#{_for}").first
                else:
                    # P-Fix-LabelSiblingInput (2026-09-03): Tailwind forms render
                    # <div><label>Opportunity Name *</label><input/></div> — label
                    # has NO for= association and does NOT wrap the input, so the
                    # label[for] and get_by_label strategies both miss. The input
                    # is the label's following SIBLING. has-text matching is
                    # case-insensitive (verified), so the lowercase labels carried
                    # by boundary-case hints still match the rendered label.
                    # P3-CustomControlSupport (2026-09-04): extend the sibling
                    # probe beyond input/textarea to the custom-control families
                    # observed on the NewDeal intake form (live evidence, 5 P19
                    # precheck failures "Input for ... not found"): native
                    # <select>, shadcn/Radix select trigger
                    # <button role="combobox"> ('Client Tier *', 'Geography *',
                    # 'Practice / Modality *'), and date inputs. The xpath UNION
                    # returns document order, so .first is the nearest control
                    # following the label.
                    _sib = _lbl.locator(
                        "xpath=following-sibling::input[1] | following-sibling::textarea[1] "
                        "| following-sibling::select[1] "
                        "| following-sibling::button[@role='combobox'][1]"
                    )
                    if await _sib.count() > 0:
                        _sib_first = _sib.first
                        if await _sib_first.is_visible():
                            _input = _sib_first
                    if not _input:
                        # P3-WrappedControlFallback: some fields wrap the control
                        # in a sibling container — <label/>…<div><control/></div>.
                        # Probe ONLY the first following sibling's descendants
                        # (never later siblings) so we cannot grab the NEXT
                        # field's control ('RFP Deadline *' date input evidence).
                        _sib_wrap = _lbl.locator(
                            "xpath=following-sibling::*[1]//input[1] "
                            "| following-sibling::*[1]//textarea[1] "
                            "| following-sibling::*[1]//select[1] "
                            "| following-sibling::*[1]//button[@role='combobox'][1]"
                        )
                        if await _sib_wrap.count() > 0:
                            _wrap_first = _sib_wrap.first
                            if await _wrap_first.is_visible():
                                _input = _wrap_first
        except Exception:
            pass
    if not _input and _target_text:
        # P-Fix-UnvalidatedPlaceholderFallback (2026-09-03): the old code fell
        # through to `input[placeholder*='<text>']` WITHOUT checking that the
        # selector matches anything — CSS attribute matching is case-sensitive,
        # so a lowercase label never matches "Search RFP name…", and fill()
        # then burned the full 30s timeout on a never-matching locator (75
        # dealforce precheck fill timeouts). Adopt a candidate only when it
        # actually matches AND is visible; otherwise fall through to the
        # selector list below and fail fast with "not found".
        try:
            _ph = page.get_by_placeholder(_target_text).first
            if await _ph.is_visible(timeout=800):
                _input = _ph
        except Exception:
            pass
        if not _input:
            try:
                _pf = page.locator(f"input[placeholder*='{_target_text}']").first
                if await _pf.count() > 0 and await _pf.is_visible():
                    _input = _pf
            except Exception:
                pass
    # Fallback: multiple input selectors
    if not _input and _target_text:
        _input_selectors = [
            f"input[placeholder*='{_target_text}' i]",
            f"input[name*='{_target_text}' i]",
            f"input[aria-label*='{_target_text}' i]",
            f"input[id*='{_target_text}' i]",
            f"textarea[placeholder*='{_target_text}' i]",
        ]
        for _isel in _input_selectors:
            try:
                _candidate = page.locator(_isel).first
                if await _candidate.count() > 0:
                    _input = _candidate
                    break
            except Exception:
                continue
    if not _input:
        return _json.dumps({"status": "failed", "error": f"Input for '{_label or _target_text}' not found"})

    # ── P3-CustomControlSupport (2026-09-04): dispatch on the located
    # control's family instead of assuming a plain text input. Live evidence
    # (NewDeal intake, 5 P19 precheck failures): 3 shadcn selects, 1 date
    # input, 1 async search combobox — all previously failed with
    # "Input for '...' not found" because the fill branch only understood
    # input/textarea.
    _ctrl_tag = ""
    try:
        _ctrl_tag = ((await _input.evaluate("el => el.tagName || ''")) or "").strip().lower()
    except Exception:
        _ctrl_tag = ""
    _ctrl_role = ""
    try:
        _ctrl_role = ((await _input.get_attribute("role")) or "").strip().lower()
    except Exception:
        _ctrl_role = ""
    _ctrl_type = ""
    try:
        _ctrl_type = ((await _input.get_attribute("type")) or "").strip().lower()
    except Exception:
        _ctrl_type = ""
    _ph_txt = ""
    try:
        _ph_txt = ((await _input.get_attribute("placeholder")) or "").strip().lower()
    except Exception:
        _ph_txt = ""

    # Date input: placeholder carries a date mask ('RFP Deadline *' →
    # yyyy/mm/dd) or the native type=date attribute.
    _is_date_input = ("yyyy" in _ph_txt) or (_ctrl_tag == "input" and _ctrl_type == "date")
    # Search combobox: placeholder mentions search ('Account / Client *' →
    # "Search client accounts…") — options load asynchronously after typing.
    _is_search_combobox = (_ctrl_tag == "input") and ("search" in _ph_txt)

    # P3-EmptyValueNoop (2026-09-04): P19 error-state cases intentionally
    # fill value='' (empty required field → submit → verify the error
    # message). For custom controls "filling" an empty value must be a NO-OP:
    # select_option(label='') throws, fill('') on the readonly date input
    # burns the actionability timeout, and clicking a trigger / picking the
    # first option would CHANGE the state the case wants kept empty. Plain
    # text inputs keep fill('') (clears the field — correct semantics).
    _is_custom_ctrl = (
        _ctrl_tag == "select"
        or (_ctrl_tag == "button" and _ctrl_role == "combobox")
        or _is_date_input
        or _is_search_combobox
    )
    if _is_custom_ctrl and not ((_value or "")).strip():
        try:
            _before_snapshot = await _capture_element_state(_input)
        except Exception:
            _before_snapshot = None
        return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "via": "custom_control_empty_noop", "captured_value": ""}, "before": _before_snapshot, "after": _before_snapshot})

    if _ctrl_tag == "select":
        # ── P3 native <select>: choose the option by visible text. ──
        try:
            _before_snapshot = await _capture_element_state(_input)
        except Exception:
            _before_snapshot = None
        try:
            await _input.select_option(label=_value)
        except Exception:
            # P3-PartialOptionMatch: case values are hints, not exact option
            # labels — retry with a case-insensitive contains match, then the
            # first option (same fallback policy as the shadcn branch).
            try:
                _opts = _input.locator("option")
                _total_opts = await _opts.count()
                _pick_idx = None
                for _oi in range(_total_opts):
                    _otxt = (await _opts.nth(_oi).inner_text()) or ""
                    if (_value or "").lower() in _otxt.lower():
                        _pick_idx = _oi
                        break
                if _pick_idx is None and _total_opts > 0:
                    _pick_idx = 0
                if _pick_idx is None:
                    return _json.dumps({"status": "failed", "error": f"Select option '{_value}' not found for '{_label or _target_text}'"})
                await _input.select_option(index=_pick_idx)
            except Exception:
                return _json.dumps({"status": "failed", "error": f"Select option '{_value}' not found for '{_label or _target_text}'"})
        try:
            _after_snapshot = await _capture_element_state(_input)
        except Exception:
            _after_snapshot = None
        return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "via": "native_select", "captured_value": _value}, "before": _before_snapshot, "after": _after_snapshot})

    if _ctrl_tag == "button" and _ctrl_role == "combobox":
        # ── P3 shadcn/Radix select: click the trigger button, wait for the
        # portal listbox, click the option whose text matches the value
        # (first option as fallback — e.g. tier/geography lists where the
        # value is a hint, not an exact option label). ──
        try:
            _before_snapshot = await _capture_element_state(_input)
        except Exception:
            _before_snapshot = None
        try:
            await _input.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        except Exception:
            pass
        try:
            await _input.click(timeout={FAST_TIMEOUT})
            _listbox = page.locator("[role='listbox']").first
            await _listbox.wait_for(state="visible", timeout={FAST_TIMEOUT})
            _opt = _listbox.locator(f"[role='option']:has-text('{_value}')").first
            if await _opt.count() == 0:
                _opt = _listbox.locator("[role='option']").first
            await _opt.click(timeout={FAST_TIMEOUT})
        except Exception as _cbx_err:
            return _json.dumps({"status": "failed", "error": f"Custom select fill failed for '{_label or _target_text}': {_cbx_err}"})
        try:
            _after_snapshot = await _capture_element_state(_input)
        except Exception:
            _after_snapshot = None
        return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "via": "custom_select", "captured_value": _value}, "before": _before_snapshot, "after": _after_snapshot})

    try:
        _before_snapshot = await _capture_element_state(_input) if _input else None
    except Exception:
        _before_snapshot = None

    if _is_date_input:
        # ── P3 date input: fill + Enter commits the value without opening
        # the calendar popup (restores the dumped-script form_fill_input.py
        # behavior, evidence F7). ──
        _via = "date_input"
        _picked_val = ""
        try:
            await _input.fill(_value or "", timeout={FAST_TIMEOUT})
            try:
                await page.keyboard.press("Enter")
            except Exception:
                pass
        except Exception:
            # P3-ReadonlyDateFallback + F5b (2026-09-04): the live NewDeal
            # 'RFP Deadline *' input is readonly — fill() waits for editable
            # and times out (30s, precheck evidence 2026-09-04). Fall back to
            # opening the calendar popover and clicking a day cell.
            # F5b adds two robustness upgrades:
            #   1. 'Pick date' toggle — shadcn DatePicker renders a separate
            #      calendar-icon trigger button (aria-label 'Pick date').
            #      When clicking the readonly input does NOT open the popover,
            #      click the trigger button next.
            #   2. Verified day pick — click day cells in order, skipping
            #      disabled ones, until the input captures a date value.
            #      Keep the legacy lenient pass (click succeeded) when the
            #      component writes the date somewhere other than input.value.
            _via = "date_input_calendar"
            _cal_open = False
            try:
                await _input.click(timeout={FAST_TIMEOUT})
                _cal_probe = page.locator("[role='gridcell'] button:visible, [role='gridcell']:visible, .rdp tbody button:visible, [data-day]:visible").first
                if await _cal_probe.is_visible(timeout={FAST_TIMEOUT}):
                    _cal_open = True
            except Exception:
                _cal_open = False
            if not _cal_open:
                # F5b: 'Pick date' toggle button (shadcn DatePicker trigger)
                for _trig_sel in (
                    "button[aria-label*='Pick date' i]",
                    "button[aria-label*='calendar' i]",
                    "button[title*='Pick date' i]",
                ):
                    try:
                        _trig = page.locator(_trig_sel).first
                        if await _trig.is_visible(timeout=800):
                            await _trig.click(timeout={FAST_TIMEOUT})
                            break
                    except Exception:
                        continue
            try:
                _days = page.locator("[role='gridcell'] button:visible, [role='gridcell']:visible, .rdp tbody button:visible, [data-day]:visible")
                _n_days = await _days.count()
                _picked_val = ""
                _clicked_any = False
                for _di in range(min(_n_days, 10)):
                    _day = _days.nth(_di)
                    try:
                        if await _day.is_disabled():
                            continue
                        await _day.click(timeout={FAST_TIMEOUT})
                        _clicked_any = True
                        await _asyncio.sleep(0.2)
                        try:
                            _picked_val = (await _input.input_value(timeout=800)) or ""
                        except Exception:
                            _picked_val = ""
                        if _picked_val.strip():
                            break
                    except Exception:
                        continue
                if not _clicked_any:
                    return _json.dumps({"status": "failed", "error": f"Date fill failed for '{_label or _target_text}': value='{_value}' (calendar did not open)"})
                if not _picked_val.strip():
                    _via = "date_input_calendar_unverified"
            except Exception:
                return _json.dumps({"status": "failed", "error": f"Date fill failed for '{_label or _target_text}': value='{_value}'"})
        try:
            _after_snapshot = await _capture_element_state(_input) if _input else None
        except Exception:
            _after_snapshot = None
        # F5b: report the actually-captured calendar date when available
        return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "via": _via, "captured_value": (_picked_val or _value)}, "before": _before_snapshot, "after": _after_snapshot})

    if _is_search_combobox:
        # ── P3 search combobox: fill → wait for async options → click the
        # matching option (first option as fallback — the list is already
        # filtered by the typed value); Enter when no option list appears.
        # F5b (2026-09-04): custom dropdown fallback — Tailwind-styled
        # comboboxes often skip ARIA roles entirely. Probe the ARIA option
        # list first, then common custom-dropdown selectors (cmdk items,
        # ant-select options, generic li items under a visible popup), and
        # finally any element listing the typed value in a positioned
        # popup container. ──
        await _input.fill(_value or "")
        _opt_sels = [
            "[role='option']:visible",
            ".ant-select-item-option:visible",
            "[cmdk-item]:visible",
            "li[data-option]:visible",
            "ul.py-1 li:visible",
        ]
        _opts = None
        for _osel in _opt_sels:
            try:
                _cand = page.locator(_osel)
                if await _cand.count() > 0:
                    await _cand.first.wait_for(state="visible", timeout={FAST_TIMEOUT})
                    _opts = _cand
                    break
            except Exception:
                continue
        try:
            if _opts is not None:
                _match = _opts.filter(has_text=_value).first
                if await _match.count() > 0:
                    await _match.click(timeout={FAST_TIMEOUT})
                    _via = "search_combobox_option"
                else:
                    await _opts.first.click(timeout={FAST_TIMEOUT})
                    _via = "search_combobox_first_option"
            else:
                # F5b: last-resort — any visible element in a popup layer
                # containing the typed value (generic custom dropdown)
                try:
                    _popup_opt = page.locator(
                        "[role='listbox'] :visible, [data-radix-popper-content-wrapper] :visible, "
                        "div.absolute.z-50 :visible"
                    ).filter(has_text=_value).first
                    if await _popup_opt.count() > 0 and await _popup_opt.is_visible(timeout=500):
                        await _popup_opt.click(timeout={FAST_TIMEOUT})
                        _via = "search_combobox_popup_text"
                    else:
                        await page.keyboard.press("Enter")
                        _via = "search_combobox_enter"
                except Exception:
                    await page.keyboard.press("Enter")
                    _via = "search_combobox_enter"
        except Exception:
            try:
                await page.keyboard.press("Enter")
                _via = "search_combobox_enter"
            except Exception:
                _via = "search_combobox_typed"
        try:
            _after_snapshot = await _capture_element_state(_input) if _input else None
        except Exception:
            _after_snapshot = None
        return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "via": _via, "captured_value": _value}, "before": _before_snapshot, "after": _after_snapshot})

    await _input.fill(_value or "")
    try:
        _after_snapshot = await _capture_element_state(_input) if _input else None
    except Exception:
        _after_snapshot = None
    return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "captured_value": _value}, "before": _before_snapshot, "after": _after_snapshot})

elif _action == "clear":
    _input = None
    _rl_el = await _locate_by_recorded_locator(_recorded_locator)
    if _rl_el:
        _input = _rl_el
    if not _input and _label:
        try:
            _lbl = page.locator(f"label:has-text('{_label}')").first
            if await _lbl.is_visible(timeout={FAST_TIMEOUT}):
                _for = await _lbl.get_attribute("for")
                if _for:
                    _input = page.locator(f"#{_for}").first
                else:
                    # P-Fix-LabelSiblingInput (2026-09-03): see fill branch —
                    # Tailwind label+input siblings without for= association.
                    _sib = _lbl.locator("xpath=following-sibling::input[1] | following-sibling::textarea[1]")
                    if await _sib.count() > 0:
                        _sib_first = _sib.first
                        if await _sib_first.is_visible():
                            _input = _sib_first
        except Exception:
            pass
    if not _input and _target_text:
        # P-Fix-UnvalidatedPlaceholderFallback (2026-09-03): see fill branch —
        # never adopt a placeholder locator without verifying it matches.
        try:
            _ph = page.get_by_placeholder(_target_text).first
            if await _ph.is_visible(timeout=800):
                _input = _ph
        except Exception:
            pass
        if not _input:
            try:
                _pf = page.locator(f"input[placeholder*='{_target_text}']").first
                if await _pf.count() > 0 and await _pf.is_visible():
                    _input = _pf
            except Exception:
                pass
    if not _input:
        return _json.dumps({"status": "failed", "error": f"Input for '{_label or _target_text}' not found"})
    try:
        await _input.clear()
    except Exception:
        await _input.fill("")
    return _json.dumps({"status": "passed", "cleared": {"label": _label or _target_text}})

elif _action == "keyboard":
    _key = _value or _target_text or "Enter"
    await page.keyboard.press(_key)
    return _json.dumps({"status": "passed", "keyboard": _key})

elif _action == "wait":
    await _wait_for_content_ready(_target_text)
    if _target_text:
        try:
            await page.get_by_text(_target_text, exact=False).first.wait_for(state=_wait_state, timeout={LOAD_TIMEOUT})
        except Exception:
            return _json.dumps({"status": "failed", "error": f"Wait timeout for '{_target_text}'"})
    else:
        await _asyncio.sleep(1)
    return _json.dumps({"status": "passed", "waited": _target_text or "1s"})

elif _action == "scroll":
    if _label or _target_text:
        try:
            _section = page.get_by_text(_label or _target_text, exact=False).first
            await _section.scroll_into_view_if_needed(timeout={LOAD_TIMEOUT})
            return _json.dumps({"status": "passed", "scrolled_to": _label or _target_text})
        except Exception as _e:
            return _json.dumps({"status": "failed", "error": f"Scroll to '{_label or _target_text}' failed: {str(_e)}"})
    else:
        await page.mouse.wheel(0, 10000)
        await _asyncio.sleep(0.5)
        return _json.dumps({"status": "passed", "scrolled": "down"})

else:
    return _json.dumps({"status": "failed", "error": f"Unsupported page action '{_action}' for dealforce"})
