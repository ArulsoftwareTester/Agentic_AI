"""Search discovery module — spec §2.1, §3.1-3.7, §6.1.

Discovers search functionality from frontend .tsx source code via Babel AST
parsing, producing a search inventory dict that maps pages to their search
capabilities.

The discovery uses 5 detection patterns (spec §3.1-3.6):
  - Pattern 1: Form.Item + Input/Select (most common in Ant Design)
  - Pattern 2: Input.Search with onSearch
  - Pattern 3: Standalone Input + onChange state setter
  - Pattern 4: SearchPanel/SearchForm/FilterPanel component usage
  - Pattern 5: Target table association (trace onSearch -> Table dataSource)

Babel AST parsing is delegated to search_extractor.mjs (Node.js subprocess)
which loads @babel/parser from the frontend's node_modules via createRequire.
The Python side walks the returned AST dicts to detect search patterns.

Usage (programmatic):
    from semantic_harness._25_search_discovery.search_discoverer import (
        discover_search_inventory,
    )
    inventory = discover_search_inventory(
        frontend_root=Path("CN_Digital_AITesting_MCPPlaywrightWeb"),
        project_name="testing_coworker",
    )

Usage (CLI):
    python -m semantic_harness._25_search_discovery.search_discoverer \\
        --project testing_coworker
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Path to the Node.js AST extractor script (sibling of this module)
_EXTRACTOR_MJS = Path(__file__).parent / "search_extractor.mjs"

# Default frontend root (relative to the CMP project root)
_DEFAULT_FRONTEND_ROOT = (
    Path(__file__).parents[4] / "CN_Digital_AITesting_MCPPlaywrightWeb"
)

# ── Constants ───────────────────────────────────────────────────────────────

# Component names that indicate a search panel (spec §3.4)
_SEARCH_PANEL_NAMES = {
    "SearchPanel", "SearchForm", "FilterPanel", "FilterForm",
}

# Input element types that can be search boxes (spec §3.1)
# Maps JSX tag name -> normalized input_type string
_INPUT_TYPE_MAP = {
    "Input": "text",
    "Input.Search": "search",
    "Input.TextArea": "textarea",
    "Select": "select",
    "AutoComplete": "autocomplete",
}

# State setter name patterns for Pattern 3 (spec §3.3)
_SETTER_KEYWORDS = ("search", "filter", "keyword", "query")

# API call indicators for search type classification (spec §3.5)
_API_CALL_KEYWORDS = ("fetch", "axios", "api.", "request", "query", "getlist", "getpage")

# Button label keywords
_SEARCH_BUTTON_KEYWORDS = ("search", "query", "查询", "搜索")
_RESET_BUTTON_KEYWORDS = ("reset", "clear", "重置", "清空")


# ═══════════════════════════════════════════════════════════════════════════
# AST walking helpers (operate on Babel AST dicts parsed from JSON)
# ═══════════════════════════════════════════════════════════════════════════

def _walk_nodes(node: Any) -> Any:
    """Recursively yield all AST nodes (dicts with a 'type' key) in a Babel AST.

    This is the Python equivalent of @babel/traverse's enter visitor — it yields
    every node in the tree depth-first. Callers filter by node['type'].
    """
    if isinstance(node, dict):
        if "type" in node:
            yield node
        for key, value in node.items():
            if key == "type":
                continue
            yield from _walk_nodes(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_nodes(item)


def _get_jsx_tag_name(name_node: dict) -> str:
    """Extract the tag name from a JSXOpeningElement's name node.

    Handles:
      - JSXIdentifier: <Input> -> "Input"
      - JSXMemberExpression: <Form.Item> -> "Form.Item"
    """
    if not name_node:
        return ""
    t = name_node.get("type")
    if t == "JSXIdentifier":
        return name_node.get("name", "")
    if t == "JSXMemberExpression":
        obj = _get_jsx_tag_name(name_node.get("object", {}))
        prop = name_node.get("property", {}).get("name", "")
        return f"{obj}.{prop}" if obj else prop
    return ""


def _find_jsx_elements(ast: dict, tag_names: set) -> List[dict]:
    """Find all JSXElement nodes whose tag name is in tag_names.

    If `ast` is a JSXElement itself, its subtree is also searched (excluding
    the element itself unless its own tag matches).
    """
    results: List[dict] = []
    for node in _walk_nodes(ast):
        if node.get("type") != "JSXElement":
            continue
        opening = node.get("openingElement", {})
        tag = _get_jsx_tag_name(opening.get("name", {}))
        if tag in tag_names:
            results.append(node)
    return results


def _get_jsx_attributes(opening_element: dict) -> Dict[str, Any]:
    """Extract attributes from a JSXOpeningElement as a dict.

    Returns a dict mapping attribute name -> Python value:
      - String literal -> str
      - Numeric/Boolean literal -> int/bool
      - Identifier (e.g. {handleSearch}) -> str (the name)
      - Member expression (e.g. {api.search}) -> str ("api.search")
      - Expression container with inline function -> "<inline_function>"
      - Boolean attribute (no value) -> True
    """
    attrs: Dict[str, Any] = {}
    for attr in opening_element.get("attributes", []):
        if attr.get("type") != "JSXAttribute":
            continue  # skip JSXSpreadAttribute
        name = attr.get("name", {}).get("name", "")
        if not name:
            continue
        attrs[name] = _get_jsx_attr_value(attr.get("value"))
    return attrs


def _get_jsx_attr_value(value_node: Optional[dict]) -> Any:
    """Extract a Python value from a JSXAttribute value node."""
    if value_node is None:
        return True  # boolean attribute: <Input disabled />
    t = value_node.get("type")
    if t == "StringLiteral":
        return value_node.get("value", "")
    if t == "JSXExpressionContainer":
        return _get_expression_value(value_node.get("expression"))
    if t == "JSXFragment":
        return ""
    return None


def _get_expression_value(expr: Optional[dict]) -> Any:
    """Try to extract a simple value from an expression node.

    For complex expressions (inline functions, JSX, etc.), returns a descriptive
    string so callers can distinguish "no value" from "complex value".
    """
    if expr is None:
        return None
    t = expr.get("type")
    if t in ("StringLiteral", "NumericLiteral", "BooleanLiteral"):
        return expr.get("value")
    if t == "NullLiteral":
        return None
    if t == "Identifier":
        return expr.get("name")
    if t == "MemberExpression":
        obj = _get_expression_value(expr.get("object"))
        prop = expr.get("property", {}).get("name", "")
        if obj and prop:
            return f"{obj}.{prop}"
        return prop or obj
    if t == "ArrowFunctionExpression" or t == "FunctionExpression":
        return "<inline_function>"
    if t == "CallExpression":
        callee = _get_expression_value(expr.get("callee"))
        return f"{callee}()" if callee else "<call>"
    if t == "ObjectExpression":
        return "<object>"
    if t == "ArrayExpression":
        return "<array>"
    return None


def _get_jsx_children(element: dict) -> List[dict]:
    """Get child JSXElement nodes from a JSXElement (direct children only)."""
    children: List[dict] = []
    for child in element.get("children", []):
        if child.get("type") == "JSXElement":
            children.append(child)
    return children


def _get_jsx_text(element: dict) -> str:
    """Extract visible text content from a JSX element's children."""
    texts: List[str] = []
    for child in element.get("children", []):
        t = child.get("type")
        if t == "JSXText":
            val = child.get("value", "").strip()
            if val:
                texts.append(val)
        elif t == "JSXExpressionContainer":
            val = _get_jsx_attr_value(child)
            if val and isinstance(val, str) and not val.startswith("<"):
                texts.append(val)
    return " ".join(texts).strip()


def _find_function_def(ast: dict, name: str) -> Optional[dict]:
    """Find a function definition by name in the AST.

    Supports:
      - FunctionDeclaration: function handleSearch() {...}
      - VariableDeclarator with arrow/function init: const handleSearch = () => {...}
    Returns the function body node (ArrowFunctionExpression / FunctionExpression /
    FunctionDeclaration) or None.
    """
    for node in _walk_nodes(ast):
        t = node.get("type")
        if t == "FunctionDeclaration":
            if node.get("id", {}).get("name") == name:
                return node
        elif t == "VariableDeclarator":
            if node.get("id", {}).get("name") == name:
                init = node.get("init")
                if init and init.get("type") in (
                    "ArrowFunctionExpression", "FunctionExpression",
                ):
                    return init
    return None


def _find_imports(ast: dict) -> Dict[str, str]:
    """Find import declarations: { local_name: source_path }.

    Example: import SearchPanel from './components/SearchPanel/SearchPanel'
    -> { "SearchPanel": "./components/SearchPanel/SearchPanel" }
    """
    imports: Dict[str, str] = {}
    for node in _walk_nodes(ast):
        if node.get("type") != "ImportDeclaration":
            continue
        source = node.get("source", {}).get("value", "")
        for spec in node.get("specifiers", []):
            local = spec.get("local", {}).get("name", "")
            if local:
                imports[local] = source
    return imports


def _extract_handler_name(prop_value: Any) -> Optional[str]:
    """Extract a handler function name from a prop value.

    Returns the function name if the prop is a simple identifier (e.g.
    {handleSearch} -> "handleSearch"), or None for inline functions.
    """
    if not prop_value or not isinstance(prop_value, str):
        return None
    # _get_expression_value returns the identifier name for simple identifiers,
    # or descriptive strings like "<inline_function>" for complex expressions.
    if prop_value.startswith("<"):
        return None
    return prop_value


# ═══════════════════════════════════════════════════════════════════════════
# Pattern 1: Form.Item + Input/Select (spec §3.1)
# ═══════════════════════════════════════════════════════════════════════════

def detect_form_item_search(ast: dict) -> List[dict]:
    """Pattern 1: Form.Item with label + name, child is Input/Select.

    Extracts: label, form_item_name, input_type, placeholder, handler_name.

    The handler_name is traced from the enclosing Form's onFinish/onSubmit prop.

    Detection signal (spec §3.1):
        <Form.Item label="Test Case ID" name="testCaseId">
          <Input placeholder="Test Case ID" />
        </Form.Item>
    """
    search_boxes: List[dict] = []

    # Find all Form elements to get their onFinish handlers
    forms = _find_jsx_elements(ast, {"Form"})
    form_infos: List[Tuple[str, set]] = []  # (handler_name, set of form_item node ids)

    for form in forms:
        form_attrs = _get_jsx_attributes(form.get("openingElement", {}))
        handler = form_attrs.get("onFinish") or form_attrs.get("onSubmit")
        handler_name = _extract_handler_name(handler)
        # Collect Form.Item node ids inside this Form
        inner_items = _find_jsx_elements(form, {"Form.Item"})
        inner_ids = {id(item) for item in inner_items}
        form_infos.append((handler_name, inner_ids))

    # Find all Form.Item elements
    all_form_items = _find_jsx_elements(ast, {"Form.Item"})

    for form_item in all_form_items:
        attrs = _get_jsx_attributes(form_item.get("openingElement", {}))
        label = attrs.get("label")
        name = attrs.get("name")

        if not label or not name:
            continue
        if not isinstance(label, str) or not isinstance(name, str):
            continue

        # Find the enclosing Form's handler
        handler_name: Optional[str] = None
        for form_handler, inner_ids in form_infos:
            if id(form_item) in inner_ids:
                handler_name = form_handler
                break

        # Check children for Input/Select
        children = _get_jsx_children(form_item)
        input_type: Optional[str] = None
        placeholder: str = ""

        for child in children:
            child_tag = _get_jsx_tag_name(
                child.get("openingElement", {}).get("name", {})
            )
            if child_tag in _INPUT_TYPE_MAP:
                input_type = _INPUT_TYPE_MAP[child_tag]
                child_attrs = _get_jsx_attributes(
                    child.get("openingElement", {})
                )
                ph = child_attrs.get("placeholder")
                if ph and isinstance(ph, str):
                    placeholder = ph
                break

        if input_type:
            search_boxes.append({
                "label": label,
                "form_item_name": name,
                "input_type": input_type,
                "placeholder": placeholder,
                "handler_name": handler_name,
                "source_pattern": "form_item",
            })

    return search_boxes


# ═══════════════════════════════════════════════════════════════════════════
# Pattern 2: Input.Search with onSearch (spec §3.2)
# ═══════════════════════════════════════════════════════════════════════════

def detect_input_search(ast: dict) -> List[dict]:
    """Pattern 2: Input.Search with onSearch handler.

    Extracts: label (from placeholder), placeholder, handler_name.

    Detection signal (spec §3.2):
        <Input.Search placeholder="Search by name" onSearch={handleSearch} />
    """
    search_boxes: List[dict] = []
    inputs = _find_jsx_elements(ast, {"Input.Search"})

    for inp in inputs:
        attrs = _get_jsx_attributes(inp.get("openingElement", {}))
        placeholder = attrs.get("placeholder")
        on_search = attrs.get("onSearch")
        handler_name = _extract_handler_name(on_search)

        label = ""
        if placeholder and isinstance(placeholder, str):
            label = placeholder

        search_boxes.append({
            "label": label,
            "form_item_name": None,
            "input_type": "search",
            "placeholder": label,
            "handler_name": handler_name,
            "source_pattern": "input_search",
        })

    return search_boxes


# ═══════════════════════════════════════════════════════════════════════════
# Pattern 3: Standalone Input + onChange Filter (spec §3.3)
# ═══════════════════════════════════════════════════════════════════════════

def detect_standalone_input_filter(ast: dict) -> List[dict]:
    """Pattern 3: Input with onChange calling a search-related state setter.

    Detects <Input onChange={(e) => setFilterKeyword(e.target.value)} /> where
    the setter name contains "filter"/"search"/"keyword"/"query".

    Detection signal (spec §3.3):
        <Input placeholder="Search..."
               onChange={(e) => setFilterKeyword(e.target.value)} />
    """
    search_boxes: List[dict] = []
    inputs = _find_jsx_elements(ast, {"Input"})

    for inp in inputs:
        opening = inp.get("openingElement", {})
        attrs_raw = opening.get("attributes", [])

        on_change_attr: Optional[dict] = None
        placeholder: str = ""

        for attr in attrs_raw:
            if attr.get("type") != "JSXAttribute":
                continue
            attr_name = attr.get("name", {}).get("name", "")
            if attr_name == "onChange":
                on_change_attr = attr
            elif attr_name == "placeholder":
                val = _get_jsx_attr_value(attr.get("value"))
                if val and isinstance(val, str):
                    placeholder = val

        if not on_change_attr:
            continue

        # Extract the setter name from the onChange handler body
        setter_name = _find_setter_in_handler_attr(on_change_attr)
        if not setter_name:
            continue

        # Check if the setter name contains search-related keywords
        setter_lower = setter_name.lower()
        if not any(kw in setter_lower for kw in _SETTER_KEYWORDS):
            continue

        search_boxes.append({
            "label": placeholder,
            "form_item_name": None,
            "input_type": "text",
            "placeholder": placeholder,
            "handler_name": setter_name,
            "source_pattern": "standalone_input",
        })

    # Pattern 3b: raw lowercase <input> with a search-related placeholder.
    # Non-Ant-Design apps (e.g. DealForce's Tailwind UI) use plain HTML
    # inputs whose onChange setters have generic names (setQ) — the
    # placeholder text is the reliable search signal:
    #   <input value={q} onChange={(e) => setQ(e.target.value)}
    #          placeholder="Search RFP name…" />
    raw_inputs = _find_jsx_elements(ast, {"input"})
    for inp in raw_inputs:
        opening = inp.get("openingElement", {})
        placeholder = ""
        for attr in opening.get("attributes", []):
            if (
                attr.get("type") == "JSXAttribute"
                and attr.get("name", {}).get("name", "") == "placeholder"
            ):
                val = _get_jsx_attr_value(attr.get("value"))
                if val and isinstance(val, str):
                    placeholder = val
                    break
        if not placeholder:
            continue
        if not any(kw in placeholder.lower() for kw in _SETTER_KEYWORDS):
            continue
        search_boxes.append({
            "label": placeholder,
            "form_item_name": None,
            "input_type": "text",
            "placeholder": placeholder,
            "handler_name": None,
            "source_pattern": "raw_input_placeholder",
        })

    return search_boxes


def _find_setter_in_handler_attr(attr_node: dict) -> Optional[str]:
    """Find a state setter call (setXxx) inside an onChange handler attribute.

    Looks for CallExpression nodes where the callee is an Identifier starting
    with "set" (e.g., setFilterKeyword, setSearchQuery).
    """
    value = attr_node.get("value")
    if not value:
        return None

    # Get the function body
    fn_body: Optional[dict] = None
    if value.get("type") == "JSXExpressionContainer":
        expr = value.get("expression")
        if expr and expr.get("type") in (
            "ArrowFunctionExpression", "FunctionExpression",
        ):
            fn_body = expr.get("body")

    if not fn_body:
        return None

    # Walk the body for CallExpression with setter name
    for node in _walk_nodes(fn_body):
        if node.get("type") != "CallExpression":
            continue
        callee = node.get("callee", {})
        if callee.get("type") == "Identifier":
            name = callee.get("name", "")
            if name.startswith("set") and len(name) > 3:
                return name

    return None


# ═══════════════════════════════════════════════════════════════════════════
# Pattern 4: SearchPanel Component Convention (spec §3.4)
# ═══════════════════════════════════════════════════════════════════════════

def detect_search_panel_component(ast: dict) -> Optional[dict]:
    """Pattern 4: SearchPanel/SearchForm/FilterPanel component usage.

    Returns dict with component_name, handler_name, has_reset — or None.

    Detection signal (spec §3.4):
        <SearchPanel onSearch={handleSearch} onReset={handleReset} />
    """
    for node in _walk_nodes(ast):
        if node.get("type") != "JSXElement":
            continue
        tag = _get_jsx_tag_name(node.get("openingElement", {}).get("name", {}))
        if tag not in _SEARCH_PANEL_NAMES:
            continue

        attrs = _get_jsx_attributes(node.get("openingElement", {}))
        handler = (
            attrs.get("onSearch")
            or attrs.get("onFilter")
            or attrs.get("onFinish")
            or attrs.get("onSubmit")
        )
        handler_name = _extract_handler_name(handler)

        return {
            "component_name": tag,
            "handler_name": handler_name,
            "has_reset": bool(
                attrs.get("onReset") or attrs.get("onClear")
            ),
        }

    return None


# ═══════════════════════════════════════════════════════════════════════════
# Pattern 5: Target Table Association (spec §3.6)
# ═══════════════════════════════════════════════════════════════════════════

def associate_target_table(handler_name: Optional[str], ast: dict) -> Optional[str]:
    """Pattern 5: trace onSearch handler -> Table dataSource -> target_table_id.

    Extraction steps (spec §3.6):
      1. Find the handler function definition
      2. Walk its body for API calls (-> api type) or state setters (-> client_filter)
      3. Find <Table> elements whose dataSource prop matches the traced variable
      4. Extract target_table_id from Table id/name/rowKey props

    Fallback: if only one Table in the file, use it. If no Table, return None.
    """
    tables = _find_jsx_elements(ast, {"Table"})

    if not tables:
        return None

    # If no handler name, fall back to single-table heuristic
    if not handler_name:
        if len(tables) == 1:
            return _extract_table_id(tables[0])
        # Multiple tables, no handler — cannot determine
        return None

    # Find the handler function definition
    handler_node = _find_function_def(ast, handler_name)

    if handler_node:
        # Collect state setters called in the handler body
        state_vars: set = set()
        for node in _walk_nodes(handler_node):
            if node.get("type") == "CallExpression":
                callee = node.get("callee", {})
                if callee.get("type") == "Identifier":
                    name = callee.get("name", "")
                    if name.startswith("set") and len(name) > 3:
                        # setFilteredData -> filteredData
                        state_vars.add(name[3].lower() + name[4:])

        # Try to match Table dataSource to a state variable
        for table in tables:
            table_attrs = _get_jsx_attributes(
                table.get("openingElement", {})
            )
            ds = table_attrs.get("dataSource")
            if ds and isinstance(ds, str):
                ds_lower = ds.lower()
                for var in state_vars:
                    if var.lower() == ds_lower:
                        return _extract_table_id(table)

    # Fallback: if only one Table, use it
    if len(tables) == 1:
        return _extract_table_id(tables[0])

    # Multiple tables, couldn't match — try to find a Table with an id/name
    for table in tables:
        table_id = _extract_table_id(table)
        if table_id:
            return table_id

    return None


def _extract_table_id(table_node: dict) -> Optional[str]:
    """Extract target_table_id from a Table JSX element.

    Priority (spec §3.6):
      1. Table id prop
      2. Table name prop
      3. Table rowKey prop (prefixed with "table_rowkey_")
    """
    attrs = _get_jsx_attributes(table_node.get("openingElement", {}))

    # Try id prop
    table_id = attrs.get("id")
    if table_id and isinstance(table_id, str) and not table_id.startswith("<"):
        return table_id

    # Try name prop
    name = attrs.get("name")
    if name and isinstance(name, str) and not name.startswith("<"):
        return name

    # Try rowKey as fallback identifier (only string values, not inline functions)
    row_key = attrs.get("rowKey")
    if row_key and isinstance(row_key, str) and not row_key.startswith("<"):
        return f"table_rowkey_{row_key}"

    return None


# ═══════════════════════════════════════════════════════════════════════════
# Search Type Classification (spec §3.5)
# ═══════════════════════════════════════════════════════════════════════════

def classify_search_type(handler_name: Optional[str], ast: dict) -> str:
    """Classify search type: api / client_filter / unknown (spec §3.5).

    | Type          | Detection                                  |
    |---------------|--------------------------------------------|
    | api           | onSearch handler calls fetch/axios/API     |
    | client_filter | onSearch/onChange sets state, .filter()    |
    | unknown       | Cannot determine (execution treats as api) |
    """
    if not handler_name:
        return "unknown"

    # If the handler is a state setter (Pattern 3), check for .filter() in file
    if handler_name.startswith("set") and len(handler_name) > 3:
        for node in _walk_nodes(ast):
            if node.get("type") != "CallExpression":
                continue
            callee = node.get("callee", {})
            if callee.get("type") == "MemberExpression":
                prop = callee.get("property", {}).get("name", "")
                if prop == "filter":
                    return "client_filter"
        return "unknown"

    # Find the handler function definition and check its body
    handler_node = _find_function_def(ast, handler_name)
    if not handler_node:
        return "unknown"

    has_api_call = False
    has_filter_call = False

    for node in _walk_nodes(handler_node):
        if node.get("type") != "CallExpression":
            continue
        callee = node.get("callee", {})
        callee_str = _get_expression_value(callee)

        if callee_str and isinstance(callee_str, str):
            callee_lower = callee_str.lower()
            if any(kw in callee_lower for kw in _API_CALL_KEYWORDS):
                has_api_call = True
            if ".filter" in callee_lower:
                has_filter_call = True

    if has_api_call:
        return "api"
    if has_filter_call:
        return "client_filter"
    return "unknown"


# ═══════════════════════════════════════════════════════════════════════════
# Multi-Search-Box Selection Strategy (spec §3.7)
# ═══════════════════════════════════════════════════════════════════════════

def select_search_box(
    search_boxes: List[dict], target_field: str
) -> Optional[dict]:
    """Select the best search box for a target field (spec §3.7).

    Selection priority (highest to lowest):
      1. Field match: searchable_fields contains the target field name
      2. Wildcard match: searchable_fields contains ["*"]
      3. Label heuristic: label contains Search/搜索/Filter/Keyword
      4. First available: use the first search box in the list

    Example:
        Page: TestSuite
        Search boxes:
          sb_1: label="Test Case ID", searchable_fields=["testCaseId"]
          sb_2: label="Test Case Name", searchable_fields=["testCaseName"]

        select_search_box(boxes, "testCaseName")  -> sb_2 (field match)
        select_search_box(boxes, "unknown")       -> sb_1 (first available)
    """
    if not search_boxes:
        return None

    target_lower = target_field.lower()

    # 1. Field match
    for box in search_boxes:
        fields = box.get("searchable_fields", [])
        if any(f.lower() == target_lower for f in fields):
            return box

    # 2. Wildcard match
    for box in search_boxes:
        fields = box.get("searchable_fields", [])
        if "*" in fields:
            return box

    # 3. Label heuristic
    for box in search_boxes:
        label = (box.get("label") or "").lower()
        if any(kw in label for kw in ("search", "搜索", "filter", "keyword")):
            return box

    # 4. First available
    return search_boxes[0]


# ═══════════════════════════════════════════════════════════════════════════
# Button label extraction
# ═══════════════════════════════════════════════════════════════════════════

def _find_button_labels(ast: dict) -> Tuple[str, str]:
    """Find search and reset button labels from Button elements in the AST.

    Looks for Button JSX elements and checks their text content against
    search/reset keywords. Returns (search_label, reset_label).
    """
    search_label = "Search"
    reset_label = "Reset"

    buttons = _find_jsx_elements(ast, {"Button"})
    for btn in buttons:
        text = _get_jsx_text(btn)
        if not text:
            continue
        text_lower = text.lower()
        if any(kw in text_lower for kw in _SEARCH_BUTTON_KEYWORDS):
            search_label = text
        elif any(kw in text_lower for kw in _RESET_BUTTON_KEYWORDS):
            reset_label = text

    return search_label, reset_label


# ═══════════════════════════════════════════════════════════════════════════
# Import path resolution
# ═══════════════════════════════════════════════════════════════════════════

def _resolve_import_to_file(
    import_path: str, importing_rel_path: str, pages_src: Path
) -> str:
    """Resolve a relative import path to a file path with extension.

    Tries common extensions (.tsx, .ts, /index.tsx, /index.ts) and returns
    the first existing file path. Falls back to .tsx.
    """
    if not import_path.startswith("."):
        return import_path  # absolute import (e.g. from node_modules)

    importing_dir = Path(importing_rel_path).parent
    resolved = importing_dir / import_path
    normalized = str(resolved).replace("\\", "/")

    # Try common extensions
    candidates = [
        (resolved.with_suffix(".tsx"), ".tsx"),
        (resolved.with_suffix(".ts"), ".ts"),
        (resolved / "index.tsx", "/index.tsx"),
        (resolved / "index.ts", "/index.ts"),
    ]

    for candidate, _suffix in candidates:
        full_path = pages_src / candidate
        if full_path.exists():
            return str(candidate).replace("\\", "/")

    # Default to .tsx
    return str(resolved.with_suffix(".tsx")).replace("\\", "/")


# ═══════════════════════════════════════════════════════════════════════════
# Page name derivation
# ═══════════════════════════════════════════════════════════════════════════

def _derive_page_name(rel_path: str, flat_layout: bool = False) -> str:
    """Derive a page name from a relative file path under the scan root.

    Nested layout (scan root = src/pages/, flat_layout=False): the first
    directory segment is used as the page name:
      "TestSuite/index.tsx"                              -> "TestSuite"
      "TestSuite/List.tsx"                               -> "TestSuite"
      "TestSuite/components/SearchPanel/SearchPanel.tsx" -> "TestSuite"
      "Home/index.tsx"                                   -> "Home"

    Flat layout (scan root = src/, flat_layout=True): each root-level file is
    itself a page component, so the file name stem is used:
      "Dashboard.tsx"                                   -> "Dashboard"
      "Historical.tsx"                                  -> "Historical"
    """
    normalized = rel_path.replace("\\", "/")
    if flat_layout:
        return Path(normalized).stem
    parts = normalized.split("/")
    if not parts or not parts[0]:
        return ""
    return parts[0]


# ═══════════════════════════════════════════════════════════════════════════
# Node.js extractor subprocess
# ═══════════════════════════════════════════════════════════════════════════

def _run_extractor(frontend_root: Path, pages_src: Path) -> dict:
    """Run the search_extractor.mjs Node.js script via subprocess.

    Returns the parsed JSON output. If Node.js is unavailable or the script
    fails, returns an empty result dict ({"files": []}).
    """
    if not _EXTRACTOR_MJS.exists():
        logger.error("search_extractor.mjs not found at %s", _EXTRACTOR_MJS)
        return {"files": []}

    # Use a temp file for the JSON output (ASTs can be large)
    with tempfile.NamedTemporaryFile(
        suffix=".json", delete=False, mode="w"
    ) as tmp:
        tmp_path = Path(tmp.name)

    try:
        cmd = [
            "node", str(_EXTRACTOR_MJS),
            str(frontend_root), str(pages_src), str(tmp_path),
        ]
        logger.info("Running search extractor: %s", " ".join(cmd))
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            cwd=str(frontend_root),
        )
        if result.returncode != 0:
            logger.error(
                "Search extractor failed (exit %d): %s",
                result.returncode, result.stderr,
            )
            return {"files": []}

        # Log progress info (extractor writes progress to stderr)
        if result.stderr:
            for line in result.stderr.strip().split("\n"):
                logger.info("[search_extractor] %s", line)

        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            logger.error("Search extractor produced no output file")
            return {"files": []}

        return json.loads(tmp_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.error(
            "Node.js (node) not found on PATH — skipping search discovery"
        )
        return {"files": []}
    except subprocess.TimeoutExpired:
        logger.error("Search extractor timed out after 5 minutes")
        return {"files": []}
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════════════════
# Element Registry table_id integration (spec Task 4)
# ═══════════════════════════════════════════════════════════════════════════

def _load_element_registry(
    element_registry_path: Optional[Path],
) -> Dict[str, Dict[str, List[str]]]:
    """Load element_registry.json and group table_column entries by page/table.

    Spec Task 4: search_discoverer reads element_registry's table_id (set by
    fe_probe._compute_table_id) to match search boxes to their target table,
    eliminating the 50+ "Could not determine target table" warnings.

    The element_registry.json schema (from element_registry_builder.py) has one
    entry per interactable element. table_column entries carry a ``table_id``
    field that identifies the parent <Table> component. For legacy registries
    generated before Task 1, ``table_id`` may be missing — we fall back to the
    ``container`` field (which holds the parent table component name).

    Args:
        element_registry_path: Path to element_registry.json, or None.

    Returns:
        Dict mapping page_name -> {table_id -> [column_label, ...]}.
        Empty dict if path is None, file is missing, or parse fails.
    """
    if element_registry_path is None or not element_registry_path.exists():
        return {}
    try:
        data = json.loads(element_registry_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "Failed to load element_registry.json (%s) — falling back to "
            "AST-based table association",
            exc,
        )
        return {}

    if not isinstance(data, list):
        logger.warning(
            "element_registry.json is not a list — falling back to AST-based "
            "table association"
        )
        return {}

    page_to_tables: Dict[str, Dict[str, List[str]]] = {}
    for entry in data:
        if not isinstance(entry, dict):
            continue
        if entry.get("element_type") != "table_column":
            continue
        page = entry.get("page", "")
        if not page:
            continue
        # table_id is the canonical identifier (Task 1). Fall back to container
        # for legacy registries that predate the table_id field.
        table_id = entry.get("table_id") or entry.get("container") or ""
        if not table_id:
            continue
        label = entry.get("label", "")
        page_to_tables.setdefault(page, {}).setdefault(table_id, []).append(label)

    return page_to_tables


def _normalize_label(text: str) -> str:
    """Normalize a label for similarity comparison.

    Lowercases, strips, and collapses internal whitespace so that
    "Test Case ID" and "test  case id" compare equal.
    """
    return " ".join(text.lower().split())


def _match_table_via_registry(
    search_box_label: str,
    search_box_placeholder: str,
    page_tables: Dict[str, List[str]],
) -> Optional[str]:
    """Match a search box to a target table_id using element_registry data.

    Strategy (spec Task 4):
      1. If the page has only one table → return its table_id.
      2. If the page has multiple tables → pick the table whose column labels
         best match the search box's label/placeholder (label similarity).
      3. If the page has no tables → return None (caller falls back to AST
         Pattern 5 or logs the "Could not determine" warning).

    Label similarity scoring (per table):
      - +10 for each exact match between a normalized search-box term
        (label or placeholder) and a normalized column label.
      - +5 for each substring match (box term contains a column label or
        vice versa).
      - Tie-breaker: +0.01 per column (prefer larger/primary tables).

    If every table scores 0 (no label overlap), the largest table is returned
    as a best-guess match so the caller does not emit a spurious warning.

    Args:
        search_box_label: the search box's label (may be empty).
        search_box_placeholder: the search box's placeholder (may be empty).
        page_tables: dict mapping table_id -> list of column labels.

    Returns:
        target_table_id, or None if page_tables is empty.
    """
    if not page_tables:
        return None

    # Strategy 1: single table on the page
    if len(page_tables) == 1:
        return next(iter(page_tables))

    # Strategy 2: multi-table — score by label similarity
    box_terms = {
        _normalize_label(search_box_label),
        _normalize_label(search_box_placeholder),
    }
    box_terms.discard("")

    best_table_id: Optional[str] = None
    best_score = -1.0

    for table_id, column_labels in page_tables.items():
        normalized_cols = [
            _normalize_label(c) for c in column_labels if c
        ]
        score = 0.0
        for term in box_terms:
            if not term:
                continue
            # Exact match → highest score
            if term in normalized_cols:
                score += 10.0
                continue
            # Substring match → medium score
            for col in normalized_cols:
                if not col:
                    continue
                if term in col or col in term:
                    score += 5.0
                    break
        # Tie-breaker: prefer larger tables (primary table over lookup tables)
        score += len(column_labels) * 0.01
        if score > best_score:
            best_score = score
            best_table_id = table_id

    return best_table_id


# ═══════════════════════════════════════════════════════════════════════════
# Main entry point (spec §2.1, §6.1)
# ═══════════════════════════════════════════════════════════════════════════

def discover_search_inventory(
    frontend_root: Path,
    project_name: str,
    element_registry_path: Optional[Path] = None,
) -> dict:
    """Discover search inventory from frontend source code.

    Walks all .tsx files under src/pages/ (nested layout, e.g.
    testing_coworker), or — when src/pages/ does not exist — under src/
    directly (flat layout, e.g. DealForce, where page components live at
    src/*.tsx with no pages/ subdirectory). Runs the 4 detection patterns
    on each file, associates target tables (Pattern 5), and returns a
    search inventory dict per spec §2.1 schema. In flat layout the page
    name is the root-level file name stem (e.g. "Dashboard.tsx" ->
    "Dashboard"); in nested layout it is the first directory segment under
    src/pages/ (e.g. "TestSuite/index.tsx" -> "TestSuite").

    Args:
        frontend_root: Path to the frontend repo root (containing node_modules
            and src/). Babel is loaded from this path's node_modules. When
            the path has no src/ subdir it is treated as the source dir
            itself (scanned directly).
        project_name: Project name (e.g. "testing_coworker").
        element_registry_path: Optional path to element_registry.json (spec
            Task 4). When provided and the file exists, search boxes are
            matched to their target table via the registry's ``table_id``
            field (preferred over the AST-based Pattern 5 heuristic). When
            None or missing, falls back to Pattern 5.

    Returns:
        Search inventory dict with schema:
        {
            "project": "<project_name>",
            "pages": {
                "<PageName>": {
                    "has_search": true/false,
                    "search_boxes": [...],
                    "search_panel_component": "SearchPanel",  # optional
                    "search_panel_file": "..."                 # optional
                },
                ...
            }
        }

    Fallback behavior:
        - Page with no search patterns -> has_search: false
        - src/pages/ missing -> flat fallback scan of src/ (+ INFO log)
        - target_table_id cannot be determined (registry + Pattern 5 both
          fail) -> null + WARNING log
        - AST parse failure -> WARNING + skip file
        - Node.js unavailable -> empty inventory with all pages has_search: false
    """
    frontend_root = Path(frontend_root).resolve()
    pages_src = frontend_root / "src" / "pages"

    # ── Scan root resolution ────────────────────────────────────────────
    # Nested layout (e.g. testing_coworker): every page lives in its own
    # directory under src/pages/. Flat layout (e.g. DealForce): page
    # components live directly under src/ with no pages/ subdirectory —
    # fall back to scanning the src/ directory itself. When frontend_root
    # already IS the source directory (no src/ subdir), scan it directly.
    if pages_src.is_dir():
        scan_root = pages_src
        flat_layout = False
    else:
        src_dir = frontend_root / "src"
        scan_root = src_dir if src_dir.is_dir() else frontend_root
        flat_layout = True
        logger.info(
            "pages/ subdirectory not found; falling back to flat scan of %s",
            scan_root,
        )

    # Spec Task 4: load element_registry.json (if available) so we can match
    # search boxes to target tables via the registry's table_id field. This
    # is preferred over the AST-based Pattern 5 heuristic because table_id is
    # a stable identifier computed by fe_probe._compute_table_id.
    page_to_tables = _load_element_registry(element_registry_path)
    if page_to_tables:
        logger.info(
            "element_registry loaded: %d page(s) with table column data",
            len(page_to_tables),
        )

    # Run the Node.js AST extractor
    raw = _run_extractor(frontend_root, scan_root)

    inventory: Dict[str, Any] = {"project": project_name, "pages": {}}

    for file_info in raw.get("files", []):
        rel_path = file_info.get("path", "")

        # Flat layout: only root-level files are page components — files
        # in subdirectories (shared components, hooks, utils) are not pages.
        if flat_layout and "/" in rel_path.replace("\\", "/"):
            continue

        page_name = _derive_page_name(rel_path, flat_layout=flat_layout)

        if not page_name:
            continue

        # Initialize page entry if not exists
        if page_name not in inventory["pages"]:
            inventory["pages"][page_name] = {
                "has_search": False,
                "search_boxes": [],
            }

        page_entry = inventory["pages"][page_name]

        # Skip if no search keywords (page stays has_search: false)
        if not file_info.get("has_search_keywords"):
            continue

        # Check for AST parse failure
        ast = file_info.get("ast")
        if ast is None:
            logger.warning(
                "AST parse failed for %s — skipping file", rel_path
            )
            continue

        # ── Run detection patterns ──────────────────────────────────────

        boxes: List[dict] = []
        boxes.extend(detect_form_item_search(ast))
        boxes.extend(detect_input_search(ast))
        boxes.extend(detect_standalone_input_filter(ast))

        # Pattern 4: SearchPanel component usage
        panel_info = detect_search_panel_component(ast)
        if panel_info:
            page_entry["search_panel_component"] = panel_info["component_name"]
            # Find the import path for the SearchPanel component
            imports = _find_imports(ast)
            comp_name = panel_info["component_name"]
            if comp_name in imports:
                resolved = _resolve_import_to_file(
                    imports[comp_name], rel_path, scan_root
                )
                page_entry["search_panel_file"] = resolved

        # ── Deduplicate search boxes ────────────────────────────────────
        # A Form.Item with Input.Search child could be detected by both
        # Pattern 1 and Pattern 2. Deduplicate by (label, form_item_name).
        seen_keys: set = set()
        unique_boxes: List[dict] = []
        for box in boxes:
            key = (box.get("label", ""), box.get("form_item_name") or "")
            if key in seen_keys:
                continue
            seen_keys.add(key)
            unique_boxes.append(box)
        boxes = unique_boxes

        # ── Enrich each search box ──────────────────────────────────────
        # Find button labels (shared across all boxes in the file)
        search_btn_label, reset_btn_label = _find_button_labels(ast)

        for box in boxes:
            handler_name = box.get("handler_name")

            # Classify search type (spec §3.5)
            box["search_type"] = classify_search_type(handler_name, ast)

            # Set searchable_fields
            if box.get("form_item_name"):
                box["searchable_fields"] = [box["form_item_name"]]
            else:
                box["searchable_fields"] = ["*"]

            # Associate target table:
            #   1. Spec Task 4 — try element_registry table_id (preferred,
            #      stable identifier from fe_probe._compute_table_id).
            #   2. Fall back to AST-based Pattern 5 (trace onSearch handler
            #      → Table dataSource).
            #   3. If both fail, target_table_id stays None + WARNING.
            target_table: Optional[str] = None
            page_tables = page_to_tables.get(page_name, {})
            if page_tables:
                target_table = _match_table_via_registry(
                    box.get("label", ""),
                    box.get("placeholder", ""),
                    page_tables,
                )
            if not target_table:
                target_table = associate_target_table(handler_name, ast)
            if target_table:
                box["target_table_id"] = target_table
            else:
                box["target_table_id"] = None
                logger.warning(
                    "Could not determine target table for search box "
                    "'%s' on page '%s' — using generic table locator",
                    box.get("label", ""), page_name,
                )

            # Set button labels
            box["search_button_label"] = search_btn_label
            box["reset_button_label"] = reset_btn_label

            # Assign stable ID within the page
            box_id = f"sb_{len(page_entry['search_boxes']) + 1}"
            box["id"] = box_id

            # Reorder keys to match spec §2.1 schema
            ordered_box = {
                "id": box["id"],
                "label": box.get("label", ""),
                "form_item_name": box.get("form_item_name"),
                "input_type": box.get("input_type", "text"),
                "placeholder": box.get("placeholder", ""),
                "target_table_id": box.get("target_table_id"),
                "searchable_fields": box.get("searchable_fields", []),
                "search_type": box.get("search_type", "unknown"),
                "search_button_label": box.get("search_button_label", "Search"),
                "reset_button_label": box.get("reset_button_label", "Reset"),
            }
            page_entry["search_boxes"].append(ordered_box)

        if page_entry["search_boxes"]:
            page_entry["has_search"] = True

    # Log summary
    total_pages = len(inventory["pages"])
    pages_with_search = sum(
        1 for p in inventory["pages"].values() if p.get("has_search")
    )
    total_boxes = sum(
        len(p.get("search_boxes", []))
        for p in inventory["pages"].values()
    )
    logger.info(
        "Search discovery: %d pages (%d with search), %d search boxes total",
        total_pages, pages_with_search, total_boxes,
    )

    return inventory


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

def _main_cli() -> int:
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )

    parser = argparse.ArgumentParser(
        description="Search discovery module (spec §6.1) — discovers search "
                    "functionality from frontend .tsx source code",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. testing_coworker)",
    )
    parser.add_argument(
        "--frontend-root",
        help="Override frontend root path (default: auto-detected)",
    )
    parser.add_argument(
        "--output",
        help="Output JSON file path (default: stdout)",
    )
    args = parser.parse_args()

    frontend_root = (
        Path(args.frontend_root) if args.frontend_root else _DEFAULT_FRONTEND_ROOT
    )

    inventory = discover_search_inventory(frontend_root, args.project)

    output_json = json.dumps(inventory, indent=2, ensure_ascii=False)

    if args.output:
        Path(args.output).write_text(output_json, encoding="utf-8")
        print(f"Wrote {args.output}", file=sys.stderr)
    else:
        print(output_json)

    return 0


if __name__ == "__main__":
    sys.exit(_main_cli())
