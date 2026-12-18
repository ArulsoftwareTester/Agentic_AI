"""Unit tests for cross_page_flow_probe.py — Phase 1D.

Covers:
  - navigate('/path') simple navigation
  - navigate('/path', { state: {...} }) state passing
  - navigate(`/path?key=${expr}`) template literal with query param
  - navigate('/path?literal=value') literal query param
  - <Link to="/path"> element navigation
  - window.location.href = '/path' redirect
  - useParams() destructuring (path param consumer)
  - useSearchParams() + .get('key') (query param consumer)
  - location.state destructuring (state param consumer)
  - Path → page name resolution via route_inventory
  - Template literal expr extraction for query params
  - State object parsing (key: value pairs, nested object handling)
"""
from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from semantic_harness._10_source_probe.cross_page_flow_probe import (
    DataFlowGraph,
    NavigationEdge,
    PageConsumedParams,
    QueryParam,
    StateParam,
    _extract_consumed_params,
    _extract_navigation_edges,
    _parse_path_params_from_template,
    _parse_query_params,
    _parse_state_object,
    _resolve_page_from_path,
    _split_top_level_pairs,
    _strip_path_arg,
    probe_cross_page_flow,
)
from semantic_harness._10_source_probe.static_probe import RouteEntry


# ── Fixtures ────────────────────────────────────────────────────────────────

ROUTE_INVENTORY = [
    RouteEntry(path="/home", page_name="Home", component_import="../pages/Home/Home"),
    RouteEntry(path="/library", page_name="Library", component_import="../pages/Library/Library"),
    RouteEntry(path="/suite", page_name="Site", component_import="../pages/Site/Site"),
    RouteEntry(path="/account", page_name="Account", component_import="../pages/Account/Account"),
    RouteEntry(path="suite/Detail/:id", page_name="Detail", component_import="../pages/SiteDetail/Detail"),
    RouteEntry(path="/breaking-changes", page_name="BreakingChanges", component_import="../pages/BreakingChanges/BreakingChanges"),
    RouteEntry(path="/testSuite", page_name="TestSuite", component_import="../pages/TestSuite/TestSuite"),
    RouteEntry(path="/groupPage", page_name="GroupPage", component_import="../pages/GroupPage/GroupPage"),
]


# ── Tests: _strip_path_arg ──────────────────────────────────────────────────

class TestStripPathArg:
    def test_single_quote(self):
        assert _strip_path_arg("'/library'") == "/library"

    def test_double_quote(self):
        assert _strip_path_arg('"/library"') == "/library"

    def test_template_literal(self):
        assert _strip_path_arg("`/detail/${id}`") == "/detail/${id}"

    def test_brace_wrapped(self):
        assert _strip_path_arg("{'/library'}") == "/library"

    def test_brace_wrapped_template(self):
        assert _strip_path_arg("{`/detail/${id}`}") == "/detail/${id}"

    def test_empty(self):
        assert _strip_path_arg("") == ""


# ── Tests: _parse_query_params ──────────────────────────────────────────────

class TestParseQueryParams:
    def test_literal_query(self):
        params = _parse_query_params("/path?key=value")
        assert len(params) == 1
        assert params[0].name == "key"
        assert params[0].source_expr == ""

    def test_template_query(self):
        params = _parse_query_params("/path?groupId=${selectedGroup.id}")
        assert len(params) == 1
        assert params[0].name == "groupId"
        assert params[0].source_expr == "selectedGroup.id"

    def test_multiple_query(self):
        params = _parse_query_params("/path?a=1&b=2&c=${x}")
        assert len(params) == 3
        assert params[0].name == "a"
        assert params[2].source_expr == "x"

    def test_no_query(self):
        params = _parse_query_params("/path")
        assert len(params) == 0

    def test_hash_fragment_stripped(self):
        params = _parse_query_params("/path?key=value#section")
        assert len(params) == 1
        assert params[0].name == "key"


# ── Tests: _parse_path_params_from_template ─────────────────────────────────

class TestParsePathParams:
    def test_single_param(self):
        params = _parse_path_params_from_template("/suite/Detail/:id")
        assert len(params) == 1
        assert params[0].name == "id"

    def test_multiple_params(self):
        params = _parse_path_params_from_template("/suite/:suiteId/Detail/:id")
        assert len(params) == 2
        names = [p.name for p in params]
        assert "suiteId" in names
        assert "id" in names

    def test_no_params(self):
        params = _parse_path_params_from_template("/library")
        assert len(params) == 0


# ── Tests: _parse_state_object ──────────────────────────────────────────────

class TestParseStateObject:
    def test_simple_state(self):
        text = "state: { accountId: row.id, name: row.name }"
        params = _parse_state_object(text)
        assert len(params) == 2
        assert params[0].name == "accountId"
        assert params[0].source_expr == "row.id"
        assert params[1].name == "name"
        assert params[1].source_expr == "row.name"

    def test_nested_object_in_value(self):
        text = "state: { data: { nested: true }, key: 'literal' }"
        params = _parse_state_object(text)
        assert len(params) == 2
        assert params[0].name == "data"
        assert "nested" in params[0].source_expr
        assert params[1].name == "key"

    def test_no_state_key(self):
        text = "{ replace: true }"
        params = _parse_state_object(text)
        assert len(params) == 0

    def test_empty_state(self):
        text = "state: {}"
        params = _parse_state_object(text)
        assert len(params) == 0

    def test_string_values_with_quotes(self):
        text = "state: { fromModal: true, label: 'hello' }"
        params = _parse_state_object(text)
        assert len(params) == 2
        assert params[1].name == "label"
        assert "hello" in params[1].source_expr


# ── Tests: _split_top_level_pairs ───────────────────────────────────────────

class TestSplitTopLevelPairs:
    def test_simple_pairs(self):
        pairs = _split_top_level_pairs("a: 1, b: 2")
        assert len(pairs) == 2
        assert pairs[0] == ("a", "1")
        assert pairs[1] == ("b", "2")

    def test_nested_object_in_value(self):
        pairs = _split_top_level_pairs("data: { x: 1 }, key: 'val'")
        assert len(pairs) == 2
        assert pairs[0][0] == "data"
        assert "x: 1" in pairs[0][1]

    def test_string_with_comma(self):
        pairs = _split_top_level_pairs("msg: 'hello, world', n: 1")
        assert len(pairs) == 2
        assert pairs[0][0] == "msg"
        assert "hello, world" in pairs[0][1]

    def test_quoted_key(self):
        pairs = _split_top_level_pairs("'quoted-key': 'val', normal: 2")
        assert len(pairs) == 2
        assert pairs[0][0] == "quoted-key"

    def test_empty(self):
        assert _split_top_level_pairs("") == []


# ── Tests: _resolve_page_from_path ──────────────────────────────────────────

class TestResolvePageFromPath:
    def test_exact_match(self):
        page, path = _resolve_page_from_path("/library", ROUTE_INVENTORY)
        assert page == "Library"
        assert path == "/library"

    def test_param_match(self):
        page, path = _resolve_page_from_path("/suite/Detail/123", ROUTE_INVENTORY)
        assert page == "Detail"

    def test_template_param_match(self):
        page, path = _resolve_page_from_path("/suite/Detail/${id}", ROUTE_INVENTORY)
        assert page == "Detail"

    def test_no_match(self):
        page, path = _resolve_page_from_path("/unknown", ROUTE_INVENTORY)
        assert page == ""
        assert path == "/unknown"

    def test_relative_path_dot(self):
        page, path = _resolve_page_from_path(".", ROUTE_INVENTORY)
        assert page == ""

    def test_query_string_stripped(self):
        page, path = _resolve_page_from_path("/library?tab=1", ROUTE_INVENTORY)
        assert page == "Library"


# ── Tests: _extract_navigation_edges ────────────────────────────────────────

class TestExtractNavigationEdges:
    def test_simple_navigate(self):
        content = "navigate('/library');"
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        assert edges[0].from_page == "Home"
        assert edges[0].to_page == "Library"
        assert edges[0].navigation_kind == "navigate"

    def test_navigate_with_state(self):
        content = "navigate('/breaking-changes', { state: { releaseVersion: '1.0', fromModal: true } });"
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        assert edges[0].to_page == "BreakingChanges"
        assert len(edges[0].state_params) == 2
        names = [p.name for p in edges[0].state_params]
        assert "releaseVersion" in names
        assert "fromModal" in names

    def test_navigate_template_query(self):
        content = "navigate(`/testSuite?groupId=${selectedHeaderGroup.id}`, { state: { groupId: selectedHeaderGroup.id } });"
        edges = _extract_navigation_edges(
            content, "test.tsx", "GroupPage", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        assert edges[0].to_page == "TestSuite"
        # Query param from template literal
        assert len(edges[0].query_params) == 1
        assert edges[0].query_params[0].name == "groupId"
        assert edges[0].query_params[0].source_expr == "selectedHeaderGroup.id"
        # State param
        assert len(edges[0].state_params) == 1
        assert edges[0].state_params[0].name == "groupId"

    def test_link_element(self):
        content = '<Link to="/library">Library</Link>'
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        assert edges[0].navigation_kind == "link"
        assert edges[0].to_page == "Library"

    def test_link_template(self):
        content = '<Link to={`/suite/Detail/${row.id}`}>View</Link>'
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        assert edges[0].to_page == "Detail"
        # Path param via template
        assert len(edges[0].path_params) == 0  # /${row.id} doesn't match :param

    def test_window_location_href(self):
        content = "window.location.href = '/library';"
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        assert edges[0].navigation_kind == "redirect"
        assert edges[0].to_page == "Library"

    def test_multiple_navigations(self):
        content = """
        navigate('/library');
        navigate('/account');
        navigate('/home');
        """
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 3
        to_pages = [e.to_page for e in edges]
        assert "Library" in to_pages
        assert "Account" in to_pages
        assert "Home" in to_pages

    def test_source_line_number(self):
        content = "line1\nline2\nnavigate('/library');"
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        assert edges[0].source_line == 3

    def test_navigate_with_replace_option(self):
        content = "navigate('.', { replace: true, state: { key: 'val' } });"
        edges = _extract_navigation_edges(
            content, "test.tsx", "Home", ROUTE_INVENTORY,
        )
        assert len(edges) == 1
        # to_page empty for relative path
        assert edges[0].to_page == ""
        # But state params still extracted
        assert len(edges[0].state_params) == 1
        assert edges[0].state_params[0].name == "key"


# ── Tests: _extract_consumed_params ─────────────────────────────────────────

class TestExtractConsumedParams:
    def test_use_params_destructured(self):
        content = "const { id } = useParams<RouteParams>();"
        consumed = _extract_consumed_params(content, "Detail.tsx", "Detail")
        assert "id" in consumed.path_params

    def test_use_params_multiple(self):
        content = "const { suiteId, caseId } = useParams();"
        consumed = _extract_consumed_params(content, "Detail.tsx", "Detail")
        assert "suiteId" in consumed.path_params
        assert "caseId" in consumed.path_params

    def test_use_search_params(self):
        content = """
        const [searchParams] = useSearchParams();
        const suiteId = searchParams.get('suiteId');
        const envId = searchParams.get('environmentId');
        """
        consumed = _extract_consumed_params(content, "Detail.tsx", "Detail")
        assert "suiteId" in consumed.query_params
        assert "environmentId" in consumed.query_params

    def test_location_state_destructured(self):
        content = "const { fileUploadId, uploadData } = location.state;"
        consumed = _extract_consumed_params(content, "Prd.tsx", "Prd")
        assert "fileUploadId" in consumed.state_params
        assert "uploadData" in consumed.state_params

    def test_location_state_typed_alias(self):
        content = """
        const routeState = location.state as {
            releaseVersion: string;
            fromModal: boolean;
        };
        """
        consumed = _extract_consumed_params(content, "BreakingChanges.tsx", "BreakingChanges")
        assert "releaseVersion" in consumed.state_params
        assert "fromModal" in consumed.state_params

    def test_location_state_optional_chaining(self):
        content = "const preselectGroupId = (location.state as any)?.preselectGroupId;"
        consumed = _extract_consumed_params(content, "GroupPage.tsx", "GroupPage")
        assert "preselectGroupId" in consumed.state_params

    def test_url_search_params_window_location(self):
        content = """
        const urlToken = new URLSearchParams(window.location.search).get('token');
        """
        consumed = _extract_consumed_params(content, "routes.tsx", "Routes")
        assert "token" in consumed.query_params

    def test_no_consumed_params(self):
        content = "const [count, setCount] = useState(0);"
        consumed = _extract_consumed_params(content, "Page.tsx", "Page")
        assert consumed.path_params == []
        assert consumed.query_params == []
        assert consumed.state_params == []

    def test_mixed_consumed_params(self):
        content = """
        const { id } = useParams();
        const [searchParams] = useSearchParams();
        const tab = searchParams.get('tab');
        const { fileUploadId } = location.state;
        """
        consumed = _extract_consumed_params(content, "Detail.tsx", "Detail")
        assert "id" in consumed.path_params
        assert "tab" in consumed.query_params
        assert "fileUploadId" in consumed.state_params

    def test_destructured_keys_with_rename(self):
        content = "const { id: routeId, name } = useParams();"
        consumed = _extract_consumed_params(content, "Detail.tsx", "Detail")
        # Renames: original key is captured
        assert "id" in consumed.path_params
        assert "name" in consumed.path_params

    def test_destructured_keys_with_type_annotation(self):
        content = "const { id?: string, name: string } = useParams();"
        consumed = _extract_consumed_params(content, "Detail.tsx", "Detail")
        assert "id" in consumed.path_params
        assert "name" in consumed.path_params


# ── Tests: probe_cross_page_flow (end-to-end) ───────────────────────────────

class TestProbeCrossPageFlow:
    def test_probes_tsx_files(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Home.tsx").write_text(
            "navigate('/library'); navigate('/account');",
            encoding="utf-8",
        )
        (fe_src / "Library.tsx").write_text(
            "const [searchParams] = useSearchParams();\nconst tab = searchParams.get('tab');",
            encoding="utf-8",
        )

        graph = probe_cross_page_flow(fe_src, ROUTE_INVENTORY)
        # 2 nav edges from Home.tsx
        nav_edges = [e for e in graph.navigation_edges if e.from_page == "Home"]
        assert len(nav_edges) == 2
        # Library consumes 'tab' query param
        library_consumed = next(
            c for c in graph.consumed_params if c.page_name == "Library"
        )
        assert "tab" in library_consumed.query_params

    def test_skips_test_files(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.test.tsx").write_text("navigate('/library');", encoding="utf-8")

        graph = probe_cross_page_flow(fe_src, ROUTE_INVENTORY)
        assert len(graph.navigation_edges) == 0

    def test_skips_node_modules(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        node_modules = fe_src / "node_modules" / "lib"
        node_modules.mkdir(parents=True)
        (node_modules / "Page.tsx").write_text("navigate('/library');", encoding="utf-8")

        graph = probe_cross_page_flow(fe_src, ROUTE_INVENTORY)
        assert len(graph.navigation_edges) == 0

    def test_nonexistent_path_returns_empty(self, tmp_path: Path):
        graph = probe_cross_page_flow(tmp_path / "nonexistent", ROUTE_INVENTORY)
        assert len(graph.navigation_edges) == 0
        assert len(graph.consumed_params) == 0

    def test_data_flow_graph_to_dict(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Home.tsx").write_text("navigate('/library');", encoding="utf-8")

        graph = probe_cross_page_flow(fe_src, ROUTE_INVENTORY)
        d = graph.to_dict()
        assert "navigation_edges" in d
        assert "consumed_params" in d
        assert len(d["navigation_edges"]) == 1

    def test_state_passing_captured(self, tmp_path: Path):
        """Verify state passing is captured end-to-end."""
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        # GroupPage navigates to TestSuite with state
        (fe_src / "GroupPage.tsx").write_text(
            "navigate(`/testSuite?groupId=${selectedHeaderGroup.id}`, { state: { groupId: selectedHeaderGroup.id, groupName: selectedHeaderGroup.name } });",
            encoding="utf-8",
        )
        # TestSuite consumes state
        (fe_src / "TestSuite.tsx").write_text(
            "const { groupId, groupName } = location.state;",
            encoding="utf-8",
        )

        graph = probe_cross_page_flow(fe_src, ROUTE_INVENTORY)
        # GroupPage → TestSuite edge
        edge = next(
            e for e in graph.navigation_edges
            if e.from_page == "GroupPage" and e.to_page == "TestSuite"
        )
        assert len(edge.state_params) == 2
        assert len(edge.query_params) == 1
        # TestSuite consumes groupId + groupName from state
        testsuite_consumed = next(
            c for c in graph.consumed_params if c.page_name == "TestSuite"
        )
        assert "groupId" in testsuite_consumed.state_params
        assert "groupName" in testsuite_consumed.state_params
