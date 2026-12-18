"""L1Verify refactor - module 1: side-effect detector.

Captures a multi-dimensional page snapshot before/after a click and diffs
it into a SideEffect. Does not rely on LLM self-report — pure objective
evidence.

Design principles:
- Multi-dimensional signal capture (URL/title/modal/wizard/tab/dropdown/dom_hash)
- Configurable thresholds (dom_changed_delta avoids loading-animation noise)
- Performance-first (single evaluate captures all dimensions, < 150ms total)

P2-Task14 (B11 parity): css_prefix awareness. All Ant Design family
selectors (`.ant-*`) are now built from `semantic_snapshot.css_prefix`
(e.g. `.ai-testing-*` for the testing_coworker project, which uses
`prefixCls='ai-testing'`). This eliminates `TAB_NOT_SWITCHED` /
`MODAL_NOT_OPENED` false negatives caused by the detector checking
`.ant-tabs-tab-active` while the page actually renders `.ai-testing-tabs-tab-active`.

Element UI (`.el-*`), radix-ui / shadcn, and role-based selectors are
framework-agnostic and NOT governed by `css_prefix` — they are preserved
as-is. Only the Ant Design family is parameterized.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, asdict
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)


# ── DOM capture script template (single evaluate, reduces IPC overhead) ──
# P2-Task14: __CSS_PREFIX__ placeholder is substituted by _build_snapshot_js().
# Default prefix "ant" reproduces the legacy JS byte-for-byte (backward compat).
_SNAPSHOT_JS_TEMPLATE = """() => {
    const isVisible = (el) => {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    };
    const countVisible = (sel) => {
        const els = document.querySelectorAll(sel);
        let n = 0;
        for (const el of els) if (isVisible(el)) n++;
        return n;
    };
    const getActiveText = (sel) => {
        const el = document.querySelector(sel);
        return el ? (el.innerText || el.textContent || '').trim() : '';
    };

    // modal detection (multi UI library compatible)
    // Note: cannot use jQuery pseudo-selectors like :visible; document.querySelectorAll does not support them
    let modal_count = 0;
    try { modal_count += countVisible('.__CSS_PREFIX__-modal-wrap:not([style*="display: none"]) .__CSS_PREFIX__-modal'); } catch(e) {}
    try { modal_count += countVisible('.el-dialog'); } catch(e) {}  // Element UI dialog (filtered by isVisible)
    try { modal_count += countVisible('[role="dialog"][aria-modal="true"]'); } catch(e) {}
    // radix-ui / shadcn-dialog (centrifuge_pricing uses) — aria-modal may be missing, fall back to data-state="open"
    try { modal_count += countVisible('[data-radix-dialog-content]'); } catch(e) {}
    try { modal_count += countVisible('[role="dialog"][data-state="open"]'); } catch(e) {}
    try { modal_count += countVisible('.shadcn-dialog:not([hidden]):not([style*="display: none"])'); } catch(e) {}
    // vaul-drawer (mobile drawer, radix-ui ecosystem)
    try { modal_count += countVisible('[vaul-drawer]'); } catch(e) {}
    // P29-DrawerDetect: Ant Design Drawer (with custom prefixCls support).
    // testing_coworker uses prefixCls='ai-testing', so Drawer opens with
    // .ai-testing-drawer-open on body and .ai-testing-drawer-content wrapper
    // visible. Without this detection, clicking "New Test Case" (which opens
    // a Drawer, not a Modal) is misjudged as MODAL_NOT_OPENED → step failed.
    // Cross-project: works for any prefixCls via __CSS_PREFIX__ substitution.
    // Note: cannot use :visible pseudo-class (jQuery-only); countVisible
    // already filters by isVisible() which checks computed style + rect.
    try { modal_count += countVisible('.__CSS_PREFIX__-drawer-open'); } catch(e) {}
    try { modal_count += countVisible('.__CSS_PREFIX__-drawer-content'); } catch(e) {}
    try { modal_count += countVisible('.__CSS_PREFIX__-drawer-content-wrapper'); } catch(e) {}
    // Element UI Drawer
    try { modal_count += countVisible('.el-drawer__wrapper:not([style*="display: none"])'); } catch(e) {}
    try { modal_count += countVisible('.el-drawer'); } catch(e) {}
    // radix-ui Popover / HoverCard don't count as modal (don't block outside click), excluded

    // wizard step detection (Ant Design / Element UI / custom)
    let wizard_step = '';
    try { wizard_step = getActiveText('.__CSS_PREFIX__-steps-item-active .__CSS_PREFIX__-steps-item-title'); } catch(e) {}
    if (!wizard_step) try { wizard_step = getActiveText('.__CSS_PREFIX__-steps-item-process .__CSS_PREFIX__-steps-item-title'); } catch(e) {}
    if (!wizard_step) try { wizard_step = getActiveText('.el-step__head.is-process .el-step__title'); } catch(e) {}
    if (!wizard_step) {
        // custom wizard: look for .wizard-step.active etc.
        try { wizard_step = getActiveText('.wizard-step.active'); } catch(e) {}
    }
    // P-Fix-ModalWizard: modal-based wizard detection.
    // Some wizards don't use ant-steps; they use step titles inside the modal body
    // (e.g. "1. translation engine & language settings" -> "2. tts engine" -> "3. advanced settings").
    // Capture modal body first 200 chars as the wizard_step signal to detect step switches.
    // Note: input value isn't reflected in innerText, so form input won't pollute this signal.
    if (!wizard_step) {
        try {
            // P29-DrawerDetect: also check drawer content (testing_coworker uses
            // Drawer for create/edit forms, not Modal). Without this, wizard
            // step detection misses drawer-based forms.
            const _modal = document.querySelector('.__CSS_PREFIX__-modal-wrap:not([style*="display: none"]) .__CSS_PREFIX__-modal')
                || document.querySelector('.__CSS_PREFIX__-drawer-content')
                || document.querySelector('[role="dialog"][aria-modal="true"]');
            if (_modal) {
                const _body = _modal.querySelector('.__CSS_PREFIX__-modal-body')
                    || _modal.querySelector('.__CSS_PREFIX__-drawer-body')
                    || _modal.querySelector('.modal-body')
                    || _modal;
                const _text = (_body.innerText || _body.textContent || '').trim();
                if (_text) wizard_step = _text.substring(0, 200);
            }
        } catch(e) {}
    }

    // tab detection
    let active_tab = '';
    try { active_tab = getActiveText('.__CSS_PREFIX__-tabs-tab-active'); } catch(e) {}
    if (!active_tab) try { active_tab = getActiveText('.el-tabs__item.is-active'); } catch(e) {}
    if (!active_tab) try { active_tab = getActiveText('[role="tab"][aria-selected="true"]'); } catch(e) {}

    // dropdown detection
    let dropdown_open = false;
    try { dropdown_open = countVisible('.__CSS_PREFIX__-select-dropdown') > 0; } catch(e) {}
    if (!dropdown_open) try { dropdown_open = countVisible('.el-select-dropdown:not([style*="display: none"])') > 0; } catch(e) {}

    // spinner detection
    let spinner_visible = false;
    try { spinner_visible = countVisible('.__CSS_PREFIX__-spin-spinning') > 0; } catch(e) {}
    if (!spinner_visible) try { spinner_visible = countVisible('.el-loading-spinner') > 0; } catch(e) {}
    if (!spinner_visible) try { spinner_visible = countVisible('.loading-container') > 0; } catch(e) {}

    // R2-b (2026-09-08): window.__toastLog length (injected by
    // playwright_manager._setup_toast_capture; entries expire after 120s, so
    // within a step window the log only grows). A delta between the before/
    // after snapshots means a NEW toast appeared since the action — including
    // success/info toasts, which are side-effect evidence for Add/Create
    // buttons. Previously only ERROR toasts were checked, so a click answered
    // with a success toast was judged "no side effect"
    // (batch 61e5e391 cluster 8).
    let toast_log_len = 0;
    try { toast_log_len = (window.__toastLog || []).length; } catch(e) {}

    // dom hash (body innerHTML length)
    const dom_hash = document.body ? document.body.innerHTML.length : 0;

    // input values hash: capture value property of all visible input/textarea.
    // Vue/React fill operations set el.value, which isn't reflected in innerHTML,
    // causing dom_delta to be nearly 0 and text_input intent to be misjudged INPUT_REJECTED.
    // Use value-string length + charCode sum (dual dimensions) to cover replacement scenarios.
    let input_values_len = 0;
    let input_values_sum = 0;
    try {
        const inputs = document.querySelectorAll('input[type="text"], input[type="search"], input[type="password"], input[type="email"], input[type="url"], input[type="number"], input:not([type]), textarea');
        for (const el of inputs) {
            if (!isVisible(el)) continue;
            const v = el.value || '';
            input_values_len += v.length;
            for (let i = 0; i < v.length; i++) input_values_sum += v.charCodeAt(i);
        }
    } catch(e) {}

    // TinyMCE / RTE: content lives in iframe — not visible input/textarea.value
    let rte_content_len = 0;
    let rte_content_sum = 0;
    try {
        document.querySelectorAll('.tox-tinymce iframe, iframe.tox-edit-area__iframe').forEach((iframe) => {
            try {
                const doc = iframe.contentDocument || (iframe.contentWindow && iframe.contentWindow.document);
                const body = doc && doc.body;
                if (!body) return;
                const t = (body.innerText || body.textContent || '').trim();
                rte_content_len += t.length;
                for (let i = 0; i < t.length; i++) rte_content_sum += t.charCodeAt(i);
            } catch (e) {}
        });
    } catch(e) {}

    return {
        url: location.href,
        title: document.title || '',
        page_count: 1,  // set by caller (context.pages.length)
        modal_count,
        wizard_step,
        active_tab,
        dropdown_open,
        spinner_visible,
        dom_hash,
        input_values_len,
        input_values_sum,
        rte_content_len,
        rte_content_sum
    };
}"""


# ── Error toast capture script template (reuses existing logic) ──
# P-Fix-ErrorToastDiag: returns {detected, source, detail} for diagnosing false-positive sources.
# P2-Task14: __CSS_PREFIX__ placeholder substituted by _build_error_toast_js().
_ERROR_TOAST_JS_TEMPLATE = """() => {
    const isVisible = (el) => {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    };
    // 1. Read window.__toastLog first (persistent capture)
    if (window.__toastLog && window.__toastLog.length > 0) {
        const _now = Date.now();
        for (const entry of window.__toastLog) {
            if (!_now || (entry.ts && _now - entry.ts < 2000)) {
                const t = (entry.type || '').toLowerCase();
                const text = (entry.text || '').toLowerCase();
                if (t === 'error' || t === 'danger' ||
                    text.includes('error') || text.includes('failed') ||
                    text.includes('already exists') || text.includes('duplicate')) {
                    return {detected: true, source: 'toastLog', detail: 'type=' + t + ' text=' + (entry.text || '').substring(0, 100)};
                }
            }
        }
    }
    // 2. Point-in-time DOM query
    const errorSels = [
        '.__CSS_PREFIX__-message-error', '.el-message--error',
        '.__CSS_PREFIX__-notification-notice-error', '.el-notification--error',
        '[data-sonner-toast][data-type="error"]',
        '[data-sonner-toast][data-status="error"]',
        '[data-sonner-toast][data-type="danger"]',
        '[class*="sonner-toast"][class*="error"]'
    ];
    for (const s of errorSels) {
        const els = document.querySelectorAll(s);
        for (const el of els) if (isVisible(el)) {
            return {detected: true, source: 'dom:' + s, detail: (el.innerText || '').substring(0, 100)};
        }
    }
    // 3. [role="alert"] text detection
    // P-Fix-FormValidationFalsePositive: exclude AntDesign/ElementUI form-field validation errors.
    // Form validation errors (e.g. "The term base already exists.", "Validation error: required")
    // render in .__CSS_PREFIX__-form-item-explain / .el-form-item__error containers — these are
    // field-level validation feedback, not global error toasts. fill operations that trigger form
    // validation must NOT be judged as operation failure.
    // Evidence: runGuid=ed109e91 Step4 fill 'TB-NameT' -> [role=alert] "The term base
    // already exists." (class=<prefix>-form-item-explain) -> L1 ERROR_TOAST false positive -> case abort
    const alerts = document.querySelectorAll('[role="alert"]');
    for (const el of alerts) {
        if (!isVisible(el)) continue;
        // exclude form validation error elements
        const cls = (el.className || '');
        if (cls.includes('__CSS_PREFIX__-form-item-explain') ||
            cls.includes('el-form-item__error') ||
            cls.includes('__CSS_PREFIX__-form-item-explain-error') ||
            el.closest('.__CSS_PREFIX__-form-item-explain') ||
            el.closest('.el-form-item__error')) {
            continue;
        }
        const text = (el.innerText || '').toLowerCase();
        if (text.includes('error') || text.includes('danger') ||
            text.includes('failed') || text.includes('already exists') ||
            text.includes('duplicate') || text.includes('conflict')) {
            return {detected: true, source: 'role=alert', detail: (el.innerText || '').substring(0, 100) + ' class=' + (el.className || '').substring(0, 80)};
        }
    }
    return {detected: false, source: '', detail: ''};
}"""


def _build_snapshot_js(css_prefix: str = "ant") -> str:
    """Build the side-effect snapshot JS with prefix-aware Ant Design selectors.

    P2-Task14 (B11 parity): substitutes the ``__CSS_PREFIX__`` placeholder
    with the project's css_prefix (e.g. ``ai-testing`` for testing_coworker).
    The default ``"ant"`` reproduces the legacy hardcoded JS byte-for-byte,
    preserving backward compatibility for projects without a custom prefixCls.
    """
    return _SNAPSHOT_JS_TEMPLATE.replace("__CSS_PREFIX__", css_prefix or "ant")


def _build_error_toast_js(css_prefix: str = "ant") -> str:
    """Build the error-toast JS with prefix-aware Ant Design selectors.

    P2-Task14 (B11 parity): substitutes the ``__CSS_PREFIX__`` placeholder.
    Default ``"ant"`` reproduces the legacy hardcoded JS.
    """
    return _ERROR_TOAST_JS_TEMPLATE.replace("__CSS_PREFIX__", css_prefix or "ant")


# Legacy module-level constants (default prefix "ant"), preserved for any
# external code that imports them by name. The detector itself uses the
# per-instance JS built in __init__ / _get_js().
_SNAPSHOT_JS = _build_snapshot_js()
_ERROR_TOAST_JS = _build_error_toast_js()


@dataclass
class PageSnapshot:
    """Page snapshot: multi-dimensional state captured before/after a click."""
    url: str = ""
    title: str = ""
    page_count: int = 1
    dom_hash: int = 0
    modal_count: int = 0
    wizard_step: str = ""
    active_tab: str = ""
    dropdown_open: bool = False
    spinner_visible: bool = False
    error_toast: bool = False
    # R2-b (2026-09-08): window.__toastLog length at capture time (any toast
    # type). Delta between before/after snapshots = new toast appeared.
    toast_log_len: int = 0
    # input/textarea value property capture (Vue/React fill not reflected in innerHTML)
    input_values_len: int = 0
    input_values_sum: int = 0
    rte_content_len: int = 0
    rte_content_sum: int = 0


@dataclass
class SideEffect:
    """Side effect: diff between before/after snapshots."""
    # URL change (core navigation signal)
    url_changed: bool = False
    # title change (SPA view switch signal)
    title_changed: bool = False
    # page count change (new tab opened)
    page_count_changed: bool = False
    # Large DOM change (content refresh, modal appears, etc.)
    # threshold 500: avoid loading animation / class toggle false triggers
    dom_changed: bool = False
    dom_delta: int = 0
    # modal appeared / disappeared
    modal_appeared: bool = False
    modal_disappeared: bool = False
    modal_count_delta: int = 0
    # wizard step switch
    wizard_step_changed: bool = False
    wizard_step_before: str = ""
    wizard_step_after: str = ""
    # tab switch
    tab_changed: bool = False
    tab_before: str = ""
    tab_after: str = ""
    # dropdown open/close
    dropdown_toggled: bool = False
    # spinner appeared (data loading)
    spinner_appeared: bool = False
    # toast
    error_toast: bool = False
    # R2-b (2026-09-08): a NEW toast (any type) appeared since the action —
    # success/info toasts count as side-effect evidence (Add/Create buttons
    # commonly answer with a success toast and nothing else observable).
    toast_appeared: bool = False
    # input/textarea value change (core fill signal, Vue/React not reflected in innerHTML)
    input_value_changed: bool = False
    rte_content_changed: bool = False
    # overall judgment
    no_effect: bool = False  # no dimension changed at all

    def to_dict(self) -> dict:
        return asdict(self)


def _resolve_css_prefix(css_prefix: Optional[str], project: Optional[str]) -> str:
    """Resolve css_prefix from an explicit value, a project snapshot, or legacy fallback.

    P2-Task14: mirror of the B11 pattern in playwright_tools.py audit_dom.
    Priority:
        1. Explicit css_prefix (non-empty) — caller knows the prefix.
        2. project snapshot — load via config_loader.get_semantic_snapshot(project)
           and read snapshot.css_prefix.
        3. Fallback "ant" — legacy Ant Design default, preserves backward behavior.

    Reads YAML at most once per project (the caller caches results per project
    via SideEffectDetector._prefix_cache). If the snapshot is missing or
    css_prefix is None/empty, falls back to "ant".
    """
    if css_prefix:
        return css_prefix
    if project:
        try:
            from src.mcp_server.config_loader import get_semantic_snapshot
            snapshot = get_semantic_snapshot(project)
            prefix = snapshot.get("css_prefix") if snapshot else None
            if prefix:
                return prefix
        except Exception as e:
            logger.debug(
                f"[SideEffect] css_prefix load failed for project={project} "
                f"(non-fatal, falling back to 'ant'): {e}"
            )
    return "ant"


class SideEffectDetector:
    """Side-effect detector: capture snapshots + diff them.

    P2-Task14: css_prefix awareness. The detector loads the project's
    css_prefix from semantic_snapshot at construction time (cached on the
    instance) and builds all Ant Design family selectors (``.ant-*``) from
    it. Element UI (``.el-*``), radix / shadcn, and role-based selectors are
    framework-agnostic and unaffected.

    For per-page effectiveness (the manager is a singleton constructed before
    any case runs), ``capture_snapshot`` resolves the css_prefix for the
    page's project via ``detect_project(page)`` (cheap URL regex) and a
    per-project cache — YAML is read at most once per project, NOT per call.
    """

    # DOM change threshold (must exceed this to count as a real change)
    # old value 100: loading animation / class toggle could trigger
    # new value 500: modal appears (usually delta > 2000) / wizard switch (delta > 1000) still triggers
    DOM_CHANGE_THRESHOLD = 500

    def __init__(self, css_prefix: Optional[str] = None, project: Optional[str] = None) -> None:
        # Construction-time load: resolve css_prefix from explicit value or
        # project snapshot (config_loader.get_semantic_snapshot). Falls back
        # to "ant" (legacy) when both are absent — preserves SideEffectDetector()
        # no-arg construction used by playwright_manager.
        self._css_prefix = _resolve_css_prefix(css_prefix, project)
        # Per-project css_prefix cache: {project: css_prefix}. Populated lazily
        # by _resolve_prefix_for_page(). YAML is read at most once per project.
        self._prefix_cache: Dict[str, str] = {}
        # Per-prefix compiled JS cache: {css_prefix: (snapshot_js, error_toast_js)}.
        # Avoids rebuilding the (large) JS string on every capture_snapshot call.
        self._js_cache: Dict[str, Tuple[str, str]] = {}
        self._snapshot_js, self._error_toast_js = self._get_js(self._css_prefix)
        logger.info(f"[SideEffect] css_prefix={self._css_prefix}")

    def _get_js(self, css_prefix: str) -> Tuple[str, str]:
        """Return (snapshot_js, error_toast_js) for the given prefix, cached."""
        cached = self._js_cache.get(css_prefix)
        if cached is None:
            cached = (_build_snapshot_js(css_prefix), _build_error_toast_js(css_prefix))
            self._js_cache[css_prefix] = cached
        return cached

    def _resolve_prefix_for_page(self, page) -> str:
        """Resolve css_prefix for the page's project (cached per project).

        Uses detect_project(page) (cheap URL regex, no I/O) to identify the
        project, then looks up — or loads and caches — the project's css_prefix.
        YAML (get_semantic_snapshot) is read at most once per project.

        Falls back to the construction-time css_prefix when:
          - page is None
          - detect_project raises (import failure, etc.)
          - project is empty or "default" (unknown URL)
        """
        if page is None:
            return self._css_prefix
        try:
            from src.mcp_server.config_loader import detect_project
            project = detect_project(page)
        except Exception as e:
            logger.debug(f"[SideEffect] detect_project failed (non-fatal): {e}")
            return self._css_prefix
        if not project or project == "default":
            return self._css_prefix
        cached = self._prefix_cache.get(project)
        if cached is None:
            cached = _resolve_css_prefix(None, project)
            self._prefix_cache[project] = cached
        return cached

    async def capture_snapshot(self, page, context=None) -> PageSnapshot:
        """Capture the current page snapshot.

        Args:
            page: Playwright page object.
            context: Playwright context (used to compute page_count).

        Performance:
            Single page.evaluate for the snapshot JS (designed <150ms).
            Timing logged at INFO when >200ms or DEBUG level to prove
            non-bottleneck.

        P2-Task14: resolves css_prefix for the page's project (cached per
        project — NOT a per-call YAML read) and evaluates the prefix-aware JS.
        """
        snap = PageSnapshot()
        if page is None or page.is_closed():
            return snap
        # P0-1: timing instrumentation — prove side_effect_detector is not the bottleneck
        import time as _time
        _t0 = _time.perf_counter()
        # P2-Task14: pick the prefix-aware JS for this page's project (cached)
        _css_prefix = self._resolve_prefix_for_page(page)
        _snapshot_js, _error_toast_js = self._get_js(_css_prefix)
        try:
            data = await page.evaluate(_snapshot_js)
            if isinstance(data, dict):
                snap.url = data.get("url", "")
                snap.title = data.get("title", "")
                snap.page_count = len(context.pages) if context else 1
                snap.dom_hash = int(data.get("dom_hash", 0))
                snap.modal_count = int(data.get("modal_count", 0))
                snap.wizard_step = str(data.get("wizard_step", ""))
                snap.active_tab = str(data.get("active_tab", ""))
                snap.dropdown_open = bool(data.get("dropdown_open", False))
                snap.spinner_visible = bool(data.get("spinner_visible", False))
                snap.input_values_len = int(data.get("input_values_len", 0))
                snap.input_values_sum = int(data.get("input_values_sum", 0))
                snap.rte_content_len = int(data.get("rte_content_len", 0))
                snap.rte_content_sum = int(data.get("rte_content_sum", 0))
        except Exception as e:
            logger.debug(f"[SideEffect] capture_snapshot failed: {e}")

        # error toast captured separately (complex logic, independent JS)
        # P-Fix-ErrorToastDiag: parse {detected, source, detail} return format
        try:
            _toast_result = await page.evaluate(_error_toast_js)
            if isinstance(_toast_result, dict):
                snap.error_toast = bool(_toast_result.get("detected", False))
                if snap.error_toast:
                    _toast_source = _toast_result.get("source", "")
                    _toast_detail = _toast_result.get("detail", "")
                    logger.warning(
                        f"[SideEffect] error_toast DETECTED source={_toast_source} "
                        f"detail={_toast_detail} url={snap.url[:80]}"
                    )
            else:
                # legacy format (bool)
                snap.error_toast = bool(_toast_result)
        except Exception:
            pass

        _elapsed_ms = int((_time.perf_counter() - _t0) * 1000)
        if _elapsed_ms > 200 or logger.isEnabledFor(logging.DEBUG):
            logger.info(f"[SideEffect] capture_snapshot elapsed={_elapsed_ms}ms prefix={_css_prefix} modal={snap.modal_count} url={snap.url[:80]}")
        return snap

    def diff(self, before: PageSnapshot, after: PageSnapshot) -> SideEffect:
        """Diff before/after snapshots to compute the side effect.

        Note: diff() does NOT touch DOM selectors — it operates purely on the
        PageSnapshot dataclass fields captured by capture_snapshot. It is
        therefore unaffected by css_prefix (verified by unit tests).
        """
        # URL compare: ignore case + trailing slash
        url_b = before.url.rstrip("/").lower()
        url_a = after.url.rstrip("/").lower()
        url_changed = url_b != url_a

        title_changed = (before.title != after.title) and bool(before.title) and bool(after.title)

        page_count_changed = before.page_count != after.page_count

        dom_delta = abs(after.dom_hash - before.dom_hash)
        dom_changed = dom_delta >= self.DOM_CHANGE_THRESHOLD

        modal_count_delta = after.modal_count - before.modal_count
        modal_appeared = modal_count_delta > 0
        modal_disappeared = modal_count_delta < 0

        wizard_step_changed = (
            bool(before.wizard_step)
            and bool(after.wizard_step)
            and before.wizard_step != after.wizard_step
        )

        tab_changed = (
            bool(before.active_tab)
            and bool(after.active_tab)
            and before.active_tab != after.active_tab
        )

        dropdown_toggled = before.dropdown_open != after.dropdown_open

        spinner_appeared = (not before.spinner_visible) and after.spinner_visible

        error_toast = after.error_toast

        # R2-b (2026-09-08): new toast since the action (any type). The log
        # only grows within a step window (120s expiry, 30s cleanup), so
        # strictly-greater is the reliable "toast appeared" signal.
        toast_appeared = after.toast_log_len > before.toast_log_len

        # input value change: len OR sum change counts as a change
        # dual dimensions: len captures add/delete chars, sum captures equal-length replace (e.g. "abc"->"xyz")
        input_value_changed = (
            before.input_values_len != after.input_values_len
            or before.input_values_sum != after.input_values_sum
        )
        rte_content_changed = (
            before.rte_content_len != after.rte_content_len
            or before.rte_content_sum != after.rte_content_sum
        )

        # overall judgment: none of the key dimensions changed
        no_effect = not any([
            url_changed, title_changed, page_count_changed, dom_changed,
            modal_appeared, modal_disappeared, wizard_step_changed,
            tab_changed, dropdown_toggled, spinner_appeared, error_toast,
            toast_appeared, input_value_changed, rte_content_changed
        ])

        return SideEffect(
            url_changed=url_changed,
            title_changed=title_changed,
            page_count_changed=page_count_changed,
            dom_changed=dom_changed,
            dom_delta=dom_delta,
            modal_appeared=modal_appeared,
            modal_disappeared=modal_disappeared,
            modal_count_delta=modal_count_delta,
            wizard_step_changed=wizard_step_changed,
            wizard_step_before=before.wizard_step,
            wizard_step_after=after.wizard_step,
            tab_changed=tab_changed,
            tab_before=before.active_tab,
            tab_after=after.active_tab,
            dropdown_toggled=dropdown_toggled,
            spinner_appeared=spinner_appeared,
            error_toast=error_toast,
            toast_appeared=toast_appeared,
            input_value_changed=input_value_changed,
            rte_content_changed=rte_content_changed,
            no_effect=no_effect,
        )
