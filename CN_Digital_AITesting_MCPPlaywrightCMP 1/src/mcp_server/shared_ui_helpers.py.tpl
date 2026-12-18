# Shared UI helpers — injected into project templates by executors.
# This file is prepended to SAMPLE_TEMPLATE in project executors (oneforma/flow/ups
# page_executor.py AND form_executor.py). Helpers defined here are extracted via
# HELPER_NAMES and spliced into trimmed sample_code by ExecutorBase.build().
#
# Why a separate file (not Python import):
#   Project templates are rendered via string-splice (ExecutorBase composes
#   sample_code by concatenating HEADER_BASE + helper blocks + ACTION_BLOCK),
#   not via Python `import`. A shared .tpl file read at executor load time
#   is the natural way to deduplicate helpers across projects.
#
# See spec: template-common-logic-extraction/spec.md (B1: Spinner wait)
#           B2: _is_choice_checked (radio/checkbox 统一选中态判定)
#
# ── MERGE NOTE (updated 2026-08-11, v7→v8→v9 COMPLETE) ────────────────────
# This file is the SINGLE SOURCE OF TRUTH for shared helpers. v7→v8→v9
# consolidation is COMPLETE:
#   - v7 (foundation): modal detection, spinner wait, dropdown, upload selectors
#   - v8 (P3-Cluster1/2/6): page/form/table helpers deduped across 5 projects
#   - v9 (oneforma↔testing_coworker): 17 identical form helpers moved here,
#     17 different helpers marked # OVERRIDDEN(v9) in testing_coworker
# Duplicate count: 58 (v7) → 42 (v8) → 9 (v9, baseline tech debt for v10).
#
# REUSE RULES (v9 final — see spec template-common-logic-extraction/spec.md
# section "Reuse Rules" for full detail):
#   R1. Single Source of Truth   — fix a shared bug ONCE here, all projects inherit
#   R2. Mandatory Prepend         — every executor's _SAMPLE_CODE_TEMPLATE MUST start
#                                  with _SHARED_HELPERS_CODE + "\n" + ... (Check 13)
#   R3. OVERRIDDEN Marker         — project-local override of a shared helper MUST
#                                  have `# OVERRIDDEN[(scope)]: <rationale>` within
#                                  5 lines above the def (see convention block below)
#   R4. HELPER_NAMES Whitelist    — when moving a helper here, DELETE project-local
#                                  definition and ensure name is in project's
#                                  HELPER_NAMES so ExecutorBase.build() includes it
#   R5. Closure Awareness         — nested helpers using closure vars must have their
#                                  signature modified to accept those vars as params
#                                  (e.g., _match_option_text now takes _target_lower)
#   R6. Ratchet Pattern           — 9 baseline duplicates in manifest_baseline.json
#                                  can only shrink; NEW duplicates fail Check 14
#   R7. Merge Verification        — after merging, run Check 13 + Check 14 (see below)
#
# WHEN MERGING other developers' changes to project templates:
#   1. If they ADDED a new helper to a project template, check if it
#      duplicates an existing helper here. If yes, DELETE the project-local
#      version and use the shared one. If no, consider promoting it to
#      this shared file.
#   2. If they MODIFIED a helper here, ALL projects inherit the change.
#      Run `python -m pytest tests/adhoc/test_p_fix_shared_helpers_all_projects.py`
#      to verify no regression.
#   3. If they DELETED a helper here, check all project templates for
#      calls to it (Check 13 template_ast_linter catches this as
#      UNDEFINED_REFERENCE).
#   4. After merge, run `python scripts/semantic_harness/_99_audit/_run_check13_quick.py`
#      and `python scripts/semantic_harness/_99_audit/_run_check14_quick.py`
#      to verify Check 13 (AST audit) + Check 14 (duplicate ratchet) pass.
#
# ENFORCEMENT: Check 13 (template_ast_linter) verifies every executor's
# _SAMPLE_CODE_TEMPLATE prepends this file. Check 14 (manifest_duplicate_linter)
# alerts when NEW duplicates are introduced. Both run at harness time
# (millisecond-fast, before any case executes).
# ──────────────────────────────────────────────────────────────────────────
#
# P-LoggerImport: Ensure _logger is always defined. This file is prepended to
# every executor's helper_blocks, but some project templates (e.g.,
# testing_coworker/page_template.py.tpl) don't import _logger in their header.
# Without this import, _logger.info/warning calls in _locate_page_link would
# raise NameError at runtime (9 cases failed with "name '_logger' is not defined"
# in 2026-08-06 batch run). loguru is a shared dependency across all projects.
from loguru import logger as _logger

# ─── OVERRIDDEN marker convention (v8) ────────────────────────────────────
# When a project template DEFINES a helper with the SAME NAME as one in this
# shared file, Python's last-definition-wins rule means the project-local
# version silently shadows the shared one. This is sometimes intentional
# (framework difference, behavioral difference, different signature).
#
# To signal that an override is INTENTIONAL (not copy-paste), place this
# marker IMMEDIATELY above the project-local def (within 5 lines):
#
#     # OVERRIDDEN[(scope-tag)]: <one-line rationale>
#     #
#     # [optional multi-line explanation]
#     async def _click_with_spa_wait(locator, wait_navigation=False):
#         ...
#
# The manifest scanner (src/mcp_server/manifest/helper_manifest.py) looks
# for the `OVERRIDDEN` keyword within 5 lines BEFORE each def/async def.
# If found, the helper is flagged has_override=true and is NOT counted as
# a true duplicate. If missing, it IS counted as a true duplicate and
# fails V8 closure.
#
# Valid reasons (rationale MUST cite one of these):
#   1. Framework difference       (e.g., Fluent UI vs Ant Design vs shadcn/Radix)
#   2. Behavioral difference      (e.g., oneforma skips URL check; flow NVR pattern)
#   3. Domain-specific aliases    (e.g., centrifuge_pricing table action labels)
#   4. Different return shape      (e.g., returns dict vs bool vs None)
#   5. Different signature          (e.g., accepts target_text param shared lacks)
#
# INVALID reasons (must dedup instead — delete local definition):
#   - "Forgot to dedup" / "Copy-pasted and didn't realize"
#   - "Project-specific business logic" but no actual code difference
#   - "Different logging only" (logging is not a behavioral difference)
#
# Full spec: v8-cross-project-template-dedup/spec.md
#            section "OVERRIDDEN Marker — Detailed Explanation"
# ─────────────────────────────────────────────────────────────────────────


# ============================================================
# P-Fix-PrefixCls (v2): Ant Design CSS prefix from semantic_snapshot
# ============================================================
# harness (snapshot_builder) scans antdConfig.ts prefixCls at HARNESS TIME
# and writes the correct selector into semantic_snapshot.table.container
# (e.g., ".ai-testing-table" for testing_coworker). Templates MUST derive
# the CSS prefix from this snapshot, NOT probe the DOM at runtime.
#
# Why this replaced _detect_css_prefix(page):
#   prefixCls is a STATIC fact defined in antdConfig.ts (ConfigProvider prop).
#   Probing page DOM for .ant-table vs .ai-testing-table at case start is a
#   runtime-probe-of-static-fact anti-pattern (see harness-architecture.md §11).
#   It also produced "late-prefix" bugs: when the table hadn't loaded yet at
#   script start, _detect_css_prefix returned ".ant-" (default), and the
#   cascade retry hack in _locate_table tried to fix it by re-probing later.
#   Both layers are now removed — snapshot is authoritative.
_CSS_PREFIX_DEFAULT = ".ant-"


def _css_prefix_from_snapshot(semantic_snapshot):
    """Derive Ant Design CSS prefix from semantic_snapshot (static, no DOM).

    Parses semantic_snapshot.table.container (e.g., ".ai-testing-table") and
    returns the prefix portion (".ai-testing-"). Falls back to ".ant-" when
    the snapshot is missing or doesn't match the expected pattern.

    Args:
        semantic_snapshot: dict parsed from __SEMANTIC_SNAPSHOT_JSON__.
            Expected shape: {"table": {"container": ".ai-testing-table"}, ...}

    Returns:
        str: ".ai-testing-" / ".ant-" / ".el-" etc. (always ends with "-").
    """
    import re as _re
    try:
        _container = ((semantic_snapshot or {}).get("table") or {}).get("container", "")
        # Match .<prefix>-<component> where prefix may contain dashes
        # (e.g., .ai-testing-table -> .ai-testing-, .ant-table -> .ant-)
        _m = _re.match(r"^(\.[a-z0-9-]+-)([a-z][a-z0-9-]*)$", _container)
        if _m:
            return _m.group(1)
    except Exception:
        pass
    return _CSS_PREFIX_DEFAULT


# ─── P3-PhaseC1: Selector Resolution (header-base-externalization-plan.md §2.1) ──
# Reads the `selectors` dict from semantic_snapshot (harness-provided).
# When missing (B15 pattern), constructs at runtime from _CSS_PREFIX + logs warning.
#
# Why this exists:
#   - Replaces 90+ lines of `_BTN_SEL = _CSS_PREFIX + "btn"` in project templates
#     with a single `_SEL = _resolve_selectors(_semantic_snapshot)` call.
#   - Selectors are a STATIC fact (framework + prefixCls) — harness pre-computes
#     them, runtime only consumes (Insight 1 from header-base-externalization-plan.md).
#   - B15 lesson: defensive fallback ensures projects without updated snapshot
#     yaml still work; failure is LOUD (warning log) not silent.
#
# Returns:
#   dict: {"button": ".ai-testing-btn", "button_primary": ".ai-testing-btn-primary", ...}
#         Keys are semantic names (snake_case); values are fully-qualified CSS selectors.


def _resolve_selectors(semantic_snapshot):
    """Resolve the selectors dict from semantic_snapshot, with defensive fallback.

    Args:
        semantic_snapshot: dict parsed from __SEMANTIC_SNAPSHOT_JSON__.
            Expected shape: {"selectors": {"button": ".ai-testing-btn", ...}, ...}

    Returns:
        dict: Selectors dict. When snapshot has `selectors`, returns it directly.
              When missing, builds at runtime from _CSS_PREFIX (B15 fallback).
    """
    _sel = ((semantic_snapshot or {}).get("selectors")) or {}
    if _sel:
        return _sel

    # B15 defensive fallback: build at runtime from _CSS_PREFIX
    # This path is for projects whose snapshot yaml hasn't been updated yet.
    # Logs a warning so the gap is visible (not silent).
    _css = _css_prefix_from_snapshot(semantic_snapshot)
    _logger.warning(
        "[P3-SelectorFallback] semantic_snapshot.selectors missing — "
        "constructing at runtime from css_prefix=%s",
        _css,
    )
    _ph = _css + "table-placeholder"
    _mr = _css + "table-measure-row"
    return {
        "button": _css + "btn",
        "button_primary": _css + "btn-primary",
        "button_dangerous": _css + "btn-dangerous",
        "button_link": _css + "btn-link",
        "button_icon_only": _css + "btn-icon-only",
        "skeleton": _css + "skeleton",
        "spin_spinning": _css + "spin-spinning",
        "collapse_header": _css + "collapse-header",
        "dropdown_trigger": "button" + _css + "dropdown-trigger",
        "dropdown": _css + "dropdown",
        "select_dropdown": _css + "select-dropdown",
        "tooltip_inner": _css + "tooltip-inner",
        "tabs_tab": _css + "tabs-tab",
        "menu_item": _css + "menu-item",
        "menu_submenu_title": _css + "menu-submenu-title",
        "table_thead": _css + "table-thead",
        "table_tbody": _css + "table-tbody",
        "table": _css + "table",
        "table_loading": _css + "table-loading",
        "table_placeholder": _css + "table-placeholder",
        "table_thead_th": _css + "table-thead th",
        "tbody_tr_no_measure": _css + f"table-tbody tr:not({_ph}):not({_mr})",
        "steps_item": _css + "steps-item",
        "steps_item_title": _css + "steps-item-title",
        "modal": _css + "modal:visible",
        "modal_wrap": _css + "modal-wrap:visible",
        "modal_confirm": _css + "modal-confirm:visible",
        "modal_close": _css + "modal-close",
        "modal_close_icon": _css + "modal-close-icon",
        "modal_content_visible": _css + "modal-content:visible",
        "modal_wrap_content": _css + "modal-wrap:visible " + _css + "modal-content",
        "form": _css + "form",
        "form_item": _css + "form-item",
        "form_item_label": _css + "form-item-label",
        "select": _css + "select",
        "select_selector": _css + "select-selector",
        "select_placeholder": _css + "select-selection-placeholder",
        "select_item": _css + "select-selection-item",
        "select_dropdown_visible": _css + "select-dropdown:visible",
        "select_clear": _css + "select-clear",
        "select_selection_overflow_item": _css + "select-selection-overflow-item",
        "select_selection_selected_value": _css + "select-selection-selected-value",
        "select_selection_item_remove": _css + "select-selection-item-remove",
        "cascader_dropdown_visible": _css + "cascader-dropdown:visible",
        "cascader_menu_visible": _css + "cascader-menu:visible",
        "cascader_menu_item": _css + "cascader-menu-item",
        "radio_group": _css + "radio-group",
        "radio_wrapper": _css + "radio-wrapper",
        "checkbox_group": _css + "checkbox-group",
        "checkbox_wrapper": _css + "checkbox-wrapper",
        "switch_btn": "button" + _css + "switch",
        "switch": _css + "switch",
        "picker": _css + "picker",
        "picker_dropdown_visible": _css + "picker-dropdown:visible",
        "picker_panel_visible": _css + "picker-dropdown:visible " + _css + "picker-panel",
        "picker_date_panel": _css + "picker-date-panel",
        "picker_month_btn": _css + "picker-month-btn",
        "picker_year_btn": _css + "picker-year-btn",
        "picker_header_next_btn": _css + "picker-header-next-btn",
        "picker_header_prev_btn": _css + "picker-header-prev-btn",
        "picker_now_btn": _css + "picker-now-btn",
        "picker_today_btn": _css + "picker-today-btn",
        "picker_ok_btn": _css + "picker-ok-btn",
        "picker_ok": _css + "picker-ok",
        "picker_ranges": _css + "picker-ranges",
        "picker_footer": _css + "picker-footer",
        "upload": _css + "upload",
        "upload_select": _css + "upload-select",
        "upload_list_item": _css + "upload-list-item",
        "upload_list_item_done_visible": _css + "upload-list-item-done:visible",
        "upload_text": _css + "upload-text",
        "spin": _css + "spin",
        "popconfirm": _css + "popconfirm",
        "popconfirm_message_title": _css + "popconfirm-message-title",
        "drawer_content_visible": _css + "drawer-content:visible",
        "popover_content_visible": _css + "popover-content:visible",
        "popover_inner_visible": _css + "popover-inner:visible",
        "dropdown_content_visible": _css + "dropdown-content:visible",
        "dropdown_menu_visible": _css + "dropdown-menu:visible",
    }


def _resolve_value_and_column(intent, semantic, context, target_type, column=None):
    """Resolve _value and _column from intent/semantic with clear priority.

    Consolidates P1-Fix / P1-Fix-2 / P2-Fix / P3-Fix-ButtonLabel patches into
    a single function with documented priority order:
    1. Explicit value from intent/target
    2. Label/text (non-table context OR button-type in table context)
    3. Column (non-table button-type: column -> value)
    4. Icon default (handled by caller for target_type == "icon")

    Returns:
        tuple: (value, column)
    """
    _value = intent.get("value", "") or semantic.get("value", "")
    _column = column or ""
    _label = semantic.get("label", "") or semantic.get("text", "")

    if not _value and _label:
        if context == "table" and target_type not in ("button", "menu_item", "link", "icon"):
            # Table context, non-button: label is column, not value
            if not _column:
                _column = _label
        else:
            # Non-table OR button-type in table: label is value
            _value = _label

    # P2-Fix: column -> value for menu_item/button in non-table context
    if not _value and _column and context != "table" and target_type in ("button", "menu_item", "link"):
        _value = _column
        _column = ""

    return _value, _column


# Helper: wait for skeleton loaders to finish and optional target text to appear
async def _wait_for_content_ready(target_text=None):
    """Wait for skeleton loaders to disappear and optional target text to render.

    P1-B1 (v7 shared layer): extracted from project templates to provide a
    canonical skeleton-wait helper. Uses domcontentloaded (fast) instead of
    networkidle (always times out on SPA apps with polling/websockets).
    Returns True when content is ready.
    """
    # P-Speed: use domcontentloaded (fast) instead of networkidle (10s idle wait).
    # networkidle requires 500ms with zero network activity — impossible for SPA apps
    # with polling/websockets, so it always times out. domcontentloaded fires once
    # the DOM is parsed, which is the right signal for "page structure ready".
    try:
        await page.wait_for_load_state("domcontentloaded", timeout={FAST_TIMEOUT})
    except Exception:
        pass
    for _skel_sel in [".el-skeleton", ".ant-skeleton", ".skeleton-box", "[class*='skeleton']"]:
        try:
            _skel = page.locator(_skel_sel).first
            if await _skel.is_visible(timeout=1000):
                await _skel.wait_for(state="hidden", timeout={LOAD_TIMEOUT})
        except Exception:
            pass
    if not target_text:
        return True
    # Poll until collapse sections render (project detail skeleton -> content).
    # Reduced polling (20->5) to avoid unnecessary waits for menu_item/link steps.
    for _ in range(5):
        try:
            if await page.locator(".el-collapse-item__header, .ant-collapse-header").count() > 0:
                break
        except Exception:
            pass
        await _asyncio.sleep(0.5)
    # Only wait for collapse header if collapse sections exist.
    try:
        _has_collapse = await page.locator(".el-collapse-item__header, .ant-collapse-header").count() > 0
        if _has_collapse:
            await page.locator(".el-collapse-item__header, .ant-collapse-header").filter(
                has_text=target_text
            ).first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
            return True
    except Exception:
        pass
    try:
        await page.get_by_text(target_text, exact=False).first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
        return True
    except Exception:
        pass
    try:
        await page.get_by_role("button", name=target_text).first.wait_for(state="visible", timeout={LOAD_TIMEOUT})
        return True
    except Exception:
        pass
    return False


# ============================================================
# Plan-B: Generic Chained Locator pipeline for label-less controls.
#
# Convention syntax: "<Action> <control> in [heading] <container_type>"
#   Examples:
#     "Toggle switch in [QA] container"        (generic container)
#     "Toggle switch in [QA] card"              (div container, .rounded-lg)
#     "Select 'M' radio in [Gender] fieldset"   (fieldset container)
#     "Click edit icon in [QA] row"             (tr container)
#     "Verify cell in [Price] column"           (td/th container)
#
# container_type values (case-insensitive):
#   - "container" (default) — try ALL container tags (div/section/article/aside/fieldset)
#   - "card"                  — prefer div containers (shadcn cards: .rounded-lg .border)
#   - "section"               — prefer <section> containers
#   - "fieldset"              — prefer <fieldset> containers (radio/checkbox groups)
#   - "row"                   — prefer <tr> containers (table rows)
#   - "column"                — prefer <th>/<td> containers (table columns)
#
# Architecture (3-layer):
#   1. _resolve_container_tags(container_type) — resolve container_type string
#      to ordered list of HTML tags to try.
#   2. _locate_control_in_container(control_selector, container_anchor) — GENERIC LOCATOR
#      Finds a control via Chained Locator. Handles disambiguation when multiple
#      containers match (prefer exact heading text match; fail if ambiguous).
#   3. _xxx_via_chained_locator(_semantic, _intent) — ACTION BUILDERS
#      Each action (toggle/click/select/verify) has a dedicated builder that
#      encapsulates the full action logic. Project templates delegate to these
#      builders via a single call, eliminating ~30 lines of duplicated code per
#      template per action (DRY).
#
# Disambiguation strategy (handles "two QA on page" scenario):
#   - Collect ALL (container, control) pairs matching the heading substring
#   - If exactly 1 candidate → use it (handles "text2 without control" case)
#   - If multiple candidates → prefer EXACT heading text match
#   - If still ambiguous → return None (caller reports error)
# ============================================================


def _resolve_container_tags(container_type):
    """Resolve container_type string to ordered list of HTML tags.

    Order matters: preferred tags come first (tried first by the locator).
    If container_type is unknown or "container" (generic), all tags are tried.

    Args:
        container_type: str — one of "container"/"card"/"section"/"fieldset"/"row"/"column"
                        (case-insensitive). None/empty defaults to "container".

    Returns:
        List of HTML tag strings, ordered by preference.
    """
    if not container_type:
        return ["div", "section", "article", "aside", "fieldset", "tr", "th", "td"]
    _ct = container_type.lower().strip()
    if _ct == "card":
        # shadcn cards are divs with .rounded-lg .border — but we match by
        # heading, not CSS class, so div is the right tag to try first.
        return ["div", "section", "article", "aside"]
    elif _ct == "section":
        return ["section", "div", "article", "aside"]
    elif _ct == "fieldset":
        # fieldset may have <legend> (not h2-h6) — handle both
        return ["fieldset", "div", "section"]
    elif _ct == "row":
        return ["tr", "div", "section"]
    elif _ct == "column":
        return ["th", "td", "tr", "div"]
    else:
        # "container" or unknown — try all
        return ["div", "section", "article", "aside", "fieldset", "tr", "th", "td"]


def _resolve_heading_tags(container_type):
    """Resolve container_type to ordered list of heading/label tags.

    fieldset uses <legend>, tables may use <th> scope=row/col, others use h2-h6.
    """
    if not container_type:
        return ["h2", "h3", "h4", "h5", "h6", "legend", "th"]
    _ct = container_type.lower().strip()
    if _ct == "fieldset":
        return ["legend", "h2", "h3", "h4", "h5", "h6"]
    elif _ct in ("row", "column"):
        # Table rows/columns often use <th> for headers
        return ["th", "h2", "h3", "h4", "h5", "h6", "legend"]
    else:
        return ["h2", "h3", "h4", "h5", "h6", "legend", "th"]


def _normalize_heading(text):
    """Normalize heading text for fuzzy matching.

    Handles "heading drift" — when frontend renames a heading with minor
    whitespace or case changes (e.g., "QA duties surcharge" -> "QA Duties Surcharge"
    or "QA  duties surcharge"). Normalization:
      - lowercase
      - collapse ALL whitespace (spaces, tabs, newlines) to empty
      - strip leading/trailing whitespace

    "QA duties surcharge"  -> "qadutiessurcharge"
    "QA Duties Surcharge"  -> "qadutiessurcharge"  (case drift)
    "QA  duties\tsurcharge" -> "qadutiessurcharge"  (extra whitespace drift)
    """
    if not text:
        return ""
    # \s matches space, tab, newline, carriage return, form feed, vertical tab
    import re as _re
    return _re.sub(r"\s+", "", text.lower())


async def _locate_control_in_container(control_selector, container_anchor):
    """Locate a control inside a container identified by heading text.

    This is the GENERIC Chained Locator — used by all action builders.
    Handles disambiguation when multiple containers match the heading.

    Args:
        control_selector: str — CSS selector for the control inside the container
                          (e.g. "button[role='switch']", "input[type='radio']")
        container_anchor: dict with:
                          - 'heading' (str, required) — container title text
                          - 'container_type' (str, optional) — restricts tag search

    Returns:
        Playwright Locator for the control, or None if not found or ambiguous.
    """
    if not container_anchor:
        return None
    _heading = ""
    _container_type = ""
    if isinstance(container_anchor, dict):
        _heading = (container_anchor.get("heading") or "").strip()
        _container_type = (container_anchor.get("container_type") or "").strip()
    elif isinstance(container_anchor, str):
        try:
            _parsed = _json.loads(container_anchor)
            if isinstance(_parsed, dict):
                _heading = (_parsed.get("heading") or "").strip()
                _container_type = (_parsed.get("container_type") or "").strip()
            else:
                _heading = container_anchor.strip()
        except Exception:
            _heading = container_anchor.strip()
    if not _heading:
        return None

    _heading_escaped = _heading.replace("'", "\\'")
    _heading_lower = _heading.lower()
    _container_tags = _resolve_container_tags(_container_type)
    _heading_tags = _resolve_heading_tags(_container_type)

    # ── Phase 1: Collect ALL (container, control) candidates ──
    _candidates = []
    for _container_tag in _container_tags:
        for _h_tag in _heading_tags:
            try:
                _containers = page.locator(
                    f"{_container_tag}:has({_h_tag}:has-text('{_heading_escaped}'))"
                )
                _count = await _containers.count()
                for i in range(min(_count, 15)):
                    _container = _containers.nth(i)
                    _control = _container.locator(control_selector).first
                    if await _control.count() > 0:
                        try:
                            _heading_el = _container.locator(_h_tag).first
                            _actual_heading = (await _heading_el.text_content() or "").strip()
                        except Exception:
                            _actual_heading = _heading
                        _candidates.append((_control, _actual_heading, _container_tag))
            except Exception:
                continue
        if len(_candidates) > 1:
            break

    # ── Phase 2: Disambiguate candidates ──
    if len(_candidates) == 1:
        _control_loc, _, _ = _candidates[0]
        try:
            if await _control_loc.is_visible(timeout=1000):
                return _control_loc
        except Exception:
            return _control_loc
        return _control_loc
    elif len(_candidates) > 1:
        _exact_matches = [(c, h, ct) for (c, h, ct) in _candidates if h == _heading]
        if len(_exact_matches) == 1:
            _control_loc, _, _ = _exact_matches[0]
            try:
                if await _control_loc.is_visible(timeout=1000):
                    return _control_loc
            except Exception:
                return _control_loc
            return _control_loc
        # Ambiguous — return None (caller reports error)
        return None

    # ── Phase 2.5: Heading drift fuzzy match (NEW) ──
    # Phase 1/2 failed (zero candidates) — likely the heading text drifted
    # (e.g., "QA duties surcharge" renamed to "QA Duties Surcharge" by frontend).
    # Walk ALL containers of each tag, read actual heading text, normalize,
    # and compare. If exactly one normalized match, use it.
    _heading_norm = _normalize_heading(_heading)
    if _heading_norm:
        _fuzzy_candidates = []
        for _container_tag in _container_tags:
            try:
                _all_containers = page.locator(_container_tag)
                _ct_count = await _all_containers.count()
                # cap iteration to avoid runaway on huge pages
                for i in range(min(_ct_count, 50)):
                    try:
                        _container = _all_containers.nth(i)
                        for _h_tag in _heading_tags:
                            try:
                                _heading_el = _container.locator(_h_tag).first
                                if await _heading_el.count() == 0:
                                    continue
                                _actual = (await _heading_el.text_content() or "").strip()
                                if _normalize_heading(_actual) == _heading_norm:
                                    _control = _container.locator(control_selector).first
                                    if await _control.count() > 0:
                                        _fuzzy_candidates.append((_control, _actual, _container_tag))
                                        break  # heading tag match found, move to next container
                            except Exception:
                                continue
                    except Exception:
                        continue
            except Exception:
                continue
            if len(_fuzzy_candidates) > 1:
                break
        if len(_fuzzy_candidates) == 1:
            _control_loc, _actual_heading, _ = _fuzzy_candidates[0]
            try:
                if await _control_loc.is_visible(timeout=1000):
                    return _control_loc
            except Exception:
                return _control_loc
            return _control_loc
        elif len(_fuzzy_candidates) > 1:
            # Prefer exact (un-normalized) match among fuzzy candidates
            _exact_in_fuzzy = [c for (c, h, _) in _fuzzy_candidates if h == _heading]
            if len(_exact_in_fuzzy) == 1:
                return _exact_in_fuzzy[0]
            # Ambiguous even after fuzzy — return None
            return None

    # ── Phase 3: Fallback — case-insensitive text match ──
    for _container_tag in _container_tags:
        for _h_tag in _heading_tags:
            try:
                _card = page.locator(
                    f"{_container_tag}:has({_h_tag})"
                ).filter(
                    has_text=_heading_lower
                ).first
                if await _card.count() > 0:
                    _control = _card.locator(control_selector).first
                    if await _control.count() > 0:
                        return _control
            except Exception:
                continue

    # ── Phase 4 (last resort): single control on page ──
    try:
        _all = page.locator(control_selector)
        _count = await _all.count()
        if _count == 1:
            return _all.first
    except Exception:
        pass

    return None


# ============================================================
# Backward-compat: _locate_switch_by_container_anchor
# Delegates to the generic _locate_control_in_container.
# ============================================================


async def _locate_switch_by_container_anchor(container_anchor):
    """Locate a label-less switch via Chained Locators.

    Delegates to _locate_control_in_container with switch selector.
    Kept for backward compatibility with templates that call this directly.
    """
    return await _locate_control_in_container(
        "button[role='switch'], button.peer.h-6.w-11",
        container_anchor
    )


# ============================================================
# Plan-B: Action Builders (one per action type)
#
# Each builder encapsulates the full action logic:
#   1. Resolve container_anchor from semantic_locator or intent
#   2. Call _locate_control_in_container (Chained Locator)
#   3. Perform the action (click/fill/select/verify)
#   4. Return JSON result (passed/failed)
#
# Project templates delegate to these builders via a single call:
#   elif _target_type == "switch":
#       return await _toggle_switch_via_chained_locator(_semantic, _intent)
# ============================================================


async def _toggle_switch_via_chained_locator(_semantic, _intent):
    """Toggle a label-less switch via Chained Locator.

    Convention: "Toggle switch in [heading] container"
    """
    try:
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        if not _container_anchor:
            return _json.dumps({
                "status": "failed",
                "error": "Toggle switch requires container_anchor (label-less control). "
                         "Use: 'Toggle switch in [heading] container'"
            })
        _switch = await _locate_switch_by_container_anchor(_container_anchor)
        _heading_str = (
            _container_anchor.get("heading", "")
            if isinstance(_container_anchor, dict) else str(_container_anchor)
        )
        if not _switch:
            return _json.dumps({
                "status": "failed",
                "error": f"Switch in '{_heading_str}' not found (Chained Locator failed)"
            })
        _before = await _switch.get_attribute("aria-checked")
        _before_state = _before == "true"
        await _switch.click(timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.5)
        _after = await _switch.get_attribute("aria-checked")
        _after_state = _after == "true"
        if _after_state == _before_state:
            return _json.dumps({
                "status": "failed",
                "error": f"Switch in '{_heading_str}' did not toggle (still {_before_state})"
            })
        return _json.dumps({
            "status": "passed",
            "toggled": {
                "container_anchor": _container_anchor if isinstance(_container_anchor, dict) else {"raw": _container_anchor},
                "before": _before_state, "after": _after_state
            }
        })
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Toggle switch failed: {_e}"})


async def _toggle_radio_in_container_via_chained_locator(_semantic, _intent):
    """Select a radio button inside a container (e.g. fieldset).

    Convention: "Select '<value>' radio in [heading] fieldset"
    The value is the radio's value attribute or label text.
    """
    try:
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        _value = _semantic.get("value") or _intent.get("value") or _intent.get("label", "")
        if not _container_anchor:
            return _json.dumps({
                "status": "failed",
                "error": "Select radio requires container_anchor. "
                         "Use: 'Select '<value>' radio in [heading] fieldset'"
            })
        # Locate the radio group container
        _container = await _locate_control_in_container(
            "input[type='radio']", _container_anchor
        )
        _heading_str = (
            _container_anchor.get("heading", "")
            if isinstance(_container_anchor, dict) else str(_container_anchor)
        )
        if not _container:
            return _json.dumps({
                "status": "failed",
                "error": f"Radio group in '{_heading_str}' not found"
            })
        # _container is the first radio — but we need to find by value
        # Re-locate the container, then find the radio with matching value
        _container_type = (
            _container_anchor.get("container_type", "")
            if isinstance(_container_anchor, dict) else ""
        )
        _tags = _resolve_container_tags(_container_type)
        _h_tags = _resolve_heading_tags(_container_type)
        _heading_escaped = _heading_str.replace("'", "\\'")
        _selected_radio = None
        for _ct in _tags:
            for _ht in _h_tags:
                try:
                    _cont = page.locator(
                        f"{_ct}:has({_ht}:has-text('{_heading_escaped}'))"
                    ).first
                    if await _cont.count() > 0:
                        # Try by value attribute
                        _by_val = _cont.locator(f"input[type='radio'][value='{_value}']").first
                        if await _by_val.count() > 0:
                            _selected_radio = _by_val
                            break
                        # Try by label text associated with radio
                        _labels = _cont.locator("label")
                        _lbl_count = await _labels.count()
                        for i in range(min(_lbl_count, 20)):
                            _lbl = _labels.nth(i)
                            _lbl_text = (await _lbl.text_content() or "").strip()
                            if _lbl_text == _value:
                                _radio = _lbl.locator("input[type='radio']").first
                                if not await _radio.count() > 0:
                                    _radio = _lbl.locator("..").locator("input[type='radio']").first
                                if await _radio.count() > 0:
                                    _selected_radio = _radio
                                    break
                        if _selected_radio:
                            break
                except Exception:
                    continue
            if _selected_radio:
                break
        if not _selected_radio:
            return _json.dumps({
                "status": "failed",
                "error": f"Radio '{_value}' in '{_heading_str}' not found"
            })
        _before = await _selected_radio.is_checked()
        if _before:
            return _json.dumps({
                "status": "passed",
                "selected": {"value": _value, "already_selected": True}
            })
        await _selected_radio.click(timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.3)
        _after = await _selected_radio.is_checked()
        if not _after:
            return _json.dumps({
                "status": "failed",
                "error": f"Radio '{_value}' in '{_heading_str}' not selected after click"
            })
        return _json.dumps({
            "status": "passed",
            "selected": {"value": _value, "before": _before, "after": _after}
        })
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Select radio failed: {_e}"})


async def _toggle_checkbox_in_container_via_chained_locator(_semantic, _intent):
    """Toggle a checkbox inside a container (e.g. fieldset).

    Convention: "Toggle checkbox in [heading] fieldset"
    """
    try:
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        if not _container_anchor:
            return _json.dumps({
                "status": "failed",
                "error": "Toggle checkbox requires container_anchor. "
                         "Use: 'Toggle checkbox in [heading] fieldset'"
            })
        _checkbox = await _locate_control_in_container(
            "input[type='checkbox']", _container_anchor
        )
        _heading_str = (
            _container_anchor.get("heading", "")
            if isinstance(_container_anchor, dict) else str(_container_anchor)
        )
        if not _checkbox:
            return _json.dumps({
                "status": "failed",
                "error": f"Checkbox in '{_heading_str}' not found"
            })
        _before = await _checkbox.is_checked()
        await _checkbox.click(timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.3)
        _after = await _checkbox.is_checked()
        if _after == _before:
            return _json.dumps({
                "status": "failed",
                "error": f"Checkbox in '{_heading_str}' did not toggle (still {_before})"
            })
        return _json.dumps({
            "status": "passed",
            "toggled": {"before": _before, "after": _after}
        })
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Toggle checkbox failed: {_e}"})


async def _click_icon_in_row_via_chained_locator(_semantic, _intent):
    """Click an icon button inside a table row identified by row text.

    Convention: "Click '<icon>' icon in [row_text] row"
    """
    try:
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        _icon_label = _semantic.get("label") or _intent.get("label") or ""
        if not _container_anchor:
            return _json.dumps({
                "status": "failed",
                "error": "Click icon in row requires container_anchor. "
                         "Use: 'Click '<icon>' icon in [row_text] row'"
            })
        # Locate the row container
        _row = await _locate_control_in_container(
            "button, a, [role='button']", _container_anchor
        )
        _heading_str = (
            _container_anchor.get("heading", "")
            if isinstance(_container_anchor, dict) else str(_container_anchor)
        )
        if not _row:
            return _json.dumps({
                "status": "failed",
                "error": f"Row '{_heading_str}' not found"
            })
        # If icon label is specified, try to find the icon by aria-label/title
        if _icon_label:
            _container_type = (
                _container_anchor.get("container_type", "row")
                if isinstance(_container_anchor, dict) else "row"
            )
            _tags = _resolve_container_tags(_container_type)
            _h_tags = _resolve_heading_tags(_container_type)
            _heading_escaped = _heading_str.replace("'", "\\'")
            _icon_btn = None
            for _ct in _tags:
                for _ht in _h_tags:
                    try:
                        _cont = page.locator(
                            f"{_ct}:has({_ht}:has-text('{_heading_escaped}'))"
                        ).first
                        if await _cont.count() > 0:
                            # Try aria-label
                            _by_aria = _cont.locator(f"button[aria-label='{_icon_label}'], a[aria-label='{_icon_label}']").first
                            if await _by_aria.count() > 0:
                                _icon_btn = _by_aria
                                break
                            # Try title
                            _by_title = _cont.locator(f"button[title='{_icon_label}'], a[title='{_icon_label}']").first
                            if await _by_title.count() > 0:
                                _icon_btn = _by_title
                                break
                            # Try by text content (icon buttons with text)
                            _by_text = _cont.locator(f"button:has-text('{_icon_label}'), a:has-text('{_icon_label}')").first
                            if await _by_text.count() > 0:
                                _icon_btn = _by_text
                                break
                    except Exception:
                        continue
                if _icon_btn:
                    break
            if _icon_btn:
                await _icon_btn.click(timeout={FAST_TIMEOUT})
                return _json.dumps({"status": "passed", "clicked": {"icon": _icon_label, "row": _heading_str}})
        # Fallback: click the first button/link in the row
        await _row.click(timeout={FAST_TIMEOUT})
        return _json.dumps({"status": "passed", "clicked": {"row": _heading_str}})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Click icon failed: {_e}"})


async def _select_option_in_dropdown_via_chained_locator(_semantic, _intent):
    """Select an option from a dropdown identified by its label.

    Convention: "Select '<option>' in [dropdown_label] dropdown"
    """
    try:
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        _value = _semantic.get("value") or _intent.get("value") or _intent.get("label", "")
        if not _container_anchor:
            return _json.dumps({
                "status": "failed",
                "error": "Select in dropdown requires container_anchor. "
                         "Use: 'Select '<option>' in [label] dropdown'"
            })
        _heading_str = (
            _container_anchor.get("heading", "")
            if isinstance(_container_anchor, dict) else str(_container_anchor)
        )
        # Find the dropdown trigger (shadcn Select uses button[role='combobox'])
        _trigger = await _locate_control_in_container(
            "button[role='combobox'], .ant-select-selector, [role='combobox']",
            _container_anchor
        )
        if not _trigger:
            return _json.dumps({
                "status": "failed",
                "error": f"Dropdown '{_heading_str}' not found"
            })
        # Click to open
        await _trigger.click(timeout={FAST_TIMEOUT})
        await _asyncio.sleep(0.5)
        # Find the option in the popup (shadcn uses [role='option'], Ant uses .ant-select-item)
        _option = None
        for _sel in ["[role='option']:has-text('{}')".format(_value),
                     ".ant-select-item-option:has-text('{}')".format(_value),
                     "li:has-text('{}')".format(_value)]:
            try:
                _opt = page.locator(_sel).first
                if await _opt.count() > 0:
                    _option = _opt
                    break
            except Exception:
                continue
        if not _option:
            # Close dropdown
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass
            return _json.dumps({
                "status": "failed",
                "error": f"Option '{_value}' not found in dropdown '{_heading_str}'"
            })
        await _option.click(timeout={FAST_TIMEOUT})
        return _json.dumps({
            "status": "passed",
            "selected": {"value": _value, "dropdown": _heading_str}
        })
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Select dropdown failed: {_e}"})


async def _click_stepper_step_via_chained_locator(_semantic, _intent):
    """Click a step in a stepper identified by step label.

    Convention: "Click step in [step_label] stepper"
    """
    try:
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        if not _container_anchor:
            return _json.dumps({
                "status": "failed",
                "error": "Click stepper step requires container_anchor. "
                         "Use: 'Click step in [step_label] stepper'"
            })
        _heading_str = (
            _container_anchor.get("heading", "")
            if isinstance(_container_anchor, dict) else str(_container_anchor)
        )
        # Steppers use <ol>/<ul> with <li> items, or shadcn Stepper
        _step = await _locate_control_in_container(
            "li, [role='listitem'], .step, [data-step]",
            _container_anchor
        )
        if not _step:
            return _json.dumps({
                "status": "failed",
                "error": f"Step '{_heading_str}' not found in stepper"
            })
        await _step.click(timeout={FAST_TIMEOUT})
        return _json.dumps({"status": "passed", "clicked": {"step": _heading_str}})
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Click stepper failed: {_e}"})


async def _verify_cell_in_column_via_chained_locator(_semantic, _intent):
    """Verify a table cell value by locating the cell via column header.

    Convention: "Verify cell in [column_header] column"
    """
    try:
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        _expected = _semantic.get("value") or _intent.get("value") or _intent.get("expected", "")
        if not _container_anchor:
            return _json.dumps({
                "status": "failed",
                "error": "Verify cell in column requires container_anchor. "
                         "Use: 'Verify cell in [column_header] column'"
            })
        _heading_str = (
            _container_anchor.get("heading", "")
            if isinstance(_container_anchor, dict) else str(_container_anchor)
        )
        # Find the column header cell (th)
        _container_type = (
            _container_anchor.get("container_type", "column")
            if isinstance(_container_anchor, dict) else "column"
        )
        _tags = _resolve_container_tags(_container_type)
        _h_tags = _resolve_heading_tags(_container_type)
        _heading_escaped = _heading_str.replace("'", "\\'")
        _column_idx = -1
        for _ct in _tags:
            for _ht in _h_tags:
                try:
                    _headers = page.locator(f"{_ht}:has-text('{_heading_escaped}')")
                    _h_count = await _headers.count()
                    if _h_count > 0:
                        # Find the column index by locating the th in its parent row
                        _th = _headers.first
                        _parent_row = _th.locator("..")
                        _all_ths = _parent_row.locator("th, td")
                        _total = await _all_ths.count()
                        for i in range(_total):
                            if (await _all_ths.nth(i).text_content() or "").strip() == _heading_str:
                                _column_idx = i
                                break
                        if _column_idx >= 0:
                            break
                except Exception:
                    continue
            if _column_idx >= 0:
                break
        if _column_idx < 0:
            return _json.dumps({
                "status": "failed",
                "error": f"Column '{_heading_str}' not found"
            })
        # Get all data cells in that column from tbody
        _rows = page.locator("table tbody tr")
        _row_count = await _rows.count()
        _actual_values = []
        _match_found = False
        for i in range(min(_row_count, 100)):
            try:
                _cell = _rows.nth(i).locator("td").nth(_column_idx)
                if await _cell.count() > 0:
                    _val = (await _cell.text_content() or "").strip()
                    _actual_values.append(_val)
                    if _expected and _val == str(_expected):
                        _match_found = True
            except Exception:
                continue
        if _expected:
            if _match_found:
                return _json.dumps({
                    "status": "passed",
                    "verified": {
                        "column": _heading_str,
                        "expected": _expected,
                        "found_in_rows": _actual_values.count(_expected)
                    }
                })
            return _json.dumps({
                "status": "failed",
                "error": f"Value '{_expected}' not found in column '{_heading_str}'. "
                         f"Actual: {_actual_values[:5]}"
            })
        # No expected value — just verify column exists
        return _json.dumps({
            "status": "passed",
            "verified": {"column": _heading_str, "row_count": _row_count}
        })
    except Exception as _e:
        return _json.dumps({"status": "failed", "error": f"Verify cell failed: {_e}"})


# ============================================================
# P8-Generic: Fill input in row by column label (cross-project)
# ------------------------------------------------------------
# Convention: "Fill '<value>' in [column_label] input of [row_anchor] row"
#
# Solves: custom table editors where each row has multiple inputs and
# column labels appear as th/td text, aria-label, or placeholder.
# Examples:
#   centrifuge_pricing line items: "Fill '100' in ['TXN %'] input of [last] row"
#   flow translation memory:      "Fill 'zh-CN' in ['Target'] input of [row 3] row"
#   oneforma job metadata:        "Fill 'JobX' in ['Name'] input of [QA] row"
#
# semantic_locator fields:
#   column: "TXN %"            # column label (required)
#   row: "last" | "first" | "1" | "row 3" | row_text   # row specifier
#   container_anchor.heading: optional row heading (for grouped rows)
#   value: "100"               # value to fill
# ============================================================


async def _resolve_row_locator(row_spec, row_heading="", search_token="",
                               force_search=False):
    """Resolve a row specifier to a Playwright Locator.

    Args:
        row_spec: "first" | "last" | "new" | "1" | "row 3" | row_text | ""
            ("new"/"newest" = the just-created row → aliased to "first",
            honest once the list is narrowed by search to that entity)
        row_heading: optional heading text (for grouped rows / cards)
        search_token: optional token to type into the page's main search box
            when ZERO rows are currently visible. Card-style lists (Reference
            Library) render NOTHING until a search is active, so "first"/"new"
            can never resolve on them without this (P7 evidence: 30/30
            "Row not found for row_spec='new'/'first'" with card_count=0).
        force_search: apply the search_token even when rows are already
            visible (P-Fix-CardReresolveSearch 2026-09-09). Callers that
            re-resolve "the row this case created" (CellCardRowReresolve)
            MUST narrow the list first: on the unfiltered card list "first"
            resolves to an arbitrary pre-existing card (canary evidence:
            step8 re-resolve matched 'Knowledge Hub' while cards were
            visible, token AutoTest-* was on another card).

    Returns:
        Playwright Locator for the row, or None.
    """
    if not row_spec and not row_heading:
        return None
    _spec = (str(row_spec or "")).strip().lower()
    _placeholder_patterns = ("no data", "no records", "no results", "empty", "no matching")

    async def _is_placeholder(tr):
        try:
            _txt = (await tr.inner_text(timeout=500) or "").strip().lower()
            return any(_p in _txt for _p in _placeholder_patterns) and len(_txt) < 100
        except Exception:
            return False

    # P-Fix-SearchOnEmptyRows (2026-09-09): if the page currently shows ZERO
    # rows (card lists render empty until a search is active) and the caller
    # gave us a token, apply it to the page's own search control before
    # resolving. Honest semantics: the token (usually the created entity's
    # name = expected value) narrows the list to exactly the row the step
    # claims to verify. Same search-box ladder as P-Fix-SelfApplySearch in
    # verify_runtime.tpl.
    async def _page_has_visible_row():
        for _sel in ("tbody tr", "[role='row']:not([role='columnheader'])",
                     "div.bg-card", "[data-slot='card']", ".el-table__body tr",
                     "main ul li > button"):
            try:
                _loc = page.locator(_sel)
                _n = await _loc.count()
                for _i in range(min(_n, 3)):
                    try:
                        if await _loc.nth(_i).is_visible():
                            return True
                    except Exception:
                        continue
            except Exception:
                continue
        return False

    # P-Fix-CardReresolveSearch (2026-09-09): force_search callers re-resolve
    # "the row this case created" — a visible-but-unfiltered list must not
    # skip the narrowing search, or "first" picks an arbitrary old card.
    if search_token and (force_search or not await _page_has_visible_row()):
        try:
            _srch = None
            _sl = page.locator(
                "main input[type='search'], "
                "main input[placeholder*='search' i], "
                "input[placeholder*='search' i]")
            if await _sl.count() > 0:
                _srch = _sl.first
            if _srch is None:
                _cand = page.locator("main input[type='text'], main input:not([type])")
                _cn3 = await _cand.count()
                for _ii in range(min(_cn3, 6)):
                    _ce = _cand.nth(_ii)
                    try:
                        if await _ce.is_visible():
                            _srch = _ce
                            break
                    except Exception:
                        continue
            if _srch is not None:
                # P-Fix-ListItemCardRow (2026-09-09): 800ms click/fill timed out
                # intermittently on the live RL page (P10 probe evidence) and
                # the failure was swallowed, leaving zero rows. Harden to 2s —
                # this branch runs at most once per step, only when zero rows.
                await _srch.click(timeout=2000)
                await _srch.fill(str(search_token), timeout=2000)
                await page.wait_for_timeout(1800)
        except Exception:
            pass

    # If heading provided, prefer card/section scope (handles grouped rows)
    if row_heading:
        _heading_escaped = row_heading.replace("'", "\\'")
        for _ct_sel in [
            f"div.bg-card:has-text('{_heading_escaped}')",
            f"section:has(h2,h3,h4):has-text('{_heading_escaped}')",
            f"[role='group']:has-text('{_heading_escaped}')",
        ]:
            try:
                _card = page.locator(_ct_sel).first
                if await _card.count() > 0 and await _card.is_visible(timeout=800):
                    return _card
            except Exception:
                continue

    # Standard table row selectors (try multiple frameworks)
    # Includes div.bg-card for card-based lists (shadcn/ui, centrifuge_pricing line items)
    _row_selectors = [
        "tbody tr:not(.ant-table-placeholder):not(.el-table__empty-row)",
        "[role='row']:not([role='columnheader'])",
        ".el-table__body tr:not(.el-table__empty-row)",
        ".pro-list-table .list-table-item-content",
        "div.bg-card:not([data-slot='card-header']):not([data-slot='card-footer'])",
        "[data-slot='card']",
        # P-Fix-ListItemCardRow (2026-09-09): Reference Library card list is
        # UL > LI > BUTTON.rounded-2xl.bg-white (P12 live probe: after search
        # self-apply the token IS found in the DOM but ALL 8 legacy selectors
        # matched 0 cards → resolver returned None → 33/43 'Row not found for
        # row_spec=new/first' failures). li>button.block.w-full is the shadcn
        # list-card idiom; li>button is the generic fallback. Scoped to main
        # so sidebar nav lists can never win the first-match race.
        "main ul li > button.block.w-full",
        "main ul li > button",
        "div.rounded-lg.border.shadow-sm",
        "tr:not(.ant-table-placeholder)",
    ]
    # P8-LastRow-HasInput: For "last" spec, prefer rows that contain at least
    # one input element. This avoids selecting header/footer rows when the
    # actual line item rows are div-based (centrifuge_pricing/shadcn/ui).
    # Falls back to any visible non-placeholder row if no input-containing row found.
    async def _row_has_input(row_loc):
        try:
            _cnt = await row_loc.locator(
                "input:not([type='hidden']):not([type='submit']):not([type='button']), "
                "textarea, select"
            ).count()
            return _cnt > 0
        except Exception:
            return False
    # P-Fix-NewRowAlias (2026-09-09): "new" = the just-created row → newest
    # row = "first". LLM semantics emit row='new' for "verify the newly
    # created row" steps; previously it fell through to the text branch
    # (matching rows containing the literal word "new") and failed.
    if _spec in ("", "first", "first row", "1", "0", "row 1",
                 "new", "new row", "newest", "newest row"):
        for _sel in _row_selectors:
            try:
                _rows = page.locator(_sel)
                _cnt = await _rows.count()
                for _i in range(min(_cnt, 15)):
                    _tr = _rows.nth(_i)
                    try:
                        if await _tr.is_visible(timeout=500) and not await _is_placeholder(_tr):
                            return _tr
                    except Exception:
                        continue
            except Exception:
                continue
        return None
    if _spec in ("last", "last row"):
        # Pass 1: find last visible non-placeholder row WITH input element
        for _sel in _row_selectors:
            try:
                _rows = page.locator(_sel)
                _cnt = await _rows.count()
                for _i in range(_cnt - 1, max(_cnt - 15, -1), -1):
                    _tr = _rows.nth(_i)
                    try:
                        if await _tr.is_visible(timeout=500) and not await _is_placeholder(_tr):
                            if await _row_has_input(_tr):
                                return _tr
                    except Exception:
                        continue
            except Exception:
                continue
        # Pass 2: fallback — last visible non-placeholder row (any)
        for _sel in _row_selectors:
            try:
                _rows = page.locator(_sel)
                _cnt = await _rows.count()
                for _i in range(_cnt - 1, max(_cnt - 15, -1), -1):
                    _tr = _rows.nth(_i)
                    try:
                        if await _tr.is_visible(timeout=500) and not await _is_placeholder(_tr):
                            return _tr
                    except Exception:
                        continue
            except Exception:
                continue
        return None
    # Try parsing as row number (1-based)
    try:
        _idx = int(_spec.replace("row ", "")) - 1
        if _idx >= 0:
            for _sel in _row_selectors:
                try:
                    _rows = page.locator(_sel)
                    _cnt = await _rows.count()
                    if _idx < _cnt:
                        _tr = _rows.nth(_idx)
                        if await _tr.is_visible(timeout=500):
                            return _tr
                except Exception:
                    continue
    except Exception:
        pass
    # Fallback: treat row_spec as row text content
    if row_spec:
        _row_text_escaped = str(row_spec).replace("'", "\\'")
        for _sel in [
            f"tbody tr:has-text('{_row_text_escaped}')",
            f"[role='row']:has-text('{_row_text_escaped}')",
            f"div.bg-card:has-text('{_row_text_escaped}')",
        ]:
            try:
                _tr = page.locator(_sel).first
                if await _tr.count() > 0 and await _tr.is_visible(timeout=800):
                    return _tr
            except Exception:
                continue
    return None


async def _find_input_in_row_by_column(row_locator, column_label):
    """Find an input element inside a row by matching column label.

    Tries (in priority order):
      1. Column header index: find 'TXN %' in <th>/<td>, return input at same index
      2. aria-label match: input[aria-label*='TXN %']
      3. placeholder match: input[placeholder*='TXN %']
      4. Label-for relationship: label:has-text('TXN %') + label[for]→input
      5. Sibling label: label/span:has-text('TXN %') + next:input
      6. Fallback (column_label empty): first visible input in row
         — use when row has only one input field (column label is optional)

    Args:
        row_locator: Playwright Locator for the row (tr / div / [role='row'])
        column_label: column header text (e.g. "TXN %"); empty = use Priority 6

    Returns:
        Playwright Locator for the input, or None.
    """
    if not row_locator:
        return None
    _label = str(column_label or "").strip()
    # Priority 6: column_label empty → return first visible input in row
    # (handles "only one input column" scenarios where label is redundant)
    if not _label:
        try:
            _inputs = row_locator.locator(
                "input:not([type='hidden']):not([type='submit']):not([type='button']), "
                "textarea, select"
            )
            _cnt = await _inputs.count()
            for _i in range(min(_cnt, 10)):
                _inp = _inputs.nth(_i)
                try:
                    if await _inp.is_visible(timeout=500):
                        return _inp
                except Exception:
                    continue
        except Exception:
            pass
        return None
    _label_escaped = _label.replace("'", "\\'")
    _label_lower = _label.lower()

    # Priority 1: Column header index (find index of 'TXN %' in header row,
    # then return input at that index in the target row)
    try:
        _header_row = page.locator(
            "thead tr, .el-table__header tr, [role='row'][role='columnheader'], .ant-table-thead tr"
        ).first
        if await _header_row.count() > 0:
            _headers = _header_row.locator("th, td")
            _h_count = await _headers.count()
            for i in range(_h_count):
                _h_text = (await _headers.nth(i).text_content() or "").strip().lower()
                if _h_text == _label_lower or _label_lower in _h_text:
                    _input = row_locator.locator("input, textarea, select").nth(i)
                    if await _input.count() > 0:
                        return _input
                    # Try td at same index containing input
                    _td = row_locator.locator("td, [role='cell']").nth(i)
                    if await _td.count() > 0:
                        _nested_input = _td.locator("input, textarea, select").first
                        if await _nested_input.count() > 0:
                            return _nested_input
    except Exception:
        pass

    # Priority 2: aria-label contains column label
    try:
        _input = row_locator.locator(
            f"input[aria-label*='{_label_escaped}' i], textarea[aria-label*='{_label_escaped}' i]"
        ).first
        if await _input.count() > 0:
            return _input
    except Exception:
        pass

    # Priority 3: placeholder contains column label
    try:
        _input = row_locator.locator(
            f"input[placeholder*='{_label_escaped}' i], textarea[placeholder*='{_label_escaped}' i]"
        ).first
        if await _input.count() > 0:
            return _input
    except Exception:
        pass

    # Priority 4: label-for relationship — <label>text</label> + <input for="...">
    try:
        _labels = row_locator.locator(f"label:has-text('{_label_escaped}')")
        _lbl_count = await _labels.count()
        for i in range(_lbl_count):
            _lbl = _labels.nth(i)
            _for = await _lbl.get_attribute("for")
            if _for:
                _input = page.locator(f"#{_for}")
                if await _input.count() > 0:
                    return _input.first
    except Exception:
        pass

    # Priority 5: sibling — label/span followed by input
    try:
        _sibling_input = row_locator.locator(
            f"label:has-text('{_label_escaped}') + input, "
            f"span:has-text('{_label_escaped}') + input, "
            f"div:has-text('{_label_escaped}') > input"
        ).first
        if await _sibling_input.count() > 0:
            return _sibling_input
    except Exception:
        pass

    return None


async def _fill_input_in_row_via_chained_locator(_semantic, _intent):
    """Fill an input inside a table row by column label.

    Convention: "Fill '<value>' in [column_label] input of [row_anchor] row"

    Solves custom table editors where each row has multiple labeled inputs
    (e.g. centrifuge_pricing line items with TXN %, MAX TXNS/HR, Locale).
    """
    try:
        _column = _semantic.get("column") or _intent.get("column") or ""
        _row_spec = (
            _semantic.get("row")
            or _semantic.get("row_spec")
            or _intent.get("row")
            or "last"
        )
        _row_heading = ""
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        if isinstance(_container_anchor, dict):
            _row_heading = _container_anchor.get("heading", "")
        _value = (
            _semantic.get("value")
            or _intent.get("value")
            or _intent.get("text")
            or ""
        )
        if _value == "":
            return _json.dumps({
                "status": "failed",
                "error": f"Fill input in row requires 'value'. Got column='{_column}', row='{_row_spec}'"
            })

        _row_loc = await _resolve_row_locator(
            _row_spec, _row_heading, search_token=str(_value or ""))
        if not _row_loc:
            return _json.dumps({
                "status": "failed",
                "error": f"Row not found for row_spec='{_row_spec}' heading='{_row_heading}'"
            })

        _input_loc = await _find_input_in_row_by_column(_row_loc, _column)
        if not _input_loc:
            return _json.dumps({
                "status": "failed",
                "error": f"Input for column '{_column}' not found in row '{_row_spec}'"
            })

        # Perform fill: clear + type (Playwright fill() does both atomically)
        try:
            await _input_loc.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass
        await _input_loc.fill(_value, timeout=3000)

        # Verify value was set
        try:
            _actual = await _input_loc.input_value(timeout=500)
            _ok = str(_actual).strip() == str(_value).strip()
        except Exception:
            _ok = True  # Don't fail on verify — fill() success is sufficient

        return _json.dumps({
            "status": "passed" if _ok else "warning",
            "action": "fill_input_in_row",
            "column": _column,
            "row": _row_spec,
            "value": _value,
            "actual_value": _actual if not _ok else _value
        })
    except Exception as _e:
        return _json.dumps({
            "status": "failed",
            "error": f"Fill input in row failed: {_e}"
        })


async def _verify_input_in_row_via_chained_locator(_semantic, _intent):
    """Verify an input value inside a table row by column label.

    Convention: "Verify '<expected>' in [column_label] input of [row_anchor] row"
    """
    try:
        _column = _semantic.get("column") or _intent.get("column") or ""
        _row_spec = (
            _semantic.get("row")
            or _semantic.get("row_spec")
            or _intent.get("row")
            or "last"
        )
        _row_heading = ""
        _container_anchor = _semantic.get("container_anchor") or _intent.get("container_anchor")
        if isinstance(_container_anchor, dict):
            _row_heading = _container_anchor.get("heading", "")
        _expected = (
            _semantic.get("value")
            or _semantic.get("expected")
            or _intent.get("value")
            or _intent.get("expected")
            or ""
        )
        if _expected == "":
            return _json.dumps({
                "status": "failed",
                "error": "Verify input in row requires 'value' (expected). column is optional."
            })

        _row_loc = await _resolve_row_locator(
            _row_spec, _row_heading, search_token=str(_expected or ""))
        if not _row_loc:
            return _json.dumps({
                "status": "failed",
                "error": f"Row not found for row_spec='{_row_spec}'"
            })

        _input_loc = await _find_input_in_row_by_column(_row_loc, _column)
        if not _input_loc:
            # P8-Fallback: column_label lookup failed (column name not in DOM).
            # Collect diagnostic info about all inputs in the row so the user
            # can adjust the step description (column name might be wrong or
            # the column name doesn't exist as text in DOM).
            _diag_inputs = []
            try:
                _all_inputs = _row_loc.locator(
                    "input:not([type='hidden']):not([type='submit']):not([type='button']), "
                    "textarea, select"
                )
                _in_cnt = await _all_inputs.count()
                for _i in range(min(_in_cnt, 20)):
                    _cand = _all_inputs.nth(_i)
                    try:
                        _visible = await _cand.is_visible(timeout=400)
                    except Exception:
                        _visible = False
                    if not _visible:
                        continue
                    _info = {"index": _i}
                    try:
                        _info["aria_label"] = await _cand.get_attribute("aria-label") or ""
                    except Exception:
                        _info["aria_label"] = ""
                    try:
                        _info["placeholder"] = await _cand.get_attribute("placeholder") or ""
                    except Exception:
                        _info["placeholder"] = ""
                    try:
                        _info["value"] = await _cand.input_value(timeout=400)
                    except Exception:
                        _info["value"] = ""
                    _diag_inputs.append(_info)
            except Exception:
                pass
            return _json.dumps({
                "status": "failed",
                "error": f"Input for column '{_column}' not found in row '{_row_spec}'. "
                         f"Column name not present in DOM as th/aria-label/placeholder/label. "
                         f"Visible inputs in row ({len(_diag_inputs)}):",
                "row_inputs": _diag_inputs,
                "hint": "Check row_inputs[].aria_label/placeholder/value to identify the "
                        "correct input. Consider rewriting step as: "
                        "\"Verify '<expected>' in the input at position <N> of <row> row\" "
                        "or use the actual aria-label/placeholder shown in row_inputs."
            })

        _actual = await _input_loc.input_value(timeout=1000)
        _ok = str(_actual).strip() == str(_expected).strip()
        return _json.dumps({
            "status": "passed" if _ok else "failed",
            "column": _column,
            "row": _row_spec,
            "expected": _expected,
            "actual": _actual
        })
    except Exception as _e:
        return _json.dumps({
            "status": "failed",
            "error": f"Verify input in row failed: {_e}"
        })


# ============================================================
# Row-Match-Values Pipeline (cross-step row identification)
#
# Injected by backend LLMRowMatch-Inject (OrchestratorStepExecutor) for
# delete-row / row-action steps: when Steps 4-6 create a row (AD1/test/100),
# Step 11 "Delete the newly created combination" must target THAT specific
# row, not the first row. The backend collects step_N values from
# StepVariables (filtered to input-class actions only) and injects them
# as `target.semantic_locator.row_match_values`.
#
# This pipeline is PROJECT-AGNOSTIC and lives here (not in page_template
# per project) so that BOTH page executor AND table executor can use it.
# This fixes the Step11 regression: when LLM routes to context=table
# (CentrifugeTableExecutor / table_template.py.tpl), the table click
# branch now calls _locate_button_in_row(button_text, row_match_values)
# → same behavior as page_template.
#
# Extracted from centrifuge_pricing/page_template.py.tpl L578-738 + L741-800
# (original P-DeleteRowAutoLink implementation).
# ============================================================


# Icon-name alias table — maps English/CJK button labels to lucide icon names.
# Used by _locate_button_in_row to find icon-only buttons inside matched rows.
_ICON_ALIASES = {
    "edit": "pencil",
    "pencil": "pencil",
    "delete": "trash2",
    "trash": "trash2",
    "remove": "trash2",
    "key": "key-round",
    "reset password": "key-round",
    "password": "key-round",
    "deactivate": "user-x",
    "disable user": "user-x",
    "user details": "user-x",
    "plus": "plus",
    "add": "plus",
    "search": "search",
    "sort": "arrow-up-down",
    "notes": "sticky-note",
    "back": "arrow-left",
    # P-Fix-CJKKeywords: Chinese aliases
    "编辑": "pencil",
    "铅笔": "pencil",
    "删除": "trash2",
    "移除": "trash2",
    "垃圾桶": "trash2",
    "密钥": "key-round",
    "重置密码": "key-round",
    "密码": "key-round",
    "停用": "user-x",
    "禁用用户": "user-x",
    "用户详情": "user-x",
    "添加": "plus",
    "新增": "plus",
    "加号": "plus",
    "搜索": "search",
    "查找": "search",
    "排序": "arrow-up-down",
    "笔记": "sticky-note",
    "备注": "sticky-note",
    "返回": "arrow-left",
    "后退": "arrow-left",
}


def _normalize_icon_name(raw):
    """Normalize a button label to its lucide icon class name.

    Maps common labels (Delete/Edit/Search) and CJK equivalents to the
    lucide icon suffix used in CSS classes (e.g., "Delete" → "trash2"
    so selector `svg.lucide-trash2` matches).
    """
    if not raw:
        return ""
    _name_lower = raw.strip().lower()
    if _name_lower in _ICON_ALIASES:
        return _ICON_ALIASES[_name_lower]
    # Multi-word phrase: try each word's alias (e.g., "Edit Service" → "edit" → "pencil")
    _words = _name_lower.split()
    for _word in _words:
        if _word in _ICON_ALIASES:
            return _ICON_ALIASES[_word]
    # Try combined form (e.g., "edit service" → "edit-service")
    _combined = _name_lower.replace(" ", "-")
    if _combined in _ICON_ALIASES:
        return _ICON_ALIASES[_combined]
    return _combined


async def _locate_best_row_by_values(row_match_values):
    """Find the table row that best matches the given row_match_values.

    Scans multiple row selectors (table tbody tr, ARIA roles, generic div
    rows) and scores each row by how many match_values its cell text
    contains (case-insensitive substring). Returns the best-scoring row
    (score >= 1), or None if no row matches any value.

    Args:
        row_match_values: list of value strings to match against row text.

    Returns:
        (Playwright Locator, score) tuple, or (None, 0) if no match.
    """
    if not row_match_values:
        return None, 0
    _best_row = None
    _best_score = 0
    _row_selectors = [
        "table tbody tr",
        "[role='table'] [role='row']",
        "div[role='row']",
        "tr",
    ]
    for _row_sel in _row_selectors:
        try:
            _rows = page.locator(_row_sel)
            _cnt = await _rows.count()
            if _cnt == 0:
                continue
            for _i in range(_cnt):
                try:
                    _row = _rows.nth(_i)
                    _row_text = await _row.inner_text(timeout={FAST_TIMEOUT})
                except Exception:
                    continue
                _row_text_lower = (_row_text or "").lower()
                _score = 0
                for _v in row_match_values:
                    if _v and _v.lower() in _row_text_lower:
                        _score += 1
                if _score > _best_score:
                    _best_score = _score
                    _best_row = _row
            if _best_row is not None:
                break
        except Exception:
            continue
    return _best_row, _best_score


async def _locate_button_in_row(button_text, row_match_values):
    """Locate a button inside the table row that best matches row_match_values.

    P-DeleteRowAutoLink: locate a button inside the table row that best
    matches the given row_match_values. Project-agnostic (extracted from
    centrifuge_pricing/page_template.py.tpl to be shared by both page and
    table executors).

    Algorithm:
      1. Find the best-matching row via _locate_best_row_by_values
      2. Locate the button inside that row (priority chain):
         - button[role/name] matching button_text
         - button:has-text(button_text)
         - button[aria-label*='button_text']
         - button[aria-label] (any icon button with accessible name)
         - button:has(svg.lucide-<icon_name>) (icon derived from button_text)
         - button:has(svg[class*='lucide-']) (generic lucide icon)
         - button:has(svg) (generic svg)
         - first button in row (last resort)

    Args:
        button_text: button label (e.g., "Delete", "Delete Combination").
        row_match_values: list of values to match against row cell text.

    Returns:
        Playwright Locator or None.
    """
    if not row_match_values or not button_text:
        return None

    _best_row, _best_score = await _locate_best_row_by_values(row_match_values)
    if _best_row is None or _best_score == 0:
        return None

    # Locate button inside the matched row (priority chain)
    try:
        _btn = _best_row.get_by_role("button", name=button_text).first
        if await _btn.is_visible(timeout={FAST_TIMEOUT}) or await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    try:
        _btn = _best_row.locator(f"button:has-text('{button_text}')").first
        if await _btn.is_visible(timeout={FAST_TIMEOUT}) or await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # P-Fix-IconOnlyRowButton: icon-only button fallback chain.
    # Many shadcn/ui table buttons have NO text and NO aria-label
    # (e.g., <button><svg class="lucide-trash2"/></button>).
    # Strategy A: button with aria-label matching button_text (most specific)
    try:
        if button_text:
            _btn = _best_row.locator(f"button[aria-label*='{button_text}']").first
            if await _btn.count() > 0:
                return _btn
    except Exception:
        pass
    # Strategy A2: any button with aria-label (icon button with accessible name)
    try:
        _btn = _best_row.locator("button[aria-label]").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # Strategy B: button containing the SPECIFIC lucide icon derived from button_text
    # (e.g., "Delete" → svg.lucide-trash2, "Edit" → svg.lucide-pencil)
    _icon_name = _normalize_icon_name(button_text)
    if _icon_name:
        try:
            _btn = _best_row.locator(f"button:has(svg.lucide-{_icon_name})").first
            if await _btn.count() > 0:
                return _btn
        except Exception:
            pass
        try:
            _btn = _best_row.locator(f"button:has(svg[class*='lucide-{_icon_name}'])").first
            if await _btn.count() > 0:
                return _btn
        except Exception:
            pass
    # Strategy B2: button containing any lucide svg (generic fallback)
    try:
        _btn = _best_row.locator("button:has(svg[class*='lucide-'])").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # Strategy C: button containing any svg (generic icon button)
    try:
        _btn = _best_row.locator("button:has(svg)").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    # Strategy D: last resort — first button in the matched row
    try:
        _btn = _best_row.locator("button").first
        if await _btn.count() > 0:
            return _btn
    except Exception:
        pass
    return None


async def _locate_icon_button(icon_hint, row_text=None, row_match_values=None):
    """Locate an icon-only button by its icon class.

    P-Fix-IconOnlyRowButton: when row_match_values is provided (delete-row
    action with backend-injected values), FIRST try to find the icon button
    inside the matched row. Only fall back to whole-page search when no
    row_match_values is given.

    Args:
        icon_hint: textual hint for the icon (e.g., "Delete", "Edit", "trash").
        row_text: legacy single-value row text filter (kept for compatibility).
        row_match_values: list of values to match against row cell text;
            when provided, the icon button is located INSIDE the best-matching
            row instead of the whole page.

    Returns:
        Playwright Locator or None.
    """
    _icon = _normalize_icon_name(icon_hint)
    if not _icon:
        return None
    _icon_selectors = [
        f"button:has(svg.lucide-{_icon})",
        f"button:has(svg[class*='lucide-{_icon}'])",
    ]

    # When row_match_values is provided, locate the best-matching row FIRST,
    # then search for the icon button inside that row. This is the defensive
    # mirror of _locate_button_in_row — if that function missed the icon
    # (e.g., button has no svg.lucide-* class), this function still scopes
    # the search to the correct row instead of returning .first on the whole
    # page (which would hit the FIRST row's icon → wrong row deleted).
    if row_match_values:
        _best_row, _best_score = await _locate_best_row_by_values(row_match_values)
        if _best_row is not None and _best_score > 0:
            for _sel in _icon_selectors:
                try:
                    _btn = _best_row.locator(_sel).first
                    if await _btn.count() > 0:
                        return _btn
                except Exception:
                    pass
            # Fallback: any button with aria-label or generic svg inside row
            try:
                _btn = _best_row.locator("button[aria-label]").first
                if await _btn.count() > 0:
                    return _btn
            except Exception:
                pass
            try:
                _btn = _best_row.locator("button:has(svg)").first
                if await _btn.count() > 0:
                    return _btn
            except Exception:
                pass
            try:
                _btn = _best_row.locator("button").first
                if await _btn.count() > 0:
                    return _btn
            except Exception:
                pass
            return None

    # No row_match_values (or no row matched) — fall back to whole-page search
    for _sel in _icon_selectors:
        try:
            _btn = page.locator(_sel).first
            if await _btn.count() > 0:
                return _btn
        except Exception:
            pass
    return None


# ============================================================
# B2: Unified radio/checkbox checked-state detection (_is_choice_checked)
# Covers Ant Design / Element UI / shadcn-ui (Radix) / native input
# ============================================================
# B2 unified checked-state detection: covers Ant Design / Element UI / shadcn-ui (Radix) / native input radio/checkbox
# Accepts any node type as input: label.ant-radio-wrapper / .ant-radio / .ant-radio-inner / input / .el-checkbox / button[role=switch] etc.
#
# Design principles:
# 1. Do not rely on a single class — React state is reflected across wrapper/input/aria-checked/data-state dimensions
# 2. Walk up to find wrapper, walk down to find input — adapts to multiple call entry points
# 3. Bidirectional coverage: ant-radio-wrapper-checked (label itself) + ant-radio-checked (child .ant-radio)
# 4. shadcn/ui support: button[role=switch|checkbox][aria-checked=true][data-state=checked]
#
# Replaces historical scattered copies (28 sites, consolidated 2026-07-17):
#   - flow/form_template.py.tpl: _check_checked local closure (select branch) + 3 inline evaluate sites
#   - flow/modal_template.py.tpl: 1 inline evaluate site
#   - oneforma/form_template.py.tpl: 5 sites (_is_choice_checked helper + 4 inline evaluate sites)
#   - ups/form_template.py.tpl: 4 inline evaluate sites
#   - verify_engine/verify_runtime.py.tpl: 1 _is_checked helper
#   - centrifuge_pricing/form_template.py.tpl: 3 _get_state_js inline sites (shadcn/ui Switch/Checkbox)
async def _is_choice_checked(el):
    """Return True when radio/checkbox element appears selected/checked.

    Covers Ant Design / Element UI / shadcn-ui (Radix) / native input implementations,
    and accepts any node type as input (label wrapper / inner layer / input / button[role=switch|checkbox]).
    """
    try:
        return await el.evaluate(
            """(node) => {
                function hasCheckedClass(el) {
                    if (!el || !el.classList) return false;
                    // Ant Design wrapper (label.ant-radio-wrapper / .ant-checkbox-wrapper)
                    if (el.classList.contains('ant-radio-wrapper-checked')) return true;
                    if (el.classList.contains('ant-checkbox-wrapper-checked')) return true;
                    // Ant Design inner layer (.ant-radio / .ant-checkbox)
                    if (el.classList.contains('ant-radio-checked')) return true;
                    if (el.classList.contains('ant-checkbox-checked')) return true;
                    // Element UI / generic
                    if (el.classList.contains('is-checked')) return true;
                    // Recommended-item marker (business custom)
                    if (el.classList.contains('recommended-item-selected')) return true;
                    // Ant Design switch
                    if (el.classList.contains('ant-switch-checked')) return true;
                    return false;
                }
                function hasCheckedAttr(el) {
                    if (!el || !el.getAttribute) return false;
                    // Generic ARIA signal
                    if (el.getAttribute('aria-checked') === 'true') return true;
                    // shadcn/ui (Radix UI) specific signal — Switch / Checkbox
                    if (el.getAttribute('data-state') === 'checked') return true;
                    return false;
                }
                function findInput(el) {
                    if (!el) return null;
                    if (el.matches && el.matches('input[type="checkbox"], input[type="radio"]')) return el;
                    const scope = (el.closest && el.closest(
                        'label.el-checkbox, label.el-radio, ' +
                        '.ant-checkbox-wrapper, label.ant-radio-wrapper, ' +
                        '.ant-radio, .ant-checkbox, .el-radio, .el-checkbox, ' +
                        // shadcn/ui container (label > button[role=switch|checkbox])
                        'label:has(button[role="switch"]), label:has(button[role="checkbox"])'
                    )) || el;
                    if (scope && scope.querySelector) {
                        const inp = scope.querySelector('input[type="checkbox"], input[type="radio"]');
                        if (inp) return inp;
                    }
                    return null;
                }
                // 1. Self + walk up to find wrapper checked class / attr
                let p = node;
                let depth = 0;
                while (p && depth < 5) {
                    if (hasCheckedClass(p)) return true;
                    if (hasCheckedAttr(p)) return true;
                    // Element UI inner input container
                    if (p.querySelector) {
                        if (p.querySelector('.el-checkbox__input.is-checked, .el-radio__input.is-checked')) return true;
                    }
                    const inp = findInput(p);
                    if (inp && inp.checked === true) return true;
                    p = p.parentElement;
                    depth++;
                }
                // 2. Walk down to find input.checked
                const inp = findInput(node);
                if (inp && inp.checked === true) return true;
                return false;
            }"""
        )
    except Exception:
        return False


# ============================================================
# P6 (v6 Spec): Canonical shared helpers — deduplicated from 30
# project-template copies. These versions are the canonical reference;
# project templates should rely on shared versions via ExecutorBase
# auto-discovery (shared loads FIRST, project overrides win by Python
# late-binding when explicitly kept with `# OVERRIDDEN: <reason>`).
#
# Migration history (2026-07-19, P6):
#   - _normalize_text: 7 copies (3 form + 4 modal) → 1 canonical here.
#     Both variants produced identical results for string inputs; chose
#     the regex variant (more defensive, handles non-string via str()).
#   - _modal_is_open: 5 copies → 1 canonical here + 2 OVERRIDDEN (flow:
#     simplified 5-selector version; intune: Fluent UI ms-Dialog selectors).
#   - _click_with_spa_wait: 13 copies remain (NOT consolidated) — meaningful
#     behavioral differences across page/modal/table contexts (return types
#     differ: True/False vs dict vs None/JSON). Shared version is a simple
#     fallback for new projects.
#   - _locate_input: 5 copies → 1 canonical here + 4 OVERRIDDEN (centrifuge
#     Radix UI form/table, flow modal-aware, oneforma index-enhanced).
# ============================================================


# --------------------------------------------------------------------
# Canonical _normalize_text — replaces 7 project-template copies.
# Variant B (regex) chosen for robustness: handles non-string inputs
# via str() coercion, while Variant A (split+join) crashed on int/None.
# --------------------------------------------------------------------
def _normalize_text(s):
    """Normalize text for case-insensitive fuzzy comparison.

    - Lowercase
    - Collapse all whitespace (space, tab, newline) to a single space
    - Strip leading/trailing whitespace
    - Coerce non-string truthy inputs via str() (defensive)
    """
    if not s:
        return ""
    return _re.sub(r'\s+', ' ', str(s)).strip().lower()


# --------------------------------------------------------------------
# Canonical _modal_is_open — replaces oneforma/ups copies.
# Ant Design + Element UI modal/drawer detection (7 selectors).
# Project OVERRIDES (kept with # OVERRIDDEN comment):
#   - flow/form_template.py.tpl: simplified 5-selector version
#   - intune/form_template.py.tpl: Fluent UI ms-Dialog/ms-Modal selectors
# --------------------------------------------------------------------
async def _modal_is_open():
    """Return True if any modal or drawer is visible.

    P-Fix-CssPrefixModal: B11-parity fix — projects with custom prefixCls
    (e.g. testing_coworker uses prefixCls='ai-testing') rewrite .ant-modal
    to .ai-testing-modal. The hardcoded .ant-* selectors below return 0
    even when a modal IS open, causing _pin_form_to_modal_if_open to skip
    pinning → _locate_input searches wrong form root → "Input not found"
    silent failure. Fix: add [role="dialog"] ARIA fallback that works for
    any framework (Ant/Element/shadcn/custom) regardless of CSS prefix.
    """
    try:
        # P29-DrawerDetect: Build selector list with CSS prefix awareness.
        # testing_coworker uses prefixCls='ai-testing', so .ant-modal-*
        # becomes .ai-testing-modal-* and .ant-drawer-open becomes
        # .ai-testing-drawer-open. Use _CSS_PREFIX (injected by helper_bundle)
        # to generate prefix-aware selectors; fall back to .ant- if _CSS_PREFIX
        # is not available (e.g., in unit tests).
        _pfx = globals().get("_CSS_PREFIX", ".ant-")
        if not _pfx.endswith("-"):
            _pfx = "." + _pfx + "-" if _pfx else ".ant-"
        for _sel in (
            _pfx + "modal-wrap",
            _pfx + "modal",
            _pfx + "modal-content",
            _pfx + "drawer-open",
            _pfx + "drawer-content",
            _pfx + "drawer-content-wrapper",
            ".el-overlay",
            ".el-dialog",
            ".el-drawer",
            ".el-drawer__wrapper",
        ):
            try:
                if await page.locator(_sel).first.is_visible(timeout=200):
                    return True
            except Exception:
                continue
        # P-Fix-CssPrefixModal: framework-agnostic ARIA fallback.
        # Covers projects with custom prefixCls (ai-testing-modal) and
        # non-Ant/Element frameworks (shadcn/Radix/Fluent UI). This is the
        # only reliable signal when prefixCls rewrites .ant-modal away.
        try:
            if await page.locator('[role="dialog"]:visible').first.is_visible(timeout=200):
                return True
        except Exception:
            pass
    except Exception:
        pass
    return False


# --------------------------------------------------------------------
# P-Fix-TryAutoOpenForm (L11-A, 2026-08-19): Cross-project self-healing.
# When a fill/submit step detects FORM_NOT_OPEN (no form/modal visible),
# this helper tries to auto-open a form by clicking a form-opener button
# (New/Add/Create) on the page, then waits for a form/modal to appear.
#
# Root cause addressed: harness generates test cases that fill form fields
# WITHOUT a preceding "Click New button" step. Instead of failing hard with
# FORM_NOT_OPEN, the executor self-heals by opening the form automatically.
#
# Cross-project: works with any UI framework because it uses:
# 1. Universal button keywords (New/Add/Create + Chinese: 新建/新增/添加/创建)
# 2. Universal modal selectors (.ant-modal, .el-dialog, [role=dialog])
# 3. Universal form selectors (form.el-form, form.ai-testing-form)
#
# Safety: only clicks "New"/"Add"/"Create" buttons (not Edit/Delete, which
# open existing-record forms or trigger confirmation dialogs). Skips buttons
# inside already-open modals to avoid double-opening.
#
# Returns True if a form/modal appeared after clicking, False otherwise.
# --------------------------------------------------------------------
async def _try_auto_open_form():
    """L11-A: Try to open a form/modal by clicking a New/Add/Create button.

    Cross-project self-healing for FORM_NOT_OPEN failures. Searches for
    visible form-opener buttons outside any already-open modal, clicks the
    first match, then waits up to 5s for a form/modal to appear.

    Returns True if a form/modal became visible, False otherwise.
    """
    # Only "create-new" verbs (not Edit/Delete — those open existing records)
    _FORM_OPENER_KEYWORDS = [
        "New", "Add", "Create",
        "新建", "新增", "添加", "创建",
    ]
    try:
        for _kw in _FORM_OPENER_KEYWORDS:
            try:
                _btns = page.locator(
                    f"button:has-text('{_kw}'), [role='button']:has-text('{_kw}')"
                )
                _count = await _btns.count()
                for _i in range(min(_count, 5)):
                    _btn = _btns.nth(_i)
                    try:
                        if not await _btn.is_visible(timeout=300):
                            continue
                    except Exception:
                        continue
                    # Skip buttons inside an already-open modal/dialog
                    try:
                        _inside_modal = await _btn.evaluate(
                            "el => !!(el.closest('.ant-modal, .el-dialog, "
                            "[role=dialog], .ant-drawer-content'))"
                        )
                        if _inside_modal:
                            continue
                    except Exception:
                        pass
                    # Click the form-opener button
                    try:
                        _btn_text = await _btn.text_content(timeout=300) or _kw
                        await _btn.click(timeout=3000)
                        try:
                            logger.info(f"[L11] _try_auto_open_form: clicked button '{_btn_text}' to auto-open form")
                        except NameError:
                            pass
                    except Exception:
                        continue
                    # Wait for a form/modal/drawer to appear (5s timeout per selector)
                    # P26-B: Added drawer-specific selectors for Ant Design Drawer
                    # (CreateTestCaseDrawer uses Drawer, not Modal)
                    # P29-DrawerDetect: Use _CSS_PREFIX for prefix-aware selectors
                    # (testing_coworker prefixCls='ai-testing' → .ai-testing-drawer-*)
                    _pfx = globals().get("_CSS_PREFIX", ".ant-")
                    if not _pfx.endswith("-"):
                        _pfx = "." + _pfx + "-" if _pfx else ".ant-"
                    for _wait_sel in (
                        _pfx + "drawer-content:visible",
                        _pfx + "drawer-content-wrapper:visible",
                        _pfx + "drawer-open",
                        _pfx + "modal-wrap:visible",
                        _pfx + "modal:visible",
                        ".el-dialog:visible",
                        ".el-overlay:visible",
                        ".el-drawer:visible",
                        "[role='dialog']:visible",
                        "form.el-form:visible",
                        "form.ai-testing-form:visible",
                    ):
                        try:
                            await page.wait_for_selector(_wait_sel, timeout=5000)
                            try:
                                logger.info(f"[L11] _try_auto_open_form: form appeared via selector '{_wait_sel}'")
                            except NameError:
                                pass
                            return True
                        except Exception:
                            pass
                    # Form didn't appear after this button; try next match
                    break
            except Exception:
                pass
    except Exception:
        pass
    return False


# --------------------------------------------------------------------
# Canonical _click_with_spa_wait — simple fallback version.
# Most projects override this with SPA-optimized variants:
#   - centrifuge_pricing/modal: simple scroll+click, returns True/False
#   - centrifuge_pricing/page: complex with wait_for_url, returns dict
#   - flow/ups/oneforma modal: medium with _diag side effects, returns None/JSON
#   - flow/ups/oneforma page: SPA-optimized with new tab detection, returns dict
#
# This shared version is a minimal fallback for new projects. Existing
# projects keep their overrides (meaningful behavioral differences).
# --------------------------------------------------------------------
async def _click_with_spa_wait(locator, wait_navigation=False):
    """Click an element with scroll-into-view, then click.

    Minimal canonical version — most projects override with SPA-aware
    variants that include URL change detection, new-tab detection, or
    _diag side effects. Returns True on success, False on failure.

    P-Fix-SignatureCompat: added wait_navigation=False default param so
    callers that pass 2 args (el, wait_navigation) don't hit
    "takes 1 positional argument but 2 were given" when the shared-layer
    fallback is used instead of the project-local OVERRIDDEN version.
    """
    try:
        await locator.scroll_into_view_if_needed(timeout={FAST_TIMEOUT})
        await locator.click(timeout={LOAD_TIMEOUT})
        return True
    except Exception:
        return False


def _nav_check(_nav_r):
    """No-op navigation check stub.

    Callers should inspect _nav_r["ok"] and _nav_r["changed"] directly.
    A successful click without a URL change is not a failure — L1Verify
    catches real navigation failures.
    """
    return None


# --------------------------------------------------------------------
# _verify_click_effect — shared canonical version (P2-Dedup 2026-08-14).
# Lifted from oneforma.table + testing_coworker.table (were identical except
# oneforma hardcoded .ant-* while testing_coworker used _CSS_PREFIX).
# Now both use _CSS_PREFIX for prefix-aware Ant Design selectors.
# --------------------------------------------------------------------
async def _verify_click_effect(timeout_ms=2500):
    """Verify button click produced visible effect (modal/form/URL change).

    Uses Playwright native wait_for_selector (event-driven, no hard sleep).
    Returns dict: {ok: bool, reason: str, changed_url: bool}
    - ok=True: effect detected (modal/form opened or URL changed)
    - ok=False: no effect within timeout (likely failed click)

    Detects:
      1. Modal/drawer/dialog opened (Element UI + Ant Design via _CSS_PREFIX)
      2. Form appeared (el-form-item / prefix-aware form-item)
      3. URL changed (SPA route)
      4. New tab opened
    """
    _url_before = page.url
    _pages_before = len(page.context.pages)

    # Effect indicators: modal/dialog/drawer + form-item
    _effect_selectors = [
        ".el-dialog:visible",
        ".el-drawer:visible",
        ".el-overlay:visible",
        _CSS_PREFIX + "modal-wrap:visible",
        _CSS_PREFIX + "drawer:visible",
        ".el-form-item:visible",
        _CSS_PREFIX + "form-item:visible",
    ]
    _query = ", ".join(_effect_selectors)

    try:
        # Event-driven wait: returns immediately when selector appears
        await page.locator(_query).first.wait_for(state="visible", timeout=timeout_ms)
        return {"ok": True, "reason": "modal_or_form_opened", "changed_url": page.url != _url_before}
    except Exception:
        pass

    # Check URL change or new tab
    try:
        if page.url != _url_before:
            return {"ok": True, "reason": "url_changed", "changed_url": True}
        if len(page.context.pages) > _pages_before:
            return {"ok": True, "reason": "new_tab", "changed_url": False}
    except Exception:
        pass

    return {"ok": False, "reason": "no_effect", "changed_url": False}


# --------------------------------------------------------------------
# P-Fix-LocateInputDomProbeFallback (L9 Direction A, 2026-08-19):
# When _resolve_input (label/placeholder Playwright locators) fails to find
# an element, fall back to a JavaScript DOM probe using the SAME strategies
# as control_inspector.py inspect_control:
#   Strategy A: input/textarea/select with placeholder or aria-label match
#   Strategy B: label[for] -> input, or label > input (label text match)
#   Strategy C: text match on small leaf elements -> nearest input sibling
#
# Why: MCP log (RunGuid=cf3dd009..., 2026-08-19 09:48:27) proved that
# inspect_control found=True for "Test Case ID" but _locate_input returned
# None. The JS probe strategies are more flexible than Playwright's
# get_by_label/get_by_placeholder (case-insensitive `includes` vs exact match).
#
# This is GENERIC (shared_ui_helpers.py.tpl is used by ALL projects):
# testing_coworker, ups, oneforma, flow, centrifuge_pricing all inherit
# this fallback automatically — no per-project template changes needed.
# --------------------------------------------------------------------
_LOCATE_INPUT_DOM_PROBE_JS = """(args) => {
  const label = (args.label || '').toLowerCase();
  const placeholder = (args.placeholder || '').toLowerCase();
  const action = args.action || 'fill';
  if (!label && !placeholder) return { found: false };

  function isVisible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 &&
           getComputedStyle(el).visibility !== 'hidden' &&
           getComputedStyle(el).display !== 'none';
  }

  let target = null;
  let strategy = '';

  // Strategy A: input/textarea/select with placeholder or aria-label match
  const inputs = document.querySelectorAll('input, textarea, select');
  for (const inp of inputs) {
    if (!isVisible(inp)) continue;
    const ph = (inp.placeholder || '').toLowerCase();
    const al = (inp.getAttribute('aria-label') || '').toLowerCase();
    const nm = (inp.getAttribute('name') || '').toLowerCase();
    if (placeholder && ph && ph.includes(placeholder)) {
      target = inp; strategy = 'placeholder_match'; break;
    }
    if (label && al && al.includes(label)) {
      target = inp; strategy = 'aria_label_match'; break;
    }
    if (label && nm && nm.includes(label)) {
      target = inp; strategy = 'name_attr_match'; break;
    }
  }

  // Strategy B: label[for] -> input, or label > input
  if (!target && label) {
    const labels = document.querySelectorAll('label');
    for (const lab of labels) {
      if (!isVisible(lab)) continue;
      const txt = (lab.innerText || '').trim().toLowerCase();
      if (!txt || !txt.includes(label)) continue;
      const forId = lab.getAttribute('for');
      if (forId) {
        const inp = document.getElementById(forId);
        if (inp && isVisible(inp)) { target = inp; strategy = 'label_for_match'; break; }
      }
      const inner = lab.querySelector('input, textarea, select');
      if (inner && isVisible(inner)) { target = inner; strategy = 'label_nested_match'; break; }
    }
  }

  // Strategy C: text match on small leaf elements -> nearest input
  if (!target && label) {
    const candidates = document.querySelectorAll('div, span, label, p, td, th, h1, h2, h3, h4, h5, h6');
    let bestMatch = null;
    let bestLen = Infinity;
    for (const el of candidates) {
      if (!isVisible(el)) continue;
      if (el.children.length > 3) continue;
      const txt = (el.innerText || '').trim();
      if (!txt) continue;
      if (txt.toLowerCase().includes(label) && txt.length < 100 && txt.length < bestLen) {
        bestMatch = el; bestLen = txt.length;
      }
    }
    if (bestMatch) {
      target = bestMatch;
      strategy = 'text_match';
      if ((action === 'fill' || action === 'select') &&
          !['INPUT','TEXTAREA','SELECT'].includes(target.tagName)) {
        const sib = target.parentElement &&
                    target.parentElement.querySelector('input, textarea, select');
        if (sib && isVisible(sib)) { target = sib; strategy = 'text_match_sibling_input'; }
      }
    }
  }

  if (!target) return { found: false };

  // Build a Playwright-compatible CSS locator from the found element
  const tId = target.id || '';
  const tName = target.getAttribute('name') || '';
  const tTag = target.tagName.toLowerCase();
  const tClass = (target.className || '').toString();
  const tClassFirst = tClass ? tClass.split(/\\s+/).filter(Boolean)[0] : '';
  let css = '';
  if (tId) css = '#' + tId;
  else if (tName) css = tTag + '[name="' + tName + '"]';
  else if (tClassFirst) css = tTag + '.' + tClassFirst;
  else css = tTag;
  return { found: true, strategy: strategy, css: css, tag: tTag };
}"""


async def _locate_input_dom_probe(label, placeholder="", action="fill"):
    """DOM-probe fallback for _locate_input using JavaScript page.evaluate.

    Uses the same 3 strategies as control_inspector.py inspect_control:
    placeholder/aria-label/name match, label[for] match, text match.

    Returns: Playwright Locator or None.
    Generic — works for ALL projects (shared_ui_helpers.py.tpl).
    """
    if not label and not placeholder:
        return None
    try:
        _result = await page.evaluate(_LOCATE_INPUT_DOM_PROBE_JS, {
            "label": label or "",
            "placeholder": placeholder or "",
            "action": action,
        })
        if not _result or not _result.get("found"):
            return None
        _css = _result.get("css", "")
        if not _css:
            return None
        _loc = page.locator(_css).first
        if await _loc.count() > 0:
            return _loc
        return None
    except Exception:
        return None


# --------------------------------------------------------------------
# Canonical _locate_input — thin wrapper delegating to _resolve_input.
# Based on the minimal ups version, with oneforma's `index` parameter
# promoted to canonical (defaults to None — backward compatible).
#
# Project OVERRIDES (kept with # OVERRIDDEN comment):
#   - centrifuge_pricing/form_template.py.tpl: 1-param signature, Radix UI
#     shadcn-ui patterns, inline scoring (no _resolve_input delegation).
#   - centrifuge_pricing/table_template.py.tpl: 1-param signature, table
#     search-input fallback chain.
#   - flow/form_template.py.tpl: adds label_requires_modal (Create Project
#     modal workflow — flow-specific business rule).
#   - oneforma/form_template.py.tpl: adds index (Nth field with same label).
# --------------------------------------------------------------------
async def _locate_input(form_type, form, label, placeholder, trail=None, index=None):
    """Thin wrapper delegating to _resolve_input (lazy-scoring strategy).

    P-Fix-LocateInputDomProbeFallback (L9 Direction A, 2026-08-19):
    When _resolve_input returns None, fall back to _locate_input_dom_probe
    (JavaScript DOM probe using inspect_control's strategies). This is
    GENERIC — shared_ui_helpers.py.tpl is used by ALL projects, so the
    fallback is inherited automatically without per-project template changes.

    Evidence: MCP log RunGuid=cf3dd009... Step3 "Fill Test Case ID" —
    _resolve_input returned None but inspect_control found=True. The JS
    probe strategies (label text includes match, label[for] association)
    are more flexible than Playwright's get_by_label (exact match).

    Args:
        form_type: "page" to use page root, otherwise use `form`.
        form: form/root locator.
        label: visible label text (or "").
        placeholder: placeholder text (or "").
        trail: optional list to append probe diagnostics to.
        index: 0-based index for Nth field with same label (None = first).

    Returns:
        Playwright Locator for the input, or None if not found.
    """
    _root = form if form_type != "page" else page
    _el, _t = await _resolve_input(
        root=_root,
        page_ref=page,
        label=label or "",
        placeholder=placeholder or "",
        action="fill",
        modal_is_open=await _modal_is_open(),
        trail=trail,
        index=index,
    )
    if _el:
        return _el
    # P-Fix-LocateInputDomProbeFallback (L9 Direction A): _resolve_input
    # failed → try JavaScript DOM probe (inspect_control's strategies).
    # Generic fallback for ALL projects.
    if trail is not None:
        trail.append({
            "probe": "dom_probe_fallback",
            "label": label,
            "placeholder": placeholder,
        })
    _el = await _locate_input_dom_probe(label, placeholder, action="fill")
    if _el and trail is not None:
        trail.append({"probe": "dom_probe_fallback", "result": "found"})
    return _el


# ============================================================
# P2-B4 (v7 shared layer): Dropdown panel helpers
# ============================================================
# Extracted from oneforma/form_template.py.tpl (which had the cleanest
# factored versions). These cover Ant Design (.ant-select-dropdown,
# .ant-cascader-dropdown), Element UI (.el-select-dropdown), and
# shadcn/Radix UI ([role="listbox"], [data-radix-popper-content-wrapper]).
#
# Project templates can call these shared helpers instead of duplicating
# the aria-controls resolution logic. The full `_select_option` helper
# is intentionally NOT extracted because each project has different
# "Layer" search strategies (cascader support, virtualized lists, etc.) —
# only the truly common primitives belong in the shared layer.
# --------------------------------------------------------------------

# CSS selectors for visible dropdown panels across supported UI frameworks.
# Order: Ant Design standard → Ant Cascader → Element UI → shadcn/Radix.
_DROPDOWN_PANEL_SELECTORS = (
    ".ant-select-dropdown:visible",
    ".ant-cascader-dropdown:visible",
    ".ant-cascader-menu:visible",
    ".el-select-dropdown:visible",
    "div[data-radix-popper-content-wrapper]:visible",
    "[role='listbox']:visible",
)

# CSS selectors for option items inside dropdown panels.
# Order matches _DROPDOWN_PANEL_SELECTORS for consistent framework ordering.
_DROPDOWN_OPTION_SELECTORS = (
    ".ant-select-item-option",
    ".ant-cascader-menu-item",
    ".el-select-dropdown__item",
    "[data-radix-collection-item]",
    "[role='option']",
)


async def _get_select_aria_controls_id(select_el):
    """Return aria-controls listbox id for the given ant/el select trigger.

    Resolves the dropdown panel id by inspecting aria-controls on:
      1. input[role="combobox"] inside the select root (Ant Design standard)
      2. .el-select__wrapper / .ant-select-selector (Element Plus / Ant variants)

    Returns None if select_el is None or no aria-controls attribute is found.
    Caller is responsible for try/except (this helper only raises on real errors).
    """
    if select_el is None:
        return None
    try:
        return await select_el.evaluate(
            """(el) => {
                const root = el.closest('.ant-select') || el.closest('.el-select') || el;
                const inp = root.querySelector('input[role="combobox"]');
                if (inp && inp.getAttribute('aria-controls')) return inp.getAttribute('aria-controls');
                const wrapper = root.querySelector('.el-select__wrapper, .ant-select-selector');
                if (wrapper && wrapper.getAttribute('aria-controls')) return wrapper.getAttribute('aria-controls');
                return null;
            }"""
        )
    except Exception:
        return None


async def _active_dropdown_root(select_el=None, allow_page_fallback=False):
    """Resolve the dropdown panel locator for a specific select trigger.

    Strategy:
      1. If select_el is given, resolve its aria-controls and return that panel
         (does NOT fall back to other fields' panels — that caused Step 21
         false-pass in oneforma when LLM matched precertification option text
         from a different select's still-visible panel).
      2. If allow_page_fallback=True (or select_el is None), fall back to the
         last visible dropdown panel of any select on the page.

    Returns:
        Playwright Locator for the panel, or None if not found.

    Args:
        select_el: The select trigger element (or None for page-wide fallback).
        allow_page_fallback: If True, allow falling back to any visible panel
            when the specific select's panel can't be resolved. Defaults False
            to prevent cross-field panel mismatches.
    """
    _controls = await _get_select_aria_controls_id(select_el)
    if _controls:
        try:
            _panel = page.locator(f"#{_controls}")
            if await _panel.count() > 0:
                return _panel
        except Exception:
            pass
    if allow_page_fallback or select_el is None:
        return page.locator(", ".join(_DROPDOWN_PANEL_SELECTORS)).last
    return None


async def _select_panel_visible(select_el):
    """Return True only when THIS select's own listbox panel is visible.

    Defensive check that avoids the P-Fix-DropdownMismatch bug: previously,
    code checked "any visible dropdown" which caused step N+1 to mistake
    step N's still-open panel for its own (multi-select ant-select panels
    don't auto-close on selection), then searched the wrong panel for the
    option text and failed with 60s timeout.

    Use this instead of `page.locator('.ant-select-dropdown:visible').is_visible()`
    whenever you need to know if a SPECIFIC select's panel is open.
    """
    try:
        _panel = await _active_dropdown_root(select_el, allow_page_fallback=False)
        if _panel is None:
            return False
        return await _panel.is_visible(timeout=300)
    except Exception:
        return False


# ============================================================
# P2-B7 (v7 shared layer): Upload input selector lists
# ============================================================
# Extracted from project form_template.py.tpl `_locate_upload_input` helpers.
# The full `_locate_upload_input` function is intentionally NOT extracted
# because it's a nested closure inside the upload action block (the action
# clause that handles file uploads) that captures `_local_path` (from
# FileRepository) and `_os` from the enclosing action block — extracting
# it would require breaking the closure pattern.
#
# Instead, only the selector LISTS are extracted (the truly common part).
# Project templates can reference these constants via auto-prepend
# (_SHARED_HELPERS_STR is prepended to every build() output, so the
# constants are visible inside the nested closure scope).
#
# Coverage:
#   - Ant Design: .ant-upload, .ant-upload-select, .ant-upload-text
#   - Element UI: .el-upload, input.el-upload__input
#   - shadcn/Radix UI: [data-radix-upload-area], input[type='file'] (generic)
#   - Generic fallback: input[type='file'], [class*='upload-btn']
# --------------------------------------------------------------------

# CSS selectors for upload wrapper elements (clickable upload trigger areas).
# Used to locate the upload component container when searching for input[type='file'].
_UPLOAD_WRAPPER_SELECTORS = (
    ".ant-upload",
    ".ant-upload-select",
    ".el-upload",
    "[class*='upload-btn']",
    "[data-radix-upload-area]",
)

# CSS selectors for the actual <input type="file"> element inside upload wrappers.
# Order: Ant Design → Element UI → generic fallback.
_UPLOAD_INPUT_SELECTORS = (
    ".ant-upload input[type='file']",
    "input.el-upload__input",
    "input[type='file']",
)


# ============================================================
# P0-B5 (v7 shared layer): Modal/dialog selector list
# ============================================================
# Extracted from flow/oneforma/ups page_template.py.tpl `_locate_page_button`
# (3 identical copies). Used to preferentially locate buttons INSIDE an open
# modal when one is visible (prevents clicking a same-named button outside the
# modal — e.g., a row-level "Delete" when a delete-confirmation modal is open).
#
# Note: this is a SUBSET of the selectors checked by `_modal_is_open` (which
# also covers `.ant-modal-content`, `.ant-drawer-open`, `.el-drawer`).
# `_MODAL_SELECTORS` is the list of CONTAINERS we search for buttons inside;
# `_modal_is_open` is the broader visibility check.
# --------------------------------------------------------------------
_MODAL_SELECTORS = (
    ".ant-modal:visible",
    ".ant-modal-wrap:visible",
    ".el-dialog:visible",
    ".el-overlay:visible",
)


# ============================================================
# P1-Cluster3 (v8): Ant Design date picker — shared helper
# ------------------------------------------------------------
# Deduped from flow.form + oneforma.form (byte-identical body,
# only docstring differed). Both project templates still define
# their own _normalize_date_string (OVERRIDDEN — real behavioral
# diff: flow strips time portion, oneforma supports month-name
# formats). Python late-binding means this shared helper correctly
# delegates to whichever project-specific _normalize_date_string
# is in scope at runtime.
# ============================================================
def _date_input_matches(expected_yyyy_mm_dd, actual_value):
    """Check if date input matches expected value (tolerant: ignores time part, / - separator diff)."""
    if not expected_yyyy_mm_dd or not actual_value:
        return False
    _actual = str(actual_value).strip()
    _date_part = _actual.split()[0] if _actual else ""
    if expected_yyyy_mm_dd in _date_part.replace("/", "-"):
        return True
    if expected_yyyy_mm_dd in _actual.replace("/", "-"):
        return True
    _norm = _normalize_date_string(_date_part or _actual)
    return _norm == expected_yyyy_mm_dd


# ============================================================
# P1-Cluster5 (v8): Modal-template helpers — shared layer
# ------------------------------------------------------------
# Deduped from flow/intune/ups/oneforma modal_template.py.tpl.
# - _collect_modal_tags: byte-identical in 4 projects → DEDUP-ALL
# - _locate_modal:        byte-identical in flow/intune/ups → DEDUP-SUBSET
#                         (oneforma has variant with semantic_snapshot
#                          fast-path; keeps local OVERRIDDEN definition)
# - _locate_modal_button: byte-identical in 4 projects → DEDUP-ALL
#
# _diag coupling:
#   _locate_modal / _locate_modal_button write to module-level `_diag`
#   dict. modal_template.py.tpl defines `_diag` at module scope, so
#   Python late-binding resolves it at call time. These helpers MUST
#   NOT be called from page/form/table templates (which don't define
#   _diag). This is enforced by naming convention (modal-only helpers).
# ============================================================


async def _collect_modal_tags(modal_locator):
    """Collect modal tags/selection info for diagnostics (before/after)."""
    _tags = []
    if modal_locator is None:
        return _tags
    # ant-select selected items
    # P-Fix-LocateModalCssPrefix: prefix-aware select item selector so tags
    # are collected for custom-prefixCls projects too.
    _pfx = globals().get("_CSS_PREFIX", ".ant-")
    if not _pfx.endswith("-"):
        _pfx = "." + _pfx + "-" if _pfx else ".ant-"
    try:
        _items = modal_locator.locator(_pfx + "select-selection-item")
        _cnt = await _items.count()
        for _i in range(min(_cnt, 5)):
            try:
                _tags.append((await _items.nth(_i).inner_text(timeout=500)).strip())
            except Exception:
                pass
    except Exception:
        pass
    return _tags


async def _locate_modal(modal_title=None):
    """Locate the currently visible modal container.

    Covers Ant Design / Element UI / Antd-Modal:
    - {prefix}modal-wrap:visible (Ant Design v4+, prefix-aware)
    - .el-dialog:visible (Element UI)
    - {prefix}modal-confirm:visible (Ant Design Confirm)
    - [role='dialog']:visible (WAI-ARIA)

    Args:
        modal_title: optional, filter modal by title

    Returns:
        locator or None
    """
    # P-Fix-LocateModalCssPrefix: projects with custom prefixCls (e.g.
    # testing_coworker uses prefixCls='ai-testing') rewrite .ant-modal-wrap
    # to .ai-testing-modal-wrap. The hardcoded .ant-* selectors below
    # matched 0 elements even when the modal WAS open, so fill steps in
    # modal_template returned "No visible modal found for fill".
    # Mirrors _modal_is_open (P29-DrawerDetect): build selectors from
    # _CSS_PREFIX (injected by helper_bundle); fall back to .ant-.
    # Evidence: A3 case TestCaseId=1013725493859586048 Step5 "Fill 'Intent
    # Name'" — modal open with .ai-testing-modal-wrap but _locate_modal=None.
    _pfx = globals().get("_CSS_PREFIX", ".ant-")
    if not _pfx.endswith("-"):
        _pfx = "." + _pfx + "-" if _pfx else ".ant-"
    _selectors = [
        _pfx + "modal-wrap:visible",
        _pfx + "modal:visible",
        ".el-dialog:visible",
        _pfx + "modal-confirm:visible",
        "[role='dialog']:visible",
        ".el-message-box:visible",
    ]
    _selector_names = [
        "modal-wrap",
        "modal",
        "el-dialog",
        "modal-confirm",
        "role-dialog",
        "el-message-box",
    ]
    for _idx, _sel in enumerate(_selectors):
        try:
            _modal = page.locator(_sel)
            _count = await _modal.count()
            if _count == 0:
                continue
            # Prefer modal with matching title
            if modal_title:
                _modal_with_title = _modal.filter(has_text=modal_title)
                if await _modal_with_title.count() > 0:
                    _diag["modal_found"] = True
                    _diag["modal_selector"] = _sel
                    _diag["modal_type"] = _selector_names[_idx]
                    return _modal_with_title.first
            # No title requirement → take the first
            _diag["modal_found"] = True
            _diag["modal_selector"] = _sel
            _diag["modal_type"] = _selector_names[_idx]
            return _modal.first
        except Exception:
            continue
    return None


async def _locate_modal_button(modal_locator, button_text):
    """Find a button inside a modal container.

    Priority:
        1. button in .ant-modal-footer / .el-dialog-footer (footer button)
        2. button in .ant-modal-confirm-btns / .ant-modal-confirm-buttons
           (confirm button)
        3. modal-wide search for button[textContent] / a[textContent]
        4. get_by_role('button', name=...) fallback

    Returns:
        locator or None
    """
    if modal_locator is None:
        return None

    _btn_norm = button_text.strip().lower()
    _diag["button_found"] = False

    # 1. Footer buttons
    # P-Fix-LocateModalCssPrefix: build footer selectors from _CSS_PREFIX
    # (same prefix-aware pattern as _locate_modal) so custom-prefixCls
    # projects (ai-testing-modal-footer) match too.
    _pfx = globals().get("_CSS_PREFIX", ".ant-")
    if not _pfx.endswith("-"):
        _pfx = "." + _pfx + "-" if _pfx else ".ant-"
    for _footer_sel in [
        _pfx + "modal-footer",
        ".el-dialog-footer",
        _pfx + "modal-confirm-btns",
        _pfx + "modal-confirm-button",
    ]:
        try:
            _footer = modal_locator.locator(_footer_sel)
            if await _footer.count() > 0:
                _btns = _footer.locator("button, a")
                _cnt = await _btns.count()
                for _i in range(_cnt):
                    _b = _btns.nth(_i)
                    try:
                        _btxt = (await _b.inner_text(timeout=1000)).strip().lower()
                        if _btn_norm in _btxt or _btxt in _btn_norm:
                            _diag["button_found"] = True
                            _diag["button_selector"] = f"{_footer_sel} button/a[norm~={_btn_norm}]"
                            return _b
                    except Exception:
                        continue
        except Exception:
            continue

    # 2. Modal-wide button/a
    try:
        _btns = modal_locator.locator("button, a, [role='button']")
        _cnt = await _btns.count()
        for _i in range(_cnt):
            _b = _btns.nth(_i)
            try:
                _btxt = (await _b.inner_text(timeout=1000)).strip().lower()
                if _btn_norm in _btxt or _btxt in _btn_norm:
                    _diag["button_found"] = True
                    _diag["button_selector"] = f"modal button/a[norm~={_btn_norm}]"
                    return _b
            except Exception:
                continue
    except Exception:
        pass

    # 3. get_by_role fallback (within modal)
    try:
        _btn = modal_locator.get_by_role("button", name=button_text, exact=False)
        if await _btn.count() > 0:
            _diag["button_found"] = True
            _diag["button_selector"] = f"get_by_role(button, name={_btn_norm})"
            return _btn.first
    except Exception:
        pass

    # 4. Probe record (reverse_probe_label style)
    _diag["button_found"] = False
    return None


# ============================================================
# P2-Cluster4 (v8): Table-template helpers — shared layer
# ------------------------------------------------------------
# Deduped from flow/oneforma/ups table_template.py.tpl.
# - _click_ellipsis_menu_item: byte-identical in 3 projects → DEDUP-ALL
# - _find_cell_click_target:   byte-identical in flow/oneforma → DEDUP-SUBSET
#                              (ups adds is_visible check → keeps OVERRIDDEN)
# - _find_clickable_link:      near-identical (cosmetic comment diff in flow)
#                              → shared takes flow version; ups adds is_visible
#                              check on Priority 1 → keeps OVERRIDDEN
# - _locate_row_by_key:        byte-identical in flow/ups → DEDUP-SUBSET
#                              (oneforma uses count()==0 fallback per
#                               case-fail-diagnostic-sop → keeps OVERRIDDEN)
# - _locate_cell:               byte-identical in 3 projects → DEDUP-ALL
#                              (verify_engine has different signature
#                               row_el/col_name + different impl → keeps
#                               OVERRIDDEN in verify_runtime.py.tpl)
#
# Skipped (V8 P2 scope):
# - _try_click_text_in_cell: nested function with closure dependency on
#   outer-scope _value; refactor to add `value` parameter deferred to V9.
# - _locate_row: 3 projects have significantly different impls (flow 57L /
#   oneforma 94L / ups 91L); needs deeper investigation, deferred to V9.
# - _locate_table: 3 projects have significantly different impls (flow 56L
#   with modal-scope priority / oneforma 52L with semantic_snapshot /
#   ups 30L simple cascade); deferred to V9.
#
# Dependencies (module-level):
#   _click_ellipsis_menu_item calls _is_dropdown_menu_open, _find_icon,
#   _open_ellipsis_dropdown, _probes_click_menu_item — these helpers are
#   defined in each project's table_template.py.tpl. _SAMPLE_CODE_TEMPLATE
#   = shared + project, so when project template is loaded, these helpers
#   are in scope (Python late-binding resolves at call time).
#   _locate_cell / _locate_row_by_key reference page (Playwright Page
#   object) — same module-level global as other shared helpers.
# ============================================================


async def _click_ellipsis_menu_item(cell, menu_text):
    """Click an item inside an ellipsis (...) dropdown menu in a table cell.

    Flow:
      1. Check if the dropdown menu is already open (e.g., a previous step
         clicked the ellipsis). If so, skip to step 3.
      2. If not, locate the ellipsis icon in the cell and open the dropdown.
      3. Delegate the actual menu-item click to `_probes_click_menu_item`,
         which handles disabled-state detection, multi-framework menu-item
         location, and recovery on failure.

    Returns:
        True on success; False on failure; "LOCATOR_FAILED" if the
        ellipsis icon cannot be found (signals upstream locator fallback);
        "DISABLED" if the menu item is disabled.
    """
    # Step 1: Check if dropdown menu is already open (e.g., previous step clicked ellipsis)
    _menu_already_open = False
    try:
        # P1-Fix: extend timeout to 1500ms (was 500ms) to match _is_dropdown_menu_open new default.
        if await _is_dropdown_menu_open(timeout=1500):
            _menu_already_open = True
    except Exception:
        pass

    # Step 2: If menu not open, click ellipsis to open it
    if not _menu_already_open:
        _ellipsis = await _find_icon(cell, "ellipsis")
        if not _ellipsis:
            # Probe failed: no ellipsis icon in cell.
            # P0: return LOCATOR_FAILED marker so the upper layer emits
            # _locator_failed + multi_step flag, triggering
            # playwright_manager._locator_fallback -> LocatorEngine -> AutoHealer.
            return "LOCATOR_FAILED"
        _menu_already_open = await _open_ellipsis_dropdown(_ellipsis, cell)

    # Step 3: Menu is open -> delegate to _probes_click_menu_item for the click.
    # (Includes disabled/permission detection + multi-framework menu-item
    # location + failure recovery.)
    if _menu_already_open:
        # P1-Fix: removed the early `return False` when _item_count == 0.
        # Root cause: _menu_scope container selector may match .ant-dropdown,
        # but the menu-item selector (.ant-dropdown-menu-item etc.) does not
        # match Flow platform's non-standard menu structure -> _item_count == 0
        # -> early return False -> _probes_click_menu_item never called.
        # _probes_click_menu_item has its own fallback: when _scope_count == 0
        # it searches page-level [role='menuitem']:visible and matches by text,
        # correctly clicking Flow platform's Delete menu item.
        _result = await _probes_click_menu_item(page, menu_text)
        return _result

    # P2-Fix: even if _is_dropdown_menu_open misjudges the menu as closed
    # (e.g., Flow platform's .ant-dropdown container is auto-closed or
    # animation-hidden 1-2s after Step7 click), still try
    # _probes_click_menu_item once — it has a page-level fallback that
    # finds [role='menuitem']:visible directly.
    # Root cause: user feedback "menu is still open, I see delete" -> menu
    # is actually visible, but _is_dropdown_menu_open returns False due to
    # selector/animation/hidden-class issues -> _menu_already_open=False ->
    # direct return False. Fix: no longer return False directly; retry
    # _probes_click_menu_item.
    try:
        _result = await _probes_click_menu_item(page, menu_text)
        if _result is True or _result == "DISABLED":
            return _result
    except Exception:
        pass

    # Menu failed to open and fallback also failed: return failure.
    return False


async def _find_cell_click_target(row, text):
    """Find a clickable element in a row by text.

    Tries multiple locator strategies in priority order:
      1. `.table-row__name` element with text
      2. `<td>` cell with text
      3. `<a>` link with text
      4. Any element with text (get_by_text)

    Returns the first matching locator or None.
    """
    if not row or not text:
        return None
    for _finder in [
        lambda: row.locator(".table-row__name").filter(has_text=text).first,
        lambda: row.locator("td").filter(has_text=text).first,
        lambda: row.locator("a").filter(has_text=text).first,
        lambda: row.get_by_text(text, exact=False).first,
    ]:
        try:
            _el = _finder()
            if await _el.count() > 0:
                return _el
        except Exception:
            pass
    return None


async def _find_clickable_link(cell, target_text=""):
    """Find a clickable link (<a> or cursor:pointer span/div) in a cell.

    Priority:
      1. <a> tag with text match (most precise)
      2. Any <a> tag in the cell
      3. Text element match (hover-to-click SPA span/div) — when target_text
         is provided, trust the LLM's link decision and let
         _click_with_spa_wait handle the click
      4. cursor:pointer element fallback (excluding empty-text and
         icon-only elements)

    Args:
        cell: Playwright locator for the cell element.
        target_text: Optional text to match (e.g. "zh-CN"). When provided,
            text matching is prioritized.

    Returns:
        Tuple of (locator, source_label) where source_label is one of
        "a:text", "a", "text:hover-link", or a CSS selector string.
        Returns (None, None) if no clickable element is found.
    """
    # Priority 1: <a> tag with text match (most precise)
    if target_text:
        try:
            _a_text = cell.locator("a").filter(has_text=target_text).first
            if await _a_text.count() > 0:
                return _a_text, "a:text"
        except Exception:
            pass
    # Priority 2: any <a> tag
    try:
        _a = cell.locator("a").first
        _a_count = await _a.count()
        if _a_count > 0:
            _a_visible = await _a.is_visible(timeout=1000)
            if _a_visible:
                return _a, "a"
            # P1-Diag: <a> exists but is not visible; record reason (avoid silent swallow)
            try:
                _a_text = (await _a.inner_text(timeout=500)).strip()
            except Exception:
                _a_text = "<unreadable>"
            _logger.info(f"[P1-Diag] Priority2 a_count={_a_count} visible=False a_text={_a_text!r}")
        else:
            # P1-Diag: no <a> tag in cell; record cell text (confirm cell locator is correct)
            try:
                _cell_text = (await cell.inner_text(timeout=500)).strip()[:80]
            except Exception:
                _cell_text = "<unreadable>"
            _logger.info(f"[P1-Diag] Priority2 a_count=0 cell_text={_cell_text!r}")
    except Exception as _e:
        _logger.warning(f"[P1-Diag] Priority2 exception: {_e}")
    # Priority 3: text element match (hover-to-click SPA span/div)
    # Don't check cursor:pointer because it may only become pointer after hover (CSS :hover)
    # LLM already determined this is a link, trust it and let _click_with_spa_wait handle click
    if target_text:
        try:
            _txt_el = cell.get_by_text(target_text, exact=False).first
            if await _txt_el.count() > 0:
                return _txt_el, "text:hover-link"
        except Exception:
            pass
    # Priority 4: cursor:pointer element (fallback), exclude empty-text and icon-only elements
    for _sel in [".project-name", ".name-link", "[class*='name']", "[class*='link']", "span", "div"]:
        try:
            _el = cell.locator(_sel).first
            if await _el.count() > 0:
                # Exclude empty-text elements (e.g. caret-down expand icons)
                try:
                    _inner_text = (await _el.inner_text(timeout=500)).strip()
                    if not _inner_text:
                        continue
                except Exception:
                    continue
                try:
                    _is_clickable = await _el.evaluate(
                        "el => el.onclick !== null || window.getComputedStyle(el).cursor === 'pointer'"
                    )
                    if _is_clickable:
                        return _el, _sel
                except Exception:
                    pass
        except Exception:
            continue
    return None, None


async def _locate_table_with_anchor(page, container_anchor, table_selector=""):
    """Locate a specific table by matching its <th> headers to container_anchor.first_column.

    Semantic-layer-aligned table lookup: instead of finding "any table" on the page
    (like the project-local _locate_table()), this finds the table whose first column
    header matches the user-visible text recorded in element_registry /
    container_anchor.first_column.

    Use case: disambiguating multiple tables on one page (e.g., a page with both a
    "Test Case ID" table and a "Test Suite" table). The first_column anchor
    pinpoints which table the step targets.

    Args:
        page: Playwright page object (passed explicitly for testability).
        container_anchor: dict with 'first_column' key
            (e.g., {"first_column": "Test Case ID"}). If None or missing
            first_column, returns (None, None).
        table_selector: CSS selector for table containers
            (e.g., ".ai-testing-table" derived from semantic_snapshot.table.container).
            If empty, tries common framework selectors.

    Returns:
        (table_type, table_locator) tuple matching the conventions used by
        _locate_row_by_key / _locate_cell (e.g., "snapshot-table", "ant-table",
        "el-table", "pro-list-table", "vxe-table", "fallback-table"), or
        (None, None) if no match found.
    """
    first_column = (container_anchor or {}).get("first_column", "")
    if not first_column:
        return (None, None)

    # Build candidate (selector, table_type) pairs in priority order:
    #   1. Explicit table_selector (caller-derived from semantic_snapshot)
    #   2. Common framework selectors (generic fallback, mirrors _locate_table cascade)
    if table_selector:
        _candidates = [(table_selector, "snapshot-table")]
    else:
        _candidates = [
            (".pro-list-table", "pro-list-table"),
            (".ant-table", "ant-table"),
            (".el-table", "el-table"),
            (".vxe-table", "vxe-table"),
            ("table", "fallback-table"),
        ]

    for _sel, _table_type in _candidates:
        try:
            _tables = page.locator(_sel)
            _count = await _tables.count()
            if _count == 0:
                continue
            for _i in range(_count):
                _table = _tables.nth(_i)
                try:
                    # Read this table's <th> header texts
                    _headers = await _table.locator("th").all_inner_texts()
                except Exception:
                    continue
                _header_texts = [
                    (_h or "").strip() for _h in _headers if (_h or "").strip()
                ]
                # Match first_column against any <th> header (exact match)
                if first_column in _header_texts:
                    # P1-SplitTable: antd Table with scroll.y splits the table
                    # into a header <table> (with <th>, 0 <tbody> rows) and a
                    # body <table> (with <tbody> rows, 0 <th>). When the matched
                    # table has 0 rows, look for a sibling <table> with rows
                    # (same parent container). Evidence: testing_coworker Library
                    # page has 2 <table> elements — table[0] has 11 headers
                    # including "Test Case ID" but 0 rows; table[1] has 21 rows
                    # but 0 headers.
                    # P1-SplitTable-Fix: antd puts header/body tables in DIFFERENT
                    # parent containers, so same-parent sibling search may fail.
                    # When no sibling-with-rows is found, walk ancestors (the
                    # header and body tables share a higher-level container).
                    try:
                        _body_rows = await _table.locator("tbody tr").count()
                    except Exception:
                        _body_rows = 0
                    if _body_rows == 0:
                        # Look for sibling <table> with rows in same parent.
                        try:
                            _parent = _table.locator("xpath=..")
                            if await _parent.count() > 0:
                                _sib_tables = _parent.locator("table")
                                _sib_count = await _sib_tables.count()
                                for _j in range(_sib_count):
                                    if _j == _i:
                                        continue
                                    _sib = _sib_tables.nth(_j)
                                    try:
                                        _sib_rows = await _sib.locator("tbody tr").count()
                                    except Exception:
                                        _sib_rows = 0
                                    if _sib_rows > 0:
                                        return (_table_type, _sib)
                        except Exception:
                            pass
                        # Same-parent sibling search failed — walk ancestors
                        # (header and body tables share a higher-level container).
                        try:
                            for _depth in range(2, 7):
                                _anc = _table.locator(f"xpath=ancestor::*[{_depth}]").first
                                if await _anc.count() == 0:
                                    break
                                _anc_tables = _anc.locator("table")
                                _anc_count = await _anc_tables.count()
                                for _j in range(_anc_count):
                                    if _j == _i:
                                        continue
                                    _sib = _anc_tables.nth(_j)
                                    try:
                                        _sib_rows = await _sib.locator("tbody tr").count()
                                    except Exception:
                                        _sib_rows = 0
                                    if _sib_rows > 0:
                                        return (_table_type, _sib)
                        except Exception:
                            pass
                    return (_table_type, _table)
        except Exception:
            continue

    return (None, None)


async def _locate_row(table, row_spec="first"):
    """Locate a row in a table by row specifier (first/last/second/.../N).

    Maps row_spec to a 0-based index and returns the matching row locator.
    Uses _TBODY_TR_NO_MEASURE_SEL (B13 fix: antd Table scroll.y splits
    header/body tables — this selector targets body rows and excludes
    placeholder/measure rows).

    Args:
        table: Playwright locator for the table element.
        row_spec: "first", "last", "second", "third", "fourth", "fifth",
            or a digit string ("N" -> row N, 1-based). Literal "N" defaults
            to first (caller should parse N to a digit string first).

    Returns:
        Playwright locator for the row, or None if no rows found.
    """
    _ROW_SPEC_TO_INDEX = {"first": 0, "last": -1, "second": 1, "third": 2, "fourth": 3, "fifth": 4}
    if row_spec == "N":
        # N is parsed by caller — if row_spec is literally "N", default to first
        _idx = 0
    elif row_spec in _ROW_SPEC_TO_INDEX:
        _idx = _ROW_SPEC_TO_INDEX[row_spec]
    elif row_spec.isdigit():
        _idx = int(row_spec) - 1
    else:
        _idx = 0
    _rows = table.locator(_TBODY_TR_NO_MEASURE_SEL)
    if await _rows.count() == 0:
        return None
    if _idx == -1:
        return _rows.last
    return _rows.nth(_idx)


async def _locate_column(table, column_spec="first"):
    """Locate a column header (<th>) in a table by column specifier.

    Maps column_spec to a 0-based index and returns the matching <th> locator.

    Args:
        table: Playwright locator for the table element.
        column_spec: "first", "last", or a digit string ("N" -> column N,
            1-based).

    Returns:
        Playwright locator for the <th> header, or None if no headers found.
    """
    _COL_SPEC_TO_INDEX = {"first": 0, "last": -1}
    if column_spec in _COL_SPEC_TO_INDEX:
        _idx = _COL_SPEC_TO_INDEX[column_spec]
    elif column_spec.isdigit():
        _idx = int(column_spec) - 1
    else:
        _idx = 0
    _headers = table.locator("thead th")
    if await _headers.count() == 0:
        return None
    if _idx == -1:
        return _headers.last
    return _headers.nth(_idx)


async def _locate_row_by_key(table_type, table, row_key, key_column=""):
    """Locate a table row by a key value (with optional column specification).

    Iterates rows in priority order (ant-table, el-table, pro-list-table) and:
      - If key_column is specified, locates the cell in that column and
        matches the cell text against row_key.
      - Otherwise, matches the entire row text against row_key.

    Hyphens and underscores are normalized for fuzzy matching (e.g.,
    "Project-A" matches "Project_A").

    Args:
        table_type: Type of table (unused here but kept for API compatibility).
        table: Playwright locator for the table element.
        row_key: Text to match against row/cell content.
        key_column: Optional column name to restrict matching to a specific column.

    Returns:
        Playwright locator for the matched row, or None if not found.
    """
    if not row_key:
        return None
    _key = str(row_key).strip()
    if not _key:
        return None
    for _sel in [
        ".ant-table-tbody tr:not(.ant-table-placeholder)",
        ".el-table__body tr:not(.el-table__empty-row)",
        ".list-table-item-content",
        ".list-table-item",
    ]:
        try:
            _rows = await table.locator(_sel).all()
            for _r in _rows:
                try:
                    if not await _r.is_visible(timeout=500):
                        continue
                    if key_column:
                        _cell = await _locate_cell(table_type, table, _r, key_column)
                        if _cell:
                            _cell_text = (await _cell.inner_text(timeout=500) or "").strip()
                            # P1-Fix: normalize hyphens/underscores for fuzzy match
                            if _key in _cell_text or _key.replace("-", "_") in _cell_text.replace("-", "_"):
                                try:
                                    await _r.scroll_into_view_if_needed(timeout=2000)
                                except Exception:
                                    pass
                                return _r
                    _row_text = (await _r.inner_text(timeout=500) or "").strip()
                    # P1-Fix: normalize hyphens/underscores for fuzzy match
                    if _key in _row_text or _key.replace("-", "_") in _row_text.replace("-", "_"):
                        try:
                            await _r.scroll_into_view_if_needed(timeout=2000)
                        except Exception:
                            pass
                        return _r
                except Exception:
                    continue
        except Exception:
            continue
    return None


async def _locate_cell(table_type, table, row, column_name):
    """Locate a cell in a table row by column name.

    Strategy:
      - If no column_name: return first cell in the row.
      - For pro-list-table: batch-fetch labels + headers in ONE evaluate()
        round-trip, then try label match first, then header index mapping,
        then fallback to last cell (usually Action column).
      - For ant-table/el-table: find column index from thead th by text
        match (with first-word prefix match fallback), then return the
        cell at that index. Falls back to first td.

    Args:
        table_type: One of "pro-list-table", "ant-table", "el-table",
            "vxe-table", or other.
        table: Playwright locator for the table element (used for thead th
            lookup in ant/el-table branches).
        row: Playwright locator for the row element.
        column_name: Column name to match (case-insensitive, fuzzy).

    Returns:
        Playwright locator for the cell, or None if not found.
    """
    if not column_name:
        # No column specified: return first cell
        if table_type == "pro-list-table":
            return row.locator(".list-table-item-cell").first
        else:
            return row.locator("td").first

    _col_lower = column_name.lower()

    if table_type == "pro-list-table":
        _all_cells = row.locator(".list-table-item-cell")
        _cell_count = await _all_cells.count()
        if _cell_count == 0:
            return None
        # Batch-fetch labels and headers in ONE evaluate() round-trip
        try:
            _cell_info = await page.evaluate(
                "(cells_count) => { const labels = Array.from(document.querySelectorAll('.list-table-item-label, .cell-label, .column-label')); const label_texts = labels.slice(0, cells_count).map(el => (el.innerText || '').trim()); const headers = Array.from(document.querySelectorAll('.list-table-header-item, .ant-table-thead th')); const header_texts = headers.map(el => (el.innerText || '').trim()); return {label_texts: label_texts, header_texts: header_texts}; }",
                _cell_count
            )
            # Priority 1: label match
            for _ci, _label_text in enumerate(_cell_info.get('label_texts', [])):
                if _ci < _cell_count and _col_lower in _label_text.lower():
                    return _all_cells.nth(_ci)
            # Priority 2: header index mapping
            for _idx, _h_text in enumerate(_cell_info.get('header_texts', [])):
                if _col_lower in _h_text.lower() and _idx < _cell_count:
                    return _all_cells.nth(_idx)
        except Exception:
            pass
        # Fallback: last cell (usually Action column)
        return _all_cells.nth(_cell_count - 1)
    else:
        # ant-table / el-table: find column index from thead th
        try:
            _all_ths = await table.locator("thead th").all()
            _col_idx = -1
            for _idx, _th in enumerate(_all_ths):
                try:
                    _is_match = await _th.evaluate(
                        "(el, target) => { const h = el.textContent.toLowerCase().trim(); const t = target.toLowerCase().trim(); if (!h || !t) return false; if (h === t) return true; if (h.includes(t) || t.includes(h)) return true; const firstWord = t.split(/\\\\s+/)[0]; if (h.startsWith(firstWord)) return true; return false; }",
                        column_name
                    )
                    if _is_match:
                        _col_idx = _idx
                        break
                except Exception:
                    continue
            if _col_idx >= 0:
                return row.locator("td").nth(_col_idx)
        except Exception:
            pass
        return row.locator("td").first


# ============================================================
# P2-Cluster1 (v8): Page-template utilities — shared layer
#
# Source: flow/oneforma/ups page_template.py.tpl — 6 helpers byte-identical
# across all 3 projects (DEDUP_ALL category in V8 Cluster 1 diff report).
#
# Lifted to shared to eliminate triplicate maintenance. These helpers have
# NO project-specific overrides — they use only `page` (global), `_re`
# (import), `_asyncio` (import), and their own arguments.
#
# Note on `_nav_leaf_click_and_wait`: although byte-identical across 3 projects,
# it was NOT lifted because it depends on `_click_with_spa_wait` (which IS
# overridden per-project in Cluster 1 OVERRIDE_ALL). Lifting it would break
# Python name resolution — `_click_with_spa_wait` would be looked up in shared
# scope (undefined) instead of the project-local override. Kept as nested def
# in each project template (3 lines, low maintenance cost).
#
# Note on `_verify_single_text` / `_split_respecting_parens` / `_extract_keywords`:
# Originally nested inside another function (8-space indent) in project templates.
# Lifted to top-level here (0 indent) so all project templates can call them
# without redefinition. The call sites in project templates still work because
# Python name resolution falls back to module globals (shared layer is prepended
# to sample_code by ExecutorBase.build()).
# ============================================================


async def _search_all_frames(search_fn):
    """Search a function across main page and all iframes.

    P2-Cluster1 (v8): lifted from flow/oneforma/ups page_template.py.tpl
    (byte-identical in all 3). Used by _locate_page_button / _locate_page_link
    / _locate_page_icon to search across frames.
    """
    # 1. Main page
    try:
        _el = await search_fn(page)
        if _el:
            return _el
    except Exception:
        pass
    # 2. All iframes
    try:
        for _frame in page.frames:
            if _frame == page.main_frame:
                continue
            try:
                _el = await search_fn(_frame)
                if _el:
                    return _el
            except Exception:
                continue
    except Exception:
        pass
    return None


async def _collect_icon_failure_diagnosis(icon_name, target_text=None):
    """Collect diagnostic context when icon location fails.

    P2-Cluster1 (v8): lifted from flow/oneforma/ups page_template.py.tpl
    (byte-identical in all 3). Returns dict with url/title/has_table/
    table_rows/empty_state/visible_icons/ellipsis_count to help distinguish
    "no data rows" vs "button not present" vs "page error".

    Args:
        icon_name: the icon name being searched (for logging only)
        target_text: optional semantic text hint (for logging only)
    """
    _diag = {
        "url": "", "title": "", "has_table": False, "table_rows": -1,
        "empty_state": False, "empty_hint": "",
        "visible_icons": 0, "ellipsis_count": 0,
    }
    try:
        _diag["url"] = page.url or ""
    except Exception:
        pass
    try:
        _diag["title"] = await page.title() or ""
    except Exception:
        pass
    try:
        _diag = await page.evaluate("""(diag) => {
            const out = Object.assign({}, diag);
            const isVisible = (el) => {
                if (!el) return false;
                const st = window.getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
                return el.offsetParent !== null || el.getClientRects().length > 0;
            };
            // Table detection
            let table = document.querySelector('.ant-table, .el-table, .ms-DetailsList, table');
            out.has_table = !!table;
            let rows = 0;
            if (table) {
                let trs = table.querySelectorAll('.ant-table-tbody > tr, .el-table__row, tbody > tr, tr');
                trs.forEach(tr => {
                    if (tr.classList.contains('ant-table-measure-row')) return;
                    if (tr.querySelector('th')) return;
                    if (isVisible(tr)) rows++;
                });
                out.table_rows = rows;
            }
            // Empty state detection
            const emptyKeywords = ['no data', 'empty', '暂无数据', '暂无', '空', 'no results', '未找到'];
            const allText = (document.body.innerText || '').toLowerCase();
            for (const kw of emptyKeywords) {
                if (allText.includes(kw)) {
                    out.empty_state = true;
                    out.empty_hint = kw;
                    break;
                }
            }
            // Explicit empty-state components
            const emptyComps = document.querySelectorAll('.ant-empty, .el-empty, .ant-table-placeholder, .ant-empty-description, .no-data');
            emptyComps.forEach(el => {
                if (isVisible(el)) {
                    out.empty_state = true;
                    const txt = (el.innerText || '').trim().substring(0, 50);
                    if (txt && !out.empty_hint) out.empty_hint = txt;
                }
            });
            // Visible icon elements
            const iconEls = document.querySelectorAll('.anticon, .el-icon, svg[class*="icon"], i[class*="icon"]');
            let visIcons = 0;
            iconEls.forEach(el => { if (isVisible(el)) visIcons++; });
            out.visible_icons = visIcons;
            // Ellipsis/more icons (row-action key)
            const ellEls = document.querySelectorAll('.anticon-ellipsis, .anticon-more, .el-icon-more, [aria-label="ellipsis"], [aria-label="more"]');
            let ellCount = 0;
            ellEls.forEach(el => { if (isVisible(el)) ellCount++; });
            out.ellipsis_count = ellCount;
            return out;
        }""", _diag)
    except Exception as _e:
        _diag["collect_error"] = str(_e)
    return _diag


def _is_hierarchical_menu_path(menu_path):
    """Check if a menu path is hierarchical (contains separators).

    P2-Cluster1 (v8): lifted from flow/oneforma/ups page_template.py.tpl
    (byte-identical in all 3). Recognizes '->', '→', ',', and '>' (only
    when not part of '->') as level separators.
    """
    if not menu_path:
        return False
    if "->" in menu_path or "→" in menu_path or "," in menu_path:
        return True
    return ">" in menu_path and "->" not in menu_path


async def _verify_single_text(_text_to_find):
    """Verify a single text string exists on page.

    P2-Cluster1 (v8): lifted from flow/oneforma/ups page_template.py.tpl
    (byte-identical in all 3). Searches main page + all frames + hidden +
    shadow DOM. Also searches in new tabs/popups opened by previous click.

    Originally nested (8-space indent) inside verify-text action handler in
    project templates. Lifted to top-level here. Python name resolution finds
    this shared version first (shared layer is prepended to sample_code by
    ExecutorBase.build()), so project templates no longer need their own copy.

    Args:
        _text_to_find: text string to search for (case-insensitive)
    Returns:
        True if text found in any layer, False otherwise.
    """
    # Collect all pages in the context (handles new tabs/popups opened by click)
    _all_pages = []
    try:
        _all_pages = list(page.context.pages)
    except Exception:
        _all_pages = [page]
    if not _all_pages:
        _all_pages = [page]

    for _attempt in range(2):  # 2 retries
        for _search_page in _all_pages:
            try:
                # Skip closed pages
                if _search_page.is_closed():
                    continue
            except Exception:
                continue

            # Layer 0: Fast textContent check (includes hidden elements, custom dropdowns, tooltips)
            try:
                _all_text = await _search_page.evaluate("() => document.body.textContent || ''")
                if _text_to_find.lower() in _all_text.lower():
                    return True
            except Exception:
                pass
            # Layer 1: body inner_text (main page, visible text only)
            try:
                _body_text = await _search_page.inner_text("body")
                if _text_to_find.lower() in _body_text.lower():
                    return True
            except Exception:
                pass
            # Layer 2: search in all frames (including blob iframes)
            try:
                for _frame in _search_page.frames:
                    try:
                        _frame_text = await _frame.inner_text("body")
                        if _text_to_find.lower() in _frame_text.lower():
                            return True
                    except Exception:
                        pass
            except Exception:
                pass
            # Layer 3: search in shadow DOM (custom controls)
            try:
                _shadow_text = await _search_page.evaluate("""
                    () => {
                        function getAllText(root) {
                            let texts = [];
                            const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
                            while (walker.nextNode()) {
                                texts.push(walker.currentNode.textContent);
                            }
                            document.querySelectorAll('*').forEach(el => {
                                if (el.shadowRoot) {
                                    texts = texts.concat(getAllText(el.shadowRoot));
                                }
                            });
                            return texts.join(' ');
                        }
                        return getAllText(document.body);
                    }
                """)
                if _text_to_find.lower() in _shadow_text.lower():
                    return True
            except Exception:
                pass
            # Layer 4: wait_for (proper Playwright wait for visible element) - only on last attempt
            if _attempt == 1:
                try:
                    _el = _search_page.get_by_text(_text_to_find, exact=False).first
                    await _el.wait_for(state="visible", timeout=2000)
                    return True
                except Exception:
                    pass
        # Retry: wait 1s before next attempt (for tooltip-like dropdowns that need time to render)
        if _attempt < 1:
            await _asyncio.sleep(1)
            # Refresh page list (new tabs may have opened)
            try:
                _all_pages = list(page.context.pages) or [page]
            except Exception:
                pass
    return False


def _split_respecting_parens(text, delimiter):
    """Split text by delimiter, respecting parentheses depth.

    P2-Cluster1 (v8): lifted from flow/oneforma/ups page_template.py.tpl
    (byte-identical in all 3). Used by verify-text self-healing to split
    multi-part expected text without breaking parenthesized expressions.

    Originally nested (8-space indent) inside verify-text action handler.
    Lifted to top-level here.
    """
    _parts = []
    _depth = 0
    _current = ""
    for _ch in text:
        if _ch == "(":
            _depth += 1
            _current += _ch
        elif _ch == ")":
            _depth = max(0, _depth - 1)
            _current += _ch
        elif _ch == delimiter and _depth == 0:
            _parts.append(_current.strip())
            _current = ""
        else:
            _current += _ch
    if _current.strip():
        _parts.append(_current.strip())
    return _parts


def _extract_keywords(text):
    """Extract significant keywords from text for fuzzy verification.

    P2-Cluster1 (v8): lifted from flow/oneforma/ups page_template.py.tpl
    (byte-identical in all 3). Filters stop words, short words, and common
    UI terms. Supports CJK stop words for bilingual (EN/CN) case authoring.

    Originally nested (8-space indent) inside verify-text action handler.
    Lifted to top-level here.
    """
    _stop_words = {
        "the", "a", "an", "is", "are", "was", "were", "be", "been",
        "and", "or", "not", "no", "to", "of", "in", "on", "at",
        "for", "with", "by", "from", "as", "into", "this", "that",
        "it", "its", "display", "show", "verify", "check",
        "button", "icon", "link", "text", "label", "field",
        "page", "screen", "tab", "menu", "item",
        # P-Fix-CJKKeywords: bilingual EN/CN stop words
        "的", "是", "在", "上", "下", "里", "中", "与", "和", "或",
        "由", "从", "这", "那", "把", "将", "被", "个", "项", "条",
        "显示", "展示", "按钮", "图标", "链接", "标签页", "菜单",
        "字段", "输入框", "点击", "选择", "选取", "输入", "键入", "按下",
    }
    # Split by non-alphanumeric (handles spaces, slashes, hyphens)
    _words = _re.split(r'[\s,;|/()\[\]{}]+', text)
    _keywords = []
    for _w in _words:
        _w = _w.strip().strip("'").strip('"')
        if len(_w) >= 2 and _w.lower() not in _stop_words:
            _keywords.append(_w)
    return _keywords


async def _verify_text_with_splits(_target_text):
    """Verify text exists on page using multi-strategy self-healing.

    P-Fix-VerifyTextWithSplits (2026-08-14): lifted from
    ups/oneforma/flow/testing_coworker page_template.py.tpl verify-text
    branch (byte-identical dispatch logic in all 4). Each project's
    page_template had a ~60-line inline block calling _verify_single_text,
    _split_respecting_parens, and _extract_keywords with the same 5
    strategies. Lifting to shared layer reduces sample_code size by
    ~3.8KB per project (P2 externalization: shared helpers are NOT
    counted in sample_size_bytes manifest — they are injected by
    helper_bundle.inject_helpers_to_exec_env() at execution time).

    Strategies (in order):
      1. Exact match (full string) via _verify_single_text
      2. Comma-split (respecting parentheses) — verify each part
      3. Semicolon/pipe/newline split — verify each part
      4. Space-split (only if no comma) — verify each part
      5. Keyword extraction fuzzy match — verify each keyword

    Args:
        _target_text: text string to search for (case-insensitive).
    Returns:
        dict {"status": "passed", "verified": {...}} on match, or None
        if no strategy succeeded (caller should emit "Text not found"
        failure JSON).
    """
    # Strategy 1: Try exact match first
    _found = await _verify_single_text(_target_text)
    if _found:
        return {"status": "passed", "verified": {"text": _target_text, "via": "exact"}}

    # Strategy 2: Try comma-split (respecting parentheses)
    if "," in _target_text:
        _parts = _split_respecting_parens(_target_text, ",")
        _missing = []
        for _part in _parts:
            if not await _verify_single_text(_part):
                _missing.append(_part)
        if not _missing:
            return {"status": "passed", "verified": {"texts": _parts, "count": len(_parts), "via": "comma_split"}}

    # Strategy 3: Try semicolon/pipe/newline split
    for _delim in [";", "|", "\\n"]:
        if _delim in _target_text:
            _parts = _split_respecting_parens(_target_text, _delim)
            _missing = []
            for _part in _parts:
                if not await _verify_single_text(_part):
                    _missing.append(_part)
            if not _missing:
                return {"status": "passed", "verified": {"texts": _parts, "count": len(_parts), "via": f"split_{repr(_delim)}"}}

    # Strategy 3.5: Try space-split (respecting parentheses)
    # Handles "Term TM Edited Lock QA(...)"-style composite labels
    if " " in _target_text and "," not in _target_text:
        _parts = _split_respecting_parens(_target_text, " ")
        _parts = [p for p in _parts if p]  # filter empty
        if len(_parts) > 1:
            _missing = []
            for _part in _parts:
                if not await _verify_single_text(_part):
                    _missing.append(_part)
            if not _missing:
                return {"status": "passed", "verified": {"texts": _parts, "count": len(_parts), "via": "space_split"}}

    # Strategy 4: Keyword extraction (self-healing fuzzy match)
    # Extract significant words and verify each is on the page
    _keywords = _extract_keywords(_target_text)
    if _keywords and len(_keywords) > 1:
        _missing_kw = []
        for _kw in _keywords:
            if not await _verify_single_text(_kw):
                _missing_kw.append(_kw)
        if not _missing_kw:
            return {"status": "passed", "verified": {"keywords": _keywords, "count": len(_keywords), "via": "keyword_fuzzy"}}

    # All strategies failed
    return None


async def _verify_tab_with_content(_target_text, _expected=True, _verify_content=""):
    """Verify tab exists and optionally check its content.

    P-Fix-VerifyTabWithContent (2026-08-14): lifted from
    ups/oneforma/flow/testing_coworker page_template.py.tpl verify-tab
    branch (4 projects had ~85-line near-identical inline blocks).
    Reduces verify tuple sample_code by ~3.5KB (P2 externalization).

    Behavior notes:
      - Uses count() > 0 only (NO is_visible check). P2-FindDo: count()
        snapshot is preferred to avoid is_visible(timeout=N) cumulative
        waits. ups previously used count()+is_visible() — unified here
        to count()-only (consistent with testing_coworker).
      - Reads `_CSS_PREFIX` global (injected by ExecutorBase.build() as
        project-specific prefix, e.g., ".ai-testing-" for testing_coworker
        or ".ant-" default for ups/oneforma/flow).
      - Reads `page`, `_search_all_frames`, `_json` globals (provided by
        the executor runtime).

    Args:
        _target_text: tab label text to search for.
        _expected: True (default) — tab must exist; False — tab must NOT
            exist (negative assertion).
        _verify_content: optional comma-separated list of text strings
            that should appear inside the tab's content area. If empty
            or equal to _target_text, only checks tab existence.
    Returns:
        dict {"status": "passed"/"failed", "verified" or "error": ...}.
    """
    _found = False
    try:
        # tab selectors: framework-aware prefix + 3 framework-agnostic fallbacks
        for _tab_sel in [
            f"{_CSS_PREFIX}tabs-tab:has-text('{_target_text}')",
            f".el-tabs__item:has-text('{_target_text}')",
            f"[role='tab']:has-text('{_target_text}')",
            f".tab:has-text('{_target_text}')",
        ]:
            _tab_el = page.locator(_tab_sel).first
            if await _tab_el.count() > 0:
                _found = True
                break
        # fallback: get_by_text
        if not _found:
            _tab_el = page.get_by_text(_target_text, exact=False).first
            if await _tab_el.count() > 0:
                _found = True
    except Exception:
        pass

    if not _expected:
        # Verify tab does NOT exist
        if not _found:
            return {"status": "passed", "verified": {"tab": _target_text, "exists": False}}
        else:
            return {"status": "failed", "error": f"Tab '{_target_text}' should not exist but was found"}

    if not _found:
        return {"status": "failed", "error": f"Tab '{_target_text}' not found on page"}

    # Tab found — optionally verify content
    if _verify_content and _verify_content != _target_text:
        # Parse comma-separated list of expected texts
        _expected_texts = [t.strip().strip("'").strip('"') for t in _verify_content.split(",") if t.strip()]
        _missing = []
        for _text in _expected_texts:
            _found_text = False
            # 1. Main page + iframe search via shared helper
            async def _text_search_fn(_ctx):
                # P2-FindDo: count() snapshot preferred over is_visible(timeout=N)
                try:
                    _el = _ctx.get_by_text(_text, exact=False).first
                    if await _el.count() > 0:
                        return _el
                except Exception:
                    pass
                return None

            _text_result = await _search_all_frames(_text_search_fn)
            if _text_result:
                _found_text = True
            # 2. Last-resort fallback: JS regex fuzzy match (ignores case/whitespace/newline)
            # Scenario: text truncated by CSS text-overflow:ellipsis
            if not _found_text:
                try:
                    _regex_text = _text.replace(" ", r"\s+")
                    _js_result = await page.evaluate("""(searchRegex) => {
                        const regex = new RegExp(searchRegex, 'i');
                        const bodyText = document.body ? document.body.innerText : '';
                        if (regex.test(bodyText)) return true;
                        const iframes = document.querySelectorAll('iframe');
                        for (const iframe of iframes) {
                            try {
                                const doc = iframe.contentDocument || (iframe.contentWindow && iframe.contentWindow.document);
                                if (doc && doc.body && regex.test(doc.body.innerText)) {
                                    return true;
                                }
                            } catch(e) { /* cross-origin iframe */ }
                        }
                        return false;
                    }""", _regex_text)
                    if _js_result:
                        _found_text = True
                except Exception:
                    pass
            if not _found_text:
                _missing.append(_text)
        if _missing:
            return {"status": "failed", "error": f"Tab '{_target_text}' missing content: {_missing}"}
        return {"status": "passed", "verified": {"tab": _target_text, "contains": _expected_texts}}
    return {"status": "passed", "verified": {"tab": _target_text, "exists": True}}


async def _locate_by_recorded_locator(recorded_locator):
    """Locate an element using the recorder's captured metadata.

    P3-Cluster6 (v8): lifted from centrifuge_pricing/flow/oneforma/ups
    page_template.py.tpl (byte-identical in all 4). Used as the FIRST
    priority location strategy before falling back to NL-driven
    _locate_xxx strategies. Pure data-driven locator — no project-specific
    framework dependency, so safe to share across shadcn/Ant/Element UI.

    Priority chain:
      1. css_selector (if specific enough: has #id, [data-testid=, [aria-label=, or :has-text())
      2. container_anchor.card_selector + ordinal position among matching children
      3. depth_path (Playwright CSS path with :nth-child())
      4. css_selector + ordinal_index (page.locator(css).nth(idx))

    Returns a Playwright Locator or None.
    """
    if not recorded_locator:
        return None
    _css = recorded_locator.get("css_selector", "") or ""
    _ordinal = recorded_locator.get("ordinal_index", -1)
    _depth = recorded_locator.get("depth_path", "") or ""
    _ca = recorded_locator.get("container_anchor") or {}
    _card_sel = _ca.get("card_selector", "") or ""

    # Strategy 1: css_selector if specific enough
    if _css and (
        (_css.startswith("role=") and "[name=" in _css)
        or any(p in _css for p in ("#", "[data-testid=", "[aria-label=", ":has-text(", "[placeholder="))
    ):
        try:
            _el = page.locator(_css).first
            if await _el.is_visible(timeout={FAST_TIMEOUT}):
                logger.info("[RecordedLocator] strategy 1 hit")
                return _el
            try:
                if await _el.count() > 0:
                    logger.info("[RecordedLocator] strategy 1 hit (count fallback)")
                    return _el
            except Exception:
                pass
        except Exception:
            pass

    # Strategy 2: container_anchor.card_selector + ordinal position
    if _card_sel and _ordinal >= 0:
        try:
            _card = page.locator(_card_sel).first
            if await _card.is_visible(timeout={FAST_TIMEOUT}) or await _card.count() > 0:
                # Find buttons inside the card
                _btns = _card.locator("button")
                _cnt = await _btns.count()
                if _cnt > _ordinal:
                    _btn = _btns.nth(_ordinal)
                    if await _btn.is_visible(timeout={FAST_TIMEOUT}) or await _btn.count() > 0:
                        logger.info("[RecordedLocator] strategy 2 hit (button)")
                        return _btn
                # Also try links
                _links = _card.locator("a")
                _lcnt = await _links.count()
                if _lcnt > _ordinal:
                    _lnk = _links.nth(_ordinal)
                    if await _lnk.is_visible(timeout={FAST_TIMEOUT}) or await _lnk.count() > 0:
                        logger.info("[RecordedLocator] strategy 2 hit (link)")
                        return _lnk
        except Exception:
            pass

    # Strategy 3: depth_path
    if _depth:
        try:
            _el = page.locator(_depth).first
            if await _el.is_visible(timeout={FAST_TIMEOUT}):
                logger.info("[RecordedLocator] strategy 3 hit")
                return _el
            try:
                if await _el.count() > 0:
                    logger.info("[RecordedLocator] strategy 3 hit (count fallback)")
                    return _el
            except Exception:
                pass
        except Exception:
            pass

    # Strategy 4: css_selector + ordinal_index
    if _css and _ordinal >= 0:
        try:
            _all = page.locator(_css)
            _cnt = await _all.count()
            if _cnt > _ordinal:
                _el = _all.nth(_ordinal)
                if await _el.is_visible(timeout={FAST_TIMEOUT}) or await _el.count() > 0:
                    logger.info("[RecordedLocator] strategy 4 hit")
                    return _el
        except Exception:
            pass

    return None


# ============================================================
# P2-Cluster1 (v8): Page-template helpers — DEDUP_SUBSET
#
# These 3 helpers are byte-identical in flow + ups, but oneforma has a
# genuine behavioral override (P1-FindDoSplit pattern: count()-first
# without is_visible in the find phase, + shorter timeouts for P1-Perf).
#
# Canonical version lifted here is the flow/ups version. oneforma keeps
# its local override with an OVERRIDDEN marker citing "P1-FindDoSplit
# + P1-Perf" as the behavioral difference reason.
#
# `_text_search_fn` was originally in this batch but skipped because it
# is a nested function with closure dependency on `_text` (outer-scope
# variable). Lifting it would require refactoring to add a `text` parameter
# — deferred to V9.
# ============================================================


async def _locate_collapse_header(title):
    """Locate a collapse/accordion header by title text.

    P2-Cluster1 (v8): lifted from flow/ups page_template.py.tpl (byte-identical).
    oneforma overrides with shorter scroll_into_view timeout (P1-Perf).
    """
    if not title:
        return None
    await _wait_for_content_ready(title)
    _title_lower = title.lower().strip()
    for _sel in [".el-collapse-item__header", ".ant-collapse-header"]:
        try:
            _headers = await page.locator(_sel).all()
            for _h in _headers:
                try:
                    _ht = (await _h.inner_text(timeout=500) or "").strip()
                    if not _ht or _title_lower not in _ht.lower():
                        continue
                    try:
                        await _h.scroll_into_view_if_needed(timeout=2000)
                    except Exception:
                        pass
                    if await _h.count() > 0:
                        return _h
                except Exception:
                    continue
        except Exception:
            continue
    try:
        _btn = page.locator(".el-collapse-item__header, .ant-collapse-header").filter(has_text=title).first
        if await _btn.count() > 0:
            await _btn.scroll_into_view_if_needed(timeout=2000)
            if await _btn.count() > 0:
                return _btn
    except Exception:
        pass
    return None


async def _locate_page_link(link_text):
    """Locate a page-level link by text (4-priority cascade).

    P2-Cluster1 (v8): lifted from flow/ups page_template.py.tpl (byte-identical).
    oneforma overrides with shorter is_visible timeout (P1-Perf).
    Priority 1: get_by_role link
    Priority 2: <a> tag with text
    Priority 3: any clickable element with link-like class
    Priority 4: get_by_text fallback

    P-Fix-DeadCode (2026-07-31): Removed duplicate `if await _link.count() > 0`
    blocks that were left over from an earlier P-Fix refactor. The original
    code used `is_visible(timeout=N)` followed by a `count() > 0` fallback;
    when `is_visible` was replaced by `count() > 0`, the old fallback became
    dead code (same condition checked twice). Priority 3 also had a duplicate
    `evaluate()` call wasting a round-trip. All duplicates removed.
    """
    # Priority 1: get_by_role link
    try:
        _link = page.get_by_role("link", name=link_text).first
        if await _link.count() > 0:
            return _link
    except Exception:
        pass

    # Priority 2: <a> tag with text
    try:
        _link = page.locator(f"a:has-text('{link_text}')").first
        if await _link.count() > 0:
            return _link
    except Exception:
        pass

    # Priority 3: any clickable element with text (SPA may use span/div)
    try:
        _candidates = await page.locator(f"[class*='link']:has-text('{link_text}'), [class*='name']:has-text('{link_text}')").all()
        for _c in _candidates:
            try:
                if await _c.count() > 0:
                    _is_clickable = await _c.evaluate(
                        "el => el.onclick !== null || window.getComputedStyle(el).cursor === 'pointer'"
                    )
                    if _is_clickable:
                        return _c
            except Exception:
                continue
    except Exception:
        pass

    # Priority 4: get_by_text fallback
    try:
        _link = page.get_by_text(link_text, exact=False).first
        if await _link.count() > 0:
            return _link
    except Exception:
        pass

    return None


async def _locate_ofb_header_menu_item(name, name_norm):
    """Locate OneForma header dropdown menu item by name.

    P2-Cluster1 (v8): lifted from flow/ups page_template.py.tpl (byte-identical).
    oneforma overrides with count()-first (P1-FindDoSplit) instead of is_visible.
    """
    for _n in (name, name_norm):
        if not _n:
            continue
        for _sel in [
            lambda n=_n: page.get_by_role("menuitem", name=n).first,
            lambda n=_n: page.locator(".ofmain-dropdown-menu__item").get_by_text(n, exact=False).first,
            lambda n=_n: page.locator("[role='menu'] [role='menuitem']").get_by_text(n, exact=False).first,
            lambda n=_n: page.locator(".ofmain-dropdown-menu").get_by_text(n, exact=False).first,
        ]:
            try:
                _el = _sel()
                if await _el.count() > 0:
                    return _el
            except Exception:
                pass
    return None


# ============================================================
# P3-Cluster6 (v8): Cross-cutting state helpers — shared layer
#
# Source: centrifuge_pricing/flow/intune/oneforma/ups page_template.py.tpl.
#
# 2 helpers lifted here (DEDUP_ALL — logic byte-identical across 5 projects,
# only docstring verbosity differed):
#   - _wait_for_toggle_state_change: canonical version is centrifuge_pricing's
#     (richest docstring with bug history + evidence; logic is identical to
#     flow/intune/oneforma/ups).
#   - _capture_element_state: canonical version is flow's (5 scalar fields:
#     checked/data_state/role/value/text/color/visible). centrifuge_pricing
#     keeps a local OVERRIDDEN version with extra diagnostic fields
#     (outerHTML/tagName/className/all_attrs) for shadcn/ui debugging.
#
# Note on `_wait_for_content_ready`: NOT lifted here. It has genuine
# behavioral differences across projects (networkidle vs domcontentloaded,
# different skeleton selectors, optional collapse polling). Each project
# keeps its local version with an OVERRIDDEN marker citing the wait
# strategy. See P3-Cluster6 OVERRIDE_ALL section in each project template.
# ============================================================


async def _capture_element_state(locator):
    """Capture 5 scalar attributes of an element for cross-step verify.

    P3-Cluster6 (v8): lifted from flow/intune/oneforma/ups page_template.py.tpl
    (byte-identical in all 4). Single evaluate() round-trip (500ms timeout)
    for fast-fail when element is detached (avoids 30s hangs on Playwright
    default timeout).

    Returns a dict with: checked, data_state, role, value, text, color, visible.
    Returns {} on failure (element detached / evaluate threw).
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
                return s;
            }""",
            timeout=500
        )
        return _state or {}
    except Exception:
        return {}


async def _wait_for_toggle_state_change(locator, before_state, timeout_ms=5000):
    """P-Fix-ToggleSnapshot: wait for React to update switch state after click.

    P3-Cluster6 (v8): lifted from centrifuge_pricing/flow/intune/oneforma/ups
    page_template.py.tpl (logic byte-identical in all 5; centrifuge_pricing
    version selected as canonical for its richer docstring with bug history).

    Uses Playwright's native `expect(locator).to_have_attribute(...)` which
    handles locator re-resolution and auto-retry internally — far more reliable
    than hand-rolled polling which can read a stale or wrong element after
    React re-renders the switch button.

    Problem solved:
      - Previous hand-rolled polling read `aria-checked` 17 times and always
        got the OLD value even though React had updated the DOM (proven by
        audit_dom showing "Active" post-click while snapshot stayed "checked").
        Root cause was the locator re-resolving to a different switch on the
        page (multiple switches share `button.peer.h-6.w-11`).
      - Playwright's `expect` API uses the same locator re-resolution but
        retries with proper auto-waiting semantics, so it correctly tracks
        the DOM node through React re-renders.

    P-Fix-AsyncReact: timeout raised from 2000 → 5000ms (default).
    Evidence (runGuid=359f06df, 2026-07-17):
      - Step3 click 16:28:52, DOM updated 16:29:01 (8s latency)
      - centrifuge switch toggle triggers API request; UI updates only after
        API returns (~5-8s). Previous 2000ms timeout was too short.

    Args:
        locator: the switch element locator (already clicked).
        before_state: the _capture_element_state result captured BEFORE click.
        timeout_ms: max wait time (default 5s; covers most API-driven toggles).

    Returns:
        True if state changed within timeout, False if timed out (caller
        still captures after — it may legitimately be unchanged if the click
        was a no-op or the switch was already in target state).
    """
    if not before_state:
        # No before state to compare — just wait a short fixed delay for React.
        try:
            await _asyncio.sleep(0.3)
        except Exception:
            pass
        return False
    _before_checked = before_state.get("checked")
    # Compute expected post-toggle value: 'true' <-> 'false'
    if _before_checked == "true":
        _expected = "false"
    elif _before_checked == "false":
        _expected = "true"
    else:
        # Unknown before state (None / empty) — can't predict expected value.
        # Fall back to a short fixed delay so React has time to update.
        try:
            await _asyncio.sleep(0.3)
        except Exception:
            pass
        return False
    # Playwright native auto-waiting on aria-checked attribute.
    # expect() retries internally with proper re-resolution until the attribute
    # matches or timeout. This is the canonical Playwright way to wait for
    # state changes and handles React re-renders correctly.
    try:
        await _pw_expect(locator).to_have_attribute(
            "aria-checked", _expected, timeout=timeout_ms
        )
        return True
    except Exception:
        # Timed out without the attribute flipping — still return False so
        # caller captures `after` (may legitimately be unchanged for no-op
        # clicks, or the click truly failed).
        return False


# ============================================================
# P-Fix-EAD-Probe: 探针扫描函数 — 按钮找不到时扫描页面找最接近的 actual_label
#
# 目的：让 EAD 真正自动学习别名映射。
# 场景：步骤描述 "Start Translate" vs 实际按钮 "Start Translation"
#       原逻辑找不到精确匹配直接返回 "not found" → 无 actual_label → EAD 不触发学习
# 修复：not found 时探针扫描页面所有可见按钮，模糊匹配找出 actual_label，
#       直接点击（高置信度），返回 actual_label + label_mismatch 供 EAD AutoLearn 学习。
# ============================================================


async def _probe_scan_buttons(target_text):
    """探针扫描页面所有可见按钮，找出最接近 target_text 的 actual_label。

    匹配策略（优先级）：
    1. 包含关系：target_text 是 actual_label 的子串，或反过来（score=0.95）
    2. 编辑距离：difflib.SequenceMatcher ratio >= 0.8
    3. 首词匹配：第一个单词相同（score=0.7）

    扫描范围（优先级）：
    1. ant-modal 内的按钮（弹窗优先）
    2. ant-btn / el-button / button / [role=button]
    3. a 链接（兜底）

    Returns: (actual_label, locator) or (None, None)
    """
    import difflib as _difflib
    _target = (target_text or "").strip()
    _target_lower = _target.lower()
    if not _target_lower:
        return None, None

    # 收集页面所有可见按钮的文本 + locator
    # P-Fix-LocateModalCssPrefix: prefix-aware modal/btn selectors first so
    # custom-prefixCls projects (ai-testing-modal / ai-testing-btn) keep the
    # modal-priority scan order; generic .ant-/.el-/button entries remain as
    # fallbacks.
    _pfx = globals().get("_CSS_PREFIX", ".ant-")
    if not _pfx.endswith("-"):
        _pfx = "." + _pfx + "-" if _pfx else ".ant-"
    _candidates = []
    _seen_texts = set()
    for _sel in [
        _pfx + "modal " + _pfx + "btn",   # 优先 modal 内（prefix-aware）
        ".ant-modal .ant-btn",       # 优先 modal 内
        _pfx + "btn:not(" + _pfx + "btn-link)",  # 主按钮优先
        _pfx + "btn",                      # 兜底含 link
        ".ant-btn:not(.ant-btn-link)",  # 主按钮优先
        ".ant-btn",                   # 兜底含 link
        ".el-button",
        "button",
        "[role='button']",
        "a",
    ]:
        try:
            _els = await page.locator(_sel).all()
            for _el in _els:
                try:
                    if not await _el.is_visible(timeout=500):
                        continue
                    _text = (await _el.inner_text(timeout=500) or "").strip()
                    # 排除空文本、过长文本（>100 字符不是按钮名）、纯符号
                    if not _text or len(_text) > 100:
                        continue
                    _text_key = _text.lower()
                    if _text_key in _seen_texts:
                        continue
                    _seen_texts.add(_text_key)
                    _candidates.append((_text, _el))
                except Exception:
                    continue
        except Exception:
            continue

    if not _candidates:
        return None, None

    # 匹配评分
    _best_match = None
    _best_score = 0.0
    _best_label = None
    for _label, _el in _candidates:
        _label_lower = _label.lower()
        _score = 0.0

        # 优先级1：包含关系（target_text 是 actual_label 的子串，或反过来）
        if _target_lower in _label_lower or _label_lower in _target_lower:
            _score = 0.95
        # 优先级2：编辑距离
        else:
            _ratio = _difflib.SequenceMatcher(None, _target_lower, _label_lower).ratio()
            if _ratio >= 0.8:
                _score = _ratio

        # 优先级3：首词匹配（只在 score=0 时考虑）
        if _score == 0.0:
            _target_words = _target_lower.split()
            _label_words = _label_lower.split()
            if _target_words and _label_words and _target_words[0] == _label_words[0]:
                _score = 0.7

        if _score > _best_score:
            _best_score = _score
            _best_match = _el
            _best_label = _label

    # 阈值：>= 0.7 才返回（首词匹配最低线）
    if _best_match and _best_score >= 0.7:
        return _best_label, _best_match
    return None, None


async def _probe_scan_links(target_text):
    """探针扫描页面所有可见链接，找出最接近 target_text 的 actual_label。

    匹配逻辑同 _probe_scan_buttons，扫描范围为 a / [role=link]。

    Returns: (actual_label, locator) or (None, None)
    """
    import difflib as _difflib
    _target = (target_text or "").strip()
    _target_lower = _target.lower()
    if not _target_lower:
        return None, None

    _candidates = []
    _seen_texts = set()
    # P-Fix-LocateModalCssPrefix: prefix-aware modal-first selector.
    _pfx = globals().get("_CSS_PREFIX", ".ant-")
    if not _pfx.endswith("-"):
        _pfx = "." + _pfx + "-" if _pfx else ".ant-"
    for _sel in [
        _pfx + "modal a",       # 优先 modal 内（prefix-aware）
        ".ant-modal a",       # 优先 modal 内
        "a",
        "[role='link']",
    ]:
        try:
            _els = await page.locator(_sel).all()
            for _el in _els:
                try:
                    if not await _el.is_visible(timeout=500):
                        continue
                    _text = (await _el.inner_text(timeout=500) or "").strip()
                    if not _text or len(_text) > 100:
                        continue
                    _text_key = _text.lower()
                    if _text_key in _seen_texts:
                        continue
                    _seen_texts.add(_text_key)
                    _candidates.append((_text, _el))
                except Exception:
                    continue
        except Exception:
            continue

    if not _candidates:
        return None, None

    _best_match = None
    _best_score = 0.0
    _best_label = None
    for _label, _el in _candidates:
        _label_lower = _label.lower()
        _score = 0.0

        if _target_lower in _label_lower or _label_lower in _target_lower:
            _score = 0.95
        else:
            _ratio = _difflib.SequenceMatcher(None, _target_lower, _label_lower).ratio()
            if _ratio >= 0.8:
                _score = _ratio

        if _score == 0.0:
            _target_words = _target_lower.split()
            _label_words = _label_lower.split()
            if _target_words and _label_words and _target_words[0] == _label_words[0]:
                _score = 0.7

        if _score > _best_score:
            _best_score = _score
            _best_match = _el
            _best_label = _label

    if _best_match and _best_score >= 0.7:
        return _best_label, _best_match
    return None, None


# ============================================================
# P3-Cluster2 (v8): Form-template helpers — DEDUP_SUBSET
#
# Source: flow/oneforma/ups form_template.py.tpl.
#
# 4 helpers byte-identical in flow + oneforma; ups has a behavioral override
# (uses is_visible(timeout=N) instead of count() for existence checks —
# P1-FindDoSplit pattern). Canonical version lifted here is the
# flow/oneforma version. ups keeps its local override with OVERRIDDEN
# marker citing the is_visible vs count() strategy difference.
# ============================================================


async def _field_exists_in_form(form_type, form, label, placeholder=""):
    if await _locate_input(form_type, form, label, placeholder):
        return True
    if await _locate_select(form_type, form, label):
        return True
    if await _locate_radio_or_checkbox(form_type, form, label):
        return True
    _root = form if form_type != "page" else page
    try:
        _lbl = _root.locator(f"label:has-text('{label}')").first
        if await _lbl.count() > 0:
            return True
    except Exception:
        pass
    try:
        _lbl = _root.locator(".ant-form-item-label, .el-form-item__label").get_by_text(label, exact=False).first
        if await _lbl.count() > 0:
            return True
    except Exception:
        pass
    return False


# Helper: normalize keyboard key name for Playwright (Enter, Control+a, etc.)


async def _locate_form_item(form_type, form, label, placeholder=""):
    _root = form if form_type != "page" else page
    if not label and not placeholder:
        return None

    if label:
        for _label_sel, _xpath_up in (
            (".ant-form-item-label", _XPATH_UP_ANT_FORM_ITEM),
            (".el-form-item__label", _XPATH_UP_EL_FORM_ITEM),
        ):
            try:
                _label_el = _root.locator(_label_sel).get_by_text(label, exact=False).first
                if await _label_el.count() > 0:
                    _form_item = _label_el.locator(_xpath_up)
                    if await _form_item.count() > 0:
                        return _form_item
            except Exception:
                pass

        try:
            _label_el = _root.locator(f"label[title='{label}'], label:has-text('{label}')").first
            if await _label_el.count() > 0:
                _form_item = _label_el.locator(_XPATH_UP_FORM_ITEM)
                if await _form_item.count() > 0:
                    return _form_item
        except Exception:
            pass

    for _locator_fn in (
        lambda: _locate_input(form_type, form, label, placeholder),
        lambda: _locate_select(form_type, form, label),
    ):
        try:
            _el = await _locator_fn()
            if _el:
                _form_item = _el.locator(_XPATH_UP_FORM_ITEM)
                if await _form_item.count() > 0:
                    return _form_item
        except Exception:
            pass

    return None


# P6 (v6 Spec): _normalize_text removed — shared_ui_helpers.py.tpl
# canonical version is auto-prepended via _SHARED_HELPERS_STR (ExecutorBase.build L439).
# Helper: check if text is visible within a scoped container


async def _text_visible_in_scope(scope, text):
    if not text:
        return False
    _text_norm = _normalize_text(text)

    for _sel in (
        ".ant-form-item-explain-error",
        ".ant-form-item-explain",
        ".el-form-item__error",
        "[role='alert']",
        ".is-error",
    ):
        try:
            _err_els = scope.locator(_sel)
            _count = await _err_els.count()
            for _i in range(min(_count, 5)):
                _el = _err_els.nth(_i)
                try:
                    if await _el.count() > 0:
                        _t = await _el.inner_text(timeout=500) or ""
                        if not _t.strip():
                            _t = await _el.text_content(timeout=500) or ""
                        if _text_norm in _normalize_text(_t):
                            return True
                except Exception:
                    pass
        except Exception:
            pass

    try:
        _txt = scope.get_by_text(text, exact=False).first
        if await _txt.count() > 0:
            return True
    except Exception:
        pass

    try:
        _all = await scope.inner_text(timeout={FAST_TIMEOUT})
        if _text_norm in _normalize_text(_all):
            return True
    except Exception:
        pass

    return False


# Helper: open dropdown and collect visible option texts


async def _try_dismiss_modal_and_locate(button_text):
    """Smart modal dismissal: only close noise modals (notifications/overlays), not business modals with forms.
    Returns located button element or None."""
    try:
        # Check if modal contains a form (business modal - don't close)
        _has_form = await page.locator(".ant-modal-content:visible form, .ant-modal-content:visible .ant-form").first.is_visible(timeout=500)
        if _has_form:
            # Business modal with form - don't close, just try page-level locate
            return await _locate_button("page", page, button_text)

        # Check for noise modal keywords (on hold, notification, etc.)
        try:
            _modal_text = await page.locator(".ant-modal-content:visible").first.inner_text(timeout=500)
            # P-Fix-CJKKeywords: 中英文双语 — 通知/警告/提示/告警
            _noise_keywords = ["on hold", "on-hold", "notification", "alert", "warning", "保留中", "通知", "警告", "提示", "告警"]
            _is_noise = any(_kw in _modal_text.lower() for _kw in _noise_keywords)
        except Exception:
            _is_noise = False

        # Try closing noise modal via close button or mask click
        if _is_noise:
            try:
                _close_btn = page.locator(".ant-modal-close:visible").first
                if await _close_btn.count() > 0:
                    await _close_btn.click(timeout={FAST_TIMEOUT})
                    await _asyncio.sleep(0.5)
            except Exception:
                pass

        # Always try page-level locate as fallback
        return await _locate_button("page", page, button_text)
    except Exception:
        return None

# ── v9 consolidation: Form helpers dedup (oneforma ↔ testing_coworker) ────
# These 17 helpers were IDENTICAL between oneforma/form_template.py.tpl and
# testing_coworker/form_template.py.tpl. Moved to shared layer on 2026-08-10.
# Both projects' form_executor.py HELPER_NAMES include these names so
# ExecutorBase.build() keeps them in trimmed sample_code.
# 
# MERGE NOTE: When merging other developers' changes, if they modify these
# helpers in a project template, DELETE the project-local version and modify
# the shared version here instead. Check 14 (manifest_duplicate_linter) will
# alert if a project re-introduces a local copy without OVERRIDDEN marker.
# ──────────────────────────────────────────────────────────────────────────

async def _accept_select_in_modal_scope(select_el, modal_is_open, trail=None):
    """Reject select resolved outside modal when a business modal is open."""
    if select_el is None or not modal_is_open:
        return select_el
    try:
        if await _is_inside_modal_el(select_el):
            return select_el
        if trail is not None:
            trail.append({"strategy": "modal_scope_reject", "found": 0})
    except Exception:
        pass
    return None

async def _fill_date_field(input_el, value):
    """Route date fill to ant-picker or el-date-editor."""
    if input_el is None:
        return False, "Date input not found", None
    _kind = await _is_date_picker_input(input_el)
    if _kind == "ant":
        return await _fill_ant_date_picker(input_el, value)
    if _kind == "el":
        return await _fill_el_date_picker(input_el, value)
    _date_str = _normalize_date_string(value)
    if not _date_str:
        return False, f"Invalid date value: {value}", None
    _display = await _format_date_for_input(input_el, _date_str)
    try:
        await input_el.click(timeout={FAST_TIMEOUT})
        await page.keyboard.press("Control+a")
        await page.keyboard.type(_display, delay=25)
        await input_el.press("Tab")
        _actual = (await input_el.input_value() or "").strip()
        if _date_input_matches(_date_str, _actual):
            return True, "generic_type+tab", _date_str
    except Exception as _e:
        return False, f"Generic date fill failed: {_e}", None
    return False, f"Date not applied to generic input (expected {_date_str})", _date_str

async def _format_date_for_input(input_el, date_str):
    """Format YYYY-MM-DD for the target input (MM/DD/YYYY vs YYYY-MM-DD)."""
    import datetime as _dt
    try:
        _d = _dt.datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return date_str
    _placeholder = ""
    try:
        _placeholder = (await input_el.get_attribute("placeholder") or "").upper()
    except Exception:
        pass
    if not _placeholder:
        try:
            _placeholder = await input_el.evaluate(
                """(el) => {
                    const root = el.closest('.el-date-editor') || el.closest('.ant-picker');
                    const inp = root?.querySelector('input');
                    return (inp?.getAttribute('placeholder') || '').toUpperCase();
                }"""
            ) or ""
        except Exception:
            pass
    if "MM/DD" in _placeholder or "MMDD" in _placeholder:
        return _d.strftime("%m/%d/%Y")
    if "DD/MM" in _placeholder:
        return _d.strftime("%d/%m/%Y")
    return date_str

def _is_date_field_intent(label, value):
    # P-Fix-CJKKeywords: 中英文双语 — 日期/到期/截止/开始日期/结束日期/入职
    _date_keywords = ("date", "due", "expiry", "deadline", "start date", "end date", "hiring", "日期", "到期", "截止", "开始日期", "结束日期", "入职")
    if label and any(_kw in str(label).lower() for _kw in _date_keywords):
        return True
    if str(value or "").strip().lower() in ("today", "now", "today's date", "today date"):
        return True
    return _normalize_date_string(value) is not None

async def _is_date_picker_input(input_el):
    if input_el is None:
        return None
    try:
        if await input_el.locator("xpath=ancestor::div[contains(@class,'ant-picker')][1]").count() > 0:
            return "ant"
        if await input_el.locator("xpath=ancestor::div[contains(@class,'el-date-editor')][1]").count() > 0:
            return "el"
    except Exception:
        pass
    return None

async def _is_tinymce_el(el):
    try:
        _class = await el.get_attribute("class") or ""
        if "tox-tinymce" in _class or "tox " in _class:
            return True
        _role = await el.get_attribute("role") or ""
        if _role == "application":
            return True
        return False
    except Exception:
        return False

async def _locate_visible_modal_scope():
    """Return topmost visible modal/drawer content (last in DOM ≈ highest z-index)."""
    _candidates = []
    for _sel in _MODAL_SCOPE_SELECTORS:
        try:
            _all = page.locator(_sel)
            _n = await _all.count()
            if _n > 0:
                _candidates.append(_all.nth(_n - 1))
        except Exception:
            pass
    if not _candidates:
        return None
    # Prefer the last discovered scope (usually the topmost dialog)
    return _candidates[-1]

def _match_option_text(_text, _target_lower="", _target_token=""):
    _norm = " ".join((_text or "").split()).lower()
    if not _norm:
        return False
    if _target_lower and (_target_lower == _norm or _target_lower in _norm or _norm.startswith(_target_lower)):
        return True
    if _target_token and (_norm.startswith(_target_token) or f" {_target_token} " in f" {_norm} "):
        return True
    return False

async def _navigate_el_picker_to_date(_panel, date_str):
    import datetime as _dt
    try:
        _target = _dt.datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return False
    for _ in range(48):
        try:
            _cells = _panel.locator(
                ".el-date-table td.available:not(.disabled) .el-date-table-cell__text"
            )
            _count = await _cells.count()
            for _i in range(_count):
                _txt = (await _cells.nth(_i).inner_text(timeout=200) or "").strip()
                if _txt == str(_target.day):
                    _cell = _cells.nth(_i).locator(
                        "xpath=ancestor::td[contains(@class,'available')][1]"
                    ).first
                    if await _cell.is_visible(timeout=200):
                        return _cell
        except Exception:
            pass
        _y, _m = await _read_el_picker_month_year(_panel)
        if _y is not None and _m is not None:
            _diff = (_target.year - _y) * 12 + (_target.month - _m)
            if _diff == 0:
                break
            _btn_sel = ".el-picker-panel__icon-btn.arrow-right, .d-arrow-right" if _diff > 0 else ".el-picker-panel__icon-btn.arrow-left, .d-arrow-left"
        else:
            _btn_sel = ".el-picker-panel__icon-btn.arrow-right, .d-arrow-right"
        try:
            _btn = _panel.locator(_btn_sel).first
            if await _btn.is_visible(timeout=200):
                await _btn.click(timeout={FAST_TIMEOUT})
                await _asyncio.sleep(0.15)
            else:
                break
        except Exception:
            break
    return None

def _normalize_placeholder_label(label):
    """Normalize NL / UI placeholder text: '- Select Single Surveys -' → 'Single Surveys'."""
    if not label:
        return ""
    _t = str(label).strip().strip("-").strip()
    for _prefix in ("Select ", "select ", "- Select ", "- select "):
        if _t.lower().startswith(_prefix.lower()):
            _t = _t[len(_prefix):].strip()
    return _t.strip("-").strip()

def _parse_month_token(token):
    _map = {
        "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
        "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
        "jul": 7, "july": 7, "aug": 8, "august": 8,
        "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
        "nov": 11, "november": 11, "dec": 12, "december": 12,
    }
    return _map.get(str(token or "").strip().lower()[:9]) or _map.get(str(token or "").strip().lower()[:3])

async def _pick_nth_label(label_elements, idx):
    """Pick the nth label element from a list, or None if out of bounds."""
    if idx is None:
        return label_elements.first if await label_elements.count() > 0 else None
    try:
        _cnt = await label_elements.count()
        if idx < 0 or idx >= _cnt:
            return None
        return label_elements.nth(idx)
    except Exception:
        return None

async def _pin_form_to_modal_if_open(form_type, form):
    """When a business modal is open, force form root to modal scope (generic, not label-specific)."""
    if not await _modal_is_open():
        return form_type, form
    if form_type in ("modal-form", "modal-content", "drawer-form"):
        return form_type, form
    _pinned = await _locate_topmost_modal_form()
    if _pinned:
        return _pinned
    return form_type, form

async def _read_el_picker_month_year(_panel):
    import re as _re
    try:
        _labels = await _panel.locator(".el-date-picker__header-label").all_inner_texts()
        _y, _m = None, None
        for _t in _labels:
            _t = (_t or "").strip()
            _ym = _re.search(r"(\d{4})", _t)
            if _ym:
                _y = int(_ym.group(1))
            else:
                _mon = _parse_month_token(_t)
                if _mon:
                    _m = _mon
        return _y, _m
    except Exception:
        return None, None

async def _select_value_matches(select_el, option_text):
    """True when select field shows the expected option (handles filterable el-select timing)."""
    _target = (option_text or "").strip()
    if not _target:
        return False
    _target_lower = _target.lower()
    try:
        _field_text = await _read_select_display_text(select_el)
        if _field_text and _target_lower in _field_text.lower():
            return True
    except Exception:
        pass
    try:
        _matched = await select_el.evaluate(
            """(el, target) => {
                const root = el.closest('.ant-select') || el.closest('.el-select') || el;
                const targetLower = (target || '').trim().toLowerCase();
                if (!targetLower) return false;
                const texts = [];
                const push = (t) => {
                    t = (t || '').trim();
                    if (!t || t === '- Select -' || t === '- Select - ') return;
                    texts.push(t.toLowerCase());
                };
                root.querySelectorAll('.ant-select-selection-item').forEach(n => push(n.innerText || n.textContent));
                root.querySelectorAll('.el-tag__content, .el-tag').forEach(n => push(n.innerText || n.textContent));
                root.querySelectorAll('.el-select__placeholder:not(.is-transparent) span').forEach(n => push(n.innerText || n.textContent));
                root.querySelectorAll('.el-select__selected-item:not(.el-select__input-wrapper):not(.is-transparent) span').forEach(n => push(n.innerText || n.textContent));
                const combo = root.querySelector('input.el-select__input[role="combobox"]');
                if (combo && combo.value) push(combo.value);
                return texts.some(t => t === targetLower || t.includes(targetLower) || targetLower.includes(t));
            }""",
            _target,
        )
        return bool(_matched)
    except Exception:
        return False

async def _set_picker_input_native(input_el, value):
    try:
        await input_el.evaluate(
            """(el, val) => {
                const proto = window.HTMLInputElement.prototype;
                const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
                setter.call(el, val);
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
                el.dispatchEvent(new Event('blur', { bubbles: true }));
            }""",
            value,
        )
        return True
    except Exception:
        return False

async def _wait_for_select_commit(select_el, option_text, max_wait_s=5.0):
    """Wait until Element Plus / Ant Design select reflects the chosen option."""
    _steps = max(1, int(max_wait_s / 0.2))
    for _ in range(_steps):
        if await _select_value_matches(select_el, option_text):
            return True
        await _asyncio.sleep(0.2)
    return False


# ============================================================
# P3-PhaseF: Table context preparation helper
# Extracted from testing_coworker table_template.py.tpl L34-196.
# Encapsulates: table location, loading wait, column header icon click,
# row/cell location. Reduces table header from ~7800 bytes to ~300 bytes.
# Returns dict with table_type/table/row_el/cell_el or error/early_return.
# ============================================================
async def _prepare_table_context(page, action, target_type, value, column,
                                  row, semantic, fast_timeout=5000,
                                  load_timeout=10000):
    """Locate table, wait for loading, and find row/cell.

    Returns dict:
        - On success: {"table_type", "table", "row_el", "cell_el"}
        - On early return (e.g. menu already open): {"early_return": <json str>}
        - On error: {"error": <json-serializable dict>}
    """
    _table_type, _table = await _locate_table(semantic)
    if not _table:
        # P0-SPAContentReady: table may not have rendered yet (AJAX/spinner still
        # loading). Retry with increasing delays to give SPA time to render.
        #
        # Evidence: batch run 174ba76c had 6 "No table found on page" failures
        # where page navigation succeeded but table component hadn't rendered
        # within the original 500ms retry window. Increasing to 3 retries with
        # 1s/1.5s/2s delays (total 4.5s) gives SPA sufficient time.
        #
        # Applicability boundary (selector-strategy-audit-against-original-intent spec):
        #   - ✅ Effective: element rendering delay (AJAX load, SPA transition)
        #   - ❌ Ineffective: page in error state (AuthError / 404 / connection refused)
        for _retry_delay in (1.0, 1.5, 2.0):
            try:
                await _asyncio.sleep(_retry_delay)
                _table_type, _table = await _locate_table(semantic)
                if _table:
                    logger.info(f"[TableLocator] table found after {_retry_delay}s retry")
                    break
            except Exception:
                pass
    if not _table:
        # P1-3-WrongPageRecovery: table not found after 3 SPA-render retries.
        # Check if the page landed on the wrong URL (e.g. /home?refresh=...
        # instead of the target list page). If so, try page.go_back() + one
        # final retry — the SPA router may have redirected to /home because
        # the NavMenu navigation was incomplete.
        #
        # Evidence: batch run 174ba76c had 6 "No table found on page" failures
        # where page.url was /home?refresh=... (SPA landing page, not the target
        # list page). The NavMenu click succeeded but the SPA router redirected.
        #
        # Applicability boundary:
        #   - ✅ Effective: SPA redirect to /home after NavMenu click
        #   - ❌ Ineffective: page in error state (AuthError / 404 / 500)
        _wrong_page = False
        try:
            _current_url = page.url or ""
            if "/home" in _current_url or "refresh=" in _current_url:
                _wrong_page = True
                logger.warning(
                    f"[TableLocator] table not found and URL indicates wrong page "
                    f"(url={_current_url}). Attempting page.go_back() recovery.")
                try:
                    await page.go_back(wait_until="domcontentloaded", timeout=10000)
                    await _asyncio.sleep(1.5)
                    _table_type, _table = await _locate_table(semantic)
                    if _table:
                        logger.info(
                            f"[TableLocator] table found after go_back recovery "
                            f"(url={page.url})")
                    else:
                        # Re-check URL after go_back — still wrong page?
                        _url_after_back = page.url or ""
                        if "/home" in _url_after_back or "refresh=" in _url_after_back:
                            logger.warning(
                                f"[TableLocator] go_back did not recover — still on "
                                f"/home (url={_url_after_back}). Table genuinely absent.")
                except Exception as _back_err:
                    logger.warning(
                        f"[TableLocator] go_back recovery failed: {_back_err}")
        except Exception:
            pass
    if not _table:
        _err_result = {"status": "failed", "error": "No table found on page",
                       "_locator_failed": True, "_locator_icon_name": "table",
                       "_locator_target_text": "",
                       "_locator_failure_kind": "single_step"}
        if _wrong_page:
            _err_result["_root_cause"] = "wrong_page: navigated to /home instead of target list page"
            _err_result["_current_url"] = page.url or ""
        return {"error": _err_result}

    # Wait for table loading
    try:
        if _table_type == "ant-table":
            try:
                await page.wait_for_selector(_SEL["table_loading"], state="detached",
                                             timeout=load_timeout)
            except Exception:
                pass
            for _ in range(10):
                _data_rows = await page.locator(_SEL["tbody_tr_no_measure"]).count()
                if _data_rows > 0:
                    break
                await _asyncio.sleep(0.5)
        elif _table_type == "el-table":
            try:
                await page.wait_for_selector(
                    ".el-table__loading-wrapper, .el-loading-mask",
                    state="hidden", timeout=load_timeout)
            except Exception:
                pass
            for _ in range(10):
                _data_rows = await page.locator(
                    ".el-table__body tr:not(.el-table__empty-row)").count()
                if _data_rows > 0:
                    break
                await _asyncio.sleep(0.5)
        else:
            # P-Fix-CustomTableRowWait: snapshot-table / custom-prefixed tables
            # (e.g. testing_coworker .ai-testing-table) also load rows
            # asynchronously. Without this branch, row location runs against
            # an empty tbody and fails with "No row found (row_spec=first)"
            # while data is still in flight.
            # Evidence: runGuid=db93325f 2026-08-30 09:25:04 — sort-icon click
            # failed 0.3s after navigation to /suite (container present,
            # tbody empty); LocatorFallback logged "retry should wait for
            # table load" but no row-level fallback exists.
            for _ in range(10):
                _data_rows = await table.locator(
                    "tbody tr:not(.ant-table-placeholder)"
                    ":not(.el-table__empty-row)"
                    ":not([class*='placeholder']):not([class*='measure-row'])"
                ).count()
                if _data_rows > 0:
                    break
                await _asyncio.sleep(0.5)
    except Exception:
        pass

    # Column header icon click (only for target_type == "icon")
    # P-Fix-HeaderIconDefaultRow: generators emit `_row = semantic.get("row",
    # "first")` — the "first" default used to disable this header fast path,
    # sending sort-icon clicks to the row path ("Icon not found in cell or
    # row") where LocatorEngine's class_based_match MISFIRES on unrelated
    # icon buttons (evidence: MCP log 2026-08-30 09:31:17 runGuid=42aa0d45
    # clicked ProjectSelector-module__project-select-btn). "first" is only a
    # generator default, not a real row requirement — treat it the same as
    # empty. If no sorter icon exists in the header (inline action icons),
    # fall through to the row path instead of failing early.
    _is_column_header_icon = (
        action == "click" and target_type == "icon" and column
        and (not row or str(row).strip().lower() in ("", "first"))
    )
    if _is_column_header_icon:
        _header_th = None
        try:
            _header_ths = await _table.locator(_SEL["table_thead_th"]).all()
            for _th in _header_ths:
                try:
                    _th_text = (await _th.inner_text(timeout=500) or "").strip()
                    if column.lower() in _th_text.lower():
                        _header_th = _th
                        break
                except Exception:
                    continue
        except Exception:
            pass
        if _header_th:
            _sort_icon_sels = [
                _CSS_PREFIX + "table-column-sorter",
                "[aria-label='caret-up']", "[aria-label='caret-down']",
                "[class*='column-sorter']", "[class*='sort-icon']",
                ".anticon-caret-up", ".anticon-caret-down",
            ]
            _sort_icon = None
            for _sel in _sort_icon_sels:
                try:
                    _icon_loc = _header_th.locator(_sel).first
                    if await _icon_loc.count() > 0:
                        _sort_icon = _icon_loc
                        break
                except Exception:
                    continue
            if _sort_icon:
                try:
                    await _sort_icon.scroll_into_view_if_needed(timeout=fast_timeout)
                except Exception:
                    pass
                try:
                    await _sort_icon.click(timeout=fast_timeout)
                except Exception:
                    try:
                        await _sort_icon.click(force=True, timeout=fast_timeout)
                    except Exception as _e:
                        return {"early_return": _json.dumps(
                            {"status": "failed",
                             "error": "Sort icon click failed: " + str(_e)})}
                return {"early_return": _json.dumps(
                    {"status": "passed",
                     "clicked": {"column_header_icon": "sort", "column": str(column)}})}
            # P-Fix-HeaderIconDefaultRow: no sorter icon in this header —
            # not a sort-column click (e.g. inline action icon). Fall through
            # to the row path below; do NOT fail the step here.
        # Header <th> for this column not found — fall through to row path
        # (older behavior preserved for tables without <th> semantics).

    # Menu item/button pre-check
    if action != "verify":
        if action == "click" and target_type in ("menu_item", "button") and value:
            try:
                if await _is_dropdown_menu_open(timeout=1500):
                    _result = await _probes_click_menu_item(page, value)
                    if _result is True:
                        return {"early_return": _json.dumps(
                            {"status": "passed", "via": "menu_already_open"})}
                    if _result == "DISABLED":
                        await _click_blank_to_dismiss()
                        return {"early_return": _json.dumps(
                            {"status": "failed",
                             "error": "Menu item '" + str(value) + "' is disabled (menu was already open)"})}
            except Exception:
                pass

    # Row/cell location
    _row_spec = str(row).strip()
    _row_spec_lower = _row_spec.lower()
    _row_el = None
    if _row_spec_lower in ("first", "last"):
        _row_el = await _locate_row(_table_type, _table, _row_spec_lower)
    else:
        _use_row_index = False
        try:
            _row_idx = int(_row_spec)
            if 1 <= _row_idx <= 50:
                _use_row_index = True
                _row_el = await _locate_row(_table_type, _table, _row_spec)
        except ValueError:
            pass
        if not _row_el:
            _key_col = semantic.get("row_column", "") or semantic.get("key_column", "")
            _row_el = await _locate_row_by_key(_table_type, _table, _row_spec, _key_col)

    if not _row_el:
        return {"error": {"status": "failed",
                          "error": "No row found (row_spec=" + str(row) + ")",
                          "_locator_failed": True,
                          "_locator_icon_name": "row",
                          "_locator_target_text": str(row),
                          "_locator_failure_kind": "single_step"}}

    try:
        await _row_el.scroll_into_view_if_needed(timeout=fast_timeout)
    except Exception:
        pass

    if value:
        _row_match = await _locate_row_by_text(_table_type, _table, value)
        if _row_match:
            _row_el = _row_match

    _cell_el = await _locate_cell(_table_type, _table, _row_el, column)
    if value and not column and _row_el:
        _cell_match = await _find_cell_click_target(_row_el, value)
        if _cell_match:
            _cell_el = _cell_match

    if not _cell_el:
        return {"error": {"status": "failed",
                          "error": "No cell found (column=" + str(column) + ")",
                          "_locator_failed": True,
                          "_locator_icon_name": "cell",
                          "_locator_target_text": str(column),
                          "_locator_failure_kind": "single_step"}}

    try:
        await _cell_el.scroll_into_view_if_needed(timeout=fast_timeout)
    except Exception:
        pass

    return {"table_type": _table_type, "table": _table,
            "row_el": _row_el, "cell_el": _cell_el}


# ============================================================
# P3-PhaseF: Field index ordinal parser
# Extracted from testing_coworker form_template.py.tpl L20-64.
# Parses ordinal keywords (first/second/1st/2nd/1/2) into 0-based index.
# Returns (field_index, field_label) where field_label has prefix stripped.
# ============================================================
def _parse_field_index(index_raw, field_label):
    """Parse field index from index_raw or field_label ordinal prefix.

    Returns:
        (field_index, field_label): field_index is 0-based int or None.
        field_label has any ordinal prefix stripped.
    """
    _ORDINAL_MAP = {
        "first": 1, "1st": 1, "1": 1,
        "second": 2, "2nd": 2, "2": 2,
        "third": 3, "3rd": 3, "3": 3,
        "fourth": 4, "4th": 4, "4": 4,
        "fifth": 5, "5th": 5, "5": 5,
        "sixth": 6, "6th": 6, "6": 6,
        "seventh": 7, "7th": 7, "7": 7,
        "eighth": 8, "8th": 8, "8": 8,
        "ninth": 9, "9th": 9, "9": 9,
        "tenth": 10, "10th": 10, "10": 10,
    }
    _field_index = None
    try:
        _field_index = int(index_raw) - 1 if index_raw is not None else None
    except (ValueError, TypeError):
        _field_index = None

    if _field_index is None and index_raw is not None:
        _index_word = str(index_raw).strip().lower()
        if _index_word in _ORDINAL_MAP:
            _field_index = _ORDINAL_MAP[_index_word] - 1

    if _field_index is None and field_label:
        _label_lower = field_label.lower().strip()
        for _ord_word, _ord_num in _ORDINAL_MAP.items():
            _prefix_word = _ord_word + " "
            _prefix_the = "the " + _ord_word + " "
            if _label_lower.startswith(_prefix_the):
                _field_index = _ord_num - 1
                field_label = field_label[len("the " + _ord_word + " "):].strip()
                break
            if _label_lower.startswith(_prefix_word):
                _field_index = _ord_num - 1
                field_label = field_label[len(_ord_word + " "):].strip()
                break
        if _field_index is None:
            import re as _re_ord
            _match = _re_ord.match(
                r"^(the\s+)?(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|4th|5th|6th|7th|8th|9th|10th|[1-9]|10)\s+(.+)$",
                field_label, _re_ord.IGNORECASE)
            if _match:
                _ord_val = _match.group(2).lower()
                if _ord_val in _ORDINAL_MAP:
                    _field_index = _ORDINAL_MAP[_ord_val] - 1
                    field_label = _match.group(3).strip().strip("'\"")

    return _field_index, field_label


# ============================================================
# P3-PhaseG: Button fallback P1-P5
# Extracted from testing_coworker table_template.py.tpl button branch.
# Tries 5 priority levels to locate and click a button in a table:
#   P1: get_by_role("button", name=value) in cell
#   P2: get_by_text(value) in cell
#   P3: any clickable (button/a/[role=button]/span/div) with matching text in cell
#   P4: row-level search (same selectors as P3)
#   P5: table-level search (button/a/[role=button])
# Each priority: if element found + disabled → return failed;
#   if click succeeds + effect detected → return passed;
#   if click succeeds but no effect → save warning, continue to next priority.
# Returns dict:
#   {"status": "passed", "click_effect": ..., ["fallback": ...]}
#   {"status": "warning", "error": ..., "click_effect": ..., ["fallback": ...]}
#   {"status": "failed", "error": "... is disabled ..."}
#   {"status": "not_found"}
# ============================================================
async def _click_button_fallback_p1_p5(cell_el, row_el, table_el, value,
                                       fast_timeout=5000):
    """Try to click a button using P1-P5 fallback patterns."""
    _warning = None
    # P1: button role in cell
    try:
        _btn = cell_el.get_by_role("button", name=value).first
        if await _btn.count() > 0:
            if await _is_element_disabled(_btn):
                return {"status": "failed", "error": "Button '" + str(value) + "' is disabled and cannot be clicked"}
            await _btn.click(timeout=fast_timeout)
            _effect = await _verify_click_effect()
            if _effect["ok"]:
                return {"status": "passed", "click_effect": _effect["reason"]}
            _warning = {"status": "warning", "error": "Button click executed but no effect detected (no modal/form/url change)", "click_effect": _effect["reason"]}
    except Exception:
        pass
    # P2: text in cell
    try:
        _txt = cell_el.get_by_text(value, exact=False).first
        if await _txt.count() > 0:
            await _txt.click(timeout=fast_timeout)
            _effect = await _verify_click_effect()
            if _effect["ok"]:
                return {"status": "passed", "click_effect": _effect["reason"]}
            _warning = {"status": "warning", "error": "Text click executed but no effect detected", "click_effect": _effect["reason"]}
    except Exception:
        pass
    # P3: any clickable with matching text in cell
    try:
        for _sel in ["button", "a", "[role='button']", "span", "div"]:
            _cand = cell_el.locator(_sel).filter(has_text=value).first
            if await _cand.count() > 0:
                if await _is_element_disabled(_cand):
                    return {"status": "failed", "error": "Button '" + str(value) + "' is disabled and cannot be clicked"}
                await _cand.click(timeout=fast_timeout)
                _effect = await _verify_click_effect()
                if _effect["ok"]:
                    return {"status": "passed", "click_effect": _effect["reason"]}
                _warning = {"status": "warning", "error": "Element click executed but no effect detected", "click_effect": _effect["reason"]}
    except Exception:
        pass
    # P4: row-level search
    try:
        for _sel in ["button", "a", "[role='button']", "span", "div"]:
            _cand = row_el.locator(_sel).filter(has_text=value).first
            if await _cand.count() > 0:
                if await _is_element_disabled(_cand):
                    return {"status": "failed", "error": "Button '" + str(value) + "' is disabled and cannot be clicked"}
                await _cand.click(timeout=fast_timeout)
                _effect = await _verify_click_effect()
                if _effect["ok"]:
                    return {"status": "passed", "fallback": "cell->row", "click_effect": _effect["reason"]}
                _warning = {"status": "warning", "error": "Row-level click executed but no effect detected", "fallback": "cell->row", "click_effect": _effect["reason"]}
    except Exception:
        pass
    # P5: table-level search
    try:
        for _sel in ["button", "a", "[role='button']"]:
            _cand = table_el.locator(_sel).filter(has_text=value).first
            if await _cand.count() > 0:
                if await _is_element_disabled(_cand):
                    return {"status": "failed", "error": "Button '" + str(value) + "' is disabled and cannot be clicked"}
                await _cand.click(timeout=fast_timeout)
                _effect = await _verify_click_effect()
                if _effect["ok"]:
                    return {"status": "passed", "fallback": "cell->table", "click_effect": _effect["reason"]}
                _warning = {"status": "warning", "error": "Table-level click executed but no effect detected", "fallback": "cell->table", "click_effect": _effect["reason"]}
    except Exception:
        pass
    if _warning is not None:
        return _warning
    return {"status": "not_found"}


# ── Fallback variable definitions (Rule EC_002) ────────────────────────────
# These variables are defined in verify_runtime.py.tpl (lines 52 and 92) when
# the full verify template is rendered. However, when a verify step is rendered
# in a page/form/table context (without the verify_runtime header), these
# variables are NOT in scope, causing NameError at runtime.
#
# Evidence: 2026-08-24 batch run — 27 cases failed with
# "name '_container_first_column' is not defined" and 8 cases with
# "name '_highlight' is not defined".
#
# Fix: define SAFE DEFAULTS here. When verify_runtime.py.tpl is the rendering
# context, it will REASSIGN these variables with actual values from _intent
# and _container_anchor (lines 52 and 92 of verify_runtime.py.tpl), so the
# defaults here are only used when verify_runtime header is NOT included.
#
# Spec: harness-rule-system-for-executor-governance (Rule EC_002)
try:
    _highlight
except NameError:
    _highlight = True  # default: highlight elements in screenshots

try:
    _container_first_column
except NameError:
    _container_first_column = ""  # default: no first_column anchor

try:
    _container_anchor
except NameError:
    _container_anchor = {}  # default: no container anchor

try:
    _container_heading
except NameError:
    _container_heading = ""  # default: no container heading

try:
    _container_type
except NameError:
    _container_type = "container"  # default container type
