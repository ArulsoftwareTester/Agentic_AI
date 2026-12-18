"""Snapshot builder — Phase 4G.

Builds Semantic Snapshot YAML from element_registry (harness-time, NO browser).

Background:
    MCP's `page_template.py.tpl` consumes `__SEMANTIC_SNAPSHOT_JSON__` placeholder
    (see page_executor.py). Currently snapshot comes from:
      1. LMSL path (preferred): SemanticMemory reads AuditDomRecordEntity DB
      2. Legacy path (fallback): yaml merge (.gen.yaml → .yaml, manual wins)

    Existing probe_lib.py runs at RUNTIME (opens browser, probes DOM) and
    produces .gen.yaml. This snapshot_builder runs at HARNESS TIME (no browser)
    — extracts snapshot from statically-built element_registry. Both write to
    the same `config/scan_profiles/{project}.gen.yaml` file format.

Role of 4G:
    - First batch run (DB empty): MCP legacy path reads yaml (harness-generated
      bootstrap) → renders scripts → executes
    - During execution: runtime audit_dom probe collects REAL DOM → writes to
      AuditDomRecordEntity DB
    - Subsequent runs (LMSL path): MCP reads DB snapshot (refined) → yaml ignored
    - yaml is bootstrap-only: once DB has data, yaml is bypassed.

Snapshot structure (framework-level metadata, NOT element-level):
    semantic_snapshot:
      form:
        framework: antd | element_react | react_tailwind | vue | unknown
        container: ".ant-form" | "form" | ...
        item_label: ".ant-form-item-label" | "label" | ...
        input_field: ".ant-input" | "input" | ...
      table:
        container: ".ant-table" | "table" | ...
        row: ".ant-table-row" | "tbody tr" | ...
        cell: ".ant-table-cell" | "tbody td" | ...
        header: ".ant-table-thead" | "thead" | ...
        # P2-ComponentLayout (Task 11): auto-detected layout quirk stamp.
        #   "antd_split_table" — scroll.y splits <table> into header + body
        #   "virtualized_table" — only visible rows in DOM (vxe-table / virtual prop)
        #   None — no layout quirk detected (default; legacy behavior)
        # verify_runtime._locate_cell reads this to short-circuit the
        # empty-headers check and go straight to the ancestor-walk fast path.
        component_layout: "antd_split_table" | None
      button:
        container: ".ant-btn" | "button" | ...
      page:
        framework: react | vue | unknown
        sidebar: ".ant-layout-sider" | "aside" | ""
      dialog:
        container: "[role='dialog'], .fixed.inset-0"
      tabs:
        container: ".ant-tabs" | "[role='tablist']"
        # P2-ComponentLayout: "tabs_no_wrap" | None (wrap={false} detected).
        component_layout: "tabs_no_wrap" | None
      pagination:
        container: ".ant-pagination" | ".pagination"
    _probe_meta:
      auto_generated: true
      source: scripts/semantic_harness/_65_dryrun/snapshot_builder.py
      do_not_edit: true
      merge_strategy: .gen.yaml (auto) deep-merged with .yaml (manual); manual wins
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Framework Detection ─────────────────────────────────────────────────────
# Source code patterns used to detect the UI framework of the project.
# Order matters: most specific first (e.g., AntD before generic React).

_FRAMEWORK_PATTERNS: List[tuple] = [
    # (regex_pattern, framework_label, form_class, table_class, button_class)
    (
        re.compile(r"from\s+['\"]antd['\"]|import\s+.*['\"]antd/", re.IGNORECASE),
        "antd",
        ".ant-form",
        ".ant-table",
        ".ant-btn",
    ),
    (
        re.compile(r"from\s+['\"]element-ui['\"]|from\s+['\"]element-plus['\"]", re.IGNORECASE),
        "element",
        ".el-form",
        ".el-table",
        ".el-button",
    ),
    (
        re.compile(r"from\s+['\"]@mui/material['\"]|from\s+['\"]@material-ui/core['\"]", re.IGNORECASE),
        "mui",
        "form",
        "table",
        "button",
    ),
    (
        re.compile(r"from\s+['\"]tailwindcss['\"]|className=.*\b(px-|py-|bg-|text-)", re.IGNORECASE),
        "react_tailwind",
        "form",
        "table",
        "button",
    ),
    (
        re.compile(r"from\s+['\"]vue['\"]|from\s+['\"]nuxt['\"]|<template>\s*<div", re.IGNORECASE),
        "vue",
        ".el-form",
        ".el-table",
        ".el-button",
    ),
]

# Default fallback framework
_DEFAULT_FRAMEWORK = {
    "label": "unknown",
    "form_class": "form",
    "table_class": "table",
    "button_class": "button",
}


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class FrameworkDetection:
    """Result of framework detection from source files."""
    label: str = "unknown"
    form_class: str = "form"
    table_class: str = "table"
    button_class: str = "button"
    matched_pattern: str = ""
    # P-Fix-PrefixCls: Ant Design prefixCls from antdConfig.ts (e.g., "ai-testing").
    # When set, all .ant-* selectors are rewritten to .{css_prefix}-*.
    # Empty string = default prefix (".ant-"). Source: source_probe scans antdConfig.ts.
    css_prefix: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "form_class": self.form_class,
            "table_class": self.table_class,
            "button_class": self.button_class,
            "matched_pattern": self.matched_pattern,
            "css_prefix": self.css_prefix,
        }


@dataclass
class SnapshotBuildResult:
    """Result of building a semantic snapshot."""
    project: str
    framework: FrameworkDetection = field(default_factory=FrameworkDetection)
    snapshot: Dict[str, Any] = field(default_factory=dict)
    output_path: str = ""
    elements_used: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project": self.project,
            "framework": self.framework.to_dict(),
            "snapshot": self.snapshot,
            "output_path": self.output_path,
            "elements_used": self.elements_used,
        }


# ── Framework Detection from Source Files ──────────────────────────────────

def _infer_fe_src_path(source_files: List[str]) -> Optional[Path]:
    """Infer the frontend src root from source_file paths.

    Looks for the 'src' directory in the common path prefix of source_files.
    Returns None if cannot determine (e.g., all paths empty).
    """
    valid = [Path(f) for f in source_files if f]
    if not valid:
        return None
    # Find the first path that has a 'src' parent directory
    for p in valid:
        for parent in p.parents:
            if parent.name == "src":
                return parent
    return None


def _detect_prefix_cls(source_files: List[str]) -> str:
    """Detect Ant Design prefixCls from antdConfig.ts (P-Fix-PrefixCls).

    Scans antdConfig.ts for `prefixCls: 'xxx'` or `prefixCls: CONST_NAME`.
    If a const reference is found, resolves it from constants.ts.

    Why this exists: testing_coworker uses ConfigProvider prefixCls='ai-testing'
    which rewrites .ant-* to .ai-testing-*. Without scanning this, snapshot_builder
    generates .ant-table (wrong) instead of .ai-testing-table (correct).
    Evidence: runGuid=ec8acb37 Step6 — .ant-table found 0 rows, .ai-testing-table
    was the actual selector.

    Args:
        source_files: List of source file paths from element_registry.

    Returns:
        prefixCls value (e.g., "ai-testing"), or "" if not found / default.
    """
    fe_src = _infer_fe_src_path(source_files)
    if not fe_src:
        return ""

    # Find antdConfig.ts (common locations)
    candidates = [
        fe_src / "config" / "antdConfig.ts",
        fe_src / "config" / "antdConfig.js",
        fe_src / "antdConfig.ts",
        fe_src / "antdConfig.js",
    ]
    config_path = next((p for p in candidates if p.exists()), None)
    if not config_path:
        return ""

    try:
        content = config_path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        logger.debug("Failed to read %s: %s", config_path, e)
        return ""

    # Pattern 1: prefixCls: 'literal-string'
    m = re.search(r"prefixCls\s*:\s*['\"]([^'\"]+)['\"]", content)
    if m:
        prefix = m.group(1)
        logger.info(
            "Detected prefixCls='%s' from %s (literal)",
            prefix, config_path.name,
        )
        return prefix

    # Pattern 2: prefixCls: CONST_NAME → resolve from constants
    m = re.search(r"prefixCls\s*:\s*([A-Z_][A-Z_0-9]*)", content)
    if m:
        const_name = m.group(1)
        # Find constants file
        const_candidates = [
            fe_src / "constants.ts",
            fe_src / "constants.js",
            fe_src / "constants" / "index.ts",
            fe_src / "constants" / "index.js",
        ]
        const_path = next((p for p in const_candidates if p.exists()), None)
        if const_path:
            try:
                const_content = const_path.read_text(encoding="utf-8", errors="ignore")
                # export const PROJECT_NAME = 'ai-testing'
                cm = re.search(
                    rf"export\s+const\s+{re.escape(const_name)}\s*=\s*['\"]([^'\"]+)['\"]",
                    const_content,
                )
                if cm:
                    prefix = cm.group(1)
                    logger.info(
                        "Detected prefixCls='%s' from %s (via const %s in %s)",
                        prefix, config_path.name, const_name, const_path.name,
                    )
                    return prefix
            except Exception as e:
                logger.debug("Failed to read %s: %s", const_path, e)

    return ""


# ── Component Layout Detection (P2-ComponentLayout) ────────────────────────
#
# Detects antd component-library layout quirks that affect runtime DOM
# structure. Stamped onto `semantic_snapshot.table.component_layout` (and
# `tabs.component_layout`) so the executor knows the layout BEFORE runtime
# DOM probing — turns today's P-Fix-SplitTableCell fallback into a fast path.
#
# Patterns (Task 12 of harness-runtime-executability-precheck spec):
#   - `scroll={{ y: N }}` on <Table> → "antd_split_table"
#       (header <table> + body <table> split; B13/_locate_cell fix territory)
#   - `wrap={false}` on <Tabs> → "tabs_no_wrap"
#       (tabs may overflow horizontally; scroll detection needed)
#   - `<Table virtual>` or `components: { VxeTable }` → "virtualized_table"
#       (only visible rows in DOM; row_spec='last' unreliable)

# Regex patterns for layout detection. Word boundaries + whitespace tolerance
# so they survive Prettier formatting variations.
_TABLE_SCROLL_Y_RE = re.compile(r"scroll\s*=\s*\{\{\s*y\s*:\s*\d+", re.IGNORECASE)
_TABS_WRAP_FALSE_RE = re.compile(r"wrap\s*=\s*\{\s*false\s*\}", re.IGNORECASE)
# `<Table virtual ...>` — opening Table tag with a `virtual` attribute.
_TABLE_VIRTUAL_RE = re.compile(r"<Table\b[^>]*\svirtual\b", re.IGNORECASE)
# `components={{ VxeTable }}` or `components: { VxeTable }` — vxe-table
# integration (virtualized table library).
_VXE_TABLE_RE = re.compile(r"\bVxeTable\b")


def detect_component_layout(
    source_files: List[str], container_type: str = "table"
) -> Optional[str]:
    """Detect antd/component-library layout quirks from source files.

    Scans .tsx/.jsx source files for layout patterns that affect the runtime
    DOM structure produced by the component library (e.g., antd ``Table``
    with ``scroll.y`` splits into a header ``<table>`` and a body
    ``<table>`` — the harness's static scan has no way to know this without
    reading the JSX).

    Args:
        source_files: List of source file paths (strings) to scan. Only the
            first ~10 readable files are scanned (mirrors
            ``_detect_framework_from_source`` cap).
        container_type: One of ``"table"`` or ``"tab_list"``. Selects which
            layout patterns to look for:
              - ``"table"`` → ``antd_split_table`` / ``virtualized_table``
              - ``"tab_list"`` → ``tabs_no_wrap``

    Returns:
        Layout string (one of ``"antd_split_table"``, ``"tabs_no_wrap"``,
        ``"virtualized_table"``) or ``None`` if no layout markers found.

    Idempotency:
        This function is a pure read — it returns the same value for the
        same input regardless of how many times it's called. Stamping the
        result onto a snapshot is idempotent at the caller level (see
        ``source_probe.stamp_component_layout``).
    """
    if not source_files:
        return None

    max_files = 10
    content_buffer: List[str] = []
    for src_path in source_files[:max_files]:
        try:
            path = Path(src_path)
            if not path.exists() or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            content_buffer.append(text)
        except Exception as exc:
            logger.debug("Failed to read source %s: %s", src_path, exc)

    if not content_buffer:
        return None

    combined = "\n".join(content_buffer)

    if container_type == "table":
        # antd_split_table takes precedence — a split table is also possibly
        # virtualized, but the split-table fallback is the more impactful
        # fix (it unblocks _locate_cell immediately).
        if _TABLE_SCROLL_Y_RE.search(combined):
            return "antd_split_table"
        if _TABLE_VIRTUAL_RE.search(combined) or _VXE_TABLE_RE.search(combined):
            return "virtualized_table"
        return None

    if container_type == "tab_list":
        if _TABS_WRAP_FALSE_RE.search(combined):
            return "tabs_no_wrap"
        return None

    return None


def _detect_framework_from_source(source_files: List[str]) -> FrameworkDetection:
    """Detect UI framework by scanning source file imports.

    Looks at .tsx/.jsx/.vue source files referenced by element_registry entries
    and matches import patterns against the framework library list.

    Args:
        source_files: List of source file paths from element_registry entries.

    Returns:
        FrameworkDetection with framework label + selector classes.
    """
    if not source_files:
        return FrameworkDetection(**{k: v for k, v in _DEFAULT_FRAMEWORK.items()})

    # Read first ~2000 chars of each source file (enough for imports)
    read_count = 0
    max_files = 10  # cap to avoid scanning hundreds of files
    content_buffer: List[str] = []

    for src_path in source_files[:max_files]:
        try:
            path = Path(src_path)
            if not path.exists() or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            # Only look at first 4000 chars (imports + early component decls)
            content_buffer.append(text[:4000])
            read_count += 1
        except Exception as e:
            logger.debug("Failed to read source %s: %s", src_path, e)

    if read_count == 0:
        logger.debug("No readable source files for framework detection — using defaults")
        return FrameworkDetection(**{k: v for k, v in _DEFAULT_FRAMEWORK.items()})

    combined = "\n".join(content_buffer)

    for pattern, label, form_cls, table_cls, btn_cls in _FRAMEWORK_PATTERNS:
        match = pattern.search(combined)
        if match:
            logger.info(
                "Detected framework '%s' (matched pattern: %r in source files)",
                label, pattern.pattern[:80],
            )
            # P-Fix-PrefixCls: if antd detected, scan antdConfig.ts for prefixCls.
            # If prefixCls is set (e.g., "ai-testing"), rewrite .ant-* → .{prefix}-*.
            css_prefix = ""
            if label == "antd":
                css_prefix = _detect_prefix_cls(source_files)
                if css_prefix:
                    form_cls = f".{css_prefix}-form"
                    table_cls = f".{css_prefix}-table"
                    btn_cls = f".{css_prefix}-btn"
                    logger.info(
                        "Applied prefixCls='%s' — selectors rewritten to .%s-*",
                        css_prefix, css_prefix,
                    )
            return FrameworkDetection(
                label=label,
                form_class=form_cls,
                table_class=table_cls,
                button_class=btn_cls,
                matched_pattern=pattern.pattern,
                css_prefix=css_prefix,
            )

    # No framework-specific pattern matched — fall back to generic HTML
    logger.debug("No framework pattern matched — using generic HTML selectors")
    return FrameworkDetection(**{k: v for k, v in _DEFAULT_FRAMEWORK.items()})


# ── Snapshot Builder ────────────────────────────────────────────────────────

def _collect_source_files(element_registry: List[Dict[str, Any]]) -> List[str]:
    """Collect unique source_file paths from element_registry entries."""
    seen: set = set()
    files: List[str] = []
    for elem in element_registry:
        src = elem.get("source_file", "")
        if src and src not in seen:
            seen.add(src)
            files.append(src)
    return files


def _antd_sel(framework: FrameworkDetection, suffix: str) -> str:
    """Build an antd selector with prefixCls awareness (P-Fix-PrefixCls).

    If framework.css_prefix is set (e.g., "ai-testing"), returns
    ".ai-testing-{suffix}". Otherwise returns ".ant-{suffix}" (default).
    """
    prefix = framework.css_prefix or "ant"
    return f".{prefix}-{suffix}"


def _detect_dialog_selector(framework: FrameworkDetection) -> str:
    """Build dialog container selector based on framework."""
    if framework.label == "antd":
        return f"{_antd_sel(framework, 'modal')}, [role='dialog']"
    if framework.label == "element":
        return ".el-dialog, [role='dialog']"
    if framework.label == "mui":
        return "[role='dialog'], .MuiDialog-paper"
    # react_tailwind + unknown
    return "[role='dialog'], .fixed.inset-0"


def _detect_tabs_selector(framework: FrameworkDetection) -> str:
    """Build tabs container selector based on framework."""
    if framework.label == "antd":
        return _antd_sel(framework, "tabs")
    if framework.label == "element":
        return ".el-tabs"
    # react_tailwind + unknown
    return "[role='tablist']"


def _detect_pagination_selector(framework: FrameworkDetection) -> str:
    """Build pagination container selector based on framework."""
    if framework.label == "antd":
        return _antd_sel(framework, "pagination")
    if framework.label == "element":
        return ".el-pagination"
    # react_tailwind + unknown
    return ".pagination, nav[aria-label*='pagination']"


def _detect_page_sidebar_selector(framework: FrameworkDetection) -> str:
    """Build page sidebar selector based on framework (empty if not detected)."""
    if framework.label == "antd":
        return _antd_sel(framework, "layout-sider")
    if framework.label == "element":
        return ".el-aside"
    # react_tailwind + unknown
    return "aside"


def _detect_page_framework(framework: FrameworkDetection) -> str:
    """Map framework label to underlying JS framework (react | vue | unknown).

    AntD and MUI are React-based; Element UI/Plus is Vue-based;
    react_tailwind is React; vue is Vue.
    """
    _REACT_BASED = {"antd", "mui", "react_tailwind"}
    _VUE_BASED = {"element", "vue"}
    if framework.label in _REACT_BASED:
        return "react"
    if framework.label in _VUE_BASED:
        return "vue"
    return "unknown"


def _detect_input_field_selector(framework: FrameworkDetection) -> str:
    """Build input field selector based on framework."""
    if framework.label == "antd":
        return _antd_sel(framework, "input")
    if framework.label == "element":
        return ".el-input__inner"
    if framework.label == "mui":
        return ".MuiInput-input"
    # react_tailwind + unknown
    return "input:not([type='hidden']):not([type='submit']):not([type='button'])"


def _detect_item_label_selector(framework: FrameworkDetection) -> str:
    """Build form item label selector based on framework."""
    if framework.label == "antd":
        return _antd_sel(framework, "form-item-label")
    if framework.label == "element":
        return ".el-form-item__label"
    # react_tailwind + unknown
    return "label"


def _detect_row_selector(framework: FrameworkDetection) -> str:
    """Build table row selector based on framework."""
    if framework.label == "antd":
        return _antd_sel(framework, "table-row")
    if framework.label == "element":
        return ".el-table__body tr"
    # react_tailwind + unknown
    return "tbody tr"


def _detect_cell_selector(framework: FrameworkDetection) -> str:
    """Build table cell selector based on framework."""
    if framework.label == "antd":
        return _antd_sel(framework, "table-cell")
    if framework.label == "element":
        return ".el-table__body td"
    # react_tailwind + unknown
    return "tbody td"


def _detect_header_selector(framework: FrameworkDetection) -> str:
    """Build table header selector based on framework."""
    if framework.label == "antd":
        return _antd_sel(framework, "table-thead")
    if framework.label == "element":
        return ".el-table__header tr"
    # react_tailwind + unknown
    return "thead"


# ── Selectors Snapshot (Phase C'.1) ────────────────────────────────────────
# P3-PhaseC1 (header-base-externalization-plan.md §2.1):
# Harness pre-computes all framework-prefixed selectors as a flat dict, so
# runtime sample_code can replace 18+ lines of `_BTN_SEL = _CSS_PREFIX + "btn"`
# with a single `_SEL = _semantic_snapshot["selectors"]` lookup.
#
# Key naming convention: snake_case, framework-agnostic (e.g., "button" not
# "ant_btn"). The runtime constructs the actual CSS selector by prepending the
# framework prefix.
#
# B15 lesson: selectors that need `:not()` filters (e.g., measure-row exclusion)
# are pre-built with the filter included, so runtime doesn't need defensive
# upgrade logic.


def _build_selectors_snapshot(framework: FrameworkDetection) -> Dict[str, str]:
    """Build the `selectors` dict for semantic_snapshot.

    Returns a flat dict mapping semantic selector names to fully-qualified
    CSS selectors (including framework prefix). Consumed by runtime
    `_resolve_selectors()` in shared_ui_helpers.py.tpl.

    Args:
        framework: Detected framework (label + css_prefix).

    Returns:
        Dict like {"button": ".ai-testing-btn", "button_primary": ".ai-testing-btn-primary", ...}
    """
    if framework.label == "antd":
        p = _antd_sel  # alias for brevity
        # B15: tbody_tr_no_measure includes :not() filters for measure-row
        # and placeholder row (antd Table scroll.y quirk).
        _tbody_prefix = f".{framework.css_prefix}-table-tbody " if framework.css_prefix else ".ant-table-tbody "
        _ph = f".{framework.css_prefix}-table-placeholder" if framework.css_prefix else ".ant-table-placeholder"
        _mr = f".{framework.css_prefix}-table-measure-row" if framework.css_prefix else ".ant-table-measure-row"
        return {
            # Button variants
            "button": p(framework, "btn"),
            "button_primary": p(framework, "btn-primary"),
            "button_dangerous": p(framework, "btn-dangerous"),
            "button_link": p(framework, "btn-link"),
            "button_icon_only": p(framework, "btn-icon-only"),
            # Loaders
            "skeleton": p(framework, "skeleton"),
            "spin_spinning": p(framework, "spin-spinning"),
            # Collapse
            "collapse_header": p(framework, "collapse-header"),
            # Dropdown
            "dropdown_trigger": f"button{p(framework, 'dropdown-trigger')}",
            "dropdown": p(framework, "dropdown"),
            "select_dropdown": p(framework, "select-dropdown"),
            # Tooltip
            "tooltip_inner": p(framework, "tooltip-inner"),
            # Tabs
            "tabs_tab": p(framework, "tabs-tab"),
            # Menu
            "menu_item": p(framework, "menu-item"),
            "menu_submenu_title": p(framework, "menu-submenu-title"),
            # Table
            "table": p(framework, "table"),
            "table_thead": p(framework, "table-thead"),
            "table_tbody": p(framework, "table-tbody"),
            "table_loading": p(framework, "table-loading"),
            "table_placeholder": p(framework, "table-placeholder"),
            "table_thead_th": p(framework, "table-thead th"),
            # B15: pre-built with :not() filters for measure-row + placeholder
            "tbody_tr_no_measure": f"{_tbody_prefix}tr:not({_ph}):not({_mr})",
            # Steps
            "steps_item": p(framework, "steps-item"),
            "steps_item_title": p(framework, "steps-item-title"),
            # Modal
            "modal": f"{p(framework, 'modal')}:visible",
            "modal_wrap": f"{p(framework, 'modal-wrap')}:visible",
            "modal_confirm": f"{p(framework, 'modal-confirm')}:visible",
            "modal_close": p(framework, "modal-close"),
            "modal_close_icon": p(framework, "modal-close-icon"),
            "modal_content_visible": f"{p(framework, 'modal-content')}:visible",
            "modal_wrap_content": f"{p(framework, 'modal-wrap')}:visible {p(framework, 'modal-content')}",
            # Form
            "form": p(framework, "form"),
            "form_item": p(framework, "form-item"),
            "form_item_label": p(framework, "form-item-label"),
            # Select (form control)
            "select": p(framework, "select"),
            "select_selector": p(framework, "select-selector"),
            "select_placeholder": p(framework, "select-selection-placeholder"),
            "select_item": p(framework, "select-selection-item"),
            "select_dropdown_visible": f"{p(framework, 'select-dropdown')}:visible",
            "select_clear": p(framework, "select-clear"),
            "select_selection_overflow_item": p(framework, "select-selection-overflow-item"),
            "select_selection_selected_value": p(framework, "select-selection-selected-value"),
            "select_selection_item_remove": p(framework, "select-selection-item-remove"),
            # Cascader
            "cascader_dropdown_visible": f"{p(framework, 'cascader-dropdown')}:visible",
            "cascader_menu_visible": f"{p(framework, 'cascader-menu')}:visible",
            "cascader_menu_item": p(framework, "cascader-menu-item"),
            # Radio / Checkbox
            "radio_group": p(framework, "radio-group"),
            "radio_wrapper": p(framework, "radio-wrapper"),
            "checkbox_group": p(framework, "checkbox-group"),
            "checkbox_wrapper": p(framework, "checkbox-wrapper"),
            # Switch
            "switch_btn": f"button{p(framework, 'switch')}",
            "switch": p(framework, "switch"),
            # DatePicker
            "picker": p(framework, "picker"),
            "picker_dropdown_visible": f"{p(framework, 'picker-dropdown')}:visible",
            "picker_panel_visible": f"{p(framework, 'picker-dropdown')}:visible {p(framework, 'picker-panel')}",
            "picker_date_panel": p(framework, "picker-date-panel"),
            "picker_month_btn": p(framework, "picker-month-btn"),
            "picker_year_btn": p(framework, "picker-year-btn"),
            "picker_header_next_btn": p(framework, "picker-header-next-btn"),
            "picker_header_prev_btn": p(framework, "picker-header-prev-btn"),
            "picker_now_btn": p(framework, "picker-now-btn"),
            "picker_today_btn": p(framework, "picker-today-btn"),
            "picker_ok_btn": p(framework, "picker-ok-btn"),
            "picker_ok": p(framework, "picker-ok"),
            "picker_ranges": p(framework, "picker-ranges"),
            "picker_footer": p(framework, "picker-footer"),
            # Upload
            "upload": p(framework, "upload"),
            "upload_select": p(framework, "upload-select"),
            "upload_list_item": p(framework, "upload-list-item"),
            "upload_list_item_done_visible": f"{p(framework, 'upload-list-item-done')}:visible",
            "upload_text": p(framework, "upload-text"),
            # Spin
            "spin": p(framework, "spin"),
            # Popconfirm
            "popconfirm": p(framework, "popconfirm"),
            "popconfirm_message_title": p(framework, "popconfirm-message-title"),
            # Drawer / Popover
            "drawer_content_visible": f"{p(framework, 'drawer-content')}:visible",
            "popover_content_visible": f"{p(framework, 'popover-content')}:visible",
            "popover_inner_visible": f"{p(framework, 'popover-inner')}:visible",
            "dropdown_content_visible": f"{p(framework, 'dropdown-content')}:visible",
            "dropdown_menu_visible": f"{p(framework, 'dropdown-menu')}:visible",
        }

    if framework.label == "element":
        return {
            "button": ".el-button",
            "button_primary": ".el-button--primary",
            "button_dangerous": ".el-button--danger",
            "button_link": ".el-button--text",
            "skeleton": ".el-skeleton",
            "dropdown": ".el-dropdown",
            "select_dropdown": ".el-select-dropdown",
            "tabs_tab": ".el-tabs__item",
            "menu_item": ".el-menu-item",
            "menu_submenu_title": ".el-submenu__title",
            "table_thead": ".el-table__header tr",
            "modal": ".el-dialog:visible",
            "form": ".el-form",
            "form_item": ".el-form-item",
            "form_item_label": ".el-form-item__label",
            "select": ".el-select",
            "radio_group": ".el-radio-group",
            "radio_wrapper": ".el-radio",
            "checkbox_group": ".el-checkbox-group",
            "checkbox_wrapper": ".el-checkbox",
            "switch": ".el-switch",
            "picker": ".el-date-editor",
            "upload": ".el-upload",
            "spin": ".el-loading-mask",
        }

    # react_tailwind + unknown — minimal set, native HTML elements
    return {
        "button": "button",
        "button_primary": "button.primary, button.btn-primary",
        "button_dangerous": "button.danger, button.btn-danger",
        "skeleton": ".skeleton, [class*='skeleton']",
        "dropdown": "[role='listbox'], .dropdown",
        "select_dropdown": "[role='listbox']",
        "tabs_tab": "[role='tab']",
        "menu_item": "[role='menuitem'], nav a, nav button",
        "table_thead": "thead",
        "modal": "[role='dialog']:visible",
        "form": "form",
        "form_item": ".form-item, .form-group",
        "form_item_label": "label",
        "select": "select, [role='combobox']",
        "radio_group": "[role='radiogroup']",
        "checkbox_group": "[role='group']",
        "switch": "[role='switch']",
    }


def _compute_template_fingerprints(project: str) -> Dict[str, str]:
    """Compute per-file sha256 for all templates relevant to a project.

    Returns {relative_path: sha256_hex}. Paths are relative to
    CN_Digital_AITesting_MCPPlaywrightCMP/ (so MCP can resolve them
    regardless of CWD). MCP reads this at startup to detect template
    drift — if harness template hashes differ from MCP's, MCP falls
    back to INLINE_HELPERS=1 (defensive).

    Spec: harness-alignment-with-script-externalization-and-routing
    """
    import hashlib
    # __file__ = .../CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/_65_dryrun/snapshot_builder.py
    # parents[3] = CN_Digital_AITesting_MCPPlaywrightCMP/
    repo_root = Path(__file__).resolve().parents[3]

    files = [
        "src/mcp_server/shared_ui_helpers.py.tpl",
        f"src/mcp_server/projects/{project}/templates/page_template.py.tpl",
        f"src/mcp_server/projects/{project}/templates/modal_template.py.tpl",
        f"src/mcp_server/projects/{project}/templates/table_template.py.tpl",
        f"src/mcp_server/projects/{project}/templates/form_template.py.tpl",
    ]
    fingerprints: Dict[str, str] = {}
    for rel in files:
        abs_path = repo_root / rel
        if abs_path.exists():
            content = abs_path.read_bytes()
            fingerprints[rel] = hashlib.sha256(content).hexdigest()
        else:
            logger.debug(f"[TemplateFingerprints] file not found: {rel}")
    logger.info(
        "[TemplateFingerprints] computed %d fingerprints for project '%s'",
        len(fingerprints), project,
    )
    return fingerprints


def build_snapshot(
    element_registry: List[Dict[str, Any]],
    project: str,
) -> SnapshotBuildResult:
    """Build a Semantic Snapshot dict from element_registry.

    Args:
        element_registry: List of element dicts (from Phase 2A).
        project: Project name (e.g., "testing_coworker", "oneforma").

    Returns:
        SnapshotBuildResult with framework + snapshot dict.
    """
    # Step 1: collect source files from element_registry
    source_files = _collect_source_files(element_registry)

    # Step 2: detect framework from source code imports
    framework = _detect_framework_from_source(source_files)

    # Step 3: build semantic_snapshot dict
    # Strategy: use framework-level selectors (containers, not element-level).
    # These are stable CSS selectors for form/table/button containers that
    # page_template.py.tpl uses for fast-path location.
    # P2-ComponentLayout (Task 11): `component_layout` is auto-detected from
    # source files (not user-set in YAML). When set, verify_runtime._locate_cell
    # short-circuits to the split-table fast path instead of waiting for the
    # count==0 fallback. None means "no layout quirk detected" — the executor
    # falls back to its original behavior (regression-safe).
    _table_layout = detect_component_layout(source_files, "table")
    _tabs_layout = detect_component_layout(source_files, "tab_list")
    snapshot: Dict[str, Any] = {
        "framework": framework.label,
        "form": {
            "container": framework.form_class,
            "item_label": _detect_item_label_selector(framework),
            "input_field": _detect_input_field_selector(framework),
        },
        "table": {
            "container": framework.table_class,
            "row": _detect_row_selector(framework),
            "cell": _detect_cell_selector(framework),
            "header": _detect_header_selector(framework),
            # P2-ComponentLayout: "antd_split_table" | "virtualized_table" | None.
            # Auto-detected by detect_component_layout(); consumed by
            # verify_runtime._locate_cell to short-circuit the empty-headers
            # check and go straight to the ancestor-walk fast path.
            "component_layout": _table_layout,
        },
        "button": {
            "container": framework.button_class,
        },
        "page": {
            "framework": _detect_page_framework(framework),
            "sidebar": _detect_page_sidebar_selector(framework),
        },
        "dialog": {
            "container": _detect_dialog_selector(framework),
        },
        "tabs": {
            "container": _detect_tabs_selector(framework),
            # P2-ComponentLayout: "tabs_no_wrap" | None. Auto-detected; the
            # executor uses this to know tabs may overflow horizontally.
            "component_layout": _tabs_layout,
        },
        "pagination": {
            "container": _detect_pagination_selector(framework),
        },
        # P3-PhaseC1 (header-base-externalization-plan.md §2.1):
        # Flat dict of fully-qualified CSS selectors, keyed by semantic name.
        # Runtime sample_code reads this via `_SEL = _semantic_snapshot["selectors"]`
        # (1 line) instead of 90+ lines of `_BTN_SEL = _CSS_PREFIX + "btn"`.
        # When css_prefix is set (e.g., "ai-testing"), selectors use the
        # custom prefix; B15-style `:not()` filters pre-built where needed.
        "selectors": _build_selectors_snapshot(framework),
        # P-TemplateFingerprints: per-file sha256 for MCP startup validation.
        # MCP reads this at startup to detect template drift (spec:
        # harness-alignment-with-script-externalization-and-routing).
        # Paths are relative to CN_Digital_AITesting_MCPPlaywrightCMP/.
        "template_fingerprints": _compute_template_fingerprints(project),
    }

    result = SnapshotBuildResult(
        project=project,
        framework=framework,
        snapshot=snapshot,
        elements_used=len(element_registry),
    )
    logger.info(
        "Built snapshot for project '%s' (framework=%s, %d elements scanned)",
        project, framework.label, len(element_registry),
    )
    return result


# ── YAML Writer ─────────────────────────────────────────────────────────────

def _to_yaml_value(value: Any, indent: int = 0) -> str:
    """Convert a Python value to YAML format string (simple serializer).

    Handles nested dicts/lists/scalars. Quoted strings use double quotes
    when they contain special characters.
    """
    pad = "  " * indent
    if isinstance(value, dict):
        lines: List[str] = []
        for k, v in value.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{pad}{k}:")
                lines.append(_to_yaml_value(v, indent + 1))
            else:
                lines.append(f"{pad}{k}: {_to_yaml_scalar(v)}")
        return "\n".join(lines)
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, (dict, list)):
                lines.append(f"{pad}-")
                lines.append(_to_yaml_value(item, indent + 1))
            else:
                lines.append(f"{pad}- {_to_yaml_scalar(item)}")
        return "\n".join(lines)
    return f"{pad}{_to_yaml_scalar(value)}"


def _to_yaml_scalar(value: Any) -> str:
    """Convert a scalar value to YAML format."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if value is None:
        return ""
    text = str(value)
    # Quote if contains special chars
    if any(c in text for c in ":#{}[]&,*?|-<>=!%@`\"'") or text.strip() != text:
        # Escape backslash + double-quote
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


def write_snapshot_yaml(
    result: SnapshotBuildResult,
    output_path: Optional[str] = None,
) -> str:
    """Write the semantic snapshot to a .gen.yaml file.

    Args:
        result: SnapshotBuildResult from build_snapshot.
        output_path: Optional explicit path; default is
                     `config/scan_profiles/{project}.gen.yaml`.

    Returns:
        Absolute path to the written YAML file.
    """
    if output_path is None:
        # Default: config/scan_profiles/{project}.gen.yaml
        # __file__ = .../CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/_65_dryrun/snapshot_builder.py
        # parents[0]=_65_dryrun, [1]=semantic_harness, [2]=scripts, [3]=CMP repo root
        repo_root = Path(__file__).resolve().parents[3]  # .../CN_Digital_AITesting_MCPPlaywrightCMP
        output_path = str(repo_root / "config" / "scan_profiles" / f"{result.project}.gen.yaml")

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Build full YAML content: semantic_snapshot + _probe_meta
    yaml_lines: List[str] = [
        f"# Auto-generated by harness snapshot_builder (Phase 4G).",
        f"# Framework: {result.framework.label}",
        f"# Elements scanned: {result.elements_used}",
        f"# Manual overrides: edit {result.project}.yaml (manual wins on deep-merge).",
        "",
        "semantic_snapshot:",
    ]

    # Append semantic_snapshot block (indent=1)
    snapshot_yaml = _to_yaml_value(result.snapshot, indent=1)
    yaml_lines.append(snapshot_yaml)

    # Append _probe_meta block
    yaml_lines.extend([
        "",
        "_probe_meta:",
        f'  auto_generated: true',
        f'  source: scripts/semantic_harness/_65_dryrun/snapshot_builder.py',
        f'  do_not_edit: true',
        f'  merge_strategy: .gen.yaml (auto) deep-merged with .yaml (manual); manual wins',
        f'  framework: {result.framework.label}',
        f'  matched_pattern: {_to_yaml_scalar(result.framework.matched_pattern)}',
        f'  elements_scanned: {result.elements_used}',
    ])

    content = "\n".join(yaml_lines) + "\n"
    out_path.write_text(content, encoding="utf-8")
    logger.info("Wrote snapshot YAML to %s", out_path)

    # spec: harness-business-content-persist-to-db Task 9
    # Mirror the snapshot into ProjectEntity.SemanticSnapshotJson so the
    # MCP executor can read it from DB (cross-machine visibility). The
    # local .gen.yaml remains as the diff input + fallback when DB is
    # unreachable. Non-blocking — DB write failure does NOT prevent the
    # yaml from being written (the current run is unaffected). The next
    # harness run will retry the DB write.
    try:
        from semantic_harness._00_common.db_persistence import (
            upsert_project_semantic_snapshot_to_db,
        )
        upsert_project_semantic_snapshot_to_db(
            snapshot_dict=result.snapshot,
            framework_label=result.framework.label,
            project_slug=result.project,
        )
    except Exception as db_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Task9] DB mirror of semantic snapshot FAILED (non-blocking) — "
            "project=%s, framework=%s, error=%s. Local yaml is still written "
            "at %s; pipeline NOT blocked.",
            result.project, result.framework.label, db_exc, out_path,
        )
    return str(out_path)


# ── Top-level Entry ─────────────────────────────────────────────────────────

def build_and_write_snapshot(
    element_registry: List[Dict[str, Any]],
    project: str,
    output_path: Optional[str] = None,
) -> SnapshotBuildResult:
    """Build snapshot from element_registry and write to YAML file.

    Args:
        element_registry: List of element dicts (from Phase 2A).
        project: Project name (e.g., "testing_coworker").
        output_path: Optional explicit YAML output path.

    Returns:
        SnapshotBuildResult with framework + snapshot dict + output_path set.
    """
    result = build_snapshot(element_registry, project)
    written_path = write_snapshot_yaml(result, output_path=output_path)
    result.output_path = written_path
    return result
