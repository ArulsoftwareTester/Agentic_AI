"""Frontend source code probe — regex-based AST extraction.

Parses:
  - routes.config.tsx → route_inventory (path, page_name, component_import)
  - Layout.tsx → menu_items (navMenuItems array)
  - Page components → label_registry (Form.Item label, Button text, Table column title)
  - Page components → component_tree (parent-child relationships)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from semantic_harness._00_config.page_classification import is_documentation_page
from semantic_harness._10_source_probe.static_probe import (
    ComponentNode,
    DataFlow,
    LabelEntry,
    ProbeResults,
    RouteEntry,
    RouteHandler,
)

logger = logging.getLogger(__name__) if False else __import__("logging").getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _read(path: Path) -> str:
    if not path.is_file():
        # Path('.') (empty config value) exists() is True but is a dir —
        # read_text would raise. Treat as unreadable.
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


# ── A.1: Parse routes.config.tsx ─────────────────────────────────────────────

# Match: const X = lazy(() => import('...'))
_LAZY_IMPORT_RE = re.compile(
    r"const\s+(\w+)\s*=\s*lazy\s*\(\s*\(\)\s*=>\s*import\s*\(\s*[/\*'\"][^'\"]*['\"]\s*([^)]+)\)",
)
# Simpler: const X = lazy(() => import('path'))
# Also handles webpack magic comments: import(/* webpackPrefetch: true */ 'path')
_LAZY_IMPORT_SIMPLE_RE = re.compile(
    r"const\s+(\w+)\s*=\s*lazy\s*\(\s*\(\)\s*=>\s*import\s*\(\s*(?:/\*[^*]*\*/\s*)?['\"]([^'\"]+)['\"]\s*\)",
)
# Match: { path: 'xxx', element: <X /> } or { index: true, element: <X /> }
_ROUTE_RE = re.compile(
    r"\{\s*(?:(index)\s*:\s*true|path\s*:\s*['\"]([^'\"]*)['\"])\s*,\s*element\s*:\s*<(\w+)\s*/>",
)

# B1: Task-driven page modeling — classify routes by user task type.
# A route whose path matches one of these patterns is a SPA operation entry
# for that task type (e.g. /run-pass is the entry page for the run-pass flow).
# Empty task_type = not a task entry route (legacy entity-only modeling).
_TASK_TYPE_PATTERNS = {
    "run-pass": re.compile(r"^/run-pass"),
    "intent": re.compile(r"^/intent"),
    "preprocess": re.compile(r"^/preprocess"),
}


def parse_routes_config(routes_config_path: Path) -> Tuple[List[RouteEntry], Dict[str, str]]:
    """Parse routes.config.tsx → list of RouteEntry + component_import map.

    Returns:
        (routes, component_imports) where component_imports maps
        component_name → import_path (e.g. "Home" → "../pages/Home/Home")
    """
    content = _read(routes_config_path)
    if not content:
        return [], {}

    # 1. Extract lazy imports: component_name → import_path
    component_imports: Dict[str, str] = {}
    for m in _LAZY_IMPORT_SIMPLE_RE.finditer(content):
        comp_name = m.group(1)
        import_path = m.group(2)
        component_imports[comp_name] = import_path

    # 2. Extract routes: path + component_name
    routes: List[RouteEntry] = []
    for m in _ROUTE_RE.finditer(content):
        is_index = m.group(1) == "index"
        path = m.group(2) or ""
        comp_name = m.group(3)
        import_path = component_imports.get(comp_name, "")
        route_path = "/" if is_index else f"/{path}"
        # B1: classify route by user task type (run-pass / intent / preprocess).
        task_type = next(
            (t for t, pat in _TASK_TYPE_PATTERNS.items() if pat.match(route_path)),
            "",
        )
        routes.append(RouteEntry(
            path=route_path,
            page_name=comp_name,
            component_import=import_path,
            task_type=task_type,
        ))

    return routes, component_imports


# ── A.2: Parse Layout.tsx → menu_items ──────────────────────────────────────

# Match: { key: 'xxx', label: 'yyy' } (single level)
_MENU_ITEM_RE = re.compile(
    r"\{\s*key\s*:\s*['\"]([^'\"]+)['\"]\s*,\s*label\s*:\s*['\"]([^'\"]+)['\"]\s*\}",
)


def parse_layout_menu(layout_path: Path) -> List[Dict]:
    """Parse Layout.tsx → list of menu items.

    Returns:
        List of {key, label, parent_key} dicts. parent_key is "" for top-level,
        or the parent dropdown key for nested items.
    """
    content = _read(layout_path)
    if not content:
        return []

    # Find the navMenuItems array (may contain nested children)
    # Strategy: find "const navMenuItems = [" then match all {key, label} pairs
    # Track nesting via "children" to assign parent_key
    menu_items: List[Dict] = []
    nav_match = re.search(r"const\s+navMenuItems\s*=\s*\[", content)
    if not nav_match:
        return menu_items

    # Extract the navMenuItems block (find matching closing bracket)
    start = nav_match.end()
    depth = 1
    end = start
    while end < len(content) and depth > 0:
        if content[end] == "[":
            depth += 1
        elif content[end] == "]":
            depth -= 1
        end += 1
    nav_block = content[start:end]

    # Parse menu items with parent tracking
    # Find {key: ..., label: ..., (optional children: [...])}
    # Use a state machine to track current parent
    current_parent = ""
    pos = 0
    # Match either { key: 'x', label: 'y', children: [ (start of children)
    # or { key: 'x', label: 'y' } (leaf item)
    # or } (end of children block)
    _CHILDREN_START_RE = re.compile(
        r"\{\s*key\s*:\s*['\"]([^'\"]+)['\"]\s*,\s*label\s*:\s*['\"]([^'\"]+)['\"]\s*,\s*children\s*:\s*\[",
    )
    _LEAF_RE = re.compile(
        r"\{\s*key\s*:\s*['\"]([^'\"]+)['\"]\s*,\s*label\s*:\s*['\"]([^'\"]+)['\"]\s*\}",
    )

    while pos < len(nav_block):
        # Try children start first
        m = _CHILDREN_START_RE.match(nav_block, pos)
        if m:
            current_parent = m.group(1)
            menu_items.append({"key": m.group(1), "label": m.group(2), "parent_key": ""})
            pos = m.end()
            continue

        # Try leaf
        m = _LEAF_RE.match(nav_block, pos)
        if m:
            menu_items.append({
                "key": m.group(1),
                "label": m.group(2),
                "parent_key": current_parent,
            })
            pos = m.end()
            continue

        # Check for end of children block
        if nav_block[pos] == "]":
            current_parent = ""
        pos += 1

    return menu_items


def mark_routes_in_menu(routes: List[RouteEntry], menu_items: List[Dict]) -> None:
    """Mark routes that appear in menu, and fill menu_path."""
    menu_keys = {mi["key"]: mi for mi in menu_items}
    for route in routes:
        # Route path is like "/home", menu key is "home"
        path_key = route.path.lstrip("/")
        if path_key in menu_keys:
            route.in_menu = True
            mi = menu_keys[path_key]
            if mi["parent_key"]:
                parent_label = menu_keys.get(mi["parent_key"], {}).get("label", "")
                route.menu_path = f"{parent_label} > {mi['label']}" if parent_label else mi["label"]
            else:
                route.menu_path = mi["label"]


# ── A.3: Probe page components → labels + component tree ────────────────────

def _resolve_component_path(import_path: str, base_dir: Path) -> Optional[Path]:
    """Resolve a relative import path to an actual file path.

    Args:
        import_path: e.g. "../pages/Home/Home"
        base_dir: directory of the file containing the import (routes.config dir)

    Returns:
        Path to the component file, or None if not found.
    """
    if not import_path:
        return None
    # Try common extensions
    for ext in (".tsx", ".ts", ".jsx", ".js"):
        candidate = (base_dir / import_path).with_suffix(ext)
        if candidate.exists():
            return candidate.resolve()
        # Also try import_path as directory (index file)
        candidate_dir = base_dir / import_path
        if candidate_dir.is_dir():
            index_file = candidate_dir / f"index{ext}"
            if index_file.exists():
                return index_file.resolve()
    return None


# Match: <Form.Item label="xxx"> or <Form.Item label='xxx'>
_FORM_LABEL_RE = re.compile(
    r'<Form\.Item[^>]*\slabel\s*=\s*["\']([^"\']+)["\']',
)
# Match: <Button>xxx</Button> (capture inner text, skip if contains { or <)
# Bug fix (spec §8.6.22): Original regex `[^>]*` failed on multi-line Button
# tags with embedded JSX like `icon={<ArrowLeftOutlined />}` — the `>` inside
# the icon attribute prematurely closed the opening tag. Also failed on mixed
# content like `<PlusOutlined /> Add Intent` — the `[^<{]` excluded `<`.
#
# Fix: 1. Use `(?:[^>{}]|{[^}]*})*` for attributes — allows `>` inside `{...}`
#      2. Capture full inner content `(.*?)`, then post-process to strip JSX
#         tags and extract visible text.
# Also match <CommonButton> — a custom wrapper used in some projects (e.g.,
# Terminology's Save button). Without this, buttons rendered via <CommonButton>
# are invisible to the label_registry, causing case_semantic_auditor to reject
# cases that click them. The closing tag is </CommonButton>.
_BUTTON_TEXT_RE = re.compile(
    r"<(?:Button|CommonButton)(?:[^>{}]|{[^}]*})*>(.*?)</(?:Button|CommonButton)>",
    re.DOTALL,
)
# Tags to strip from button inner content (icons, etc.)
_INLINE_JSX_TAG_RE = re.compile(r"<[^>]+/>")
_LEADING_JSX_TAG_RE = re.compile(r"^\s*<[^>]+>\s*")
# Match AntD Modal okText="Save" / cancelText="Cancel". These render as
# default confirm/close buttons inside <Modal>, but are NOT <Button> tags —
# without this, fe_probe missed them and case_semantic_auditor rejected
# cases that click the modal's OK button. Captures okText and cancelText as
# button labels.
_MODAL_OKTEXT_RE = re.compile(
    r'\bokText\s*=\s*["\']([^"\']+)["\']',
)
_MODAL_CANCELTEXT_RE = re.compile(
    r'\bcancelText\s*=\s*["\']([^"\']+)["\']',
)
# Match: title: 'xxx' or title: "xxx" (table column headers)
# Require dataIndex or key within next 200 chars (within same object, no nested {})
# to avoid false positives on documentation cards / list items using
# { title: 'X', desc: '...' } pattern.
# Ant Design table columns always have dataIndex (data columns) or key (action columns).
_TABLE_TITLE_RE = re.compile(
    r"title\s*:\s*['\"]([^'\"]+)['\"](?=[^{}]{0,200}?(?:dataIndex|key\s*:))",
    re.DOTALL,
)
# Match: <TabPane tab="xxx"> or <Tabs.TabPane tab="xxx">
_TAB_RE = re.compile(
    r'<TabPane[^>]*\stab\s*=\s*["\']([^"\']+)["\']',
)
# Match: modern AntD Tabs items API — label: 'string' or label: "string"
# within a <Tabs items={[...]} /> block.
_TABS_ITEMS_LABEL_RE = re.compile(
    r"label\s*:\s*['\"]([^'\"]+)['\"]",
)
# Match: modern AntD Tabs items API — label: (<span>...text...</span>)
# Extracts visible text from the first text node inside the JSX expression.
_TABS_ITEMS_JSX_LABEL_RE = re.compile(
    r"label\s*:\s*\(\s*<[^>]*>\s*([^<]+)",
)
# Match: component name from file content (export default function X or const X =)
_COMPONENT_NAME_RE = re.compile(
    r"(?:export\s+default\s+function\s+(\w+)|const\s+(\w+)\s*=\s*(?:\(|React\.FC))",
)


# Filter out documentation/FAQ tab labels. NewProjectOnline.tsx has a Tabs
# component used for documentation/FAQ that contains 18 entries like
# "How does this interact with the FastPath closed-loop delete?" These are
# not functional UI tabs — they're documentation content. Test cases
# generated from these labels always fail because the verify step checks
# visibility of tab content that is not active by default.
# Heuristics:
#   1. Contains "?" → FAQ question
#   2. Starts with digit + "." → documentation step ("1. UI Page...")
#   3. Contains " — " (em-dash) → documentation edit step
#   4. Starts with "." → CSS class false positive
#   5. Length > 70 → documentation sentence (functional tab labels are short)
_DOC_TAB_QUESTION_RE = re.compile(r"\?")
_DOC_TAB_STEP_RE = re.compile(r"^\d+\.\s")
_DOC_TAB_DASH_RE = re.compile(r"\s—\s")
_CSS_CLASS_RE = re.compile(r"^\.[a-zA-Z_-]")
# Filter out code-file-name labels that fe_probe mistakenly extracts from
# documentation Tabs (e.g., CoachOnce.tsx has documentation tabs like
# "Python implementation (capability_learned_writer.py)" — these are
# code-showing tabs, not interactive UI controls). Without this filter,
# element_registry gets dirty entries that become verify_cell cases with
# nonsensical column names like "Python implementation (X.py)".
_PYTHON_FILE_LABEL_RE = re.compile(r"\b[\w_]+\.py\b", re.IGNORECASE)
_CODE_IMPL_LABEL_RE = re.compile(r"\bimplementation\b", re.IGNORECASE)


def _is_documentation_tab(label: str) -> bool:
    """Return True if the tab label looks like documentation/FAQ content, not a functional UI tab."""
    if not label:
        return True
    label = label.strip()
    # CSS class false positive (e.g., ".el-form-item__label")
    if _CSS_CLASS_RE.match(label):
        return True
    # FAQ question
    if _DOC_TAB_QUESTION_RE.search(label):
        return True
    # Documentation step ("1. UI Page...", "2. MCP REST Endpoint...")
    if _DOC_TAB_STEP_RE.match(label):
        return True
    # Documentation edit step ("Edit 1 — Template...", "Edit 2 — Executor...")
    if _DOC_TAB_DASH_RE.search(label):
        return True
    # code-file-name labels from documentation Tabs (e.g.,
    # "Python implementation (X.py)")
    if _PYTHON_FILE_LABEL_RE.search(label) or _CODE_IMPL_LABEL_RE.search(label):
        return True
    # Very long labels are documentation sentences, not functional tab names
    if len(label) > 70:
        return True
    return False


# Filter out code-identifier labels that fe_probe mistakenly extracts from
# debug tables / status filter tabs. Without this, generated cases included
# nonsensical entries like:
#   - "NewProjectOnline - 'form_executor' column behavior" (debug-table field)
#   - "CapabilityInsights - 'TargetType' column behavior" (PascalCase code field)
#   - "NewProjectOnline - '学习什么' column behavior" (Chinese debug-table column)
#   - "CapabilityInsights - 'flow' tab behavior" (project-name filter tab)
# These are NOT business UI labels — they're internal field names or filter values.
#
# Heuristics (CONSERVATIVE — only rejects clear code identifiers):
#   1. Pure CJK label (no ASCII letters) → violates English-only UI rule
#   2. snake_case (all-lowercase + underscores: form_executor, page_executor)
#   3. PascalCase multi-word (TargetType, LastUsedAt, IntentHint) — no spaces,
#      multiple uppercase letters. Single-word like "Save" / "Edit" passes.
#   4. Known project names used as filter tabs (flow, oneforma, ups, intune, wcx)
#   5. Known executor context names used as filter tabs (form, table, page, modal)
#   6. Status value tabs containing " = " (e.g., "1 = NoBuilder")

# CJK Unicode ranges (Chinese/Japanese/Korean)
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]")
# snake_case: all-lowercase with at least one underscore (form_executor)
_SNAKE_CASE_LABEL_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")
# PascalCase multi-word: no spaces, multiple uppercase-initiated words
# (TargetType, LastUsedAt, IntentHint, StepNo). Single-word (Save, Edit) is OK.
_PASCAL_MULTI_WORD_RE = re.compile(r"^[A-Z][a-z]+([A-Z][a-z0-9]*)+$")
# Status value tab: " = " with spaces around equals
_STATUS_VALUE_TAB_RE = re.compile(r"\s=\s")

# Known project names used as filter tabs (CapabilityInsights page)
_PROJECT_NAME_FILTER_TABS = frozenset({
    "flow", "oneforma", "ups", "intune", "wcx",
    "centrifuge_pricing", "testing_coworker",
})
# Known executor context names used as filter tabs (CapabilityInsights page)
_CONTEXT_NAME_FILTER_TABS = frozenset({
    "form", "table", "page", "modal",
})
# Known brand / product names that look like PascalCase multi-word but are
# legitimate UI labels (verified in DOM via runtime census). Without this
# whitelist, _is_business_label would reject them as code identifiers.
# Evidence: test_points.json contains "OneForma" 16 times as a real button
# label on Prd / TestSuite / TestCaseLibrary pages (PascalCase = One+Forma
# matches _PASCAL_MULTI_WORD_RE). See supervision_gate Check 19.
_BRAND_NAME_WHITELIST = frozenset({
    "OneForma",
})


def _is_business_label(label: str) -> bool:
    """Return True if label looks like a business UI label (not a code identifier).

    Conservative filter — only rejects clear code identifiers / non-English labels.
    Business labels like "Test Case ID", "Save", "Edit", "Is Default Account" pass.

    Args:
        label: The extracted label text (table column title, tab text, etc.)

    Returns:
        True if the label is a business UI label worth testing.
        False if the label is a code identifier / non-English / filter value.
    """
    if not label:
        return False
    label = label.strip()
    if not label:
        return False
    # 1. Reject pure CJK labels (English-only UI rule)
    if _CJK_RE.search(label) and not re.search(r"[a-zA-Z]", label):
        return False
    # 2. Reject snake_case code identifiers (form_executor, page_executor)
    if _SNAKE_CASE_LABEL_RE.match(label):
        return False
    # 3. Reject PascalCase multi-word code fields (TargetType, LastUsedAt)
    # Single-word PascalCase like "Save" / "Edit" passes (only one uppercase)
    # Exception: known brand names (OneForma) — see _BRAND_NAME_WHITELIST.
    if _PASCAL_MULTI_WORD_RE.match(label) and label not in _BRAND_NAME_WHITELIST:
        return False
    # 4. Reject known project names used as filter tabs (flow, oneforma, ...)
    # Exception: brand names in _BRAND_NAME_WHITELIST (e.g. "OneForma"
    # PascalCase real button on Prd page) — only the lowercase form
    # ("oneforma") is a CapabilityInsights filter tab, not the PascalCase
    # form. Without this exception, real "OneForma" buttons on Prd /
    # TestSuite / TestCaseLibrary pages are falsely rejected.
    if label.lower() in _PROJECT_NAME_FILTER_TABS and label not in _BRAND_NAME_WHITELIST:
        return False
    # 5. Reject known executor context names used as filter tabs (form, table, ...)
    if label.lower() in _CONTEXT_NAME_FILTER_TABS:
        return False
    # 6. Reject status value tabs ("1 = NoBuilder")
    if _STATUS_VALUE_TAB_RE.search(label):
        return False
    return True


def _is_select_option(content: str, match_start: int, match_end: int) -> bool:
    """Check if a `label:` match is inside a Select option object (has `value:`).

    P-Fix-SelectNotTab (2026-08-04): When a page has BOTH <Tabs> and <Select>,
    the `_TABS_ITEMS_LABEL_RE` regex matches `label: 'xxx'` from Select options
    too. This function distinguishes Select options from Tab items by checking
    if the enclosing object literal contains `value:`.

    AntD patterns:
      - Select options:  { label: 'xxx', value: 'yyy' }
      - Tabs items:      { key: 'xxx', label: 'yyy', children: ... }

    The `value:` field is unique to Select options and never appears in Tab items.

    Args:
        content: Full file content string.
        match_start: Start index of the regex match in content.
        match_end: End index of the regex match in content.

    Returns:
        True if the match is inside a Select option (has `value:` nearby),
        False if it's a genuine Tab item or indeterminate.
    """
    # Find the enclosing object literal { ... } by searching outward from the match.
    # Look for the nearest `{` before the match and nearest `}` after.
    # Limit search to 500 chars to avoid matching unrelated objects.
    search_back = max(0, match_start - 500)
    search_fwd = min(len(content), match_end + 500)
    window = content[search_back:search_fwd]

    # Find the last `{` before the match position (relative to window)
    rel_start = match_start - search_back
    obj_start_rel = window.rfind('{', 0, rel_start)
    if obj_start_rel == -1:
        return False

    # Find the first `}` after the match position (relative to window)
    rel_end = match_end - search_back
    obj_end_rel = window.find('}', rel_end)
    if obj_end_rel == -1:
        return False

    obj_content = window[obj_start_rel:obj_end_rel + 1]
    # Check for `value:` field — unique to Select options, never in Tab items
    return bool(re.search(r'\bvalue\s*:', obj_content))


def _extract_tabs_items_blocks(content: str) -> List[tuple]:
    """Extract content within `<Tabs ... items={[ ... ]}>` blocks.

    P-Fix-SelectNotTab v2 (2026-08-04): Replaces the whole-file `label:` search
    with a scoped search that only looks inside genuine `<Tabs items={[...]}>`
    blocks. This correctly excludes `<Collapse items={[...]}>`,
    `<Select options={[...]}>`, `<Menu items={[...]}>`, and any other AntD
    component that uses the `items` or `options` API with `label:` fields.

    Uses balanced bracket matching with string-literal awareness to handle
    nested arrays and brackets inside JSX expressions.

    Args:
        content: Full file content string.

    Returns:
        List of (block_content, block_offset) tuples, where:
          - block_content: the text inside `items={[ ... ]}` (excluding
            the opening `items={[` and closing `]}`)
          - block_offset: the character offset of block_content's start
            within the original content (for line-number calculation)
    """
    blocks = []
    # Match <Tabs ... items={[  (allow attributes between <Tabs and items=)
    for m in re.finditer(r'<Tabs[^>]*?\sitems\s*=\s*\{\s*\[', content):
        start = m.end()  # position right after `items={[`
        depth = 1
        i = start
        in_string = False
        string_char = None
        while i < len(content) and depth > 0:
            ch = content[i]
            if in_string:
                if ch == '\\':
                    i += 2  # skip escaped char
                    continue
                if ch == string_char:
                    in_string = False
            else:
                if ch in ('"', "'", '`'):
                    in_string = True
                    string_char = ch
                elif ch == '[':
                    depth += 1
                elif ch == ']':
                    depth -= 1
            i += 1
        if depth == 0:
            # i is now right after the closing ]
            blocks.append((content[start:i - 1], start))
    return blocks


# ── A.3a: Element-level extraction helpers (Phase 1A, 2026-07-29) ───────────
# Block-based Form.Item extraction: captures full <Form.Item ...>...</Form.Item>
# block to extract label, name, rules, child input type, and line range.

# Opening Form.Item tag (may span multiple lines with attributes)
_FORM_ITEM_OPEN_RE = re.compile(r"<Form\.Item\b", re.DOTALL)

# Attribute extractors (run on the opening tag content)
_LABEL_ATTR_RE = re.compile(r'\blabel\s*=\s*["\']([^"\']+)["\']')
_NAME_ATTR_RE = re.compile(r'\bname\s*=\s*["\']([^"\']+)["\']')
_RULES_ATTR_RE = re.compile(r'\brules\s*=\s*\{(\[.*?\])\}', re.DOTALL)

# Task 9.1 (2026-08-27): JSX expression label `label={<span>text</span>}` used by
# AccountFormModal.tsx:136-196 for the Account Name / Password / Role /
# Description fields. DOTALL lets the match span newlines (multi-line variant).
# <span> may carry attributes (<span style=...>); [^>]* tolerates them. The
# captured text BETWEEN <span> and </span> is stripped of whitespace/newlines
# by the caller (_parse_form_item_attrs). Non-greedy [^<]+? stops at the first
# nested '<' (best-effort — plain-text labels only, matching the real source).
_LABEL_JSX_RE = re.compile(
    r'\blabel\s*=\s*\{\s*<span[^>]*>\s*([^<]+?)\s*</span>\s*\}',
    re.DOTALL,
)

# Task 4.1 (2026-08-27): Form.Item `help="..."` prop — inline hint/error message
# rendered below the field. Captured into LabelEntry.error_messages so the
# boundary case generator can use it as the verify-step assertion text. Two
# variants handle double- and single-quoted string literals (JSX expression
# help={<Tooltip/>} is intentionally not matched — best-effort, string-only).
_HELP_ATTR_RE = re.compile(r'\bhelp\s*=\s*"([^"]+)"')
_HELP_ATTR_SINGLE_RE = re.compile(r"\bhelp\s*=\s*'([^']+)'")

# Task 4.1: message.error('...') / message.warning('...') imperative toast
# calls. Best-effort — associated with a field by proximity (see
# _extract_message_calls). message.success/info are excluded: they signal a
# positive outcome, not a validation error.
_MESSAGE_CALL_RE = re.compile(
    r'\bmessage\.(?:error|warning)\s*\(\s*["\']([^"\']+)["\']'
)

# Child input element types (first capitalized element inside Form.Item)
# RangePicker must come before DatePicker to avoid partial match on
# "DatePicker.RangePicker" patterns; RangePicker is also a standalone
# export from antd (import { RangePicker } from 'antd').
_CHILD_INPUT_RE = re.compile(
    r"<(Input\.TextArea|Input\.Password|Input\.Number|Input|InputNumber|RangePicker|Select|DatePicker|TimePicker|Switch|Radio\.Group|Checkbox\.Group|Checkbox|Radio|Upload|AutoComplete)\b",
)

# Map child input element → field_type
_FIELD_TYPE_MAP: Dict[str, str] = {
    "Input": "text",
    "Input.Password": "password",
    "Input.TextArea": "textarea",
    "Input.Number": "number",
    "InputNumber": "number",
    "RangePicker": "date_range",
    "Select": "select",
    "DatePicker": "date",
    "TimePicker": "time",
    "Switch": "switch",
    "Radio.Group": "radio",
    "Checkbox.Group": "checkbox",
    "Checkbox": "checkbox",
    "Radio": "radio",
    "Upload": "file",
    "AutoComplete": "autocomplete",
}

# Container anchor detection: nearest Modal/Drawer/Form opening before Form.Item
_MODAL_TITLE_RE = re.compile(r'<(?:Custom)?Modal[^>]*\stitle\s*=\s*["\']([^"\']+)["\']')
_DRAWER_TITLE_RE = re.compile(r'<(?:Custom)?Drawer[^>]*\stitle\s*=\s*["\']([^"\']+)["\']')
_FORM_NAME_RE = re.compile(r'<Form[^>]*\sname\s*=\s*["\']([^"\']+)["\']')

# Modal/Drawer trigger detection: button onClick calls setShowModal/setVisible/setFormDrawerVisible etc.
_MODAL_TRIGGER_RE = re.compile(
    r'set(?:ShowModal|Visible|IsModalVisible|FormDrawerVisible|FormModalVisible|DrawerVisible)\s*\(\s*true'
)

# Table column with dataIndex/sorter/filter (enhanced _TABLE_TITLE_RE)
# Captures title + optional dataIndex + optional sorter/filter flags
#
# Require at least one table-column marker (dataIndex / key: / render: /
# sorter: / filter:) inside the object. Previously dataIndex was optional,
# so react-joyride Tour steps ({ title: 'Welcome', description: '...',
# target: ... }) were misclassified as table columns — generating
# sort_asc 'Welcome' / verify_cell 'Welcome' cases that always fail
# (Welcome is a tour step title, not a table column). Real Ant Design
# table columns always have dataIndex (data columns) or key + render
# (action columns) or sorter/filter flags.
_TABLE_COLUMN_RE = re.compile(
    r"\{\s*title\s*:\s*['\"]([^'\"]+)['\"]"
    r"(?:[^{}]*?dataIndex\s*:\s*['\"]([^'\"]+)['\"])?"  # optional dataIndex
    r"([^{}]*)\}",  # rest of column object (for sorter/filter detection)
    re.DOTALL,
)
# Markers that distinguish real table columns from Tour steps / card titles
# / documentation entries. At least one must be present in the
# rest-of-object capture for the match to be a real column.
_TABLE_COLUMN_MARKER_RE = re.compile(
    r"(?:\bdataIndex\b|\bkey\s*:|\brender\s*:|\bsorter\s*:|\bfilter(?:Dropdown|edValue)?\s*:|\balign\s*:|\bwidth\s*:|\bellipsis\s*:)",
    re.IGNORECASE,
)
_SORTER_FLAG_RE = re.compile(r'\bsorter\s*:\s*true', re.IGNORECASE)
_FILTER_FLAG_RE = re.compile(r'\bfilter(?:Dropdown|edValue)?\s*:', re.IGNORECASE)

# Task 2.2 (2026-08-02): Table-component-level attribute detection.
# pagination and rowSelection are <Table> JSX props (not column-def fields).
# They apply to ALL columns in the Table. Detected at file level (heuristic:
# if any <Table> in the file has the prop, all columns get the validator).
# pagination={false} explicitly disables pagination — excluded from paginated.
_PAGINATION_TRUE_RE = re.compile(
    r'pagination\s*=\s*\{(?![fF]alse\b)', re.IGNORECASE,
)
_PAGINATION_FALSE_RE = re.compile(
    r'pagination\s*=\s*\{\s*false\s*\}', re.IGNORECASE,
)
_ROW_SELECTION_RE = re.compile(r'rowSelection\s*=\s*\{', re.IGNORECASE)
# Task 2.3: display-only Table — pagination={false} + size="small"
_SMALL_SIZE_RE = re.compile(r'size\s*=\s*["\']small["\']', re.IGNORECASE)

# SubTask 6.1 (2026-08-02): Detect tables with NO interactivity markers.
# A table is display_only if it has no sorter, no filterDropdown/filteredValue,
# no rowSelection, and no pagination (or pagination={false}). This catches
# presentational tables like the NewProjectOnline RACI matrix that don't fit
# the existing pagination={false} + size="small" pattern.
# Note: _SORTER_KEYWORD_RE matches any `sorter:` (not just `sorter: true`) to
# also catch functional sorters like `sorter: (a, b) => a - b`.
_SORTER_KEYWORD_RE = re.compile(r'\bsorter\s*:', re.IGNORECASE)
_FILTER_KEYWORD_RE = re.compile(r'\bfilter(?:Dropdown|edValue)\b', re.IGNORECASE)


def _has_no_interactability(table_block_text: str) -> bool:
    """Return True if the table block has no interactivity markers.

    A table is considered non-interactive (display_only) if it has NONE of:
    - sorter: (column-level sort, any form — true or function)
    - filterDropdown / filteredValue (column-level filter)
    - rowSelection (table-level row selection)
    - pagination (table-level pagination, EXCLUDING pagination={false})

    This catches presentational tables that don't fit the existing
    pagination={false} + size="small" pattern (e.g., NewProjectOnline RACI
    matrix table).

    Args:
        table_block_text: The full <Table>...</Table> or <Table .../> block text.

    Returns:
        True if the table has no interactivity markers (display_only candidate).
    """
    if not table_block_text:
        return False
    # sorter: (any sorter keyword, not just sorter: true — also catches
    # functional sorters like sorter: (a, b) => a - b)
    if _SORTER_KEYWORD_RE.search(table_block_text):
        return False
    # filterDropdown / filteredValue
    if _FILTER_KEYWORD_RE.search(table_block_text):
        return False
    # rowSelection
    if _ROW_SELECTION_RE.search(table_block_text):
        return False
    # pagination (enabled — _PAGINATION_TRUE_RE excludes pagination={false})
    if _PAGINATION_TRUE_RE.search(table_block_text):
        return False
    return True


# Detect sample/demo table column arrays declared as CONSTANT_CASE variables
# (e.g., `const ORDERS_TABLE_COLUMNS = [`). These are teaching-preview data
# in documentation pages (Tips.tsx line 281: "Sample table data for scenario
# 4 (HTML preview)"), NOT real business tables. Business code uses camelCase
# (`const columns = [...]`), never ALL_CAPS with TABLE_COLUMNS / TABLE_DATA
# suffixes. Without this filter, fe_probe misreads the Tips teaching preview
# as a real Tips table and the case generator emits sort_asc / verify_cell /
# filter_by cases for a table that does not exist on the page.
#
# Match: const ORDERS_TABLE_COLUMNS = [  / const SAMPLE_TABLE_DATA = [
#         const MOCK_COLUMNS = [          / const PREVIEW_TABLE_DATA = [
_SAMPLE_TABLE_DATA_RE = re.compile(
    r"const\s+[A-Z][A-Z0-9_]*"
    r"(?:TABLE[_]?COLUMNS|TABLE[_]?DATA|COLUMNS|DATA|SAMPLE|EXAMPLE|PREVIEW|DEMO|MOCK)"
    r"[A-Z0-9_]*\s*=",
)

# Search input detection: <Input.Search or <Input prefix={<SearchOutlined
_SEARCH_INPUT_RE = re.compile(
    r"<Input\.Search\b|<Input\b[^>]*prefix\s*=\s*\{<SearchOutlined",
    re.IGNORECASE,
)


# ── SubTask 1.1: Per-table block detection ─────────────────────────────────
# Find each <Table> JSX component block and extract its columns prop text.
# Previously, _TABLE_COLUMN_RE scanned the entire file globally, mixing columns
# from different <Table> components (e.g., Site page's Test Case table and
# Account table). This per-table approach isolates columns by their parent Table.

# Match <Table (word boundary to avoid <TableColumn / <TableRow)
_TABLE_OPEN_RE = re.compile(r"<Table\b")


def _normalize_table_id_label(label: str) -> str:
    """Normalize a column label for use in a table_id fallback.

    Transform: "Test Case ID" → "TestCaseID"
    Steps: remove spaces → capitalize first char → strip non-alphanumeric.
    """
    if not label:
        return ""
    # Remove all whitespace
    s = re.sub(r"\s+", "", label)
    # Capitalize first character
    if s:
        s = s[0].upper() + s[1:]
    # Remove non-alphanumeric characters (keep underscore)
    s = re.sub(r"[^a-zA-Z0-9_]", "", s)
    return s


def _extract_bracket_content(content: str, open_pos: int, open_ch: str, close_ch: str) -> str:
    """Extract content between matching brackets starting at open_pos.

    Args:
        content: full text
        open_pos: position of the opening bracket (open_ch)
        open_ch: '[' or '{'
        close_ch: ']' or '}'

    Returns:
        Content including the opening and closing brackets, or "" if unbalanced.
    """
    depth = 1
    pos = open_pos + 1
    while pos < len(content) and depth > 0:
        ch = content[pos]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
        pos += 1
    if depth != 0:
        return ""
    return content[open_pos:pos]


def _resolve_column_variable(content: str, var_name: str) -> Tuple[str, int]:
    """Resolve a column variable reference to its array content.

    Finds `const/let/var varName = [...]` and returns the array text
    (including brackets) plus its start position in content.

    Args:
        content: full file content
        var_name: variable name (e.g., "columns")

    Returns:
        (array_text, start_pos) where array_text includes [ ] and start_pos
        is the position of [ in content. Returns ("", -1) if not found.
    """
    pattern = re.compile(
        r"(?:const|let|var)\s+" + re.escape(var_name) + r"\s*=\s*\["
    )
    m = pattern.search(content)
    if not m:
        return "", -1
    bracket_pos = m.end() - 1  # position of '['
    array_text = _extract_bracket_content(content, bracket_pos, "[", "]")
    if not array_text:
        return "", -1
    return array_text, bracket_pos


def _extract_columns_prop(
    content: str, table_start: int, open_tag_end: int
) -> Tuple[str, int, str]:
    """Extract the columns={...} prop from a <Table> opening tag.

    Handles three cases:
    1. Inline array:   columns={[{ title: 'X', ... }]}  → resolve inline
    2. Variable ref:   columns={columns}                 → resolve const columns = [...]
    3. No columns prop or complex expression             → ("", -1, "")

    Args:
        content: full file content
        table_start: position of '<' in '<Table'
        open_tag_end: position of '>' closing the opening tag

    Returns:
        (columns_prop_text, columns_prop_start, columns_var_name)
        - columns_prop_text: array text [...] to scan for column objects
        - columns_prop_start: position of '[' in content (for line number calc)
        - columns_var_name: variable name if columns={varName}, else ""
    """
    open_tag = content[table_start : open_tag_end + 1]
    col_m = re.search(r"\bcolumns\s*=\s*\{", open_tag)
    if not col_m:
        return "", -1, ""

    # Position of '{' in content (the start of the columns expression).
    # col_m.end() is the position right after '{', so subtract 1 to get '{'.
    brace_open_pos = table_start + col_m.end() - 1
    # Find matching } using brace matching
    brace_content = _extract_bracket_content(content, brace_open_pos, "{", "}")
    if not brace_content:
        return "", -1, ""

    # brace_content includes outer { }; inner is brace_content[1:-1]
    inner = brace_content[1:-1].strip()

    # Case 1: Inline array starting with '['
    if inner.startswith("["):
        # Find the '[' position in content (within the brace content)
        bracket_pos = content.find("[", brace_open_pos, brace_open_pos + len(brace_content))
        if bracket_pos == -1:
            return "", -1, ""
        array_text = _extract_bracket_content(content, bracket_pos, "[", "]")
        if array_text:
            return array_text, bracket_pos, ""
        return "", -1, ""

    # Case 2: Simple variable reference (identifier only)
    var_m = re.match(r"^([a-zA-Z_$][a-zA-Z0-9_$]*)\s*$", inner)
    if var_m:
        var_name = var_m.group(1)
        array_text, bracket_pos = _resolve_column_variable(content, var_name)
        if array_text:
            return array_text, bracket_pos, var_name
        # Variable not found or not a simple array → can't resolve
        return "", -1, var_name

    # Case 3: Complex expression (function call, spread, etc.)
    return "", -1, ""


def _find_table_blocks(content: str) -> List[Dict]:
    """Find each <Table> JSX component block in the content.

    For each Table:
    1. Locate the full JSX block (self-closing /> or paired </Table>)
    2. Extract the columns prop (inline array or variable reference)
    3. Resolve variable references to their array content

    Returns:
        List of dicts with keys:
        - table_index: int (0-based positional index)
        - table_block: str (full <Table ...>...</Table> or <Table .../> text)
        - table_open_tag: str (just the opening tag, for prop extraction)
        - columns_prop_text: str (array text [...] to scan for columns)
        - columns_prop_start: int (position of '[' in content, -1 if none)
        - columns_var_name: str (variable name if columns={varName}, else "")
        - full_match_start: int (position of '<' in content)
        - full_match_end: int (position after closing tag or />)
    """
    blocks: List[Dict] = []
    for open_m in _TABLE_OPEN_RE.finditer(content):
        start = open_m.start()
        # Find end of opening tag (handles {...} in attributes)
        open_tag_end = _find_open_tag_end(content, start)
        if open_tag_end == -1:
            continue

        # Determine if self-closing or paired
        if content[open_tag_end - 1] == "/":
            # Self-closing: <Table ... />
            block_end = open_tag_end + 1
        else:
            # Paired: <Table ...>...</Table>
            close_pos = _find_matching_close_tag(
                content, open_tag_end + 1, "<Table", "</Table>"
            )
            if close_pos == -1:
                continue
            block_end = close_pos + len("</Table>")

        table_block = content[start:block_end]
        # Extract just the opening tag (for data-testid/id/aria-label extraction)
        open_tag = content[start : open_tag_end + 1]

        # Extract columns prop
        columns_prop_text, columns_prop_start, columns_var_name = (
            _extract_columns_prop(content, start, open_tag_end)
        )

        blocks.append({
            "table_index": len(blocks),
            "table_block": table_block,
            "table_open_tag": open_tag,
            "columns_prop_text": columns_prop_text,
            "columns_prop_start": columns_prop_start,
            "columns_var_name": columns_var_name,
            "full_match_start": start,
            "full_match_end": block_end,
        })

    return blocks


def _compute_table_id(
    open_tag: str,
    first_column_label: str,
    table_index: int,
    has_columns: bool,
) -> str:
    """Compute a stable table_id using a fallback chain.

    Fallback priority:
    1. data-testid prop value
    2. id prop value
    3. aria-label prop value
    4. table_{normalized first column label}
    5. table_{table_index} (positional, last resort)

    If the table has no columns (has_columns=False) and we fall through to
    option 5, log a WARNING.

    Args:
        open_tag: the <Table ...> opening tag text
        first_column_label: label of the first extracted column ("" if none)
        table_index: 0-based positional index of the table
        has_columns: whether any columns were extracted from this table

    Returns:
        Stable table_id string.
    """
    # 1. data-testid prop
    m = re.search(r'data-testid\s*=\s*["\']([^"\']+)["\']', open_tag)
    if m:
        return m.group(1)
    # 2. id prop (use \b to avoid matching other props like dataSourceId)
    m = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', open_tag)
    if m:
        return m.group(1)
    # 3. aria-label prop
    m = re.search(r'aria-label\s*=\s*["\']([^"\']+)["\']', open_tag)
    if m:
        return m.group(1)
    # 4. First column's normalized label
    if first_column_label:
        normalized = _normalize_table_id_label(first_column_label)
        if normalized:
            return f"table_{normalized}"
    # 5. Positional index (last resort)
    if not has_columns:
        logger.warning(
            "Table has no columns, using positional index for table_id: table_%d",
            table_index,
        )
    return f"table_{table_index}"


def _compute_element_id(page: str, label: str, element_type: str, container: str) -> str:
    """Stable 12-char hash for element identity (page + label + element_type + container)."""
    import hashlib
    raw = f"{page}|{label}|{element_type}|{container}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


def _find_matching_close_tag(
    content: str, start: int, open_tag: str, close_tag: str
) -> int:
    """Find position of matching close tag, accounting for nesting.

    Args:
        content: full file content
        start: position to start searching (after the opening tag's '>')
        open_tag: e.g. "<Form.Item"
        close_tag: e.g. "</Form.Item>"

    Returns:
        Position of the closing tag's '<', or -1 if not found.
    """
    depth = 1
    pos = start
    open_len = len(open_tag)
    close_len = len(close_tag)
    while pos < len(content):
        # Check for nested opening tag
        if content[pos:pos + open_len] == open_tag:
            depth += 1
            pos += open_len
            continue
        # Check for closing tag
        if content[pos:pos + close_len] == close_tag:
            depth -= 1
            if depth == 0:
                return pos
            pos += close_len
            continue
        pos += 1
    return -1


def _extract_form_item_block(
    content: str, start_pos: int
) -> Optional[Tuple[str, int, int]]:
    """Extract a full <Form.Item ...>...</Form.Item> block.

    Args:
        content: full file content
        start_pos: position of '<' in '<Form.Item'

    Returns:
        (block_content, start_line, end_line) or None if no matching close tag
        or self-closing tag (no children to extract input type from).
    """
    # Find end of opening tag (first '>' after start_pos)
    open_tag_end = content.find(">", start_pos)
    if open_tag_end == -1:
        return None
    # Self-closing: <Form.Item ... /> — no children, skip
    if content[open_tag_end - 1] == "/":
        return None

    # Find matching </Form.Item>
    close_pos = _find_matching_close_tag(
        content, open_tag_end + 1, "<Form.Item", "</Form.Item>"
    )
    if close_pos == -1:
        return None

    block_end = close_pos + len("</Form.Item>")
    block = content[start_pos:block_end]
    start_line = content[:start_pos].count("\n") + 1
    end_line = content[:block_end].count("\n") + 1
    return block, start_line, end_line


def _parse_form_item_attrs(block: str) -> Dict[str, str]:
    """Extract label, name, rules_raw, child_input_type, help from a <Form.Item> block.

    Args:
        block: the full <Form.Item ...>...</Form.Item> block

    Returns:
        {label, name, rules_raw, child_input_type, help}
    """
    # Opening tag ends at the '>' that closes the host element. For JSX
    # expression attributes (label={<span>...</span>}) the first '>' sits
    # inside the nested <span>; _find_open_tag_end skips {...} blocks so the
    # attribute block retains name=/rules=/the closing '}'. Reuse the existing
    # (content, start) helper with start=0 (block[0] is '<'). Fall back to the
    # naive find() only if the brace-aware scan finds nothing.
    open_tag_end = _find_open_tag_end(block, 0)
    if open_tag_end == -1:
        open_tag_end = block.find(">")
    open_tag = block[: open_tag_end + 1]

    label = ""
    name = ""
    rules_raw = ""
    help = ""

    label_m = _LABEL_ATTR_RE.search(open_tag)
    if label_m:
        label = label_m.group(1)
    else:
        # Task 9.2: fall back to JSX expression label={<span>...</span>}.
        # AccountFormModal.tsx:136-196 uses this multi-line form; the captured
        # text is stripped of surrounding whitespace/newlines.
        jsx_m = _LABEL_JSX_RE.search(open_tag)
        if jsx_m:
            label = jsx_m.group(1).strip()

    name_m = _NAME_ATTR_RE.search(open_tag)
    if name_m:
        name = name_m.group(1)

    rules_m = _RULES_ATTR_RE.search(open_tag)
    if rules_m:
        rules_raw = rules_m.group(1)

    # Task 4.1: Form.Item `help="..."` prop — inline hint/error message shown
    # below the field. Try double-quoted form first, then single-quoted.
    help_m = _HELP_ATTR_RE.search(open_tag)
    if not help_m:
        help_m = _HELP_ATTR_SINGLE_RE.search(open_tag)
    if help_m:
        help = help_m.group(1)

    # Child input: first capitalized input element after opening tag
    child_m = _CHILD_INPUT_RE.search(block[open_tag_end + 1 :])
    child_input_type = child_m.group(1) if child_m else ""

    return {
        "label": label,
        "name": name,
        "rules_raw": rules_raw,
        "child_input_type": child_input_type,
        "help": help,
    }


def _parse_validators(rules_raw: str) -> List[Dict]:
    """Parse Form.Item rules array into structured validators.

    Input:  "[{ required: true, message: '...' }, { max: 50, message: '...' }]"
    Output: [{rule: "required", message: "..."}, {rule: "max", value: "50", message: "..."}]

    Recognized rule patterns:
      - { required: true }       → {rule: "required"}
      - { max: 50 }              → {rule: "max", value: "50"}
      - { min: 1 }               → {rule: "min", value: "1"}
      - { type: 'url' }          → {rule: "type", value: "url"}
      - { type: 'email' }        → {rule: "type", value: "email"}
      - { pattern: /regex/ }     → {rule: "pattern", value: "regex"}
      - { whitespace: true }     → {rule: "whitespace"}
    """
    if not rules_raw:
        return []
    validators: List[Dict] = []
    # Match each rule object: { name: value, message: '...' }
    # Value may be: true/false, number, 'string', /regex/
    rule_re = re.compile(
        r"\{\s*(\w+)\s*:\s*([^,}]+?)\s*"
        r"(?:,\s*message\s*:\s*['\"]([^'\"]*)['\"])?\s*\}",
        re.DOTALL,
    )
    for m in rule_re.finditer(rules_raw):
        rule_name = m.group(1).strip()
        rule_value = m.group(2).strip().rstrip(",")
        message = m.group(3) or ""
        v: Dict = {"rule": rule_name, "message": message}
        # Only attach value if it's not a bare boolean
        if rule_value and rule_value.lower() not in ("true", "false"):
            # Strip quotes/regex delimiters
            cleaned = rule_value.strip("'\"")
            # For regex patterns: /pattern/ → pattern
            if cleaned.startswith("/") and cleaned.endswith("/"):
                cleaned = cleaned[1:-1]
            v["value"] = cleaned
        validators.append(v)
    return validators


# Task 4.1: window (in chars) around a Form.Item block used to associate
# message.error('...') / message.warning('...') toast calls with a field.
# Submit handlers are commonly defined adjacent to the JSX return, so a
# proximity window catches most co-located calls without scanning the whole
# file (which would over-attach unrelated messages). Best-effort only.
_MESSAGE_CALL_WINDOW = 2000


def _extract_message_calls(
    content: str, start_pos: int, block: str
) -> List[str]:
    """Best-effort collect message.error('...') / message.warning('...') calls
    associated with a Form.Item field.

    Task 10.1 (2026-08-27): RESTRICTED to field-level context only. A call is
    associated with the field ONLY if it occurs INSIDE the <Form.Item ...>
    </Form.Item> block (e.g. an inline onChange handler that shows a toast on
    invalid input). Component-level toasts in handler catch blocks
    (handleSubmit / handleSave / fetchAccountDetail / handleClose) are NOT
    field-level validation messages — they signal submission/fetch failures,
    not field validation — so they must NOT be associated with any field.

    The previous implementation also scanned +/- _MESSAGE_CALL_WINDOW chars
    of the whole file by proximity, which over-associated the submission toast
    "保存失败，请重试" (from handleSubmit's catch block in
    AccountFormModal.tsx:106) to ALL fields in the file. That caused
    _get_verify_text to pick the toast over the real validator message
    "Please input account name" (from Form.Item rules). The proximity pass is
    now removed; only the in-block scan remains.

    Args:
        content: full file content (retained for API stability; unused —
            the proximity pass that needed it has been removed).
        start_pos: position of '<' in '<Form.Item' (retained for API
            stability; unused — see above).
        block: the full <Form.Item ...>...</Form.Item> block; ONLY this text
            is scanned for message.error/warning calls.

    Returns:
        List of error message strings (may be empty).
    """
    messages: List[str] = []
    seen: set = set()
    for m in _MESSAGE_CALL_RE.finditer(block):
        msg = m.group(1)
        if msg and msg not in seen:
            seen.add(msg)
            messages.append(msg)
    return messages


def _detect_container_anchor(content: str, form_item_pos: int) -> str:
    """Scan backward from Form.Item to find nearest Modal/Drawer/Form container.

    Args:
        content: full file content
        form_item_pos: position of '<' in '<Form.Item'

    Returns:
        Modal title, Drawer title, or Form name, or "" if none found.
        A title containing "Modal" or "Drawer" indicates the form requires
        a form-open click (the field is inside a popup container).
    """
    backward = content[:form_item_pos]
    # Find the LAST Modal title before this position
    modal_match = None
    for m in _MODAL_TITLE_RE.finditer(backward):
        modal_match = m
    if modal_match:
        return modal_match.group(1)
    # Find the LAST Drawer title before this position
    drawer_match = None
    for m in _DRAWER_TITLE_RE.finditer(backward):
        drawer_match = m
    if drawer_match:
        return drawer_match.group(1)
    # Fall back to last Form name
    form_match = None
    for m in _FORM_NAME_RE.finditer(backward):
        form_match = m
    if form_match:
        return form_match.group(1)
    return ""


# Task 5 (2026-08-02): Modal/Drawer block detection for requires_interaction.
# Match <Modal and <Drawer opening tags with word boundary (avoids <ModalX,
# <CustomModal — the latter starts with <Custom, not <Modal). Same pattern
# as _TABLE_OPEN_RE which uses <Table\b.
_MODAL_OPEN_RE = re.compile(r"<Modal\b")
_DRAWER_OPEN_RE = re.compile(r"<Drawer\b")


def _find_modal_drawer_blocks(content: str) -> List[Tuple[int, int, str]]:
    """Find all <Modal>...</Modal> and <Drawer>...</Drawer> block ranges.

    Used by _is_inside_modal to determine whether a Form.Item is inside a
    modal/drawer (and thus requires a precondition step to open the modal
    before the field can be filled).

    Self-closing tags (<Modal ... />) are excluded — they have no body, so
    no Form.Item can be inside them.

    P-Fix-StaticModalTrigger: the third tuple element is the React state
    variable name extracted from the Modal open={stateVar} prop. Used by
    _find_modal_trigger_label to match the modal with its trigger button
    (Button onClick setXxx(true)) for static trigger inference when runtime
    census is skipped.

    Args:
        content: full file content

    Returns:
        List of (start, end, open_state) tuples where start is the position
        of '<' in the opening tag, end is the position AFTER the closing tag,
        and open_state is the state var name from open={...} ("" if absent).
    """
    ranges: List[Tuple[int, int, str]] = []
    for open_re, open_tag_text, close_tag_text in (
        (_MODAL_OPEN_RE, "<Modal", "</Modal>"),
        (_DRAWER_OPEN_RE, "<Drawer", "</Drawer>"),
    ):
        for open_m in open_re.finditer(content):
            start = open_m.start()
            open_tag_end = _find_open_tag_end(content, start)
            if open_tag_end == -1:
                continue
            # Self-closing: <Modal ... /> — no body, skip
            if content[open_tag_end - 1] == "/":
                continue
            close_pos = _find_matching_close_tag(
                content, open_tag_end + 1, open_tag_text, close_tag_text
            )
            if close_pos == -1:
                continue
            block_end = close_pos + len(close_tag_text)
            # P-Fix-StaticModalTrigger: extract open={stateVar} prop to match
            # with button onClick setXxx(true) for static trigger inference.
            open_tag = content[start : open_tag_end + 1]
            _open_state_m = re.search(r'\bopen\s*=\s*\{(\w+)\}', open_tag)
            _open_state = _open_state_m.group(1) if _open_state_m else ""
            ranges.append((start, block_end, _open_state))
    return ranges


def _is_inside_modal(form_field_pos: int, content: str) -> bool:
    """Check if a Form.Item position is inside a <Modal> or <Drawer> block.

    Args:
        form_field_pos: position of '<' in '<Form.Item'
        content: full file content

    Returns:
        True if the position is within a <Modal>...</Modal> or
        <Drawer>...</Drawer> block, False otherwise.
    """
    for start, end, _ in _find_modal_drawer_blocks(content):
        if start <= form_field_pos < end:
            return True
    return False


def _find_open_tag_end(content: str, start: int) -> int:
    """Find the '>' that closes an opening tag, skipping {...} attribute blocks.

    Bug fix (Phase 1A): content.find('>', start) prematurely matched the '>' in
    arrow functions like `onClick={() => setShowModal(true)}`. This helper scans
    forward, treating `{...}` blocks as opaque (skipping their content), so only
    a '>' OUTSIDE a {...} block is treated as the tag terminator.

    Args:
        content: full file content
        start: position of '<' in the opening tag

    Returns:
        Position of the closing '>', or -1 if not found.
    """
    pos = start
    if pos < len(content) and content[pos] != "<":
        # Find the '<' at or after start
        pos = content.find("<", start)
        if pos == -1:
            return -1
    pos += 1  # skip '<'
    while pos < len(content):
        ch = content[pos]
        if ch == "{":
            # Skip {...} block (track nesting for objects inside attributes)
            depth = 1
            pos += 1
            while pos < len(content) and depth > 0:
                if content[pos] == "{":
                    depth += 1
                elif content[pos] == "}":
                    depth -= 1
                pos += 1
            continue
        if ch == ">":
            return pos
        pos += 1
    return -1


def _detect_modal_trigger(content: str, button_pos: int) -> bool:
    """Check if a button's onClick handler opens a modal.

    Args:
        content: full file content
        button_pos: position of '<' in '<Button'

    Returns:
        True if button's onClick calls setShowModal(true)/setVisible(true).
    """
    # Extract opening tag to read onClick attribute.
    # Use _find_open_tag_end (not content.find('>')) to avoid matching '>' in
    # arrow functions like `onClick={() => setShowModal(true)}`.
    open_tag_end = _find_open_tag_end(content, button_pos)
    if open_tag_end == -1:
        return False
    open_tag = content[button_pos : open_tag_end + 1]
    on_click_m = re.search(r"\bonClick\s*=\s*\{([^}]+)\}", open_tag)
    if not on_click_m:
        return False
    handler = on_click_m.group(1)
    return bool(_MODAL_TRIGGER_RE.search(handler))


# P-OntologyCascade (2026-08-24): JSX disabled attribute patterns.
# Maps common disabled={...} expressions to precondition keys.
# Verified against actual frontend code (see spec Phase P2 for evidence):
#   - AccountTable.tsx:297 disabled={selectedRowKeys.length === 0}
#   - CapabilityGapDrawer/index.tsx:358 same pattern
#   - GroupPage.tsx:1037 disabled={!headerGroupList || !headerGroupList.length}
#   - GroupPage.tsx:1135 disabled={!selectedHeaderGroup || !testCaseId}
_DISABLED_ROW_SELECTED_RE = re.compile(
    r'selectedRowKeys\.length\s*===?\s*0'
    r'|!?\s*selectedRowKeys\.length'
    r'|!?\s*selectedRecord'
    r'|!?\s*selectedHeaderGroup'                        # GroupPage.tsx:1135
)
_DISABLED_FORM_OPEN_RE = re.compile(
    r'!?\s*(?:formVisible|formRef\.current|isFormOpen|showForm)'
    r'|!?\s*modalVisible'
    r'|!?\s*drawerVisible',
)
_DISABLED_DATA_LOADED_RE = re.compile(
    r'!?\s*(?:tableData|dataSource|records|list)\.length'
    r'|!?\s*headerGroupList'                            # GroupPage.tsx:1037
)


def _detect_disabled_condition(content: str, button_pos: int) -> str:
    """Extract the cascade dependency from a button's disabled={...} attribute.

    Scans the JSX open tag of a <Button> (or any element) for
    disabled={expression} and classifies the expression into a
    precondition key.

    This is the UI-layer counterpart to handler_logic_probe's guard scanning.
    The disabled attribute is a STRONGER signal than handler guards because
    it represents a hard UI constraint (button is physically unclickable),
    whereas handler guards are soft constraints (button clicks silently fail).

    Args:
        content: full file content
        button_pos: position of '<' in '<Button'

    Returns:
        Precondition key string, or "" if no disabled attribute or
        unrecognized expression. One of:
        - "requires_row_selected"
        - "requires_form_open"
        - "requires_data_loaded"
        - "" (no disabled attribute / unrecognized / static disabled={false})
    """
    open_tag_end = _find_open_tag_end(content, button_pos)
    if open_tag_end == -1:
        return ""
    open_tag = content[button_pos : open_tag_end + 1]
    # Extract disabled={...} attribute value.
    # NOTE: [^}]+ is safe here because JSX attribute expressions rarely
    # contain nested } (object literals are uncommon in disabled attrs).
    # For complex expressions like disabled={{ x: 1 } ? true : false},
    # _find_open_tag_end already skipped the inner {…} block, so the
    # outer regex sees `disabled={...}` with the inner braces stripped —
    # in practice this returns "" (unrecognized), which is correct
    # (we don't classify expressions we don't understand).
    disabled_m = re.search(r"\bdisabled\s*=\s*\{([^}]+)\}", open_tag)
    if not disabled_m:
        # disabled (boolean attr, no value) or disabled={false} — not a
        # cascade dependency, skip.
        return ""
    expr = disabled_m.group(1).strip()
    # Classify the expression using the three precondition regexes.
    if _DISABLED_ROW_SELECTED_RE.search(expr):
        return "requires_row_selected"
    if _DISABLED_FORM_OPEN_RE.search(expr):
        return "requires_form_open"
    if _DISABLED_DATA_LOADED_RE.search(expr):
        return "requires_data_loaded"
    # Unrecognized disabled expression (e.g. disabled={loading}) — not a
    # cascade dependency. Return "" so it doesn't trigger false injection.
    return ""


def _extract_trigger_state(content: str, button_pos: int) -> str:
    """Extract the React state variable name from a button's onClick setter.

    Matches patterns like:
        onClick={() => setIsViewModalVisible(true)}
        onClick={() => setShowAccountModal(true)}
    and returns the state var name (setter with 'set' prefix removed,
    first char lowercased): "isViewModalVisible", "showAccountModal".

    P-Fix-StaticModalTrigger: used to build trigger_map for static
    modal_trigger_label inference when runtime census is skipped.

    Args:
        content: full file content
        button_pos: position of '<' in '<Button' (or any tag with onClick)

    Returns:
        State variable name, or "" if no setter found.
    """
    open_tag_end = _find_open_tag_end(content, button_pos)
    if open_tag_end == -1:
        return ""
    open_tag = content[button_pos : open_tag_end + 1]
    on_click_m = re.search(r"\bonClick\s*=\s*\{([^}]+)\}", open_tag)
    if not on_click_m:
        return ""
    handler = on_click_m.group(1)
    # Match setXxx(true) — capture Xxx (camelCase state name after 'set')
    m = re.search(r'\bset(\w+)\s*\(\s*true\s*\)', handler)
    if not m:
        return ""
    setter = m.group(1)
    if not setter:
        return ""
    # setShowAccountModal -> showAccountModal (first char lowercase)
    return setter[0].lower() + setter[1:]


# P-Fix-StaticModalTrigger-Extended: scan all setXxx(true) patterns (not
# just inside <Button>/<CommonButton>). Many modal triggers in
# testing_coworker are <div onClick={...}> (e.g., Home.tsx capability cards
# line 1048/1072: <div onClick={() => setIsPrdModalVisible(true)}>). Without
# this regex, those modals have no trigger_map entry -> modal_trigger_label
# stays "" -> element_case_builder skips them (return [] when trigger_label
# is empty), so 90 modal-inside operations never generate cases.
_SETTER_TRUE_RE = re.compile(r'\bset(\w+)\s*\(\s*true\s*\)')


def _extract_element_visible_text(content: str, tag_start: int) -> str:
    """Extract the visible text content of a JSX element starting at tag_start.

    P-Fix-StaticModalTrigger-Extended: extends trigger_map beyond
    <Button>/<CommonButton> to <div>/<span>/<a>/<li> elements that trigger
    modals via onClick=setXxx(true). Strategy:
      1. Find the end of the opening tag via _find_open_tag_end
      2. Extract tag name (div/span/a/li/...)
      3. Find matching close tag via _find_matching_close_tag (handles nesting)
      4. Strip JSX tags (<...>) and {...} expressions from inner content
      5. Return first 50 chars of visible text

    For <Button>Save</Button>, returns "Save".
    For <div onClick={...}><i className="icon"/><h3>Upload</h3><p>PRD</p></div>,
    returns "Upload PRD" (text from h3 + p joined).

    Args:
        content: full file content
        tag_start: position of '<' in the opening tag

    Returns:
        Stripped visible text (up to 50 chars), or "" if no text found.
    """
    open_tag_end = _find_open_tag_end(content, tag_start)
    if open_tag_end == -1:
        return ""
    # Self-closing tag — no content
    if content[open_tag_end - 1] == '/':
        return ""
    # Extract tag name from opening tag (e.g., "div", "span", "Button")
    tag_name_m = re.match(r'<(\w+)', content[tag_start:open_tag_end + 1])
    if not tag_name_m:
        return ""
    tag_name = tag_name_m.group(1)
    open_tag_str = f"<{tag_name}"
    close_tag_str = f"</{tag_name}>"
    # Find matching close tag (handles nested <tag_name>...</tag_name>)
    close_pos = _find_matching_close_tag(
        content, open_tag_end + 1, open_tag_str, close_tag_str,
    )
    if close_pos == -1:
        return ""  # No matching close tag — malformed JSX
    inner = content[open_tag_end + 1:close_pos]
    # Strip JSX tags (including self-closing <.../>) and {...} expressions,
    # then collapse whitespace
    text = re.sub(r'<[^>]+>', ' ', inner)
    text = re.sub(r'\{[^}]*\}', ' ', text)
    text = ' '.join(text.split())
    return text[:50] if text else ""


def _build_trigger_map(content: str) -> Dict[str, str]:
    """Build {state_var: trigger_label} by scanning all onClick=setXxx(true).

    P-Fix-StaticModalTrigger-Extended: scans ALL elements with
    onClick={...setXxx(true)...}, not just <Button>/<CommonButton>. Many
    modal triggers in testing_coworker are <div onClick={...}> (e.g.,
    Home.tsx capability cards). The previous Button-only scan missed them.

    Priority (highest to lowest):
      1. <Button>/<CommonButton> with onClick=setXxx(true) — Button label
         is the direct innerText, most reliable trigger label.
      2. <Modal>/<Drawer> with open={stateVar} + title="..." — Modal title
         is what users see when modal opens; reliable even when trigger is
         a verbose <div> card. Used as the primary fallback.
      3. <div>/<span>/<a>/<li> with onClick=setXxx(true) — Element's visible
         text (capped to 30 chars). Last resort when no Button/modal_title.

    Args:
        content: full file content

    Returns:
        Dict mapping state_var -> trigger_label (visible text).
    """
    trigger_map: Dict[str, str] = {}

    # Pass 1: scan <Modal>/<Drawer> blocks for title + open={stateVar}
    # Priority 2: modal title. Even though it's not the actual trigger
    # element, it gives the case generator a meaningful label to reference
    # ("Open 'Upload PRD' modal"). Filled first so Pass 2/3 can override.
    for start, end, open_state in _find_modal_drawer_blocks(content):
        if not open_state or open_state in trigger_map:
            continue
        # Extract title from the modal's opening tag
        open_tag_end = _find_open_tag_end(content, start)
        if open_tag_end == -1:
            continue
        open_tag = content[start:open_tag_end + 1]
        # Try title="..." (double-quote)
        title_m = re.search(r'\btitle\s*=\s*"([^"]+)"', open_tag)
        if not title_m:
            # Try title='...' (single-quote)
            title_m = re.search(r"\btitle\s*=\s*'([^']+)'", open_tag)
        if not title_m:
            # Try title={"..."} (JSX expression with string literal)
            title_m = re.search(r'\btitle\s*=\s*\{\s*"([^"]+)"\s*\}', open_tag)
        if title_m:
            modal_title = title_m.group(1).strip()
            # Skip JSX expression placeholders like {title}
            if modal_title and '{' not in modal_title and '}' not in modal_title:
                trigger_map[open_state] = modal_title[:50]

    # Pass 2: scan <Button>/<CommonButton> via _BUTTON_TEXT_RE
    # Priority 1: Button label OVERRIDES modal_title fallback.
    for btn_m in _BUTTON_TEXT_RE.finditer(content):
        state = _extract_trigger_state(content, btn_m.start())
        if not state:
            continue
        raw_inner = btn_m.group(1)
        btn_text = _LEADING_JSX_TAG_RE.sub('', raw_inner).strip()
        btn_text = _INLINE_JSX_TAG_RE.sub('', btn_text).strip()
        if btn_text and '<' not in btn_text and '{' not in btn_text:
            trigger_map[state] = btn_text  # Override modal_title fallback

    # Pass 3: scan ALL setXxx(true) patterns (div + span + a + li + ...)
    # Priority 3: div/span visible text — only when no Button/modal_title.
    # Capped to 30 chars to avoid verbose card descriptions.
    for set_m in _SETTER_TRUE_RE.finditer(content):
        setter_camel = set_m.group(1)
        if not setter_camel:
            continue
        state_var = setter_camel[0].lower() + setter_camel[1:]
        if state_var in trigger_map:
            continue  # Already have a higher-priority label

        # Verify this setter is in an onClick context (look back 100 chars)
        look_back_start = max(0, set_m.start() - 100)
        look_back = content[look_back_start:set_m.start()]
        if 'onClick' not in look_back:
            continue  # Not an onClick setter (could be in a function body)

        # Find the '<' that opens the tag containing this onClick
        tag_start = content.rfind('<', 0, set_m.start())
        if tag_start == -1:
            continue
        # Skip if it's a closing tag </XXX>
        if content[tag_start:tag_start + 2] == '</':
            continue

        label = _extract_element_visible_text(content, tag_start)
        # Cap to 30 chars; skip if too short or contains JSX markers
        if (label and len(label) <= 30 and '<' not in label
                and '{' not in label and len(label) >= 2):
            trigger_map[state_var] = label

    return trigger_map


def _find_modal_trigger_label(
    pos: int, content: str, trigger_map: Dict[str, str]
) -> str:
    """Find the modal trigger button label for an element at pos.

    Matches the Modal block containing pos with its open={stateVar} prop,
    then looks up the trigger button label from trigger_map (built from
    button onClick setXxx(true) patterns).

    P-Fix-StaticModalTrigger: static inference fallback when runtime census
    is skipped. Allows case builder to emit "Click the '<label>' button to
    open the modal" precondition steps without runtime probe.

    Args:
        pos: position of the element in content
        content: full file content
        trigger_map: {state_var: button_label} built from button scan

    Returns:
        Button label that opens the modal, or "" if not found.
    """
    for start, end, open_state in _find_modal_drawer_blocks(content):
        if start <= pos < end:
            if open_state and open_state in trigger_map:
                return trigger_map[open_state]
            return ""
    return ""


def probe_page_component(
    page_file: Path,
    page_name: str,
    fe_src_path: Path,
    scan_siblings: bool = True,
    content_override: Optional[str] = None,
) -> Tuple[List[LabelEntry], List[ComponentNode]]:
    """Probe a single page component file → element-level labels + component nodes.

    Phase 1A (2026-07-29): Element-level extraction. Each Form.Item, Button,
    Table column, Tab, and Search input is extracted as a discrete element with:
      - element_id (stable hash)
      - element_type (form_field | button | table_column | tab | search_input |
                      modal_trigger)
      - field_type (text/number/email/password/url/select/date/textarea/switch/file)
      - field_name (Form.Item `name` attribute — for BE→FE mapping)
      - validators (from Form.Item `rules` prop)
      - container_anchor (parent Modal/Form name)
      - source_file + source_line_range (traceability)

    Backward compat: `label_type` field preserved with old values (form_label,
    button, table_header, tab) so existing consumers (intent_extractor,
    case_generator_v2, pattern_selector, scenario_templates) continue to work.

    Args:
        page_file: path to the main .tsx file
        page_name: route component name (e.g. "Home")
        fe_src_path: FE src root (for relative path display)
        scan_siblings: When False, skip the recursive sibling .tsx scan of
            the page directory. Used by the generic nav-constant probe for
            FLAT source layouts (e.g. DealForce: all page components live
            directly in src/, so a sibling scan would attribute every file's
            labels to every page).
        content_override: When provided, probe ONLY this source text (the
            page_file itself is not re-read). Used by the generic probe for
            views defined INLINE inside the app shell (e.g. DealForce
            App.tsx ``function JobsView() {...}``) so each inlined view gets
            only its own labels, not the whole App.tsx.

    Returns:
        (labels, components) for this page.
    """
    labels: List[LabelEntry] = []
    components: List[ComponentNode] = []

    # Task 2.1 (2026-08-02): Documentation pages (CoachOnce, Tips, HowItWorks,
    # etc.) are display-only — they have no real CRUD/table/form interactions
    # worth testing as business flows. Skip business element extraction
    # (form_field, button, table_column, search_input) for these pages.
    # Only tab extraction is kept (for navigation verification).
    is_doc_page = is_documentation_page(page_name)
    if is_doc_page:
        logger.info(
            "Documentation page '%s': skipping business element scan "
            "(tab-only — no table_column/form_field/button/search_input)",
            page_name,
        )

    # Collect all .tsx files in the page directory (sub-components)
    page_dir = page_file.parent
    files_to_scan: List[Path] = [page_file]
    if content_override is None and scan_siblings:
        for sibling in page_dir.rglob("*.tsx"):
            if sibling.resolve() != page_file.resolve():
                files_to_scan.append(sibling)

    seen_labels: set = set()  # dedupe (label, element_type) pairs
    for scan_file in files_to_scan:
        if content_override is not None and scan_file == page_file:
            content = content_override
        else:
            content = _read(scan_file)
        if not content:
            continue

        # Determine container name (file name without extension)
        container = scan_file.stem if scan_file != page_file else page_name
        source_file_str = str(scan_file.resolve())

        # P-Fix-StaticModalTrigger-Extended: build trigger_map by scanning ALL
        # elements (Button + div + span + a + ...) with onClick=setXxx(true).
        # Previous Button-only scan missed <div onClick={...}> modal triggers
        # (e.g., Home.tsx capability cards), leaving 90 modal-inside elements
        # with modal_trigger_label="" -> element_case_builder skipped them.
        trigger_map: Dict[str, str] = _build_trigger_map(content)

        # ── 1. Form.Item extraction (block-based, element-level) ────────────
        for open_m in _FORM_ITEM_OPEN_RE.finditer(content):
            if is_doc_page:
                break  # documentation page: skip form_field extraction
            start_pos = open_m.start()
            block_result = _extract_form_item_block(content, start_pos)
            if block_result is None:
                continue
            block, start_line, end_line = block_result
            attrs = _parse_form_item_attrs(block)
            if not attrs["label"]:
                continue  # Form.Item without label — skip (uncommon)

            label = attrs["label"]
            element_type = "form_field"
            key = (label, element_type)
            if key in seen_labels:
                continue
            seen_labels.add(key)

            field_type = _FIELD_TYPE_MAP.get(attrs["child_input_type"], "")
            validators = _parse_validators(attrs["rules_raw"])
            container_anchor = _detect_container_anchor(content, start_pos)
            if not container_anchor:
                container_anchor = container  # fall back to file stem

            # Task 4.1: Collect concrete error messages for the verify step.
            # Sources (in priority order):
            #   1. Form.Item `help="..."` prop (inline hint shown below field)
            #   2. message.error('...') / message.warning('...') toast calls
            #      co-located with the field (best-effort proximity window).
            # Used by case_matrix_generators._get_verify_text as the
            # assertion expectation; falls back to validators.message then a
            # concrete observable when this list is empty.
            error_messages: List[str] = []
            if attrs.get("help"):
                error_messages.append(attrs["help"])
            error_messages.extend(
                _extract_message_calls(content, start_pos, block)
            )

            # Task 5: Detect form_field inside <Modal>/<Drawer> — the field
            # is not visible until the user opens the modal/drawer, so the
            # case generator must emit a precondition step before the fill.
            requires_interaction = _is_inside_modal(start_pos, content)

            # P-Fix-StaticModalTrigger: infer the trigger button label that
            # opens this modal via React state matching (Modal open={stateVar}
            # <-> Button onClick setXxx(true)). Empty when the element is not
            # in a modal or no matching trigger button is found.
            form_modal_trigger_label = ""
            if requires_interaction:
                form_modal_trigger_label = _find_modal_trigger_label(
                    start_pos, content, trigger_map
                )

            element_id = _compute_element_id(
                page_name, label, element_type, container
            )

            # B3-DomLabel (2026-08-25): Record DOM-source provenance by reusing
            # the already-extracted attrs["label"] + in-scope scan_file.name +
            # start_line — NO new DOM scan logic. Reflowed by Stage 0 into
            # ontology EntityProperty.dom_label / dom_source / dom_selector_hint
            # via ontology_manager.reflow_dom_labels(). See spec
            # ontology-combat-map-breakpoint-closure/spec.md §3.3 (B3).
            _dom_source = f"fe_probe:{scan_file.name}:L{start_line}"

            labels.append(LabelEntry(
                page_name=page_name,
                label=label,
                # Backward compat: old label_type value
                label_type="form_label",
                container=container,
                # Phase 1A: element-level fields
                element_id=element_id,
                element_type=element_type,
                field_type=field_type,
                field_name=attrs["name"],
                validators=validators,
                error_messages=error_messages,
                container_anchor=container_anchor,
                source_file=source_file_str,
                source_line_range=f"{start_line}-{end_line}",
                # P-Fix-StaticModalTrigger: trigger label for static inference
                modal_trigger_label=form_modal_trigger_label,
                # Task 5: form_field inside modal/drawer needs precondition
                requires_interaction=requires_interaction,
                # B3-DomLabel: DOM-source provenance for Stage 0 ontology reflow.
                dom_source=_dom_source,
            ))

        # ── 2. Button extraction (with modal_trigger detection) ─────────────
        for m in _BUTTON_TEXT_RE.finditer(content):
            if is_doc_page:
                break  # documentation page: skip button extraction
            raw_inner = m.group(1)
            # Strip leading JSX tags like <PlusOutlined className="mr-1" />
            btn_text = _LEADING_JSX_TAG_RE.sub("", raw_inner).strip()
            btn_text = _INLINE_JSX_TAG_RE.sub("", btn_text).strip()
            # Skip if empty or contains JSX block (e.g. {expression})
            if not btn_text or "<" in btn_text or "{" in btn_text:
                continue

            # Detect modal trigger: button onClick calls setShowModal(true)
            is_modal_trigger = _detect_modal_trigger(content, m.start())
            element_type = "modal_trigger" if is_modal_trigger else "button"
            key = (btn_text, element_type)
            if key in seen_labels:
                continue
            seen_labels.add(key)

            start_line = content[:m.start()].count("\n") + 1
            end_line = content[:m.end()].count("\n") + 1
            container_anchor = _detect_container_anchor(content, m.start())
            if not container_anchor:
                container_anchor = container
            element_id = _compute_element_id(
                page_name, btn_text, element_type, container
            )

            # P-Fix-ModalButtonDetection: check if this <Button> is inside a
            # <Modal>/<Drawer> block. Buttons inside modals require a
            # precondition step (open the modal) before they can be clicked.
            # Previously only Form.Item elements were checked (Task 5), leaving
            # modal buttons (Save/Cancel/Confirm etc.) marked as page-level —
            # a generation-execution inconsistency (generation assumes visible,
            # execution fails with "Button not found").
            button_requires_interaction = _is_inside_modal(m.start(), content)

            # P-Fix-StaticModalTrigger: infer the trigger button label that
            # opens the modal containing this button via React state matching.
            # Empty when the button is not in a modal or no trigger is found.
            button_modal_trigger_label = ""
            if button_requires_interaction:
                button_modal_trigger_label = _find_modal_trigger_label(
                    m.start(), content, trigger_map
                )

            # P-OntologyCascade (2026-08-24): Extract cascade dependency from
            # the JSX disabled={...} attribute. This is the UI-layer strong
            # signal for "button requires row/form/data to be selected first".
            # See _detect_disabled_condition above and spec Phase P2.
            button_disabled_condition = _detect_disabled_condition(content, m.start())

            labels.append(LabelEntry(
                page_name=page_name,
                label=btn_text,
                # Backward compat: old label_type value
                label_type="button",
                container=container,
                # Phase 1A: element-level fields
                element_id=element_id,
                element_type=element_type,
                container_anchor=container_anchor,
                source_file=source_file_str,
                source_line_range=f"{start_line}-{end_line}",
                # P-Fix-StaticModalTrigger: trigger label for static inference
                modal_trigger_label=button_modal_trigger_label,
                # P-Fix-ModalButtonDetection: modal/drawer buttons need precondition
                requires_interaction=button_requires_interaction,
                # P-OntologyCascade: cascade dependency from disabled={...}
                disabled_condition=button_disabled_condition,
            ))

        # ── 2b. Modal okText/cancelText extraction ─────────────────────────
        # AntD <Modal okText="Save"> renders a default OK button that is NOT
        # a <Button> tag. Without this, the modal's confirm/close buttons are
        # invisible to label_registry.
        for regex, default_type in (
            (_MODAL_OKTEXT_RE, "button"),
            (_MODAL_CANCELTEXT_RE, "button"),
        ):
            if is_doc_page:
                break  # documentation page: skip modal okText/cancelText extraction
            for m in regex.finditer(content):
                btn_text = m.group(1).strip()
                if not btn_text:
                    continue
                key = (btn_text, default_type)
                if key in seen_labels:
                    continue
                seen_labels.add(key)
                start_line = content[:m.start()].count("\n") + 1
                end_line = content[:m.end()].count("\n") + 1
                element_id = _compute_element_id(
                    page_name, btn_text, default_type, container
                )
                # P-Fix-StaticModalTrigger: okText/cancelText buttons are
                # inside <Modal> by definition. Look up the modal's open
                # state in trigger_map to infer the trigger button label
                # (e.g., <Modal open={isViewModalVisible} okText="Save"> ->
                # trigger_map["isViewModalVisible"] = "Add Item" if there's
                # a Button with onClick=setIsViewModalVisible(true)).
                ok_cancel_trigger_label = _find_modal_trigger_label(
                    m.start(), content, trigger_map,
                )
                labels.append(LabelEntry(
                    page_name=page_name,
                    label=btn_text,
                    label_type="button",
                    container=container,
                    element_id=element_id,
                    element_type=default_type,
                    container_anchor=container,
                    source_file=source_file_str,
                    source_line_range=f"{start_line}-{end_line}",
                    # P-Fix-ModalButtonDetection: okText/cancelText buttons are
                    # ALWAYS inside <Modal> by definition (they are Modal props).
                    requires_interaction=True,
                    # P-Fix-StaticModalTrigger: pass trigger label so case
                    # builder can emit modal-open precondition step.
                    modal_trigger_label=ok_cancel_trigger_label,
                ))

        # ── 3. Table column extraction (per-table, SubTask 1.2-1.4) ────────
        # Refactored from global _TABLE_COLUMN_RE.finditer(content) scan to
        # per-table scan via _find_table_blocks(content). Previously, columns
        # from ALL <Table> components in the file were scanned together, causing
        # cross-table mixing (e.g., Site page's Test Case table and Account
        # table columns were merged). Now each <Table> block is isolated and
        # its columns are tagged with a stable table_id.
        #
        # SubTask 1.3: Each table_column element gets a table_id (set as a
        # dynamic attribute on LabelEntry, since LabelEntry is defined in
        # static_probe.py and we only modify fe_probe.py here).
        #
        # SubTask 1.4: display_only / filterable / paginated / selectable
        # detection is now per-table (from table_block text), not file-level.
        if not is_doc_page:
            table_blocks = _find_table_blocks(content)
            for tbl in table_blocks:
                columns_prop_text = tbl["columns_prop_text"]
                columns_var_name = tbl["columns_var_name"]
                table_open_tag = tbl["table_open_tag"]
                table_index = tbl["table_index"]
                columns_prop_start = tbl["columns_prop_start"]
                table_block_text = tbl["table_block"]

                # Skip sample/demo table column arrays declared as
                # CONSTANT_CASE variables (ORDERS_TABLE_COLUMNS,
                # MOCK_COLUMNS, etc.). These are teaching-preview data in
                # doc pages, not real business tables. With per-table
                # scanning, we check the variable name directly (cleaner
                # than the old look-back heuristic). Inline columns (no
                # variable name) are always real business columns.
                if columns_var_name and _SAMPLE_TABLE_DATA_RE.match(
                    f"const {columns_var_name} ="
                ):
                    continue

                # SubTask 1.4: Per-table attribute detection (not file-level).
                # Task 2.2: pagination / rowSelection are <Table> JSX props
                # that apply to ALL columns in THIS table only.
                has_pagination = bool(_PAGINATION_TRUE_RE.search(table_block_text))
                has_row_selection = bool(_ROW_SELECTION_RE.search(table_block_text))
                # Task 2.3: display-only Table — pagination={false} +
                # size="small" (detected per-table, not file-level).
                # SubTask 6.2 (2026-08-02): Also mark tables with NO
                # interactivity markers (no sorter, no filterDropdown, no
                # rowSelection, no enabled pagination) as display_only. This
                # catches presentational tables like the NewProjectOnline RACI
                # matrix that don't fit the pagination={false} + size="small"
                # pattern.
                has_display_only_table = bool(
                    _PAGINATION_FALSE_RE.search(table_block_text)
                    and _SMALL_SIZE_RE.search(table_block_text)
                ) or _has_no_interactability(table_block_text)

                # Collect valid columns from this table's columns prop text.
                # Two-pass: first collect (to know first_column_label for
                # table_id), then emit with table_id set.
                collected_columns: List[Dict] = []
                for m in _TABLE_COLUMN_RE.finditer(columns_prop_text):
                    title = m.group(1)
                    data_index = m.group(2) or ""
                    rest = m.group(3) or ""
                    # Skip matches that lack any real table-column marker.
                    # Without this guard, react-joyride Tour steps are
                    # misclassified as table columns. Real AntD columns
                    # always have dataIndex / key / render / sorter /
                    # filter / align / width / ellipsis.
                    full_obj = m.group(0)
                    if not _TABLE_COLUMN_MARKER_RE.search(full_obj):
                        continue
                    # Skip code-identifier column titles (form_executor,
                    # TargetType, etc.).
                    if not _is_business_label(title):
                        continue

                    # Detect sorter/filter flags (column-level)
                    col_validators: List[Dict] = []
                    if _SORTER_FLAG_RE.search(rest):
                        col_validators.append({"rule": "sortable", "message": ""})
                    if _FILTER_FLAG_RE.search(rest):
                        col_validators.append({"rule": "filterable", "message": ""})
                    # Table-component-level validators (per-table)
                    if has_pagination:
                        col_validators.append({"rule": "paginated", "message": ""})
                    if has_row_selection:
                        col_validators.append({"rule": "selectable", "message": ""})

                    # Task 2.3: display_only for this column
                    is_display_only = has_display_only_table and not any(
                        v["rule"] in ("sortable", "filterable") for v in col_validators
                    )

                    collected_columns.append({
                        "title": title,
                        "data_index": data_index,
                        "validators": col_validators,
                        "is_display_only": is_display_only,
                        "match_start": m.start(),
                        "match_end": m.end(),
                    })

                # SubTask 1.3: Compute table_id using fallback chain.
                first_column_label = (
                    collected_columns[0]["title"] if collected_columns else ""
                )
                table_id = _compute_table_id(
                    table_open_tag,
                    first_column_label,
                    table_index,
                    has_columns=bool(collected_columns),
                )

                # Emit columns with table_id set
                element_type = "table_column"
                # P-Fix-ModalTableDetection: check if this <Table> block is
                # inside a <Modal>/<Drawer>. Tables inside modals (e.g.,
                # envAccountModal.tsx, TableModal.tsx) are not visible until
                # the modal is opened — without this, cases generated to
                # verify table columns fail at execution time.
                table_requires_interaction = _is_inside_modal(tbl["full_match_start"], content)
                # P-Fix-StaticModalTrigger: infer the trigger button label that
                # opens the modal containing this table via React state matching.
                # Empty when the table is not in a modal or no trigger is found.
                table_modal_trigger_label = ""
                if table_requires_interaction:
                    table_modal_trigger_label = _find_modal_trigger_label(
                        tbl["full_match_start"], content, trigger_map
                    )
                for col in collected_columns:
                    title = col["title"]
                    # Dedup per (title, element_type, table_id) — allows same
                    # column title in different tables (different table_id).
                    key = (title, element_type, table_id)
                    if key in seen_labels:
                        continue
                    seen_labels.add(key)

                    # Compute line numbers relative to content.
                    # columns_prop_start is the position of '[' in content;
                    # col["match_start"] is relative to columns_prop_text.
                    if columns_prop_start >= 0:
                        abs_start = columns_prop_start + col["match_start"]
                        abs_end = columns_prop_start + col["match_end"]
                    else:
                        abs_start = tbl["full_match_start"]
                        abs_end = tbl["full_match_end"]
                    start_line = content[:abs_start].count("\n") + 1
                    end_line = content[:abs_end].count("\n") + 1
                    element_id = _compute_element_id(
                        page_name, title, element_type, container
                    )

                    entry = LabelEntry(
                        page_name=page_name,
                        label=title,
                        # Backward compat: old label_type value
                        label_type="table_header",
                        container=container,
                        # Phase 1A: element-level fields
                        element_id=element_id,
                        element_type=element_type,
                        field_name=col["data_index"],
                        validators=col["validators"],
                        source_file=source_file_str,
                        source_line_range=f"{start_line}-{end_line}",
                        # Task 2.3: display_only flag for presentational tables
                        display_only=col["is_display_only"],
                        # P-Fix-StaticModalTrigger: trigger label for static inference
                        modal_trigger_label=table_modal_trigger_label,
                        # P-Fix-ModalTableDetection: modal/drawer tables need precondition
                        requires_interaction=table_requires_interaction,
                    )
                    # SubTask 1.3: Attach table_id as dynamic attribute.
                    # LabelEntry is defined in static_probe.py; we set table_id
                    # dynamically (dataclass without __slots__ allows this).
                    entry.table_id = table_id
                    labels.append(entry)

        # ── 4. Tab extraction ───────────────────────────────────────────────
        for m in _TAB_RE.finditer(content):
            tab_text = m.group(1)
            # Skip documentation/FAQ tab labels
            if _is_documentation_tab(tab_text):
                continue
            # Skip code-identifier / non-English tab labels
            if not _is_business_label(tab_text):
                continue
            element_type = "tab"
            key = (tab_text, element_type)
            if key in seen_labels:
                continue
            seen_labels.add(key)

            start_line = content[:m.start()].count("\n") + 1
            end_line = content[:m.end()].count("\n") + 1
            element_id = _compute_element_id(
                page_name, tab_text, element_type, container
            )

            labels.append(LabelEntry(
                page_name=page_name,
                label=tab_text,
                # Backward compat: old label_type value
                label_type="tab",
                container=container,
                # Phase 1A: element-level fields
                element_id=element_id,
                element_type=element_type,
                source_file=source_file_str,
                source_line_range=f"{start_line}-{end_line}",
            ))

        # ── 4b. Modern Tabs items API extraction ──────────────────────────
        # Modern AntD Tabs use items={[{key:'x', label:'y', ...}]} instead of
        # <TabPane tab="y">. Extract labels from both string and JSX forms.
        #
        # P-Fix-SelectNotTab v2 (2026-08-04): The previous approach searched
        # for `label:` across the ENTIRE file when `<Tabs` was present. This
        # caused false positives from:
        #   - <Select options={[...]}>  → { label: 'All Contexts', value: '' }
        #   - <Collapse items={[...]}>  → { label: 'Pre-flight: discover...', ... }
        #   - <Menu items={[...]}>      → { label: 'Settings', key: 'settings' }
        # Fix v2: Extract only the content within `<Tabs ... items={[ ... ]}>`
        # blocks using balanced bracket matching, then search for `label:`
        # ONLY within those blocks. This correctly excludes ALL non-Tabs
        # components regardless of their field names.
        if "<Tabs" in content:
            tabs_blocks = _extract_tabs_items_blocks(content)
            for block_content, block_offset in tabs_blocks:
                # String labels: label: 'xxx' or label: "xxx"
                for m in _TABS_ITEMS_LABEL_RE.finditer(block_content):
                    tab_text = m.group(1).strip()
                    if not tab_text or len(tab_text) > 100:
                        continue
                    # Skip documentation/FAQ tab labels
                    if _is_documentation_tab(tab_text):
                        continue
                    # Skip code-identifier / non-English tab labels
                    if not _is_business_label(tab_text):
                        continue
                    element_type = "tab"
                    key = (tab_text, element_type)
                    if key in seen_labels:
                        continue
                    seen_labels.add(key)

                    abs_start = block_offset + m.start()
                    abs_end = block_offset + m.end()
                    start_line = content[:abs_start].count("\n") + 1
                    end_line = content[:abs_end].count("\n") + 1
                    element_id = _compute_element_id(
                        page_name, tab_text, element_type, container
                    )

                    labels.append(LabelEntry(
                        page_name=page_name,
                        label=tab_text,
                        label_type="tab",
                        container=container,
                        element_id=element_id,
                        element_type=element_type,
                        source_file=source_file_str,
                        source_line_range=f"{start_line}-{end_line}",
                    ))

                # JSX labels: label: (<span><Icon /> text</span>)
                # Extract visible text from the first text node
                for m in _TABS_ITEMS_JSX_LABEL_RE.finditer(block_content):
                    tab_text = m.group(1).strip()
                    if not tab_text or len(tab_text) > 100:
                        continue
                    # Skip documentation/FAQ tab labels
                    if _is_documentation_tab(tab_text):
                        continue
                    # Skip code-identifier / non-English tab labels
                    if not _is_business_label(tab_text):
                        continue
                    element_type = "tab"
                    key = (tab_text, element_type)
                    if key in seen_labels:
                        continue
                    seen_labels.add(key)

                    abs_start = block_offset + m.start()
                    abs_end = block_offset + m.end()
                    start_line = content[:abs_start].count("\n") + 1
                    end_line = content[:abs_end].count("\n") + 1
                    element_id = _compute_element_id(
                        page_name, tab_text, element_type, container
                    )

                    labels.append(LabelEntry(
                        page_name=page_name,
                        label=tab_text,
                        label_type="tab",
                        container=container,
                        element_id=element_id,
                        element_type=element_type,
                        source_file=source_file_str,
                        source_line_range=f"{start_line}-{end_line}",
                    ))

        # ── 5. Search input extraction ──────────────────────────────────────
        for m in _SEARCH_INPUT_RE.finditer(content):
            if is_doc_page:
                break  # documentation page: skip search_input extraction
            # Search inputs may not have a label — use placeholder or "Search"
            # as the label for element_id stability.
            # Try to extract placeholder from the matched Input element.
            input_end = content.find(">", m.start())
            if input_end == -1:
                continue
            input_tag = content[m.start() : input_end + 1]
            placeholder_m = re.search(
                r'placeholder\s*=\s*["\']([^"\']+)["\']', input_tag
            )
            search_label = placeholder_m.group(1) if placeholder_m else "Search"
            element_type = "search_input"
            key = (search_label, element_type, container)
            if key in seen_labels:
                continue
            seen_labels.add(key)

            start_line = content[:m.start()].count("\n") + 1
            end_line = content[:input_end].count("\n") + 1
            element_id = _compute_element_id(
                page_name, search_label, element_type, container
            )

            labels.append(LabelEntry(
                page_name=page_name,
                label=search_label,
                # No old label_type equivalent — use "search_input" for both
                label_type="search_input",
                container=container,
                # Phase 1A: element-level fields
                element_id=element_id,
                element_type=element_type,
                field_type="search",
                source_file=source_file_str,
                source_line_range=f"{start_line}-{end_line}",
            ))

        # ── 6. Native HTML element extraction (non-antd UIs) ────────────────
        # Tailwind/plain-HTML apps (e.g. DealForce) use native <button>/<th>/
        # <label>/<input placeholder>. Skipped automatically for antd files
        # (see extract_native_elements) so platform pages are unaffected.
        if not is_doc_page:
            labels.extend(extract_native_elements(
                content, page_name, container, source_file_str, seen_labels,
            ))

    # Component node for this page
    components.append(ComponentNode(
        name=page_name,
        parent="",
        page_name=page_name,
        component_type="page",
    ))

    return labels, components


# ── Generic nav-constant probe (non-platform apps, e.g. DealForce) ──────────
#
# DealForce-style apps have NO routes.config.tsx / Layout.tsx. Instead the
# app shell (App.tsx) defines:
#   - a ``View`` union of view ids,
#   - a ``NAV`` constant: [{ group, items: [{ id, label }] }],
#   - view-state switching: ``{view === "dashboard" && <DashboardPage />}``,
#   - URL query param routing: ``?view=dashboard``.
# The generic probe extracts routes/menu/elements from that structure.

# Match: { id: "dashboard", icon: "📊", label: "Dashboard" } (icon/badge optional)
_NAV_ITEM_RE = re.compile(
    r"\{\s*id\s*:\s*['\"]([\w-]+)['\"]"
    r"(?:[^{}]*)?\blabel\s*:\s*['\"]([^'\"]+)['\"][^{}]*\}",
)
# Match the NAV constant block opener: const NAV: {...}[] = [
# (the type annotation may contain braces, so match up to the first '=')
_NAV_CONST_RE = re.compile(r"const\s+NAV\s*:[^=]*=\s*\[")
# Match: {view === "dashboard" && <DashboardPage ...} or
# {view === "scorecard" && (\n <ScorecardPage ... )} — optional '(' before
# the component tag, DOTALL for multi-line JSX.
_VIEW_RENDER_RE = re.compile(
    r"\{\s*view\s*===\s*['\"]([\w-]+)['\"]\s*&&\s*\(?\s*<(\w+)",
    re.DOTALL,
)
# Match: import DashboardPage from "./Dashboard" (default import)
_DEFAULT_IMPORT_RE = re.compile(
    r"import\s+(\w+)\s+from\s+['\"]([^'\"]+)['\"]"
)
# Match: function JobsView() { ... } — inline view components in App.tsx
_INLINE_FN_RE = re.compile(r"function\s+(\w+)\s*\([^)]*\)\s*\{")

# Native HTML elements (non-antd UIs like DealForce's Tailwind app).
# Attribute pattern (?:[^>{}]|{[^}]*})* allows JSX expression attributes
# containing '>' (e.g. onClick={() => pick(id)}) — plain [^>]* would stop
# at the arrow-function '>' and fail to match the tag.
_NATIVE_TAG_ATTRS = r"(?:[^>{}]|{[^}]*})*"
# P-Fix-NativeProbe: string literals inside JSX button text expressions
# (e.g. ``{isPending ? "Creating…" : "Create Deal"}``).
_NATIVE_STRING_LIT_RE = re.compile(r'["\']([^"\']{2,80})["\']')


def _iter_native_button_text(content: str):
    """Yield the inner text of every ``<button ...>text</button>`` in content.

    Regex attribute patterns fail on JSX attrs with NESTED braces (e.g.
    ``onClick={() => { setForm({}); setFile(null); }}``), losing the page's
    real submit button. This scanner tracks quote + brace state to find the
    tag's closing ``>``, then captures everything up to ``</button>``.
    """
    pos = 0
    while True:
        start = content.find("<button", pos)
        if start == -1:
            return
        # Scan forward past the tag's attributes to the closing '>'.
        i = start + len("<button")
        quote = ""
        depth = 0
        tag_end = -1
        while i < len(content):
            ch = content[i]
            if quote:
                if ch == quote:
                    quote = ""
            elif ch in ("'", '"'):
                quote = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            elif ch == ">" and depth <= 0:
                tag_end = i
                break
            i += 1
        if tag_end == -1:
            return
        close = content.find("</button>", tag_end)
        if close == -1:
            return
        yield content[tag_end + 1 : close]
        pos = close + len("</button>")


_NATIVE_TH_RE = re.compile(
    rf"<th\b{_NATIVE_TAG_ATTRS}>([^<>{{}}]+)</th>", re.DOTALL
)
_NATIVE_LABEL_RE = re.compile(
    rf"<label\b{_NATIVE_TAG_ATTRS}>([^<>{{}}]+)</label>", re.DOTALL
)
# P-Fix-NativeProbe: custom form components with a ``label="..."`` string prop
# (e.g. DealForce ``<Field label="CRM ID *" />`` / ``<Sel label="Client *" .../>``).
# Uppercase first letter = custom component (native tags are lowercase), so
# platform <Form.Item>/<label> extraction is unaffected.
_NATIVE_COMPONENT_LABEL_RE = re.compile(
    r"<([A-Z]\w*)\b[^<>{}>]*?\blabel\s*=\s*[\"']([^\"']+)[\"']"
)
_NATIVE_INPUT_RE = re.compile(rf"<input\b{_NATIVE_TAG_ATTRS}>")
_NATIVE_PLACEHOLDER_RE = re.compile(r'placeholder\s*=\s*["\']([^"\']+)["\']')
_antd_IMPORT_RE = re.compile(r"from\s+['\"]antd['\"]|from\s+['\"]antd/")


def _extract_balanced_block(content: str, open_pos: int) -> str:
    """Extract the brace-balanced block starting at ``open_pos`` ('{')."""
    depth = 0
    for i in range(open_pos, len(content)):
        ch = content[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return content[open_pos : i + 1]
    return content[open_pos:]


def parse_nav_constant(content: str) -> List[Dict]:
    """Parse a NAV constant (``const NAV: ... = [...]``) → menu items.

    Returns:
        List of {id, label, group} dicts — one per nav item.
    """
    m = _NAV_CONST_RE.search(content)
    if not m:
        return []
    # Extract the bracket-balanced NAV array block.
    start = m.end() - 1  # position of '['
    depth = 0
    end = start
    while end < len(content):
        if content[end] == "[":
            depth += 1
        elif content[end] == "]":
            depth -= 1
            if depth == 0:
                end += 1
                break
        end += 1
    nav_block = content[start:end]

    # Track the current group by scanning group declarations in order.
    items: List[Dict] = []
    group_pattern = re.compile(r"group\s*:\s*['\"]([^'\"]*)['\"]")
    group_positions = [(gm.start(), gm.group(1)) for gm in group_pattern.finditer(nav_block)]
    for im in _NAV_ITEM_RE.finditer(nav_block):
        group = ""
        for gpos, gname in group_positions:
            if gpos < im.start():
                group = gname
        items.append({"id": im.group(1), "label": im.group(2).strip(), "group": group})
    return items


def parse_view_render_map(content: str) -> Dict[str, str]:
    """Parse ``{view === "id" && <Component`` → {view_id: component_name}."""
    return {m.group(1): m.group(2) for m in _VIEW_RENDER_RE.finditer(content)}


def parse_default_imports(content: str, fe_src_path: Path) -> Dict[str, Path]:
    """Parse default imports → {component_name: resolved file path}.

    Only relative imports are resolved (bare module imports are skipped).
    """
    imports: Dict[str, Path] = {}
    for m in _DEFAULT_IMPORT_RE.finditer(content):
        name, spec = m.group(1), m.group(2)
        if not spec.startswith("."):
            continue
        base = (fe_src_path / spec).resolve()
        for candidate in (Path(str(base) + ".tsx"), Path(str(base) + ".ts"), base / "index.tsx"):
            if candidate.is_file():
                imports[name] = candidate
                break
    return imports


def parse_inline_view_blocks(content: str) -> Dict[str, str]:
    """Extract inline ``function XView() {...}`` blocks → {name: source}."""
    blocks: Dict[str, str] = {}
    for m in _INLINE_FN_RE.finditer(content):
        block = _extract_balanced_block(content, m.end() - 1)
        blocks[m.group(1)] = block
    return blocks


def _view_page_name(view_id: str, component: str) -> str:
    """Canonical page_name for a view — the rendered component name."""
    return component if component else "".join(w.capitalize() for w in view_id.split("-"))


def extract_native_elements(
    content: str,
    page_name: str,
    container: str,
    source_file: str,
    seen_labels: set,
) -> List[LabelEntry]:
    """Extract native HTML elements (button/th/label/input+placeholder).

    Only runs on files WITHOUT antd imports (antd files use the antd
    extraction above — mixing both would double-count platform pages).
    Targets Tailwind/plain-HTML apps (e.g. DealForce).
    """
    if _antd_IMPORT_RE.search(content):
        return []

    entries: List[LabelEntry] = []

    def _add(
        label: str,
        element_type: str,
        label_type: str,
        field_type: str = "",
        validators: Optional[List[Dict]] = None,
    ) -> None:
        label = label.strip()
        if not label or len(label) > 60 or not _is_business_label(label):
            return
        key = (label, element_type)
        if key in seen_labels:
            return
        seen_labels.add(key)
        entries.append(LabelEntry(
            page_name=page_name,
            label=label,
            label_type=label_type,
            container=container,
            element_id=_compute_element_id(page_name, label, element_type, container),
            element_type=element_type,
            field_type=field_type,
            validators=validators or [],
            source_file=source_file,
        ))

    # P-Fix-NativeProbe: scan ALL buttons (nested-brace-safe). Plain-text
    # buttons register directly; JSX-expression buttons (e.g. ``{isPending ?
    # "Creating…" : "Create Deal"}``) contribute their string literals, minus
    # transient/loading states (ellipsis text).
    for btn_text in _iter_native_button_text(content):
        if "{" not in btn_text:
            _add(btn_text, "button", "button")
            continue
        for lit_m in _NATIVE_STRING_LIT_RE.finditer(btn_text):
            lit = lit_m.group(1).strip()
            # Skip loading/progress states ("Creating…", "Saving…", …)
            if lit.endswith("…") or lit.endswith("..."):
                continue
            _add(lit, "button", "button")
    for m in _NATIVE_TH_RE.finditer(content):
        _add(m.group(1), "table_column", "table_header")
    for m in _NATIVE_LABEL_RE.finditer(content):
        _add(m.group(1), "form_field", "form_label", "text")
    # P-Fix-NativeProbe: custom form components (``<Field label="X *" />``,
    # ``<Sel label="Y *" opts={...} />``). Labels ending in ``*`` are required
    # — carried via the standard validators channel so downstream
    # (element_case_builder precondition injection) treats them like antd
    # ``rules=[{required: true}]``.
    for m in _NATIVE_COMPONENT_LABEL_RE.finditer(content):
        tag_name, raw_label = m.group(1), m.group(2)
        label = raw_label.strip()
        required = False
        if label.endswith("*"):
            required = True
            label = label[:-1].strip()
        if not label:
            continue
        # Field type inference from the component tag + surrounding props.
        tag_attrs = m.group(0)
        if tag_name == "Sel" or "opts=" in tag_attrs:
            field_type = "select"
        elif 'type="number"' in tag_attrs:
            field_type = "number"
        elif 'type="date"' in tag_attrs:
            field_type = "date"
        else:
            field_type = "text"
        validators = [{"rule": "required"}] if required else []
        _add(label, "form_field", "form_label", field_type, validators=validators)
    for m in _NATIVE_INPUT_RE.finditer(content):
        pm = _NATIVE_PLACEHOLDER_RE.search(m.group(0))
        if pm:
            placeholder = pm.group(1).strip()
            is_search = any(
                kw in placeholder.lower() for kw in ("search", "filter", "find", "query")
            )
            _add(
                placeholder,
                "search_input" if is_search else "form_field",
                "search_input" if is_search else "form_label",
                "search" if is_search else "text",
            )
    return entries


def parse_nav_views(fe_src_path: Path) -> List[Dict]:
    """Parse the app shell (App.tsx) → view entries for generic projects.

    Each entry: {id, label, group, page_name, path, component, file}
    where ``file`` is the resolved component file (None for inline views —
    caller uses ``inline_source`` instead).
    """
    app_file = fe_src_path / "App.tsx"
    if not app_file.is_file():
        # Fallback: first .tsx containing a NAV constant
        for cand in sorted(fe_src_path.rglob("*.tsx")):
            if _NAV_CONST_RE.search(cand.read_text(encoding="utf-8", errors="ignore")):
                app_file = cand
                break
        else:
            return []

    content = _read(app_file)
    if not content:
        return []

    nav_items = parse_nav_constant(content)
    if not nav_items:
        return []

    render_map = parse_view_render_map(content)
    import_map = parse_default_imports(content, fe_src_path)
    inline_blocks = parse_inline_view_blocks(content)

    entries: List[Dict] = []
    for item in nav_items:
        view_id = item["id"]
        component = render_map.get(view_id, "")
        page_name = _view_page_name(view_id, component)
        file = import_map.get(component) if component else None
        # Keep inline_source even when an external file resolves — a view may
        # render a mix (imported pages + inline view blocks in the app shell).
        inline_source = inline_blocks.get(component) if component else None
        entries.append({
            "id": view_id,
            "label": item["label"],
            "group": item["group"],
            "page_name": page_name,
            "path": f"/?view={view_id}",
            "component": component,
            "file": file,
            "inline_source": inline_source,
            "app_file": app_file,
        })
    return entries


def probe_frontend_generic(fe_src_path: Path) -> ProbeResults:
    """Generic FE probe for nav-constant apps (no routes.config.tsx/Layout.tsx).

    Parses the app shell's NAV constant + view-state switching to build
    route_inventory + menu_items, then probes each view's component file
    (or inline function block) for labels/components via
    ``probe_page_component``.

    Returns:
        ProbeResults with FE sections filled (BE sections empty).
    """
    results = ProbeResults()
    entries = parse_nav_views(fe_src_path)
    if not entries:
        logger.warning(
            "Generic FE probe: no NAV constant found under %s — empty results",
            fe_src_path,
        )
        return results

    # 1. Routes + menu items from the NAV constant
    for e in entries:
        results.route_inventory.append(RouteEntry(
            path=e["path"],
            page_name=e["page_name"],
            component_import=str(e["file"].relative_to(fe_src_path)) if e["file"] else "",
            in_menu=True,
            menu_path=e["label"],
        ))
        results.menu_items.append({
            "key": e["id"],
            "label": e["label"],
            "parent_key": e["group"],
        })

    # 2. Probe each view's elements
    fe_root = fe_src_path.resolve()
    all_labels: List[LabelEntry] = []
    all_components: List[ComponentNode] = []
    for e in entries:
        page_name = e["page_name"]
        probed = False
        if e["file"] is not None:
            # Flat layout: page file sits directly in src/ — do NOT scan
            # siblings (every file would be attributed to every page).
            scan_siblings = e["file"].parent.resolve() != fe_root
            labels, components = probe_page_component(
                e["file"], page_name, fe_src_path, scan_siblings=scan_siblings,
            )
            all_labels.extend(labels)
            all_components.extend(components)
            probed = True
        if e["inline_source"]:
            labels, components = probe_page_component(
                e["app_file"], page_name, fe_src_path,
                scan_siblings=False, content_override=e["inline_source"],
            )
            all_labels.extend(labels)
            all_components.extend(components)
            probed = True
        if not probed:
            logger.debug(
                "Generic FE probe: no component file for view '%s' (page '%s')",
                e["id"], page_name,
            )
            continue

    results.label_registry = all_labels
    results.component_tree = all_components
    logger.info(
        "Generic FE probe: %d views, %d labels, %d components",
        len(entries), len(all_labels), len(all_components),
    )
    return results


def probe_frontend(
    routes_config_path: Path,
    layout_path: Path,
    fe_src_path: Path,
) -> ProbeResults:
    """Complete FE probe: routes + menu + labels + components.

    Args:
        routes_config_path: path to routes.config.tsx
        layout_path: path to Layout.tsx
        fe_src_path: FE src root

    Returns:
        ProbeResults with FE sections filled (BE sections empty).
    """
    results = ProbeResults()

    # 1. Parse routes
    routes, component_imports = parse_routes_config(routes_config_path)
    results.route_inventory = routes
    logger.info("Parsed %d routes from %s", len(routes), routes_config_path.name)

    # 2. Parse menu items
    menu_items = parse_layout_menu(layout_path)
    results.menu_items = menu_items
    logger.info("Parsed %d menu items from %s", len(menu_items), layout_path.name)

    # 3. Mark routes in menu
    mark_routes_in_menu(routes, menu_items)

    # 4. Probe each page component
    routes_dir = routes_config_path.parent
    all_labels: List[LabelEntry] = []
    all_components: List[ComponentNode] = []

    for route in routes:
        if not route.component_import:
            continue
        page_file = _resolve_component_path(route.component_import, routes_dir)
        if not page_file:
            logger.debug("Component file not found for %s: %s", route.page_name, route.component_import)
            continue
        labels, components = probe_page_component(page_file, route.page_name, fe_src_path)
        all_labels.extend(labels)
        all_components.extend(components)

    results.label_registry = all_labels
    results.component_tree = all_components
    logger.info("Probed %d pages: %d labels, %d components",
                len(routes), len(all_labels), len(all_components))

    return results
