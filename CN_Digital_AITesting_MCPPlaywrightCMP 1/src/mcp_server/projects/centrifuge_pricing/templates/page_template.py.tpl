import json as _json
import asyncio as _asyncio
import re as _re
import logging
from playwright.async_api import expect as _pw_expect
logger = logging.getLogger("centrifuge_page_template")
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

# P-NormalizeToggle: "toggle" action on switch/checkbox is semantically a click
# (HTML <button role="switch"> is clicked to toggle state). All template
# switch/checkbox handlers live inside the "click" action branch, so we
# normalize "toggle" → "click" to route correctly. This also defends against
# LLM standardizer emitting action="toggle" for Plan-B convention syntax
# ("Toggle switch in [X] container") — the intent_hint carries target_type
# and container_anchor, which the click branch already knows how to use.
# NOTE: Uses ternary assignment (not `if _action == ...:`) to avoid being
# misdetected as an action branch by _find_first_action_line (which uses
# startswith('if _action == ')).
_action = "click" if (_action == "toggle" and _target_type in ("switch", "checkbox")) else _action

# P-Fix-ContainerAnchor: extract card/section anchor captured by the recorder.
# When a control has no label (e.g., shadcn Switch button.peer.h-6.w-11), the
# recorder captures the nearest h1-h6 heading and its enclosing card container,
# producing a card_selector like: div.rounded-lg.border:has(h3:has-text("QA"))
# Templates use this as an anchor to locate the no-label control via
# Playwright Chained Locators (container:has(heading) > child-selector).
_container_anchor = _semantic.get("container_anchor") or {}
_card_selector = ""
_heading_text = ""
if _container_anchor:
    _card_selector = _container_anchor.get("card_selector", "") or ""
    _heading_text = _container_anchor.get("heading", "") or ""

# P-Fix-RecordedLocator: extract the recorder-captured locator metadata.
# This is the recorder's best-effort capture at click time, containing
# css_selector, ordinal_index, depth_path, composite_key, and container_anchor.
# Used as the FIRST priority location strategy before falling back to
# NL-driven _locate_xxx strategies.
_recorded_locator = _semantic.get("recorded_locator") or {}

# P-ChainedLocator: CSS signatures for no-label controls inside a card container.
# Each control type has an ordered list of CSS selectors tried in priority.
# The recorder captures container_anchor (card heading + card_selector), and
# _locate_in_card uses these signatures to locate the no-label control.
# To add a new control type: add an entry here + route in click branch.
ELEMENT_SIGNATURES = {
    "switch": [
        "button.peer.h-6.w-11",          # shadcn Switch (preferred CSS signature)
        'button[role="switch"]',          # WAI-ARIA compliant switch
        "button.peer.rounded-full",       # generic toggle
    ],
    "radio": [
        'button[role="radio"]',           # WAI-ARIA radio
        "button.peer.h-4.w-4",            # shadcn RadioGroup item
    ],
    "checkbox": [
        'button[role="checkbox"]',        # WAI-ARIA checkbox
        "button.peer.h-4.w-4.rounded-sm", # shadcn Checkbox
    ],
    "icon_button": [
        "button:has(svg.lucide)",         # shadcn icon button with lucide icon
        "button:has(svg):not(:has(text))",# any button with only svg child
    ],
    "slider": [
        'span[role="slider"]',            # WAI-ARIA slider
        'button[role="slider"]',           # button-based slider
    ],
}

# P-RowMatchValues: extract row_match_values injected by backend for delete-row actions.
# When step 4-6 create a row with values (AD1, test, 100), Step 11 "Delete Combination"
# should target THAT specific row, not just the first matching button. Backend
# InjectRowMatchValuesForDelete collects all step_N values from StepVariables and
# injects them as row_match_values. Template uses _locate_button_in_row to find
# the table row containing all values, then locates the button inside.
_row_match_values = _semantic.get("row_match_values") or []

try:
    await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
except Exception:
    pass

# shadcn/ui loading spinner (animate-spin)
try:
    _spinner = page.locator("[class*='animate-spin']")
    if await _spinner.first.is_visible(timeout=800):
        await _spinner.first.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
except Exception:
    pass


# OVERRIDDEN (P3-Cluster6 v8): centrifuge_pricing page uses networkidle (full-render wait) for shadcn/React SPA pages; differs from shared canonical (domcontentloaded fast-path) — networkidle is required because React Router async loaders need full network settle before content is interactive
async def _wait_for_content_ready(target_text=None):
    try:
        await page.wait_for_load_state("networkidle", timeout={LOAD_TIMEOUT})
    except Exception:
        pass
    if target_text:
        for _sel in [
            lambda: page.get_by_role("button", name=target_text).first,
            lambda: page.get_by_role("tab", name=target_text).first,
            lambda: page.get_by_text(target_text, exact=False).first,
        ]:
            try:
                _el = _sel()
                if await _el.is_visible(timeout={FAST_TIMEOUT}):
                    return True
            except Exception:
                pass
    return True


# OVERRIDDEN (P6 v6 Spec): shared_ui_helpers._click_with_spa_wait is a simple
# fallback (scroll_into_view + click, returns True/False). Project versions return
# richer types (dict/None/JSON) with SPA navigation waits, new-tab detection, and
# diagnostic fields. Keep this project-specific version for SPA-optimized behavior.
async def _click_with_spa_wait(locator, wait_navigation=False):
    _before = page.url
    try:
        await locator.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
    except Exception:
        pass
    try:
        await locator.click(timeout={LOAD_TIMEOUT})
    except Exception as _e:
        return {"ok": False, "error": str(_e), "before": _before, "after": page.url, "changed": False}
    if wait_navigation:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
        await _asyncio.sleep(0.3)
        # SPA async navigation: API call creates resource, then pushState to new URL.
        # The 0.3s sleep above is not enough — wait for URL to actually change.
        try:
            await page.wait_for_url(lambda url: url != _before, timeout=3000)
        except Exception:
            pass
    _after = page.url
    return {"ok": True, "before": _before, "after": _after, "changed": _before != _after}


# OVERRIDDEN (P3-Cluster6 v8): centrifuge_pricing keeps richer local override with
# extra diagnostic fields (outerHTML/tagName/className/all_attrs) for shadcn/ui
# debugging; shared version returns only 5 scalar fields. Behavioral difference:
# richer return shape needed because shadcn Tailwind classes are non-deterministic.
async def _capture_element_state(locator):
    """P-Snapshot: capture element state for cross-step verify.

    Captures 5 scalar attributes (checked, value, text, color, visible) so that
    a downstream VerifyIntent with assertion.type="state_changed" can compare
    before vs after snapshots stored in StepVariables[step_N_snapshot].

    P-Perf-Fix: Uses a SINGLE evaluate() call with 500ms timeout to read all 5
    attributes in one IPC round-trip. Previous version used 5 separate await
    calls (get_attribute / evaluate / inner_text / evaluate / is_visible), each
    of which would block up to 30s on Playwright's default timeout when the
    element was detached (e.g., after a navigation click). On a navigation click
    like Step1 "Admin button" -> /admin, the original element is detached and
    inner_text()/evaluate() would each wait 30s for re-attachment, causing
    60s+ hangs that exceeded the backend HttpClient.Timeout.
    The single evaluate() fails fast (500ms) when detached and returns {}.
    """
    try:
        _state = await locator.evaluate(
            """(el) => {
                const s = {};
                try { s.checked = el.getAttribute('aria-checked'); } catch (e) { s.checked = null; }
                try { s.data_state = el.getAttribute('data-state'); } catch (e) { s.data_state = null; }
                try { s.role = el.getAttribute('role'); } catch (e) { s.role = null; }
                try { s.value = el.value || ''; } catch (e) { s.value = ''; }
                try { s.text = el.innerText || ''; } catch (e) { s.text = ''; }
                try { s.color = getComputedStyle(el).backgroundColor; } catch (e) { s.color = ''; }
                try { s.visible = el.offsetParent !== null; } catch (e) { s.visible = false; }
                // P-Diag-Snapshot: capture outerHTML (truncated) + all attributes
                // to diagnose which element _sw_el actually matched.
                try {
                    s.outerHTML = el.outerHTML.substring(0, 300);
                    s.tagName = el.tagName;
                    s.className = el.className;
                    s.all_attrs = {};
                    for (const attr of el.attributes) {
                        s.all_attrs[attr.name] = attr.value;
                    }
                } catch (e) { s.outerHTML = 'ERR: ' + e.message; }
                return s;
            }""",
            timeout=500
        )
        return _state or {}
    except Exception:
        # Element detached, page navigated, or evaluate failed — return empty
        # state. The state_changed assertion will see empty before/after and
        # fail with a clear SNAPSHOT_NOT_FOUND error rather than hang.
        return {}


# P3-Cluster6 (v8): _wait_for_toggle_state_change lifted to shared_ui_helpers.py.tpl.
# Logic was byte-identical across centrifuge_pricing/flow/intune/oneforma/ups.
# ExecutorBase.build() prepends shared helpers, so calls resolve to shared version.


async def _locate_shadcn_button(button_text):
    if not button_text:
        return None
    # Dialog first
    try:
        _dlg = page.locator("[role='dialog']:visible").first
        if await _dlg.is_visible(timeout=500):
            _btn = _dlg.get_by_role("button", name=button_text).first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
            _btn = _dlg.locator(f"button:has-text('{button_text}')").first
            if await _btn.is_visible(timeout=800):
                return _btn
    except Exception:
        pass
    for _scope in ["header", "main", ""]:
        try:
            _root = page.locator(_scope).first if _scope else page
            _btn = _root.get_by_role("button", name=button_text).first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
        except Exception:
            pass
    try:
        _btn = page.locator(f"button:has-text('{button_text}')").first
        if await _btn.is_visible(timeout={FAST_TIMEOUT}):
            return _btn
    except Exception:
        pass
    try:
        _btn = page.get_by_role("link", name=button_text).first
        if await _btn.is_visible(timeout=800):
            return _btn
    except Exception:
        pass
    # P5: 模糊文本匹配 — get_by_text 匹配任意元素（含 div/span 实现的按钮）
    try:
        _btn = page.get_by_text(button_text, exact=False).first
        if await _btn.is_visible(timeout=2000):
            return _btn
    except Exception:
        pass
    # P6: 子串 CSS 匹配（更长 timeout 兜底异步渲染）
    try:
        _btn = page.locator(f"button:has-text('{button_text}')").first
        if await _btn.is_visible(timeout=2000):
            return _btn
    except Exception:
        pass
    # P7: count > 0 兜底（is_visible 可能误判 position:fixed/transform 容器）
    try:
        _btn = page.locator(f"button:has-text('{button_text}')").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    return None


async def _locate_tab(tab_text):
    # Admin nav tabs use button with -mb-px underline style
    try:
        _tab = page.locator(
            f"button.relative.inline-flex.-mb-px:has-text('{tab_text}'), "
            f"[role='tablist'] [role='tab']:has-text('{tab_text}')"
        ).first
        if await _tab.is_visible(timeout={FAST_TIMEOUT}):
            return _tab
    except Exception:
        pass
    try:
        _tab = page.get_by_role("tab", name=tab_text).first
        if await _tab.is_visible(timeout={FAST_TIMEOUT}):
            return _tab
    except Exception:
        pass
    try:
        _btn = page.locator(f"main button:has-text('{tab_text}')").first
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


async def _locate_card_action(card_title, action_text):
    if not card_title:
        return None
    try:
        _card = page.locator(f"div.bg-card:has(h3:has-text('{card_title}'))").first
        if await _card.is_visible(timeout={FAST_TIMEOUT}):
            _btn = _card.locator(f"button:has-text('{action_text or 'Show Details'}')").first
            if await _btn.is_visible(timeout={FAST_TIMEOUT}):
                return _btn
    except Exception:
        pass
    return None


async def _locate_clickable_card(text):
    """Find a shadcn card by its inner text (heading or description).

    Shadcn cards use class "rounded-lg border bg-card text-card-foreground shadow-sm".
    The card's clickable area is the whole div (onClick handler on the card or
    a wrapping <a> tag). This locates the card by matching any inner text —
    heading (h3), description (<p>), or status label.

    Use case: recorder captures card description text as the label, but the
    actual click target is the card container (not a <button> element).
    """
    if not text:
        return None
    # Priority 1: card containing a <p> with the exact description text.
    try:
        _card = page.locator(f"div.rounded-lg.border.bg-card:has(p:has-text('{text}'))").first
        if await _card.is_visible(timeout={FAST_TIMEOUT}):
            return _card
        try:
            if await _card.count() > 0:
                return _card
        except Exception:
            pass
    except Exception:
        pass
    # Priority 2: card containing any element with the text (heading, span, etc.).
    try:
        _card = page.locator(f"div.rounded-lg.border.bg-card:has-text('{text}')").first
        if await _card.is_visible(timeout={FAST_TIMEOUT}):
            return _card
        try:
            if await _card.count() > 0:
                return _card
        except Exception:
            pass
    except Exception:
        pass
    return None


# P3-Cluster6 (v8): _locate_by_recorded_locator lifted to shared_ui_helpers.py.tpl.
# Was byte-identical across centrifuge_pricing/flow/oneforma/ups page templates.
# ExecutorBase.build() prepends shared helpers, so calls like
# `_locate_by_recorded_locator(_recorded_locator)` resolve to the shared version.


async def _locate_in_card(card_selector, element_type, label_text=""):
    """P-Fix-ContainerAnchor: locate a no-label control inside a card container.

    Uses the card_selector captured by the recorder (e.g.,
    "div.rounded-lg.border:has(h3:has-text(\\"QA\\"))") to locate the card,
    then finds the target element inside the card via its CSS signature.

    This is the runtime counterpart of the recorder's getContainerAnchor JS
    function — together they form a closed loop:
      recorder captures anchor → IntentHint stores it → template uses it.

    Args:
        card_selector: CSS selector with :has(heading) anchor (from recorder).
        element_type: "switch" (shadcn Switch toggle) or other future types.
        label_text: optional label text for fallback / logging.

    Returns:
        Playwright Locator or None.
    """
    if not card_selector:
        return None
    try:
        _card = page.locator(card_selector).first
        if not await _card.is_visible(timeout={FAST_TIMEOUT}):
            # Fallback: try count()>0 (is_visible may misjudge position:fixed
            # / transform containers — same pattern as _locate_page_button).
            try:
                if await _card.count() == 0:
                    return None
            except Exception:
                return None
        _signatures = ELEMENT_SIGNATURES.get(element_type, [])
        for _sig in _signatures:
            try:
                _el = _card.locator(_sig).first
                if await _el.is_visible(timeout={FAST_TIMEOUT}):
                    return _el
                # count()>0 fallback for is_visible false negatives.
                try:
                    if await _el.count() > 0:
                        return _el
                except Exception:
                    pass
            except Exception:
                pass
        return None
    except Exception:
        return None


async def _locate_button_in_container(heading_text, button_text):
    """P-Fix-ButtonContainerAnchor: locate a button inside a container scoped by heading text.

    When container_anchor.heading is present (e.g., "Click 'pencil' button in
    [Adversarial Probing] container"), scope the button search to the container
    instead of the whole page. Without this, _locate_shadcn_button returns the
    FIRST matching button on the page — which may belong to a different card.

    Evidence: runGuid=9635e646 Step4 — label="pencil",
    container_anchor.heading="Adversarial Probing", but _locate_shadcn_button("pencil")
    returned the first pencil on the page (different card) → wrong modal opened →
    Step5 "Add Service" click failed (overlayed by wrong modal).

    Args:
        heading_text: heading text from container_anchor.heading
        button_text: button label or icon hint (e.g., "pencil", "Add Service")

    Returns:
        Playwright Locator or None.
    """
    if not heading_text or not button_text:
        return None
    _heading_safe = heading_text.replace("'", "\\'").replace('"', '\\"')
    _btn_safe = button_text.replace("'", "\\'").replace('"', '\\"')
    # Build container selectors: multiple heading tags × container classes
    # centrifuge_pricing uses div.border; shadcn uses div.bg-card; generic uses section/fieldset
    _container_sels = []
    for _htag in ("h2", "h3", "h4", "h1", "h5", "h6"):
        for _csel in ("div.border", "div.bg-card", "div.rounded-lg", "section", "fieldset", "div"):
            _container_sels.append(f"{_csel}:has({_htag}:has-text('{_heading_safe}'))")
    for _csel in _container_sels:
        try:
            _container = page.locator(_csel).first
            if await _container.count() == 0:
                continue
            # Strategy 1: by role name (most semantic)
            _btn = _container.get_by_role("button", name=_btn_safe).first
            if await _btn.count() > 0:
                return _btn
            # Strategy 2: by button text content
            _btn = _container.locator(f"button:has-text('{_btn_safe}')").first
            if await _btn.count() > 0:
                return _btn
            # Strategy 3: by icon class (pencil = lucide-pencil)
            _btn = _container.locator(
                f"button:has(svg.lucide-{_btn_safe}), "
                f"button:has(svg[class*='lucide-{_btn_safe}'])"
            ).first
            if await _btn.count() > 0:
                return _btn
            # Strategy 4: by aria-label
            _btn = _container.locator(f"button[aria-label*='{_btn_safe}' i]").first
            if await _btn.count() > 0:
                return _btn
        except Exception:
            pass
    return None


# ============================================================
# P2-B4 v7 Follow-up (2026-07-21): row-action helpers deduped to shared layer
# ============================================================
# The following 4 local definitions were duplicates of shared_ui_helpers.py.tpl
# and have been removed (manifest flagged them as duplicates without
# `# OVERRIDDEN` markers — true unintentional dup, not project-specific):
#
#   - async def _locate_button_in_row(button_text, row_match_values)
#   - _ICON_ALIASES  (constant dict, 41 entries: English + CJK)
#   - def _normalize_icon_name(raw)
#   - async def _locate_icon_button(icon_hint, row_text, row_match_values)
#
# All 4 are now sourced from `src/mcp_server/shared_ui_helpers.py.tpl` via
# ExecutorBase.build() prepend (see template_base.py L495-496). The shared
# versions use the extracted `_locate_best_row_by_values` helper (cleaner
# factoring) and produce IDENTICAL behavior — only logging verbosity differs
# (local had logger.info calls per strategy step; shared relies on caller-side
# diagnostics). Verified by:
#   - tests/test_shared_ui_helpers.py::TestRowMatchHelpers (3 tests)
#   - tests/test_shared_ui_helpers.py::TestIconButtonLocator (3 tests)
#   - tests/test_shared_ui_helpers.py::TestNormalizeIconName (icon alias)
#   - tests/test_shared_ui_helpers.py::TestIconAliases (alias table coverage)
# Callers in this template (L970, L972, L1164, L1171) and in
# centrifuge_pricing/table_template.py.tpl (L439, L445) resolve to the shared
# versions automatically.
# ============================================================

# ── MERGE NOTE (2026-08-10) ──────────────────────────────────────────────
# _resolve_row_index was removed as dead code (defined but never called —
# no call site in centrifuge_pricing or any other project template).
# Check 14 (manifest_duplicate_linter) detected this as dead code.
#
# MERGE DIRECTION: If other developers re-introduce row-index parsing logic
# for centrifuge_pricing, use the shared _resolve_value_and_column helper
# (in shared_ui_helpers.py.tpl) instead of re-defining a local helper.
# Do NOT re-add _resolve_row_index — it duplicates shared layer functionality.
# ============================================================

# Main execution
if _action == "click":
    if _target_type in ("tab", "menu_item", "nav_item", "navigation_item"):
        _el = await _locate_tab(_target_text)
        if not _el:
            _el = await _locate_shadcn_button(_target_text)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Tab/menu '{_target_text}' not found"})
        # P-Snapshot: capture element state before action for cross-step verify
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
        return _json.dumps({"status": "failed", "error": f"Tab '{_target_text}' click failed", "before": _before_snapshot, "after": _after_snapshot})

    elif _target_type in ("icon", "icon_button", "action_icon"):
        _el = await _locate_icon_button(_target_text or _label, _title)
        if not _el:
            _el = await _locate_icon_button(_target_text, None)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Icon button '{_target_text}' not found"})
        # P-Snapshot: capture element state before action for cross-step verify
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
        # P-Snapshot: capture element state before action for cross-step verify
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

    elif _target_type in ("row", "card") and _title:
        _el = await _locate_card_action(_title, _target_text)
        # P-Fix-CardVisible: If card action not found, try scrolling to card then retry
        if not _el:
            try:
                _card_sel = f"div.bg-card:has(h3:has-text('{_title.replace(chr(39), chr(92)+chr(39))}'))"
                _card = page.locator(_card_sel).first
                if await _card.count() > 0:
                    await _card.scroll_into_view_if_needed(timeout=3000)
                    _el = await _locate_card_action(_title, _target_text)
            except Exception:
                pass
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Card action '{_target_text}' not found for '{_title}'"})
        # P-Snapshot: capture element state before action for cross-step verify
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
            return _json.dumps({"status": "passed", "clicked": {"card": _title, "action": _target_text}, "before": _before_snapshot, "after": _after_snapshot})
        return _json.dumps({"status": "failed", "error": f"Card action click failed", "before": _before_snapshot, "after": _after_snapshot})

    elif _target_type in ("switch", "checkbox", "radio", "icon_button", "slider"):
        # P-Fix-CheckboxAlias: LLM often emits target_type="checkbox" for
        # shadcn Switch (because <button role="switch"> resembles a checkbox
        # semantically). Treat checkbox the same as switch — both route to
        # _locate_in_card which tries multiple CSS signatures
        # (button.peer.h-6.w-11, button[role="switch"], button.peer.rounded-full).
        #
        # P-Fix-ContainerAnchor: shadcn Switch toggle has no text/aria-label,
        # so it cannot be located by label alone. The recorder captures a
        # container_anchor (card heading + card_selector) to anchor the
        # switch inside its card. This branch uses that anchor.
        #
        # Priority 1: container_anchor path (recorded) — most reliable.
        # Priority 2: heading_text fallback — if label matches a card heading,
        #             build a card_selector from the heading.
        # Priority 3: global switch detection — last resort, only works if
        #             there's exactly one switch on the page.
        _sw_el = None
        _sw_source = ""
        # Priority 1: recorded container_anchor
        if _card_selector:
            _sw_el = await _locate_in_card(_card_selector, "switch", _label or _target_text)
            _sw_source = "container_anchor"
        # Priority 2: label as card heading (for hand-written NL like
        # "toggle QA" where "QA" is the card title)
        if not _sw_el and (_label or _target_text):
            _heading = _label or _target_text
            # Build a card_selector from heading text (h1-h6 + bg-card).
            _heading_safe = _heading.replace("'", "\\'").replace('"', '\\"')
            _fallback_sel = f"div.bg-card:has(h3:has-text('{_heading_safe}'))"
            _sw_el = await _locate_in_card(_fallback_sel, "switch", _heading)
            if _sw_el:
                _sw_source = "heading_fallback"
            else:
                # Try h2/h4 variants
                for _htag in ["h2", "h4", "h1", "h5", "h6"]:
                    _fallback_sel = f"div.bg-card:has({_htag}:has-text('{_heading_safe}'))"
                    _sw_el = await _locate_in_card(_fallback_sel, "switch", _heading)
                    if _sw_el:
                        _sw_source = "heading_fallback"
                        break
        # Priority 3: global switch detection (only if exactly one switch on page)
        if not _sw_el:
            try:
                _sw_global = page.locator("button.peer.h-6.w-11").first
                if await _sw_global.is_visible(timeout={FAST_TIMEOUT}):
                    _sw_el = _sw_global
                    _sw_source = "global_single"
                elif await _sw_global.count() > 0:
                    _sw_el = _sw_global
                    _sw_source = "global_single_count"
            except Exception:
                pass
        if not _sw_el:
            try:
                _sw_role = page.locator('button[role="switch"]').first
                if await _sw_role.is_visible(timeout={FAST_TIMEOUT}):
                    _sw_el = _sw_role
                    _sw_source = "global_role_switch"
                elif await _sw_role.count() > 0:
                    _sw_el = _sw_role
                    _sw_source = "global_role_switch_count"
            except Exception:
                pass
        if not _sw_el:
            _ctx = _heading_text or _label or _target_text or "page"
            return _json.dumps({"status": "failed", "error": f"Switch toggle not found (context: {_ctx}, card_selector: '{_card_selector}')"})
        # P-Diag-SwitchDump: capture card+switch outerHTML/role/aria-checked for
        # chained-locator diagnostics. Pure diagnostic — NO behavioral gate,
        # NO new if-branch — just attaches context to the return JSON so that
        # when Step 5 state_changed verify fails with before==after, we can
        # inspect the actual matched card+switch HTML and confirm whether
        # _locate_in_card matched the correct card/switch or got confused.
        _sw_diag = {}
        try:
            _sw_diag["switch_role"] = await _sw_el.get_attribute("role")
            _sw_diag["switch_aria_checked_before_click"] = await _sw_el.get_attribute("aria-checked")
            _sw_diag["switch_outerHTML"] = await _sw_el.evaluate("el => el.outerHTML.substring(0, 500)")
            _sw_diag["parent_card_outerHTML"] = await _sw_el.evaluate(
                "el => { let c = el.closest('div.bg-card, div.rounded-lg, [data-card], section, fieldset'); "
                "return c ? (c.tagName + '#' + (c.id||'') + '.' + (c.className||'').substring(0,120) + ' outerHTML:' + c.outerHTML.substring(0, 600)) : null; }"
            )
            _sw_diag["heading_text_intent"] = _heading_text
            _sw_diag["card_selector_intent"] = _card_selector
            _sw_diag["locate_source"] = _sw_source
        except Exception as _e:
            _sw_diag["dump_error"] = str(_e)
        # P-Snapshot: capture element state before action for cross-step verify
        try:
            _before_snapshot = await _capture_element_state(_sw_el) if _sw_el else None
        except Exception:
            _before_snapshot = None
        _nav_r = await _click_with_spa_wait(_sw_el, _wait_nav)
        # P-Fix-ToggleSnapshot: wait for React to update aria-checked/color before
        # capturing after snapshot. Without this, _capture_element_state reads the
        # pre-click DOM state (React hasn't updated yet) → before==after →
        # downstream state_changed assertion fails with STATE_NOT_CHANGED.
        #
        # P-Fix-AsyncReact: timeout raised from 2000 → 5000ms.
        # Evidence (runGuid=359f06df, 2026-07-17):
        #   - Step3 click completed at 16:28:52.923
        #   - audit_dom at 16:28:55 (3s later): QA still Active (DOM not updated)
        #   - audit_dom at 16:29:01 (8s later): QA finally Inactive (DOM updated)
        #   - Root cause: centrifuge switch toggle triggers API request, UI only
        #     updates after API returns (~5-8s latency).
        # The previous 2000ms timeout was too short → snapshot captured stale
        # state (before==after=true) → Step5 state_changed verify failed with
        # STATE_NOT_CHANGED even though toggle succeeded.
        # Playwright's `expect` API retries with auto-waiting, so 5000ms covers
        # most API-driven toggles; if still insufficient, the click is a no-op
        # and after snapshot will reflect the unchanged state.
        try:
            await _wait_for_toggle_state_change(_sw_el, _before_snapshot, timeout_ms=5000)
        except Exception:
            pass
        try:
            _after_snapshot = await _capture_element_state(_sw_el) if _sw_el else None
        except Exception:
            _after_snapshot = None
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"switch": _heading_text or _label or _target_text, "located_via": _sw_source}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot, "diagnostics": _sw_diag})
        return _json.dumps({"status": "failed", "error": f"Switch toggle click failed (located via {_sw_source})", "before": _before_snapshot, "after": _after_snapshot, "diagnostics": _sw_diag})
    elif _target_type in ("input", "search"):
        # 点击 input/search 元素（如搜索框）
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
        # P-Fix-RecordedLocator: try recorder-captured locator FIRST (Phase 4).
        # Falls through to NL-driven _locate_xxx strategies on miss.
        _el = await _locate_by_recorded_locator(_recorded_locator)
        # P-DeleteRowAutoLink: when row_match_values is injected (delete-row action),
        # locate the specific row containing those values before falling back to
        # the global button search. Without this, _locate_shadcn_button returns
        # the FIRST matching button on the page → wrong row deleted.
        if not _el and _row_match_values and _target_text:
            _el = await _locate_button_in_row(_target_text, _row_match_values)
        # P-Fix-ButtonContainerAnchor: when container_anchor.heading is present,
        # scope the button search to the container BEFORE falling back to whole-page.
        # Without this, _locate_shadcn_button returns the FIRST matching button on
        # the page — which may belong to a different card (e.g., pencil icon button).
        # Evidence: runGuid=9635e646 Step4 — pencil in [Adversarial Probing] container
        # → clicked wrong pencil → wrong modal → Step5 Add Service click failed.
        if not _el and _heading_text and _target_text:
            _el = await _locate_button_in_container(_heading_text, _target_text)
        if not _el:
            _el = await _locate_shadcn_button(_target_text)
        if not _el:
            # P-Fix-IconOnlyRowButton: when row_match_values is present, scope
            # the icon-button search to the matched row. Without this, the whole-page
            # .first call returns the FIRST row's trash icon → wrong row deleted.
            _el = await _locate_icon_button(_target_text, _title, _row_match_values or None)
        if not _el:
            _el = await _locate_clickable_card(_target_text)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' not found on page"})
        # P-Fix-WaitEnabled: Button may be temporarily disabled during loading.
        # Wait up to 5 seconds for it to become enabled before failing.
        try:
            if await _el.is_disabled():
                try:
                    await _el.wait_for(state="enabled", timeout=5000)
                except Exception:
                    # Still disabled after wait — try force click as last resort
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
        # P-Snapshot: capture element state before action for cross-step verify
        try:
            _before_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _before_snapshot = None
        _nav_r = await _click_with_spa_wait(_el, _wait_nav)
        try:
            _after_snapshot = await _capture_element_state(_el) if _el else None
        except Exception:
            _after_snapshot = None
        if _nav_r["ok"] and _nav_r["changed"]:
            return _json.dumps({"status": "passed", "clicked": {"button": _target_text}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot})
        # P-SPA-Fix: centrifuge_pricing is SPA, wizard step clicks ("Next: ...") don't change URL.
        # Click success is sufficient — subsequent verify steps validate page content.
        # Removed warning branch that caused false step failures on SPA wizard step transitions.
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "clicked": {"button": _target_text}, "nav_transition": _nav_r, "before": _before_snapshot, "after": _after_snapshot})
        return _json.dumps({"status": "failed", "error": f"Button '{_target_text}' click failed", "before": _before_snapshot, "after": _after_snapshot})

elif _action == "navigate":
    if _url:
        await page.goto(_url, wait_until="domcontentloaded", timeout={NAV_TIMEOUT})
        return _json.dumps({"status": "passed", "navigated": {"url": _url}})
    if _menu_path or _target_text:
        _name = _menu_path or _target_text
        _el = await _locate_tab(_name) or await _locate_shadcn_button(_name)
        if not _el:
            return _json.dumps({"status": "failed", "error": f"Navigation target '{_name}' not found"})
        _nav_r = await _click_with_spa_wait(_el, True)
        if _nav_r["ok"]:
            return _json.dumps({"status": "passed", "navigated": {"menu": _name}, "nav_transition": _nav_r})
        return _json.dumps({"status": "failed", "error": f"Navigation to '{_name}' failed"})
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
    # P-Fix-RecordedLocator: try recorder-captured locator FIRST (Phase 4).
    # Falls through to label/placeholder NL strategies on miss.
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
        except Exception:
            pass
    if not _input and _target_text:
        try:
            _input = page.get_by_placeholder(_target_text).first
            if not await _input.is_visible(timeout=800):
                _input = page.locator(f"input[placeholder*='{_target_text}']").first
        except Exception:
            _input = None
    # P-Fix-InputFallback: Try multiple input selectors as fallback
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
    # P-Snapshot: capture element state before action for cross-step verify
    try:
        _before_snapshot = await _capture_element_state(_input) if _input else None
    except Exception:
        _before_snapshot = None
    await _input.fill(_value or "")
    try:
        _after_snapshot = await _capture_element_state(_input) if _input else None
    except Exception:
        _after_snapshot = None
    return _json.dumps({"status": "passed", "filled": {"label": _label or _target_text, "value": _value, "captured_value": _value}, "before": _before_snapshot, "after": _after_snapshot})

elif _action == "clear":
    # P-Fix-ClearAction: dedicated clear action (not fill("")).
    # "Clear the search input field" / "清除搜索框" should use locator.clear()
    # which is more reliable than fill("") — Playwright's clear() handles
    # contenteditable, React-controlled inputs, and special key sequences.
    # Locator strategy mirrors the fill branch (recorded_locator → label → placeholder).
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
        except Exception:
            pass
    if not _input and _target_text:
        try:
            _input = page.get_by_placeholder(_target_text).first
            if not await _input.is_visible(timeout=800):
                _input = page.locator(f"input[placeholder*='{_target_text}']").first
        except Exception:
            _input = None
    if not _input:
        return _json.dumps({"status": "failed", "error": f"Input for '{_label or _target_text}' not found"})
    try:
        await _input.clear()
    except Exception:
        # Fallback: fill("") if clear() not supported (e.g. contenteditable)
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
    # P-Fix-ScrollAction: centrifuge_pricing was missing scroll support, causing
    # Step 9 ("Scroll to Complexity factors") to fail with "Unsupported page action".
    # When a label/target_text is provided, scroll that element into view;
    # otherwise scroll the page down by a fixed amount.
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
    return _json.dumps({"status": "failed", "error": f"Unsupported page action '{_action}' for centrifuge_pricing"})
