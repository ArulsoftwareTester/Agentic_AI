"""Backend source code probe — C# controller + BLL extraction.

Parses *Controller.cs files to extract:
  - Route handlers (HTTP method, path, controller, action, parameters)
  - Data flow map (FE page → BE API cross-reference, best-effort)

Phase 1B (2026-07-29): Extended with API contract + validation rule extraction.
  - Controller.cs inline validation: `if (string.IsNullOrEmpty(entity.X))`
  - BLL.cs validation patterns: required / unique / format / maxlength
  - BE→FE field mapping (Task 1.14): case-insensitive name match

Python FastAPI backends (e.g. DealForce apps/api): *.py router files are
also scanned for FastAPI decorators (`@router.get("/deals")` etc.) and
merged into the same route_handlers structure. *.cs and *.py sources can
coexist — both branches are scanned.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import logging
logger = logging.getLogger(__name__)

from semantic_harness._10_source_probe.static_probe import (
    ApiContract,
    DataFlow,
    LabelEntry,
    ProbeResults,
    RouteEntry,
    RouteHandler,
    ValidationRule,
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _read(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


# ── BE Route Handlers ────────────────────────────────────────────────────────

# Class-level route prefix: [Route("[controller]/[action]")] or [Route("api/[controller]/[action]")]
_ROUTE_ATTR_RE = re.compile(
    r'\[Route\s*\(\s*["\']([^"\']+)["\']\s*\)\s*\]',
)
# HTTP method attribute: [HttpGet] / [HttpPost] / [HttpPut] / [HttpDelete] with optional template
_HTTP_METHOD_ATTR_RE = re.compile(
    r'\[Http(Get|Post|Put|Delete)\s*(?:\(\s*["\']([^"\']*)["\']\s*\))?\s*\]',
)
# Controller class declaration: public class XxxController : ControllerBase
_CONTROLLER_CLASS_RE = re.compile(
    r'public\s+class\s+(\w+Controller)\s*(?::\s*\w+)?\s*\{',
)
# Action method: public async Task<TData<...>> MethodName(...) — captures return_type, name, params
_ACTION_METHOD_RE = re.compile(
    r'public\s+(?:async\s+)?(\S+)\s+(\w+)\s*\(([^)]*)\)',
    re.DOTALL,
)
# Filter: only methods returning Task<TData<...>> or TData
_ACTION_RETURN_TYPE_OK = re.compile(r'^(Task<.+>|TData.+|Task)$')
# Parameter: [FromQuery] Type name  or  [FromBody] Type name  or  long id
_PARAM_RE = re.compile(
    r'(?:\[(?:FromQuery|FromBody|FromRoute|FromForm)\])?\s*([\w<>?]+)\s+(\w+)',
)


def _extract_route_prefix(class_content: str) -> str:
    """Extract route prefix from class-level [Route("...")] attribute."""
    m = _ROUTE_ATTR_RE.search(class_content)
    return m.group(1) if m else ""


def _resolve_route_path(
    prefix: str, controller_name: str, action_name: str, method_template: str
) -> str:
    """Resolve actual route path from prefix template + controller + action.

    Examples:
      prefix="[controller]/[action]", controller="AccountController",
      action="SaveForm" → "Account/SaveForm"
    """
    if method_template:
        return method_template
    ctrl_short = controller_name
    if ctrl_short.endswith("Controller"):
        ctrl_short = ctrl_short[: -len("Controller")]
    path = prefix.replace("[controller]", ctrl_short).replace("[action]", action_name)
    return path.strip("/")


def _parse_parameters(params_str: str) -> List[str]:
    """Parse method parameters string into list of param names."""
    if not params_str.strip():
        return []
    names: List[str] = []
    parts: List[str] = []
    depth = 0
    cur = ""
    for ch in params_str:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    for part in parts:
        m = _PARAM_RE.search(part)
        if m:
            names.append(m.group(2))
    return names


# ── Python FastAPI route handlers ───────────────────────────────────────────

# FastAPI route decorator: @router.get("/deals") / @api_router.post("/x") /
# @app.delete("/x/{id}") — receiver may be named router / api_router / app.
# Path may be empty (exec_summary.py uses @router.get("") for the prefix
# root route), hence the `*` quantifier.
_FASTAPI_ROUTE_RE = re.compile(
    r'@(router|api_router|app)\.(get|post|put|delete|patch)\(\s*["\']([^"\']*)["\']',
)
# Python function head following a decorator: `async def name(`
_PY_FUNC_HEAD_RE = re.compile(r'(?:async\s+)?def\s+(\w+)\s*\(')


def _parse_py_parameters(params_str: str) -> List[str]:
    """Parse Python parameter list into param names.

    Handles `name`, `name: Type`, `name: Type = Default(...)` and bare `*` /
    `**` markers. Commas nested inside parens (e.g. `Query(1, ge=0)`) do not
    split parameters.
    """
    if not params_str.strip():
        return []
    names: List[str] = []
    parts: List[str] = []
    depth = 0
    cur = ""
    for ch in params_str:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    for part in parts:
        part = part.strip()
        if not part or part in {"*", "**"}:
            continue
        m = re.match(r'\*{0,2}(\w+)', part)
        if m:
            names.append(m.group(1))
    return names


def _parse_py_signature(
    content: str, search_from: int, window: int = 500
) -> Tuple[str, List[str], str]:
    """Best-effort parse of the def signature nearest after `search_from`.

    Used to attach action name / parameters / return type to a FastAPI
    decorator match. Returns ("", [], "") when no def is found in window.

    Returns:
        (action_name, parameter_names, return_type) — return_type from the
        `-> Type` annotation, "" when absent.
    """
    head = _PY_FUNC_HEAD_RE.search(content, search_from, search_from + window)
    if not head:
        return "", [], []
    action = head.group(1)
    # Balanced-paren scan for the parameter list — params may contain
    # nested parens (Depends(get_auth), File(...), Query(1, ge=0)).
    open_pos = head.end() - 1
    depth = 0
    close_pos = -1
    for i in range(open_pos, min(len(content), open_pos + 2000)):
        ch = content[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_pos = i
                break
    if close_pos == -1:
        return action, [], ""
    params = _parse_py_parameters(content[open_pos + 1:close_pos])
    # Return annotation between the closing paren and the body colon
    ret_match = re.match(
        r'\s*(?:->\s*([^\n:]+?))?\s*:',
        content[close_pos + 1:close_pos + 200],
    )
    return_type = ret_match.group(1).strip() if ret_match and ret_match.group(1) else ""
    return action, params, return_type


def _extract_fastapi_handlers(be_src_path: Path) -> List[RouteHandler]:
    """Find all *.py files → FastAPI route handlers.

    DealForce backend style: `router = APIRouter(...)` declared in
    dealforce/api/routers/*.py, handlers decorated with `@router.get("/path")`.
    controller = py file stem; action / parameters / return_type parsed from
    the def signature following each decorator (best-effort). Pure C# trees
    yield nothing here — rglob("*.py") is simply empty.
    """
    handlers: List[RouteHandler] = []
    if not be_src_path.exists():
        return handlers
    for py_file in be_src_path.rglob("*.py"):
        content = _read(py_file)
        if not content:
            continue
        controller_name = py_file.stem
        for m in _FASTAPI_ROUTE_RE.finditer(content):
            action, params, return_type = _parse_py_signature(content, m.end())
            handlers.append(RouteHandler(
                http_method=m.group(2).upper(),
                path=m.group(3),
                controller=controller_name,
                action=action,
                parameters=params,
                return_type=return_type,
            ))
    return handlers


def _extract_controllers(be_src_path: Path) -> List[Tuple[str, str, str]]:
    """Find all *Controller.cs files → (file_path, class_name, file_content)."""
    results: List[Tuple[str, str, str]] = []
    if not be_src_path.exists():
        return results
    for cs_file in be_src_path.rglob("*Controller.cs"):
        content = _read(cs_file)
        if not content:
            continue
        m = _CONTROLLER_CLASS_RE.search(content)
        if not m:
            continue
        results.append((str(cs_file), m.group(1), content))
    return results


def extract_route_handlers(be_src_path: Path) -> List[RouteHandler]:
    """Parse all *Controller.cs → route handlers list.

    Python FastAPI backends (e.g. DealForce apps/api): also scans *.py router
    files for FastAPI decorators. *.cs and *.py sources coexist — both
    branches are scanned and merged into one handlers list.
    """
    handlers: List[RouteHandler] = []
    for file_path, class_name, content in _extract_controllers(be_src_path):
        prefix = _extract_route_prefix(content)
        method_spans: List[Tuple[int, str, str, str]] = []
        for m in _ACTION_METHOD_RE.finditer(content):
            return_type = m.group(1)
            if not _ACTION_RETURN_TYPE_OK.match(return_type):
                continue
            method_spans.append((m.start(), m.group(2), return_type, m.group(3)))
        method_spans.sort(key=lambda t: t[0])

        for method_pos, action_name, return_type, params_str in method_spans:
            # Look for [HttpXxx] attribute in the 400 chars preceding the method
            lookback = content[max(0, method_pos - 400):method_pos]
            attr_match = None
            for am in _HTTP_METHOD_ATTR_RE.finditer(lookback):
                attr_match = am  # last one wins (closest to method)
            if not attr_match:
                continue
            http_method = attr_match.group(1).upper()
            method_template = attr_match.group(2) or ""
            path = _resolve_route_path(prefix, class_name, action_name, method_template)
            params = _parse_parameters(params_str)
            handlers.append(RouteHandler(
                http_method=http_method,
                path=path,
                controller=class_name,
                action=action_name,
                parameters=params,
                return_type=return_type,
            ))
    # Python FastAPI branch: scan *.py routers when present. No-op for pure
    # C# backends — rglob("*.py") yields nothing and the C# results above
    # are returned unchanged.
    handlers.extend(_extract_fastapi_handlers(be_src_path))
    return handlers


# ── Phase 1B: Validation Rule Extraction (Controller.cs + BLL.cs) ──────────

# Validation patterns (checked against method body)
# Required: string.IsNullOrEmpty(entity.X) / string.IsNullOrWhiteSpace(entity.X)
_REQUIRED_RE = re.compile(
    r'string\.Is(?:Null)?Or(?:Empty|WhiteSpace)\s*\(\s*'
    r'(\w+(?:\.\w+)?)'  # capture: entity.X  OR  X
    r'\s*\)',
)
# Required: entity.X == 0 / entity.X == "" / entity.X == string.Empty
# Conservative: require entity./input./param./dto./model. prefix to avoid
# false positives like `i == 0` in for loops, `count == 0` in conditionals.
_REQUIRED_ZERO_RE = re.compile(
    r'(?:entity|input|param|dto|model|request|command|obj|item|data)\.(\w+)\s*==\s*(0|""|string\.Empty)\b',
)
# Unique: existing != null / _.QueryAsync(...) != null / AnyAsync(...)
_UNIQUE_NULL_RE = re.compile(
    r'(\w+)\s*!=\s*null\b',  # capture: existing
)
# Format: Regex.IsMatch(entity.X, "pattern") OR Regex.IsMatch(entity.X, @"pattern")
# C# verbatim strings: @"..." — handle optional @ prefix before opening quote.
_REGEX_ISMATCH_RE = re.compile(
    r'Regex\.IsMatch\s*\(\s*(\w+(?:\.\w+)?)\s*,\s*@?["\']([^"\']+)["\']\s*\)',
)
# MaxLength: entity.X.Length > N
_MAXLENGTH_RE = re.compile(
    r'(\w+(?:\.\w+)?)\.Length\s*>\s*(\d+)',
)
# Error message: Message = "..." / Message = @"..." / return new TData { Message = "..." }
# C# verbatim strings: @"..." — handle optional @ prefix before opening quote.
_MESSAGE_RE = re.compile(
    r'Message\s*=\s*@?["\']([^"\']+)["\']',
)
# Already-exists message heuristic for unique rules
_ALREADY_EXISTS_RE = re.compile(
    r'(?:already exists|duplicate|已存在|重复|不能为空)',
    re.IGNORECASE,
)

# BLL class declaration: public class XxxBLL
_BLL_CLASS_RE = re.compile(
    r'public\s+class\s+(\w+BLL)\s*(?::\s*\w+)?\s*\{',
)
# BLL method: public async Task<TData<...>> MethodName(...) — captures return_type, name, params
_BLL_METHOD_RE = re.compile(
    r'public\s+(?:async\s+)?(\S+)\s+(\w+)\s*\(([^)]*)\)',
    re.DOTALL,
)
_BLL_RETURN_TYPE_OK = re.compile(r'^(Task<.+>|TData.+|Task)$')


def _extract_field_name(raw_field: str) -> str:
    """Normalize raw field reference to clean field name.

    Examples:
      entity.UserName → UserName
      entity.User.Name → User.Name  (keep nested path)
      input.Id        → Id
      param.Alias     → Alias
      UserName        → UserName
    """
    if not raw_field:
        return ""
    # Strip common prefixes: entity. / input. / param. / dto. / model.
    parts = raw_field.split(".")
    if len(parts) > 1 and parts[0].lower() in {
        "entity", "input", "param", "dto", "model", "request", "command",
        "obj", "item", "data",
    }:
        return ".".join(parts[1:])
    return raw_field


def _line_number_at(content: str, pos: int) -> int:
    """Return 1-based line number for character position `pos` in `content`."""
    return content.count("\n", 0, pos) + 1


def _find_nearest_message(content: str, rule_pos: int, search_window: int = 200) -> str:
    """Find nearest `Message = "..."` within search_window chars after rule_pos.

    Used to attach error messages to validation rules. Falls back to "" if no
    message found in the same conditional block.
    """
    window = content[rule_pos:rule_pos + search_window]
    m = _MESSAGE_RE.search(window)
    return m.group(1) if m else ""


def _extract_method_body(content: str, method_start: int) -> Tuple[str, int, int]:
    """Extract method body (between { and matching }) starting at method_start.

    Returns (body, body_start_pos, body_end_pos). Body excludes the wrapping { }.
    """
    # Find opening brace after method signature
    brace_start = content.find("{", method_start)
    if brace_start == -1:
        return "", 0, 0
    depth = 1
    pos = brace_start + 1
    while pos < len(content) and depth > 0:
        if content[pos] == "{":
            depth += 1
        elif content[pos] == "}":
            depth -= 1
        pos += 1
    body = content[brace_start + 1:pos - 1]
    return body, brace_start + 1, pos - 1


def _extract_validation_rules_from_block(
    body: str,
    body_offset: int,
    full_content: str,
    source_file: str,
    source_kind: str,
    controller: str = "",
    action: str = "",
) -> List[ValidationRule]:
    """Extract validation rules from a method body.

    Args:
        body: method body text (without wrapping braces)
        body_offset: character offset of `body[0]` in `full_content`
        full_content: full file content (for line number calculation)
        source_file: absolute path of source .cs file
        source_kind: "controller" | "bll"
        controller: controller class name (when source_kind="controller")
        action: action method name (when source_kind="controller")

    Returns:
        List of ValidationRule with .source_file / .source_line / .source /
        .controller / .action populated.
    """
    rules: List[ValidationRule] = []
    seen: set = set()  # dedupe (field, rule, value) within same method

    def _add_rule(raw_field: str, rule: str, value: str, message: str, body_pos: int) -> None:
        field = _extract_field_name(raw_field)
        if not field:
            return
        key = (field, rule, value)
        if key in seen:
            return
        seen.add(key)
        # Calculate absolute position in full content for line number
        abs_pos = body_offset + body_pos
        line_no = _line_number_at(full_content, abs_pos)
        rules.append(ValidationRule(
            field=field,
            rule=rule,
            value=value,
            message=message,
            source=source_kind,
            source_file=source_file,
            source_line=line_no,
            controller=controller,
            action=action,
        ))

    # 1) Required: string.IsNullOrEmpty(entity.X)
    for m in _REQUIRED_RE.finditer(body):
        message = _find_nearest_message(body, m.end(), search_window=300)
        _add_rule(m.group(1), "required", "", message, m.start())

    # 2) Required: entity.X == 0 / entity.X == "" / entity.X == string.Empty
    #    Conservative regex requires entity./input./param./ prefix → fewer false positives
    for m in _REQUIRED_ZERO_RE.finditer(body):
        field = m.group(1)  # captures just "X" (prefix stripped by regex)
        message = _find_nearest_message(body, m.end(), search_window=300)
        _add_rule(field, "required", "", message, m.start())

    # 3) Format: Regex.IsMatch(entity.X, "pattern")
    for m in _REGEX_ISMATCH_RE.finditer(body):
        message = _find_nearest_message(body, m.end(), search_window=300)
        _add_rule(m.group(1), "format", m.group(2), message, m.start())

    # 4) MaxLength: entity.X.Length > N
    for m in _MAXLENGTH_RE.finditer(body):
        message = _find_nearest_message(body, m.end(), search_window=300)
        _add_rule(m.group(1), "maxlength", m.group(2), message, m.start())

    # 5) Unique: existing != null / _.QueryAsync(...) != null
    #    Only emit when nearest message contains "exists"/"duplicate"/etc.
    for m in _UNIQUE_NULL_RE.finditer(body):
        var_name = m.group(1)
        # Look for message in window AFTER the null check
        message = _find_nearest_message(body, m.end(), search_window=400)
        if not message:
            continue
        if not _ALREADY_EXISTS_RE.search(message):
            continue
        # Best-effort field extraction: scan backwards for QueryAsync(entity.X, ...)
        # Pattern: QueryAsync(projectId, entity.Alias, entity.Context) — last entity.X
        back_window = body[max(0, m.start() - 300):m.start()]
        query_match = re.findall(r'(?:QueryAsync|GetAsync|FindAsync)\s*\(([^)]+)\)', back_window)
        if query_match:
            args = query_match[-1].split(",")
            # Take last arg that looks like entity.X
            field_arg = None
            for arg in reversed(args):
                arg = arg.strip()
                if re.match(r'\w+\.\w+', arg):
                    field_arg = arg
                    break
            if field_arg:
                _add_rule(field_arg, "unique", "", message, m.start())
                continue
        # Fallback: use var name (existing → existing)
        _add_rule(var_name, "unique", "", message, m.start())

    return rules


def extract_controller_validation(
    be_src_path: Path,
    route_handlers: List[RouteHandler],
) -> Dict[Tuple[str, str], List[ValidationRule]]:
    """Extract validation rules from Controller.cs files.

    For each route handler, find the action method body in the controller file
    and extract validation rules from it.

    Args:
        be_src_path: path to BE Controllers directory
        route_handlers: route handlers from extract_route_handlers

    Returns:
        Dict mapping (controller, action) → List[ValidationRule]
    """
    result: Dict[Tuple[str, str], List[ValidationRule]] = {}

    # Group route handlers by controller file
    handlers_by_controller: Dict[str, List[RouteHandler]] = {}
    for h in route_handlers:
        handlers_by_controller.setdefault(h.controller, []).append(h)

    for file_path, class_name, content in _extract_controllers(be_src_path):
        if class_name not in handlers_by_controller:
            continue
        # Find each action method's body
        method_spans: List[Tuple[int, str, str]] = []  # (pos, name, params_str)
        for m in _ACTION_METHOD_RE.finditer(content):
            return_type = m.group(1)
            if not _ACTION_RETURN_TYPE_OK.match(return_type):
                continue
            method_spans.append((m.start(), m.group(2), m.group(3)))
        method_spans.sort(key=lambda t: t[0])

        # Build action → body map
        for i, (method_pos, action_name, _params) in enumerate(method_spans):
            body, body_start, _body_end = _extract_method_body(content, method_pos)
            if not body:
                continue
            rules = _extract_validation_rules_from_block(
                body=body,
                body_offset=body_start,
                full_content=content,
                source_file=file_path,
                source_kind="controller",
                controller=class_name,
                action=action_name,
            )
            if rules:
                result[(class_name, action_name)] = rules

    return result


def extract_bll_validation(be_root_path: Path) -> List[ValidationRule]:
    """Extract validation rules from BLL.cs files.

    Phase 1B Task 1.6: Parse BLL methods for validation patterns. BLL files
    are looked up via `be_root_path.rglob("*BLL.cs")`. Caller is responsible
    for passing the correct BE root (typically the solution root containing
    both YiSha.Web/ and YiSha.Business/).

    Rules from BLL are NOT directly tied to a specific (controller, action)
    endpoint — they apply to the business operation. They will be matched to
    api_contracts by method-name heuristics in build_api_contracts.

    Args:
        be_root_path: BE root directory containing both Controllers and BLL
                      source (e.g. cn_digital_aitesting_mcpplaywright/).

    Returns:
        List of ValidationRule with source="bll" / source_file / source_line.
        controller left empty; action set to BLL method name.
    """
    rules: List[ValidationRule] = []
    if not be_root_path.exists():
        return rules

    # Find all *BLL.cs files via rglob from BE root
    bll_files = list(be_root_path.rglob("*BLL.cs"))
    for cs_file in bll_files:
        content = _read(cs_file)
        if not content:
            continue
        m = _BLL_CLASS_RE.search(content)
        if not m:
            continue
        class_name = m.group(1)

        # Find each BLL method's body
        method_spans: List[Tuple[int, str, str]] = []
        for mm in _BLL_METHOD_RE.finditer(content):
            return_type = mm.group(1)
            if not _BLL_RETURN_TYPE_OK.match(return_type):
                continue
            method_spans.append((mm.start(), mm.group(2), mm.group(3)))
        method_spans.sort(key=lambda t: t[0])

        for i, (method_pos, method_name, _params) in enumerate(method_spans):
            body, body_start, _body_end = _extract_method_body(content, method_pos)
            if not body:
                continue
            method_rules = _extract_validation_rules_from_block(
                body=body,
                body_offset=body_start,
                full_content=content,
                source_file=str(cs_file),
                source_kind="bll",
                controller="",  # BLL has no controller
                action=method_name,  # BLL method name (used for matching)
            )
            # Tag each rule with action=method_name for cross-ref
            for r in method_rules:
                r.action = method_name
            rules.extend(method_rules)

    return rules


# ── Phase 1B Task 1.14: BE→FE field mapping ────────────────────────────────

def map_be_to_fe_fields(
    validation_rules: List[ValidationRule],
    fe_labels: List[LabelEntry],
) -> None:
    """Map BE validation rule fields to FE Form.Item labels (case-insensitive).

    Spec Task 1.14: name-based mapping. For each validation rule, find FE
    LabelEntry (element_type=form_field) whose `field_name` matches the BE
    field name case-insensitively. Mutates validation_rules in place:
      - On match: r.fe_label = matched label, r.manual_mapping_needed = False
      - On mismatch: r.fe_label = "", r.manual_mapping_needed = True

    Args:
        validation_rules: list of rules (mutated in place)
        fe_labels: list of FE LabelEntry from probe_frontend
    """
    # Build lookup: lower(field_name) → label
    fe_name_to_label: Dict[str, str] = {}
    for lbl in fe_labels:
        if lbl.element_type != "form_field":
            continue
        if not lbl.field_name:
            continue
        key = lbl.field_name.lower()
        # First match wins (if duplicate field_name, prefer first)
        if key not in fe_name_to_label:
            fe_name_to_label[key] = lbl.label

    for r in validation_rules:
        # Strip nested path: "User.Name" → "Name" for matching
        be_field = r.field.split(".")[-1]
        key = be_field.lower()
        if key in fe_name_to_label:
            r.fe_label = fe_name_to_label[key]
            r.manual_mapping_needed = False
        else:
            r.fe_label = ""
            r.manual_mapping_needed = True


# ── Phase 1B Task 1.7: Build api_contracts.json ────────────────────────────

def build_api_contracts(
    route_handlers: List[RouteHandler],
    controller_validation: Dict[Tuple[str, str], List[ValidationRule]],
    bll_validation: List[ValidationRule],
    fe_labels: List[LabelEntry],
) -> List[ApiContract]:
    """Build complete API contracts: route + validation rules + FE mapping.

    Spec Task 1.7: {endpoint, method, parameters, validation_rules}

    Args:
        route_handlers: from extract_route_handlers
        controller_validation: from extract_controller_validation
        bll_validation: from extract_bll_validation (matched by action name)
        fe_labels: from probe_frontend (for BE→FE mapping)

    Returns:
        List[ApiContract] with validation_rules and fe_label mapping applied.
    """
    # Index BLL rules by action name (BLL method name) for heuristic matching
    bll_by_action: Dict[str, List[ValidationRule]] = {}
    for r in bll_validation:
        bll_by_action.setdefault(r.action, []).append(r)

    contracts: List[ApiContract] = []
    for h in route_handlers:
        # 1) Controller validation rules (exact match on (controller, action))
        ctrl_rules = list(controller_validation.get((h.controller, h.action), []))

        # 2) BLL validation rules (heuristic: BLL method name matches action name
        #    OR common variants SaveForm/Save/DraftForm all map to BLL.SaveForm)
        bll_rules: List[ValidationRule] = []
        candidate_actions = {
            h.action,
            h.action.replace("Form", ""),      # SaveForm → Save
            h.action.replace("DraftForm", "Save"),  # DraftForm → Save
            h.action + "Form",                 # Save → SaveForm
        }
        for cand in candidate_actions:
            if cand in bll_by_action:
                bll_rules = bll_by_action[cand]
                break

        # Merge: controller rules first, then BLL rules (dedupe by field+rule)
        seen_keys: set = set()
        merged: List[ValidationRule] = []
        for r in ctrl_rules + bll_rules:
            key = (r.field, r.rule, r.value)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            merged.append(r)

        # 3) Apply BE→FE field mapping (mutates rules in place)
        map_be_to_fe_fields(merged, fe_labels)

        contracts.append(ApiContract(
            endpoint=f"{h.http_method} {h.path}",
            method=h.http_method,
            path=h.path,
            controller=h.controller,
            action=h.action,
            parameters=h.parameters,
            return_type=h.return_type,
            validation_rules=merged,
        ))
    return contracts


# ── Data Flow Map (FE ↔ BE cross-reference) ─────────────────────────────────

# FE: import { X, Y } from '@/api/projectApi'
_FE_API_IMPORT_RE = re.compile(
    r'import\s+\{([^}]+)\}\s+from\s+[\'"](@/api/[^\'"]+|(\.\./)+api/[^\'"]+)[\'"]',
)
# FE: axiosInstance.get('Controller/Action') or fetch('Controller/Action')
_FE_DIRECT_CALL_RE = re.compile(
    r'(?:axiosInstance|axios|fetch)\s*\.\s*(?:get|post|put|delete)\s*\(\s*[\'"`]([^\'"`]+)',
)


def extract_data_flow_map(
    fe_src_path: Path,
    fe_routes: List[RouteEntry],
    be_handlers: List[RouteHandler],
) -> List[DataFlow]:
    """Cross-reference FE pages with BE route handlers.

    Best-effort: scans FE page components for direct API calls + service-layer imports.
    Returns data flows with confidence levels.
    """
    flows: List[DataFlow] = []
    route_index: Dict[str, RouteHandler] = {h.path: h for h in be_handlers}

    routes_dir = fe_src_path / "routes"
    # Reuse fe_probe's import resolver
    from semantic_harness._10_source_probe.fe_probe import _resolve_component_path, _read as _fe_read

    seen_evidence: set = set()

    for route in fe_routes:
        if not route.component_import:
            continue
        page_file = _resolve_component_path(route.component_import, routes_dir)
        if not page_file or not page_file.exists():
            continue

        content = _fe_read(page_file)
        if not content:
            continue

        # 1) Direct calls: axiosInstance.get('Controller/Action')
        for m in _FE_DIRECT_CALL_RE.finditer(content):
            url_path = m.group(1).strip().lstrip("/")
            if url_path in route_index:
                h = route_index[url_path]
                evidence = f"direct call in {page_file.name}"
                key = f"{route.page_name}|{h.http_method} {h.path}|{evidence}"
                if key in seen_evidence:
                    continue
                seen_evidence.add(key)
                flows.append(DataFlow(
                    fe_page=route.page_name,
                    fe_action=f"direct call",
                    be_route=f"{h.http_method} {h.path}",
                    confidence="direct",
                    evidence=evidence,
                ))

        # 2) Service-layer imports: import { X } from '@/api/projectApi'
        for m in _FE_API_IMPORT_RE.finditer(content):
            imported_names = [n.strip() for n in m.group(1).split(",") if n.strip()]
            for func_name in imported_names:
                # Without parsing the service file, we can't resolve the URL
                # Mark as low_confidence
                evidence = f"imports {func_name} (unresolved) in {page_file.name}"
                key = f"{route.page_name}|{func_name}|{evidence}"
                if key in seen_evidence:
                    continue
                seen_evidence.add(key)
                flows.append(DataFlow(
                    fe_page=route.page_name,
                    fe_action=f"calls {func_name}",
                    be_route="(unresolved)",
                    confidence="low_confidence",
                    evidence=evidence,
                ))

    return flows


# ── Main Entry Point ─────────────────────────────────────────────────────────

def _resolve_be_root(be_src_path: Path) -> Path:
    """Resolve BE root directory from be_src_path (Controllers dir).

    BE source layout:
      cn_digital_aitesting_mcpplaywright/        ← BE root (returned)
      ├── YiSha.Web/YiSha.Admin.WebApi/Controllers/  ← be_src_path (input)
      └── YiSha.Business/YiSha.Business/*BLL.cs

    Returns be_src_path.parent.parent.parent (3 levels up from Controllers).
    """
    return be_src_path.parent.parent.parent


def probe_backend(
    be_src_path: Path,
    fe_routes: List[RouteEntry],
    fe_labels: List[LabelEntry],
    fe_src_path: Path,
) -> ProbeResults:
    """Complete BE probe: route handlers + data flow map + api_contracts.

    Phase 1B (2026-07-29): also extracts validation rules from Controller.cs
    inline checks AND BLL.cs validation patterns, then builds api_contracts
    with BE→FE field mapping (Task 1.14).

    Args:
        be_src_path: path to BE Controllers directory
        fe_routes: FE routes (for cross-ref)
        fe_labels: FE labels (for BE→FE field mapping)
        fe_src_path: FE src root (for cross-ref)

    Returns:
        ProbeResults with BE sections filled (route_handlers, data_flow_map,
        api_contracts).
    """
    results = ProbeResults()

    # 1. Extract route handlers
    results.route_handlers = extract_route_handlers(be_src_path)
    logger.info("Extracted %d route handlers", len(results.route_handlers))

    # 2. Build data flow map (FE ↔ BE cross-ref)
    if fe_routes:
        results.data_flow_map = extract_data_flow_map(fe_src_path, fe_routes, results.route_handlers)
        logger.info("Built %d data flows", len(results.data_flow_map))

    # 3. Phase 1B: Extract validation rules from Controller.cs inline checks
    controller_validation = extract_controller_validation(be_src_path, results.route_handlers)
    total_ctrl_rules = sum(len(v) for v in controller_validation.values())
    logger.info("Extracted %d controller validation rules (across %d endpoints)",
                total_ctrl_rules, len(controller_validation))

    # 4. Phase 1B: Extract validation rules from BLL.cs
    be_root = _resolve_be_root(be_src_path)
    bll_validation = extract_bll_validation(be_root)
    logger.info("Extracted %d BLL validation rules", len(bll_validation))

    # 5. Phase 1B Task 1.7 + 1.14: Build api_contracts with BE→FE field mapping
    results.api_contracts = build_api_contracts(
        route_handlers=results.route_handlers,
        controller_validation=controller_validation,
        bll_validation=bll_validation,
        fe_labels=fe_labels,
    )
    contracts_with_rules = sum(1 for c in results.api_contracts if c.validation_rules)
    total_rules = sum(len(c.validation_rules) for c in results.api_contracts)
    mapped_count = sum(
        1 for c in results.api_contracts for r in c.validation_rules if r.fe_label
    )
    unmapped_count = total_rules - mapped_count
    logger.info(
        "Built %d api_contracts (%d with rules, %d total rules, %d mapped to FE, %d manual_mapping_needed)",
        len(results.api_contracts), contracts_with_rules, total_rules,
        mapped_count, unmapped_count,
    )

    return results
