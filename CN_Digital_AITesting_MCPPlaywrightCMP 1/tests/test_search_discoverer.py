"""Unit tests for search_discoverer.py — spec §3.1-3.7.

Tests cover all 5 detection patterns + search type classification +
multi-search-box selection + fallback behavior, using mock Babel AST
dicts (no Node.js subprocess invoked).

Test matrix (spec tasks.md SubTask 2.1-2.9):
    1. Pattern 1: Form.Item + Input (spec §3.1)
    2. Pattern 2: Input.Search with onSearch (spec §3.2)
    3. Pattern 3: Standalone Input + onChange filter (spec §3.3)
    4. Pattern 4: SearchPanel component (spec §3.4)
    5. Pattern 5: Target table association (spec §3.6)
    6. Search type classification: api / client_filter / unknown (spec §3.5)
    7. Multi-search-box selection priority (spec §3.7)
    8. Page without search → has_search: false
    9. Cross-project patterns (oneforma / flow / centrifuge_pricing / intune / ups)
"""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure scripts/ is on sys.path so semantic_harness.* imports resolve.
# (Top-level tests/ does not have the semantic_harness/conftest.py path setup.)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._25_search_discovery.search_discoverer import (
    associate_target_table,
    classify_search_type,
    detect_form_item_search,
    detect_input_search,
    detect_search_panel_component,
    detect_standalone_input_filter,
    select_search_box,
)


# ═══════════════════════════════════════════════════════════════════════════
# AST mock helpers — build Babel AST dict fragments matching the structure
# produced by search_extractor.mjs (Node.js).
# ═══════════════════════════════════════════════════════════════════════════

def _ident(name: str) -> dict:
    """JSXIdentifier node (used as a tag name)."""
    return {"type": "JSXIdentifier", "name": name}


def _ident_expr(name: str) -> dict:
    """Identifier expression node (used in expression contexts)."""
    return {"type": "Identifier", "name": name}


def _jsx_member(obj: str, prop: str) -> dict:
    """JSXMemberExpression tag: <Form.Item> or <Input.Search>."""
    return {
        "type": "JSXMemberExpression",
        "object": {"type": "JSXIdentifier", "name": obj},
        "property": {"type": "JSXIdentifier", "name": prop},
    }


def _str_lit(value: str) -> dict:
    """StringLiteral node."""
    return {"type": "StringLiteral", "value": value}


def _jsx_attr_str(name: str, value: str) -> dict:
    """JSXAttribute with string literal value: label="Test"."""
    return {
        "type": "JSXAttribute",
        "name": {"type": "JSXIdentifier", "name": name},
        "value": _str_lit(value),
    }


def _jsx_attr_expr(name: str, expr: dict) -> dict:
    """JSXAttribute with expression container: onSearch={expr}."""
    return {
        "type": "JSXAttribute",
        "name": {"type": "JSXIdentifier", "name": name},
        "value": {"type": "JSXExpressionContainer", "expression": expr},
    }


def _jsx_attr_ident(name: str, ident_name: str) -> dict:
    """JSXAttribute with identifier: onSearch={handleSearch}."""
    return _jsx_attr_expr(name, _ident_expr(ident_name))


def _jsx_element(
    tag_name_node: dict,
    attributes: list | None = None,
    children: list | None = None,
) -> dict:
    """JSXElement with the given tag name node, attributes, and children."""
    return {
        "type": "JSXElement",
        "openingElement": {
            "type": "JSXOpeningElement",
            "name": tag_name_node,
            "attributes": attributes or [],
            "selfClosing": not children,
        },
        "children": children or [],
    }


def _jsx_simple(tag: str, attributes=None, children=None) -> dict:
    """JSXElement with a simple JSXIdentifier tag name."""
    return _jsx_element(_ident(tag), attributes, children)


def _arrow_fn(body: dict, params: list | None = None) -> dict:
    """ArrowFunctionExpression."""
    return {
        "type": "ArrowFunctionExpression",
        "params": params or [],
        "body": body,
    }


def _call(callee: dict, args: list | None = None) -> dict:
    """CallExpression."""
    return {
        "type": "CallExpression",
        "callee": callee,
        "arguments": args or [],
    }


def _member_expr(obj: dict, prop_name: str) -> dict:
    """MemberExpression: obj.prop_name."""
    return {
        "type": "MemberExpression",
        "object": obj,
        "property": {"type": "Identifier", "name": prop_name},
    }


def _var_declarator(name: str, init: dict) -> dict:
    """VariableDeclarator: const name = init."""
    return {
        "type": "VariableDeclarator",
        "id": {"type": "Identifier", "name": name},
        "init": init,
    }


def _make_ast(*body_nodes: dict) -> dict:
    """Create a minimal Program AST containing the given body nodes."""
    return {"type": "Program", "body": list(body_nodes)}


# ═══════════════════════════════════════════════════════════════════════════
# Test 1: Pattern 1 — Form.Item + Input (spec §3.1)
# ═══════════════════════════════════════════════════════════════════════════

class TestPattern1FormItemSearch:
    """Pattern 1: Form.Item with label + name, child is Input/Select."""

    def test_basic_form_item_with_input(self):
        """<Form.Item label="Test Case ID" name="testCaseId"><Input /></Form.Item>"""
        input_el = _jsx_simple("Input", [_jsx_attr_str("placeholder", "Test Case ID")])
        form_item = _jsx_element(
            _jsx_member("Form", "Item"),
            [_jsx_attr_str("label", "Test Case ID"),
             _jsx_attr_str("name", "testCaseId")],
            [input_el],
        )
        ast = _make_ast(form_item)

        boxes = detect_form_item_search(ast)
        assert len(boxes) == 1
        box = boxes[0]
        assert box["label"] == "Test Case ID"
        assert box["form_item_name"] == "testCaseId"
        assert box["input_type"] == "text"
        assert box["placeholder"] == "Test Case ID"
        assert box["handler_name"] is None  # no enclosing Form
        assert box["source_pattern"] == "form_item"

    def test_form_item_with_select_child(self):
        """Form.Item with Select child → input_type='select'."""
        select_el = _jsx_simple("Select", [_jsx_attr_str("placeholder", "Choose status")])
        form_item = _jsx_element(
            _jsx_member("Form", "Item"),
            [_jsx_attr_str("label", "Status"), _jsx_attr_str("name", "status")],
            [select_el],
        )
        ast = _make_ast(form_item)

        boxes = detect_form_item_search(ast)
        assert len(boxes) == 1
        assert boxes[0]["input_type"] == "select"

    def test_form_item_inside_form_traces_handler(self):
        """Form.Item inside <Form onFinish={handleSubmit}> → handler traced."""
        input_el = _jsx_simple("Input", [_jsx_attr_str("placeholder", "Test Case ID")])
        form_item = _jsx_element(
            _jsx_member("Form", "Item"),
            [_jsx_attr_str("label", "Test Case ID"),
             _jsx_attr_str("name", "testCaseId")],
            [input_el],
        )
        form = _jsx_element(
            _ident("Form"),
            [_jsx_attr_ident("onFinish", "handleSubmit")],
            [form_item],
        )
        ast = _make_ast(form)

        boxes = detect_form_item_search(ast)
        assert len(boxes) == 1
        assert boxes[0]["handler_name"] == "handleSubmit"

    def test_form_item_without_label_skipped(self):
        """Form.Item without label → skipped."""
        input_el = _jsx_simple("Input")
        form_item = _jsx_element(
            _jsx_member("Form", "Item"),
            [_jsx_attr_str("name", "testCaseId")],  # no label
            [input_el],
        )
        ast = _make_ast(form_item)

        assert detect_form_item_search(ast) == []

    def test_form_item_without_name_skipped(self):
        """Form.Item without name → skipped."""
        input_el = _jsx_simple("Input")
        form_item = _jsx_element(
            _jsx_member("Form", "Item"),
            [_jsx_attr_str("label", "Test Case ID")],  # no name
            [input_el],
        )
        ast = _make_ast(form_item)

        assert detect_form_item_search(ast) == []

    def test_form_item_without_input_child_skipped(self):
        """Form.Item with non-input child → skipped (no input_type detected)."""
        div_el = _jsx_simple("div")
        form_item = _jsx_element(
            _jsx_member("Form", "Item"),
            [_jsx_attr_str("label", "Test"), _jsx_attr_str("name", "test")],
            [div_el],
        )
        ast = _make_ast(form_item)

        assert detect_form_item_search(ast) == []


# ═══════════════════════════════════════════════════════════════════════════
# Test 2: Pattern 2 — Input.Search with onSearch (spec §3.2)
# ═══════════════════════════════════════════════════════════════════════════

class TestPattern2InputSearch:
    """Pattern 2: Input.Search with onSearch handler."""

    def test_basic_input_search(self):
        """<Input.Search placeholder="Search by name" onSearch={handleSearch} />"""
        inp = _jsx_element(
            _jsx_member("Input", "Search"),
            [_jsx_attr_str("placeholder", "Search by name"),
             _jsx_attr_ident("onSearch", "handleSearch")],
        )
        ast = _make_ast(inp)

        boxes = detect_input_search(ast)
        assert len(boxes) == 1
        box = boxes[0]
        assert box["label"] == "Search by name"
        assert box["form_item_name"] is None
        assert box["input_type"] == "search"
        assert box["placeholder"] == "Search by name"
        assert box["handler_name"] == "handleSearch"
        assert box["source_pattern"] == "input_search"

    def test_input_search_without_placeholder(self):
        """Input.Search without placeholder → label is empty string."""
        inp = _jsx_element(
            _jsx_member("Input", "Search"),
            [_jsx_attr_ident("onSearch", "handleSearch")],
        )
        ast = _make_ast(inp)

        boxes = detect_input_search(ast)
        assert len(boxes) == 1
        assert boxes[0]["label"] == ""
        assert boxes[0]["placeholder"] == ""

    def test_input_search_with_inline_handler(self):
        """Input.Search with inline arrow function → handler_name is None."""
        inline_fn = _arrow_fn(_ident_expr("doSearch"))
        inp = _jsx_element(
            _jsx_member("Input", "Search"),
            [_jsx_attr_str("placeholder", "Search"),
             _jsx_attr_expr("onSearch", inline_fn)],
        )
        ast = _make_ast(inp)

        boxes = detect_input_search(ast)
        assert len(boxes) == 1
        assert boxes[0]["handler_name"] is None


# ═══════════════════════════════════════════════════════════════════════════
# Test 3: Pattern 3 — Standalone Input + onChange filter (spec §3.3)
# ═══════════════════════════════════════════════════════════════════════════

class TestPattern3StandaloneInputFilter:
    """Pattern 3: Input with onChange calling a search-related state setter."""

    @staticmethod
    def _on_change_setter(setter_name: str) -> dict:
        """Build onChange={(e) => setterName(e.target.value)} attribute."""
        body = _call(_ident_expr(setter_name), [
            _member_expr(
                _member_expr(_ident_expr("e"), "target"),
                "value",
            ),
        ])
        return _jsx_attr_expr(
            "onChange",
            _arrow_fn(body, [_ident_expr("e")]),
        )

    def test_input_with_filter_setter(self):
        """onChange calls setFilterKeyword → detected (keyword 'filter')."""
        inp = _jsx_simple("Input", [
            _jsx_attr_str("placeholder", "Search..."),
            self._on_change_setter("setFilterKeyword"),
        ])
        ast = _make_ast(inp)

        boxes = detect_standalone_input_filter(ast)
        assert len(boxes) == 1
        box = boxes[0]
        assert box["label"] == "Search..."
        assert box["input_type"] == "text"
        assert box["handler_name"] == "setFilterKeyword"
        assert box["source_pattern"] == "standalone_input"

    def test_input_with_search_setter(self):
        """onChange calls setSearchQuery → detected (keyword 'search')."""
        inp = _jsx_simple("Input", [
            _jsx_attr_str("placeholder", "Search"),
            self._on_change_setter("setSearchQuery"),
        ])
        ast = _make_ast(inp)

        boxes = detect_standalone_input_filter(ast)
        assert len(boxes) == 1
        assert boxes[0]["handler_name"] == "setSearchQuery"

    def test_input_with_query_setter(self):
        """onChange calls setQuery → detected (keyword 'query')."""
        inp = _jsx_simple("Input", [
            self._on_change_setter("setQuery"),
        ])
        ast = _make_ast(inp)

        boxes = detect_standalone_input_filter(ast)
        assert len(boxes) == 1
        assert boxes[0]["handler_name"] == "setQuery"

    def test_input_with_keyword_setter(self):
        """onChange calls setKeyword → detected (keyword 'keyword')."""
        inp = _jsx_simple("Input", [
            self._on_change_setter("setKeyword"),
        ])
        ast = _make_ast(inp)

        boxes = detect_standalone_input_filter(ast)
        assert len(boxes) == 1
        assert boxes[0]["handler_name"] == "setKeyword"

    def test_input_with_non_search_setter_skipped(self):
        """onChange calls setUserName → skipped (no search keyword)."""
        inp = _jsx_simple("Input", [
            _jsx_attr_str("placeholder", "Username"),
            self._on_change_setter("setUserName"),
        ])
        ast = _make_ast(inp)

        assert detect_standalone_input_filter(ast) == []

    def test_input_without_onchange_skipped(self):
        """Input without onChange → skipped."""
        inp = _jsx_simple("Input", [_jsx_attr_str("placeholder", "Search")])
        ast = _make_ast(inp)

        assert detect_standalone_input_filter(ast) == []


# ═══════════════════════════════════════════════════════════════════════════
# Test 3b: Pattern 3b — raw lowercase <input> with search placeholder
# (non-Ant-Design apps, e.g. DealForce's Tailwind UI)
# ═══════════════════════════════════════════════════════════════════════════

class TestPattern3bRawInputPlaceholder:
    """Pattern 3b: raw <input> detected via search-related placeholder."""

    def test_raw_input_with_search_placeholder_detected(self):
        """<input placeholder="Search RFP name…" onChange={(e) => setQ(...)} />
        — generic setter name, but the placeholder carries the signal."""
        inp = _jsx_simple("input", [
            _jsx_attr_str("placeholder", "Search RFP name…"),
            _jsx_attr_str("value", "q"),
        ])
        ast = _make_ast(inp)

        boxes = detect_standalone_input_filter(ast)
        assert len(boxes) == 1
        box = boxes[0]
        assert box["label"] == "Search RFP name…"
        assert box["placeholder"] == "Search RFP name…"
        assert box["source_pattern"] == "raw_input_placeholder"

    def test_raw_input_with_filter_placeholder_detected(self):
        inp = _jsx_simple("input", [
            _jsx_attr_str("placeholder", "Filter by name"),
        ])
        ast = _make_ast(inp)

        boxes = detect_standalone_input_filter(ast)
        assert len(boxes) == 1
        assert boxes[0]["source_pattern"] == "raw_input_placeholder"

    def test_raw_input_with_non_search_placeholder_skipped(self):
        """<input placeholder="Enter your name" /> → not a search box."""
        inp = _jsx_simple("input", [
            _jsx_attr_str("placeholder", "Enter your name"),
        ])
        ast = _make_ast(inp)

        assert detect_standalone_input_filter(ast) == []

    def test_raw_input_without_placeholder_skipped(self):
        inp = _jsx_simple("input", [_jsx_attr_str("value", "q")])
        ast = _make_ast(inp)

        assert detect_standalone_input_filter(ast) == []


# ═══════════════════════════════════════════════════════════════════════════
# Test 4: Pattern 4 — SearchPanel component (spec §3.4)
# ═══════════════════════════════════════════════════════════════════════════

class TestPattern4SearchPanelComponent:
    """Pattern 4: SearchPanel / SearchForm / FilterPanel component usage."""

    def test_basic_search_panel(self):
        """<SearchPanel onSearch={handleSearch} />"""
        panel = _jsx_simple("SearchPanel", [
            _jsx_attr_ident("onSearch", "handleSearch"),
        ])
        ast = _make_ast(panel)

        result = detect_search_panel_component(ast)
        assert result is not None
        assert result["component_name"] == "SearchPanel"
        assert result["handler_name"] == "handleSearch"
        assert result["has_reset"] is False

    def test_search_panel_with_reset(self):
        """<SearchPanel onSearch={...} onReset={...} /> → has_reset=True."""
        panel = _jsx_simple("SearchPanel", [
            _jsx_attr_ident("onSearch", "handleSearch"),
            _jsx_attr_ident("onReset", "handleReset"),
        ])
        ast = _make_ast(panel)

        result = detect_search_panel_component(ast)
        assert result is not None
        assert result["has_reset"] is True

    def test_filter_panel_with_on_filter(self):
        """<FilterPanel onFilter={handleFilter} /> → detected via onFilter prop."""
        panel = _jsx_simple("FilterPanel", [
            _jsx_attr_ident("onFilter", "handleFilter"),
        ])
        ast = _make_ast(panel)

        result = detect_search_panel_component(ast)
        assert result is not None
        assert result["component_name"] == "FilterPanel"
        assert result["handler_name"] == "handleFilter"

    def test_search_form_with_on_finish(self):
        """<SearchForm onFinish={handleFinish} /> → detected via onFinish prop."""
        panel = _jsx_simple("SearchForm", [
            _jsx_attr_ident("onFinish", "handleFinish"),
        ])
        ast = _make_ast(panel)

        result = detect_search_panel_component(ast)
        assert result is not None
        assert result["component_name"] == "SearchForm"
        assert result["handler_name"] == "handleFinish"

    def test_filter_form_with_on_clear(self):
        """<FilterForm onSearch={...} onClear={...} /> → has_reset=True."""
        panel = _jsx_simple("FilterForm", [
            _jsx_attr_ident("onSearch", "handleSearch"),
            _jsx_attr_ident("onClear", "handleClear"),
        ])
        ast = _make_ast(panel)

        result = detect_search_panel_component(ast)
        assert result is not None
        assert result["has_reset"] is True

    def test_no_panel_returns_none(self):
        """No SearchPanel component → returns None."""
        div = _jsx_simple("div")
        ast = _make_ast(div)

        assert detect_search_panel_component(ast) is None


# ═══════════════════════════════════════════════════════════════════════════
# Test 5: Pattern 5 — Target table association (spec §3.6)
# ═══════════════════════════════════════════════════════════════════════════

class TestPattern5TargetTableAssociation:
    """Pattern 5: trace onSearch handler → Table dataSource → target_table_id."""

    def test_handler_traces_to_table_with_id(self):
        """Handler calls setFilteredData → Table dataSource={filteredData} id='tbl'."""
        # const handleSearch = () => setFilteredData(data.filter(...))
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_ident_expr("setFilteredData"), [
                _call(_member_expr(_ident_expr("data"), "filter")),
            ])
        ))
        # <Table dataSource={filteredData} id="case_list_table" />
        table = _jsx_simple("Table", [
            _jsx_attr_ident("dataSource", "filteredData"),
            _jsx_attr_str("id", "case_list_table"),
        ])
        ast = _make_ast(handler, table)

        result = associate_target_table("handleSearch", ast)
        assert result == "case_list_table"

    def test_handler_traces_to_table_with_name(self):
        """Table with name prop but no id → return name."""
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_ident_expr("setFilteredData"), [])
        ))
        table = _jsx_simple("Table", [
            _jsx_attr_ident("dataSource", "filteredData"),
            _jsx_attr_str("name", "user_table"),
        ])
        ast = _make_ast(handler, table)

        result = associate_target_table("handleSearch", ast)
        assert result == "user_table"

    def test_table_rowkey_fallback(self):
        """Table with only rowKey → target_table_id = 'table_rowkey_xxx'."""
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_ident_expr("setRowData"), [])
        ))
        table = _jsx_simple("Table", [
            _jsx_attr_ident("dataSource", "rowData"),
            _jsx_attr_str("rowKey", "id"),
        ])
        ast = _make_ast(handler, table)

        result = associate_target_table("handleSearch", ast)
        assert result == "table_rowkey_id"

    def test_single_table_no_handler_fallback(self):
        """No handler, single Table → use it as fallback."""
        table = _jsx_simple("Table", [_jsx_attr_str("id", "only_table")])
        ast = _make_ast(table)

        result = associate_target_table(None, ast)
        assert result == "only_table"

    def test_no_table_returns_none(self):
        """No Table in AST → return None."""
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_ident_expr("setFilteredData"), [])
        ))
        ast = _make_ast(handler)

        result = associate_target_table("handleSearch", ast)
        assert result is None

    def test_multiple_tables_no_handler_returns_none(self):
        """Multiple Tables, no handler, no id/name/rowKey → None."""
        t1 = _jsx_simple("Table")  # no id/name/rowKey
        t2 = _jsx_simple("Table")
        ast = _make_ast(t1, t2)

        result = associate_target_table(None, ast)
        assert result is None

    def test_handler_not_found_falls_back_to_single_table(self):
        """Handler name not found in AST → single Table fallback."""
        table = _jsx_simple("Table", [_jsx_attr_str("id", "fallback_tbl")])
        ast = _make_ast(table)

        result = associate_target_table("nonExistentHandler", ast)
        assert result == "fallback_tbl"

    def test_multiple_tables_handler_matches_correct_one(self):
        """Two tables, handler traces to the one with matching dataSource."""
        # handler calls setFilteredData
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_ident_expr("setFilteredData"), [])
        ))
        # First table: dataSource={originalData} → no match
        table1 = _jsx_simple("Table", [
            _jsx_attr_ident("dataSource", "originalData"),
            _jsx_attr_str("id", "wrong_table"),
        ])
        # Second table: dataSource={filteredData} → match!
        table2 = _jsx_simple("Table", [
            _jsx_attr_ident("dataSource", "filteredData"),
            _jsx_attr_str("id", "right_table"),
        ])
        ast = _make_ast(handler, table1, table2)

        result = associate_target_table("handleSearch", ast)
        assert result == "right_table"


# ═══════════════════════════════════════════════════════════════════════════
# Test 6: Search type classification (spec §3.5)
# ═══════════════════════════════════════════════════════════════════════════

class TestClassifySearchType:
    """Classify search type: api / client_filter / unknown."""

    def test_api_handler_with_api_call(self):
        """Handler calls api.getList → 'api'."""
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_member_expr(_ident_expr("api"), "getList"))
        ))
        ast = _make_ast(handler)

        assert classify_search_type("handleSearch", ast) == "api"

    def test_api_handler_with_fetch(self):
        """Handler calls fetch(...) → 'api'."""
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_ident_expr("fetch"))
        ))
        ast = _make_ast(handler)

        assert classify_search_type("handleSearch", ast) == "api"

    def test_api_handler_with_axios(self):
        """Handler calls axios.get(...) → 'api'."""
        handler = _var_declarator("handleSearch", _arrow_fn(
            _call(_member_expr(_ident_expr("axios"), "get"))
        ))
        ast = _make_ast(handler)

        assert classify_search_type("handleSearch", ast) == "api"

    def test_client_filter_handler(self):
        """Handler calls data.filter(...) → 'client_filter'."""
        handler = _var_declarator("handleFilter", _arrow_fn(
            _call(_member_expr(_ident_expr("data"), "filter"))
        ))
        ast = _make_ast(handler)

        assert classify_search_type("handleFilter", ast) == "client_filter"

    def test_unknown_handler_no_relevant_calls(self):
        """Handler calls doSomething() → 'unknown'."""
        handler = _var_declarator("handleUnknown", _arrow_fn(
            _call(_ident_expr("doSomething"))
        ))
        ast = _make_ast(handler)

        assert classify_search_type("handleUnknown", ast) == "unknown"

    def test_setter_handler_with_filter_in_ast(self):
        """Setter handler (setFilterKeyword) + .filter() in AST → 'client_filter'."""
        filter_call = _call(_member_expr(_ident_expr("data"), "filter"))
        ast = _make_ast(filter_call)

        assert classify_search_type("setFilterKeyword", ast) == "client_filter"

    def test_setter_handler_without_filter_in_ast(self):
        """Setter handler + no .filter() in AST → 'unknown'."""
        ast = _make_ast()

        assert classify_search_type("setFilterKeyword", ast) == "unknown"

    def test_no_handler_name_returns_unknown(self):
        """No handler name → 'unknown'."""
        assert classify_search_type(None, _make_ast()) == "unknown"

    def test_handler_not_found_in_ast_returns_unknown(self):
        """Handler name not in AST → 'unknown'."""
        ast = _make_ast()

        assert classify_search_type("nonExistent", ast) == "unknown"


# ═══════════════════════════════════════════════════════════════════════════
# Test 7: Multi-search-box selection (spec §3.7)
# ═══════════════════════════════════════════════════════════════════════════

class TestSelectSearchBox:
    """Select the best search box for a target field."""

    @staticmethod
    def _box(box_id: str, label: str, fields: list) -> dict:
        return {"id": box_id, "label": label, "searchable_fields": fields}

    def test_field_match_priority(self):
        """Field match wins over wildcard and label heuristic."""
        sb1 = self._box("sb_1", "Test Case ID", ["testCaseId"])
        sb2 = self._box("sb_2", "Global Search", ["*"])
        sb3 = self._box("sb_3", "Keyword Filter", ["other"])

        result = select_search_box([sb1, sb2, sb3], "testCaseId")
        assert result["id"] == "sb_1"

    def test_wildcard_match_priority(self):
        """Wildcard match wins over label heuristic (no field match)."""
        sb1 = self._box("sb_1", "Test Case ID", ["testCaseId"])
        sb2 = self._box("sb_2", "Global Search", ["*"])
        sb3 = self._box("sb_3", "Keyword Filter", ["other"])

        result = select_search_box([sb1, sb2, sb3], "unknownField")
        assert result["id"] == "sb_2"

    def test_label_heuristic_priority(self):
        """Label heuristic wins over first available (no field/wildcard match)."""
        sb1 = self._box("sb_1", "Test Case ID", ["testCaseId"])
        sb3 = self._box("sb_3", "Keyword Filter", ["other"])

        result = select_search_box([sb1, sb3], "unknownField")
        assert result["id"] == "sb_3"  # "Keyword Filter" matches 'keyword'

    def test_first_available_fallback(self):
        """No match at all → first available."""
        sb = self._box("sb_4", "Name", ["name"])

        result = select_search_box([sb], "unknownField")
        assert result["id"] == "sb_4"

    def test_empty_list_returns_none(self):
        """Empty search_boxes → None."""
        assert select_search_box([], "anything") is None

    def test_case_insensitive_field_match(self):
        """Field match is case-insensitive."""
        sb = self._box("sb_1", "Test Case ID", ["TestCaseId"])

        result = select_search_box([sb], "testcaseid")
        assert result["id"] == "sb_1"

    def test_label_heuristic_search_keyword(self):
        """Label containing 'Search' triggers heuristic."""
        sb = self._box("sb_1", "Search by name", ["other"])

        result = select_search_box([sb], "unknownField")
        assert result["id"] == "sb_1"

    def test_label_heuristic_filter_keyword(self):
        """Label containing 'Filter' triggers heuristic."""
        sb = self._box("sb_1", "Filter results", ["other"])

        result = select_search_box([sb], "unknownField")
        assert result["id"] == "sb_1"


# ═══════════════════════════════════════════════════════════════════════════
# Test 8: Page without search (spec §7 fallback)
# ═══════════════════════════════════════════════════════════════════════════

class TestPageWithoutSearch:
    """A page with no search patterns → all detect functions return empty/None."""

    def test_no_search_patterns_detected(self):
        """AST with only div/h1/p → no search boxes detected."""
        h1 = _jsx_simple("h1", children=[{"type": "JSXText", "value": "Hello"}])
        p = _jsx_simple("p", children=[{"type": "JSXText", "value": "No search here"}])
        div = _jsx_simple("div", children=[h1, p])
        ast = _make_ast(div)

        assert detect_form_item_search(ast) == []
        assert detect_input_search(ast) == []
        assert detect_standalone_input_filter(ast) == []
        assert detect_search_panel_component(ast) is None

    def test_empty_ast(self):
        """Empty AST → no search boxes detected."""
        ast = _make_ast()

        assert detect_form_item_search(ast) == []
        assert detect_input_search(ast) == []
        assert detect_standalone_input_filter(ast) == []
        assert detect_search_panel_component(ast) is None


# ═══════════════════════════════════════════════════════════════════════════
# Test 9: Cross-project patterns (spec §5.1)
# ═══════════════════════════════════════════════════════════════════════════

class TestCrossProjectPatterns:
    """Verify patterns cover multiple project styles (oneforma / flow / etc.)."""

    def test_oneforma_input_search_pattern(self):
        """oneforma style: Input.Search with onSearch (Pattern 2)."""
        inp = _jsx_element(
            _jsx_member("Input", "Search"),
            [_jsx_attr_str("placeholder", "Search by name"),
             _jsx_attr_ident("onSearch", "handleSearch")],
        )
        ast = _make_ast(inp)

        boxes = detect_input_search(ast)
        assert len(boxes) == 1
        assert boxes[0]["label"] == "Search by name"
        assert boxes[0]["handler_name"] == "handleSearch"

    def test_flow_search_panel_pattern(self):
        """flow style: SearchPanel component with reset (Pattern 4)."""
        panel = _jsx_simple("SearchPanel", [
            _jsx_attr_ident("onSearch", "handleSearch"),
            _jsx_attr_ident("onReset", "handleReset"),
        ])
        ast = _make_ast(panel)

        result = detect_search_panel_component(ast)
        assert result is not None
        assert result["component_name"] == "SearchPanel"
        assert result["handler_name"] == "handleSearch"
        assert result["has_reset"] is True

    def test_centrifuge_form_item_with_select(self):
        """centrifuge_pricing style: Form.Item + Select (Pattern 1)."""
        select_el = _jsx_simple("Select", [_jsx_attr_str("placeholder", "Select type")])
        form_item = _jsx_element(
            _jsx_member("Form", "Item"),
            [_jsx_attr_str("label", "Adjustor Type"),
             _jsx_attr_str("name", "adjustorType")],
            [select_el],
        )
        ast = _make_ast(form_item)

        boxes = detect_form_item_search(ast)
        assert len(boxes) == 1
        assert boxes[0]["label"] == "Adjustor Type"
        assert boxes[0]["form_item_name"] == "adjustorType"
        assert boxes[0]["input_type"] == "select"

    def test_intune_input_search_pattern(self):
        """intune style: Input.Search (Pattern 2)."""
        inp = _jsx_element(
            _jsx_member("Input", "Search"),
            [_jsx_attr_str("placeholder", "Search users"),
             _jsx_attr_ident("onSearch", "searchUsers")],
        )
        ast = _make_ast(inp)

        boxes = detect_input_search(ast)
        assert len(boxes) == 1
        assert boxes[0]["label"] == "Search users"
        assert boxes[0]["handler_name"] == "searchUsers"

    def test_ups_standalone_input_filter(self):
        """ups style: standalone Input + onChange filter (Pattern 3)."""
        body = _call(_ident_expr("setSearchKeyword"), [
            _member_expr(
                _member_expr(_ident_expr("e"), "target"),
                "value",
            ),
        ])
        inp = _jsx_simple("Input", [
            _jsx_attr_str("placeholder", "Filter..."),
            _jsx_attr_expr("onChange", _arrow_fn(body, [_ident_expr("e")])),
        ])
        ast = _make_ast(inp)

        boxes = detect_standalone_input_filter(ast)
        assert len(boxes) == 1
        assert boxes[0]["handler_name"] == "setSearchKeyword"
