"""Cross-page data flow probe — extract navigate calls + param consumers.

Phase 1D (2026-07-29): Parses .tsx/.ts files to build a cross-page data flow
graph showing how pages navigate to each other and what data they pass.

Detection patterns:
  - Sender (data producer):
      * navigate('/path', { state: { key: expr } })  -> state param
      * navigate('/path?key=value')                  -> query param (literal)
      * navigate with template literal `/path?key=${expr}` -> query param (template)
      * <Link to="/path">                             -> link edge (no data)
      * window.location.href = '/path'                -> external redirect
  - Receiver (data consumer):
      * useParams<Type>() + `const { id } = useParams()`  -> path param
      * useSearchParams() + `searchParams.get('key')`     -> query param
      * location.state / `const { x } = location.state`   -> state param

Outputs DataFlowGraph with navigation_edges (sender side) and consumed_params
(receiver side). Used by:
  - Phase 3C (flow case generator) -> cross-page flow cases
  - Phase 4E (precondition_analyzer) -> "previous page must navigate here first"
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import logging
logger = logging.getLogger(__name__)

from semantic_harness._10_source_probe.static_probe import (
    ProbeResults,
    RouteEntry,
)


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class StateParam:
    """Parameter passed via navigate(state: {...})."""
    name: str                # e.g. "accountId"
    source_expr: str         # e.g. "row.id" — the expression producing the value


@dataclass
class QueryParam:
    """Parameter passed via URL query string (?key=value)."""
    name: str                # e.g. "groupId"
    source_expr: str         # e.g. "selectedHeaderGroup.id" or "" (literal)


@dataclass
class PathParam:
    """Parameter passed via URL path template (/path/:id)."""
    name: str                # e.g. "id"


@dataclass
class NavigationEdge:
    """Edge in the cross-page data flow graph (sender side).

    Represents a single navigate() / <Link to> / window.location.href call.
    """
    from_page: str           # Source page name (where the call is made)
    to_page: str             # Target page name (resolved from path; "" if unknown)
    to_path: str             # Raw path string (e.g. "/detail" or "/library?query=value")
    path_template: str       # Path without query string (e.g. "/detail")
    navigation_kind: str     # "navigate" | "link" | "redirect"
    # Data passing
    state_params: List[StateParam] = field(default_factory=list)
    query_params: List[QueryParam] = field(default_factory=list)
    path_params: List[PathParam] = field(default_factory=list)
    # Source location
    source_file: str = ""
    source_line: int = 0


@dataclass
class PageConsumedParams:
    """Parameters consumed by a page (receiver side).

    Captures useParams / useSearchParams / location.state usage so the flow
    case generator can verify the receiving page actually reads the params.
    """
    page_name: str
    path_params: List[str] = field(default_factory=list)   # via useParams
    query_params: List[str] = field(default_factory=list)  # via useSearchParams / URLSearchParams
    state_params: List[str] = field(default_factory=list)  # via location.state
    source_file: str = ""


@dataclass
class DataFlowGraph:
    """Cross-page data flow graph: nodes=pages, edges=navigation+data-passing."""
    navigation_edges: List[NavigationEdge] = field(default_factory=list)
    consumed_params: List[PageConsumedParams] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "navigation_edges": [asdict(e) for e in self.navigation_edges],
            "consumed_params": [asdict(c) for c in self.consumed_params],
        }


# ── Regex Patterns ──────────────────────────────────────────────────────────

# navigate('/path', {...})  OR  navigate(`/path/${expr}`, {...})
# Group 1: path argument (string literal or template literal)
# Group 2: options object (optional, may contain state)
_NAVIGATE_RE = re.compile(
    r'\bnavigate\s*\(\s*'
    r'(`[^`]*`|"[^"]*"|\'[^\']*\')'    # path arg: template/string literal
    r'\s*(?:,\s*(\{[^)]*\}))?\s*\)',   # optional options object
    re.DOTALL,
)

# <Link to="/path"> or <Link to={`/path/${x}`}>
# Note: { and } are matched outside the capture group so group(1) contains
# only the string/template literal (no surrounding braces).
_LINK_TO_RE = re.compile(
    r'<Link\s+[^>]*\bto\s*=\s*'
    r'\{?'
    r'(`[^`]*`|"[^"]*"|\'[^\']*\')'
    r'\}?',
    re.DOTALL,
)

# window.location.href = '/path'  OR  window.location.assign('/path')
_LOCATION_HREF_RE = re.compile(
    r'window\.location\.(?:href\s*=|assign\s*\()\s*'
    r'(`[^`]*`|"[^"]*"|\'[^\']*\')',
    re.DOTALL,
)

# useParams<Type>() or useParams()
_USEPARAMS_RE = re.compile(r'\buseParams\s*(?:<[^>]*>)?\s*\(\s*\)')
# const { id, name } = useParams() — destructured path params
_USEPARAMS_DESTRUCTURE_RE = re.compile(
    r'const\s*\{([^}]+)\}\s*=\s*useParams',
)

# useSearchParams()
# const [searchParams] = useSearchParams();
_USESEARCHPARAMS_RE = re.compile(
    r'const\s*\[([\w]+)\][^=]*=\s*useSearchParams\s*\(',
)
# searchParams.get('key')
_SEARCHPARAMS_GET_RE = re.compile(
    r'\b(\w+)\.get\s*\(\s*["\']([^"\']+)["\']\s*\)',
)

# location.state consumption patterns:
#   const { x, y } = location.state
#   const { x } = location.state as { x: string }
#   location.state?.key
#   (location.state as any)?.key
_LOCATION_STATE_DESTRUCTURE_RE = re.compile(
    r'const\s*\{([^}]+)\}\s*=\s*[\w.]*state(?:\s+as\s+[^\n;]+)?',
)
_LOCATION_STATE_ACCESS_RE = re.compile(
    r'(?:location\.state|routeState|[\w]+\.state)\s*(?:as\s+[^\s.]+)?\s*\?\.?\s*(\w+)',
)
# `const routeState = location.state as { x: ... };` — typed alias
_ROUTE_STATE_ALIAS_RE = re.compile(
    r'const\s+(\w+)\s*=\s*[\w.]*state\s+as\s+\{([^}]+)\}',
)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _read(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _line_number_at(content: str, pos: int) -> int:
    """Return 1-based line number for character position `pos` in `content`."""
    return content.count("\n", 0, pos) + 1


def _strip_path_arg(raw: str) -> str:
    """Strip quotes/backticks from a path argument literal.

    Examples:
      "'/library'"     → "/library"
      '"\\"/detail\\""' → "/detail"
      "`/path/${x}`"   → "/path/${x}"  (template literal kept for expr extraction)
    """
    if not raw:
        return ""
    s = raw.strip()
    # Remove wrapping braces (from <Link to={...}>)
    if s.startswith("{") and s.endswith("}"):
        s = s[1:-1].strip()
    if len(s) >= 2 and s[0] in ('"', "'", "`") and s[-1] == s[0]:
        return s[1:-1]
    return s


def _extract_template_exprs(template: str) -> List[str]:
    """Extract ${expr} interpolations from a template literal string.

    Example:
      "/path?groupId=${selectedHeaderGroup.id}" → ["selectedHeaderGroup.id"]
    """
    return re.findall(r'\$\{([^}]+)\}', template)


def _parse_state_object(state_text: str) -> List[StateParam]:
    """Parse `state: { key: expr, key2: expr2 }` into StateParam list.

    Best-effort: matches `key: value` pairs inside the state object.
    Skips nested objects (only top-level keys).
    """
    params: List[StateParam] = []
    # Find `state: { ... }` block
    m = re.search(r'state\s*:\s*\{', state_text)
    if not m:
        return params
    # Find matching close brace
    start = m.end() - 1  # position of `{`
    depth = 1
    pos = start + 1
    in_string: Optional[str] = None
    while pos < len(state_text) and depth > 0:
        ch = state_text[pos]
        if in_string:
            if ch == "\\":
                pos += 2
                continue
            if ch == in_string:
                in_string = None
            pos += 1
            continue
        if ch in ('"', "'", "`"):
            in_string = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        pos += 1
    if depth != 0:
        return params
    state_body = state_text[start + 1:pos - 1]
    # Match top-level `key: value` pairs (skip nested objects via depth tracking)
    pairs = _split_top_level_pairs(state_body)
    for key, value in pairs:
        key = key.strip().strip("'\"")
        value = value.strip().rstrip(",").strip()
        if key and value:
            params.append(StateParam(name=key, source_expr=value))
    return params


def _split_top_level_pairs(body: str) -> List[Tuple[str, str]]:
    """Split object body into top-level `key: value` pairs.

    Tracks brace/bracket/paren depth to avoid splitting on nested structures.
    """
    pairs: List[Tuple[str, str]] = []
    cur = ""
    depth = 0
    in_string: Optional[str] = None
    for ch in body:
        if in_string:
            if ch == "\\":
                cur += ch
                continue
            if ch == in_string:
                in_string = None
            cur += ch
            continue
        if ch in ('"', "'", "`"):
            in_string = ch
            cur += ch
            continue
        if ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
        if ch == "," and depth == 0:
            _maybe_add_pair(pairs, cur)
            cur = ""
            continue
        cur += ch
    if cur.strip():
        _maybe_add_pair(pairs, cur)
    return pairs


def _maybe_add_pair(pairs: List[Tuple[str, str]], text: str) -> None:
    """Parse `key: value` from text and append to pairs if valid."""
    text = text.strip()
    if not text:
        return
    # Find first top-level colon
    depth = 0
    in_string: Optional[str] = None
    for i, ch in enumerate(text):
        if in_string:
            if ch == "\\":
                continue
            if ch == in_string:
                in_string = None
            continue
        if ch in ('"', "'", "`"):
            in_string = ch
        elif ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
        elif ch == ":" and depth == 0:
            key = text[:i].strip()
            value = text[i + 1:].strip()
            if key:
                # Strip quotes from key
                if len(key) >= 2 and key[0] in ('"', "'", "`") and key[-1] == key[0]:
                    key = key[1:-1]
                pairs.append((key, value))
            return


def _parse_query_params(path: str) -> List[QueryParam]:
    """Parse query string from path into QueryParam list.

    Handles:
      - Literal: "/path?key=value" → QueryParam(key, "")
      - Template: "/path?key=${expr}" → QueryParam(key, "expr")
    """
    params: List[QueryParam] = []
    if "?" not in path:
        return params
    query = path.split("?", 1)[1]
    # Strip hash fragment
    if "#" in query:
        query = query.split("#", 1)[0]
    for pair in query.split("&"):
        if not pair:
            continue
        if "=" in pair:
            key, value = pair.split("=", 1)
        else:
            key, value = pair, ""
        # Template literal expr ${...}
        exprs = _extract_template_exprs(value)
        source_expr = exprs[0] if exprs else ""
        params.append(QueryParam(name=key, source_expr=source_expr))
    return params


def _parse_path_params_from_template(path: str) -> List[PathParam]:
    """Extract :param placeholders from a path template.

    Example: "/suite/Detail/:id" → [PathParam("id")]
    """
    return [
        PathParam(name=m.group(1))
        for m in re.finditer(r':(\w+)', path)
    ]


def _resolve_page_from_path(
    path: str,
    route_inventory: List[RouteEntry],
) -> Tuple[str, str]:
    """Resolve a navigation path to (page_name, normalized_path_template).

    Tries to match the path against route_inventory entries. Returns ("", path)
    if no match found.
    """
    # Strip query string for matching
    path_only = path.split("?", 1)[0]
    # Strip leading slash for comparison (route_inventory paths may or may not have it)
    normalized = path_only.lstrip("/")
    # Strip template interpolations (e.g. /suite/Detail/${id} → /suite/Detail/:id)
    normalized = re.sub(r'\$\{[^}]+\}', ':param', normalized)

    # First pass: exact match
    for route in route_inventory:
        route_path = route.path.lstrip("/")
        if route_path == normalized:
            return route.page_name, path_only

    # Second pass: prefix match (child routes)
    # e.g. path="/suite/Detail/123" matches route "suite/Detail/:id"
    best_match = ""
    best_page = ""
    for route in route_inventory:
        route_path = route.path.lstrip("/")
        # Convert :param to a wildcard regex
        route_pattern = re.sub(r':\w+', r'[^/]+', route_path)
        if re.fullmatch(route_pattern, normalized) and len(route_path) > len(best_match):
            best_match = route_path
            best_page = route.page_name
    if best_page:
        return best_page, path_only

    # Third pass: relative path "." (current page)
    if path == "." or path == "":
        return "", path_only

    return "", path_only


# ── Page name resolution ────────────────────────────────────────────────────

def _infer_page_name_from_file(file_path: Path) -> str:
    """Infer page name from .tsx file path (fallback when route_inventory misses).

    Examples:
      /pages/SiteDetail/Detail.tsx → "SiteDetail_Detail"
      /pages/Home/Home.tsx → "Home"
      /pages/Account/Account.tsx → "Account"
    """
    # Try: file name without extension
    name = file_path.stem
    # If file name is generic (Detail, Index, etc.), use parent dir
    if name in {"Detail", "Index", "List", "Page", "Component"}:
        return file_path.parent.name + "_" + name
    return name


# ── Sender: navigate / Link / location.href extraction ──────────────────────

def _extract_navigation_edges(
    content: str,
    source_file: str,
    from_page: str,
    route_inventory: List[RouteEntry],
) -> List[NavigationEdge]:
    """Extract all navigation edges from file content."""
    edges: List[NavigationEdge] = []

    # 1) navigate(...) calls
    for m in _NAVIGATE_RE.finditer(content):
        path_arg = _strip_path_arg(m.group(1))
        options_text = m.group(2) or ""
        line_no = _line_number_at(content, m.start())
        edges.append(_build_edge(
            path_arg, options_text, "navigate",
            from_page, route_inventory, source_file, line_no,
        ))

    # 2) <Link to="..."> elements
    for m in _LINK_TO_RE.finditer(content):
        path_arg = _strip_path_arg(m.group(1))
        line_no = _line_number_at(content, m.start())
        edges.append(_build_edge(
            path_arg, "", "link",
            from_page, route_inventory, source_file, line_no,
        ))

    # 3) window.location.href = '...' / window.location.assign('...')
    for m in _LOCATION_HREF_RE.finditer(content):
        path_arg = _strip_path_arg(m.group(1))
        line_no = _line_number_at(content, m.start())
        edges.append(_build_edge(
            path_arg, "", "redirect",
            from_page, route_inventory, source_file, line_no,
        ))

    return edges


def _build_edge(
    path_arg: str,
    options_text: str,
    kind: str,
    from_page: str,
    route_inventory: List[RouteEntry],
    source_file: str,
    line_no: int,
) -> NavigationEdge:
    """Build a NavigationEdge from raw path arg + options text."""
    # For template literals, extract ${} exprs for query params
    is_template = path_arg.startswith("`") or "${" in path_arg
    path_str = path_arg
    if is_template:
        # Keep the template string for query param extraction
        pass

    # Resolve to_page using route_inventory
    to_page, path_template = _resolve_page_from_path(path_str, route_inventory)

    # Extract data-passing
    state_params: List[StateParam] = []
    if options_text:
        state_params = _parse_state_object(options_text)

    query_params = _parse_query_params(path_str)
    path_params = _parse_path_params_from_template(path_str)

    return NavigationEdge(
        from_page=from_page,
        to_page=to_page,
        to_path=path_str,
        path_template=path_template,
        navigation_kind=kind,
        state_params=state_params,
        query_params=query_params,
        path_params=path_params,
        source_file=source_file,
        source_line=line_no,
    )


# ── Receiver: useParams / useSearchParams / location.state extraction ───────

def _extract_consumed_params(
    content: str,
    source_file: str,
    page_name: str,
) -> PageConsumedParams:
    """Extract parameters consumed by a page (receiver side)."""
    consumed = PageConsumedParams(page_name=page_name, source_file=source_file)

    # 1) useParams() — destructured path params
    for m in _USEPARAMS_DESTRUCTURE_RE.finditer(content):
        raw_keys = m.group(1)
        for key in _parse_destructured_keys(raw_keys):
            if key not in consumed.path_params:
                consumed.path_params.append(key)

    # 2) useSearchParams() + .get('key') calls
    # Find all `const [xxx] = useSearchParams()` declarations
    searchparam_vars = set()
    for m in _USESEARCHPARAMS_RE.finditer(content):
        searchparam_vars.add(m.group(1))
    # Also catch `const [searchParams, setSearchParams] = useSearchParams()`
    if not searchparam_vars:
        for m in re.finditer(r'const\s*\[([\w]+)\s*,\s*[\w]+\]\s*=\s*useSearchParams', content):
            searchparam_vars.add(m.group(1))
    # For each declared searchParams variable, find .get('key') calls
    for m in _SEARCHPARAMS_GET_RE.finditer(content):
        var_name = m.group(1)
        key = m.group(2)
        if var_name in searchparam_vars or var_name in {"searchParams", "params", "sp"}:
            if key not in consumed.query_params:
                consumed.query_params.append(key)

    # Also catch URLSearchParams(window.location.search).get('key')
    for m in re.finditer(r'URLSearchParams\s*\([^)]*location\.search[^)]*\)[^;]*\.get\s*\(\s*["\']([^"\']+)["\']\s*\)', content):
        key = m.group(1)
        if key not in consumed.query_params:
            consumed.query_params.append(key)

    # 3) location.state — destructured fields
    for m in _LOCATION_STATE_DESTRUCTURE_RE.finditer(content):
        raw_keys = m.group(1)
        for key in _parse_destructured_keys(raw_keys):
            if key not in consumed.state_params:
                consumed.state_params.append(key)

    # 4) location.state?.key access (optional chaining)
    for m in _LOCATION_STATE_ACCESS_RE.finditer(content):
        key = m.group(1)
        if key and key not in consumed.state_params:
            # Skip generic words that aren't real state keys
            if key not in {"state", "then", "catch", "finally"}:
                consumed.state_params.append(key)

    # 5) `const routeState = location.state as { x, y };` — typed alias
    for m in _ROUTE_STATE_ALIAS_RE.finditer(content):
        raw_keys = m.group(2)
        for key in _parse_destructured_keys(raw_keys):
            # Only keep identifier-like keys (skip "x: string" type annotations)
            if key and key not in consumed.state_params:
                consumed.state_params.append(key)

    return consumed


def _parse_destructured_keys(raw: str) -> List[str]:
    """Parse destructured keys from `const { x, y: z, ...rest } = ...`.

    Also handles TS type-alias blocks like `{ x: string; y: boolean; }`
    where keys are separated by `;` instead of `,`.

    Returns clean key names (handles renames, type annotations, rest spreads).
    """
    keys: List[str] = []
    # Split on both `,` (destructure) and `;` (TS type block) — robust to mixed styles
    parts = re.split(r'[;,]', raw)
    for part in parts:
        part = part.strip()
        if not part or part.startswith("..."):
            continue
        # Handle `key: alias` or `key: alias as Type`
        if ":" in part:
            part = part.split(":", 1)[0].strip()
        # Handle `key?: string` (TS optional + type)
        if "?" in part:
            part = part.split("?", 1)[0].strip()
        # Strip type annotations
        if " " in part:
            part = part.split(" ", 1)[0].strip()
        # Strip quotes
        if len(part) >= 2 and part[0] in ('"', "'", "`") and part[-1] == part[0]:
            part = part[1:-1]
        if part and re.match(r'^[a-zA-Z_]\w*$', part):
            keys.append(part)
    return keys


# ── Main Probe Entry Point ──────────────────────────────────────────────────

def probe_cross_page_flow(
    fe_src_path: Path,
    route_inventory: List[RouteEntry],
) -> DataFlowGraph:
    """Probe FE source for cross-page navigation + data passing.

    Args:
        fe_src_path: FE src root directory
        route_inventory: FE routes (from Phase 1A) for path→page resolution

    Returns:
        DataFlowGraph with navigation_edges (senders) + consumed_params (receivers).
    """
    graph = DataFlowGraph()
    if not fe_src_path.exists():
        return graph

    # Collect .tsx/.ts files (exclude tests + node_modules)
    fe_files: List[Path] = []
    for pattern in ("**/*.tsx", "**/*.ts"):
        for p in fe_src_path.glob(pattern):
            if p.name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")):
                continue
            if "node_modules" in str(p):
                continue
            fe_files.append(p)

    logger.info("Probing %d FE files for cross-page flow", len(fe_files))

    # Track consumed_params per page (avoid duplicates)
    consumed_by_page: Dict[str, PageConsumedParams] = {}

    for fe_file in fe_files:
        content = _read(fe_file)
        if not content:
            continue
        source_file = str(fe_file.resolve())
        from_page = _infer_page_name_from_file(fe_file)

        # Extract navigation edges (sender side)
        edges = _extract_navigation_edges(
            content, source_file, from_page, route_inventory,
        )
        graph.navigation_edges.extend(edges)

        # Extract consumed params (receiver side)
        # Only one PageConsumedParams per page (merge across files)
        consumed = _extract_consumed_params(content, source_file, from_page)
        if from_page not in consumed_by_page:
            consumed_by_page[from_page] = consumed
        else:
            _merge_consumed(consumed_by_page[from_page], consumed)

    graph.consumed_params = list(consumed_by_page.values())

    logger.info(
        "Cross-page flow probe done: %d edges, %d pages with consumed params",
        len(graph.navigation_edges),
        len(graph.consumed_params),
    )
    return graph


def _merge_consumed(target: PageConsumedParams, source: PageConsumedParams) -> None:
    """Merge source consumed params into target (dedupe)."""
    for k in source.path_params:
        if k not in target.path_params:
            target.path_params.append(k)
    for k in source.query_params:
        if k not in target.query_params:
            target.query_params.append(k)
    for k in source.state_params:
        if k not in target.state_params:
            target.state_params.append(k)
