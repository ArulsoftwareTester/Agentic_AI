"""Handler logic probe — extract guard clauses + condition branches from FE
handler functions.

Phase 1C (2026-07-29): Parses .tsx/.ts handler functions (useCallback, function
declarations) to extract:
  - Guard clauses: `if (!currentSuiteId) return;` → precondition {requires_suite}
  - Condition branches: top-level if/else in handler body
  - State deps: useState/useEffect references inside the handler

Outputs HandlerLogic entries that are attached to LabelEntry (button elements
with onClick handler references) for use by:
  - Phase 4E (precondition_analyzer) → intent.precondition
  - Phase 2C (constraint_registry_builder) → per-operation preconditions

Detection patterns (spec SubTask 1.8.2):
  - `if (!currentSuiteId)` / `if (!getEffectiveSuiteId())` → requires_suite
  - `if (!currentCaseId)` / `if (!getEffectiveCaseId())` → requires_case
  - `if (!selectedProject)` / `if (!getSelectedProject())` → requires_project
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import logging
logger = logging.getLogger(__name__)

from semantic_harness._10_source_probe.static_probe import (
    LabelEntry,
    ProbeResults,
)


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class GuardClause:
    """Guard clause at the start of a handler: `if (!currentSuiteId) { return; }`.

    A guard is a conditional early-exit that prevents the handler from
    executing its main logic unless the precondition is satisfied.
    """
    handler_name: str           # e.g. "handleExcel"
    condition: str              # e.g. "!currentSuiteId"
    precondition: str           # "requires_suite" | "requires_case" | "requires_project"
    action: str                 # "return" (early exit) — only supported action
    source_file: str            # absolute path
    source_line: int            # 1-based line number


@dataclass
class ConditionBranch:
    """Top-level if/else branch inside a handler body (best-effort extraction).

    Captures conditional state-dependent operations. Used to inform Phase 4
    dry-run about state-dependent execution paths.
    """
    handler_name: str
    condition: str              # e.g. "if (xxx)" / "else if (yyy)" / "else"
    branch_type: str            # "if" | "else_if" | "else"
    actions: List[str] = field(default_factory=list)  # function calls inside branch
    source_file: str = ""
    source_line: int = 0


@dataclass
class StateDep:
    """useState/useEffect/useMemo reference inside a handler body.

    Captures runtime state requirements (e.g. handler reads `currentSuiteId`
    useState value, or sets state via `setShowModal(true)`).
    """
    handler_name: str
    state_var: str              # e.g. "currentSuiteId" / "setShowModal"
    state_type: str             # "useState" | "useEffect" | "useMemo" | "useRef" | "setState"
    effect: str                 # best-effort description: "read" / "write" / "subscribe"
    source_file: str = ""
    source_line: int = 0


@dataclass
class HandlerLogic:
    """Complete logic for a single handler function.

    Aggregates guards + branches + state_deps + derived preconditions.
    """
    handler_name: str
    source_file: str
    source_line_range: str      # "372-395"
    guards: List[GuardClause] = field(default_factory=list)
    branches: List[ConditionBranch] = field(default_factory=list)
    state_deps: List[StateDep] = field(default_factory=list)
    # Derived preconditions (one true per guard detected)
    preconditions: Dict[str, bool] = field(default_factory=dict)
    # {requires_suite: bool, requires_case: bool, requires_project: bool}

    def to_dict(self) -> Dict:
        return {
            "handler_name": self.handler_name,
            "source_file": self.source_file,
            "source_line_range": self.source_line_range,
            "guards": [asdict(g) for g in self.guards],
            "branches": [asdict(b) for b in self.branches],
            "state_deps": [asdict(s) for s in self.state_deps],
            "preconditions": self.preconditions,
        }


# ── Regex Patterns ──────────────────────────────────────────────────────────

# Guard clauses (spec SubTask 1.8.2)
_GUARD_SUITE_RE = re.compile(
    r'if\s*\(\s*!(currentSuiteId|getEffectiveSuiteId\s*\(\s*\))\s*\)',
)
_GUARD_CASE_RE = re.compile(
    r'if\s*\(\s*!(currentCaseId|getEffectiveCaseId\s*\(\s*\))\s*\)',
)
_GUARD_PROJECT_RE = re.compile(
    r'if\s*\(\s*!(selectedProject|getSelectedProject\s*\(\s*\))\s*\)',
)
# P-OntologyCascade (2026-08-24): Cascade dependency guards.
# These detect handler-level early-exits that prevent the main action
# from executing unless a UI state precondition is satisfied.
# Verified against actual frontend code:
#   - AccountTable.tsx:221 `if (selectedRowKeys.length === 0) return;`
#   - CapabilityGapDrawer/index.tsx:135 same pattern
#   - McpTestSuite.tsx:1148 `handleBatchAddToSuite` checks selectedRowKeys
#   - GroupPage.tsx:1134 `disabled={!selectedHeaderGroup || ...}`
_GUARD_ROW_SELECTED_RE = re.compile(
    r'if\s*\(\s*'
    r'(?:selectedRowKeys\.length\s*===?\s*0'           # selectedRowKeys.length === 0
    r'|!?\s*selectedRowKeys\.length'                    # !selectedRowKeys.length
    r'|!?\s*selectedRecord'                             # !selectedRecord / !selectedRecords
    r'|!?\s*selectedRows?\.length'                      # !selectedRows.length
    r'|!?\s*getSelectedRowKeys\s*\(\s*\)\.length'       # getSelectedRowKeys().length
    r'|!?\s*selectedHeaderGroup'                        # !selectedHeaderGroup (GroupPage)
    r')',
)
_GUARD_FORM_OPEN_RE = re.compile(
    r'if\s*\(\s*'
    r'(?:!?\s*(?:formVisible|formRef\.current|isFormOpen|showForm)'  # form state
    r'|!?\s*modalVisible'                                            # modal open check
    r'|!?\s*drawerVisible'                                          # drawer open check
    r'|!?\s*formDrawerVisible'                                      # form drawer open (AccountTable)
    r'|!?\s*formModalVisible'                                       # form modal open
    r'|!?\s*isVisible'                                               # generic visible check
    r')',
)
_GUARD_DATA_LOADED_RE = re.compile(
    r'if\s*\(\s*'
    r'(?:!?\s*tableData\.length'                        # !tableData.length
    r'|!?\s*data\.length'                               # !data.length
    r'|!?\s*list\.length'                               # !list.length
    r'|!?\s*dataSource\.length'                          # !dataSource.length
    r'|!?\s*records\.length'                             # !records.length
    r'|!?\s*headerGroupList\.length'                    # !headerGroupList.length (GroupPage)
    r')',
)

# Handler function declarations (captures function name + start position)
# Patterns supported:
#   const handleX = useCallback(async () => { ... });
#   const handleX = useCallback(() => { ... });
#   const handleX = () => { ... };
#   const handleX = async () => { ... };
#   function handleX() { ... }
#   const handleX = function() { ... };
_HANDLER_DECL_RE = re.compile(
    r'(?:const\s+(\w+)\s*=\s*(?:async\s+)?(?:useCallback\s*\(\s*)?(?:async\s+)?(?:\([^)]*\)|[^=])\s*=>\s*\{|'
    r'function\s+(\w+)\s*\([^)]*\)\s*\{|'
    r'const\s+(\w+)\s*=\s*(?:async\s+)?function\s*\([^)]*\)\s*\{)',
)

# if/else branches (top-level, simple cases)
_IF_BRANCH_RE = re.compile(r'\bif\s*\(([^)]+)\)\s*\{', re.DOTALL)
_ELSE_IF_BRANCH_RE = re.compile(r'\belse\s+if\s*\(([^)]+)\)\s*\{', re.DOTALL)
_ELSE_BRANCH_RE = re.compile(r'\belse\s*\{', re.DOTALL)

# Tail-anchored patterns: match ONLY at the end of the text preceding `{`.
# Used by _extract_branches to detect the keyword immediately before each `{`.
# `re.search` with `$` anchor ensures we match the last if/else before `{`,
# not an earlier sibling if-block in the same handler body.
_IF_TAIL_RE = re.compile(r'\bif\s*\(([^)]+)\)\s*$', re.DOTALL)
_ELSE_IF_TAIL_RE = re.compile(r'\belse\s+if\s*\(([^)]+)\)\s*$', re.DOTALL)
_ELSE_TAIL_RE = re.compile(r'\belse\s*$', re.DOTALL)

# useState references: `const [xxx, setXxx] = useState(...)` OR just `xxx` reads
_USESTATE_DECL_RE = re.compile(
    r'const\s+\[(\w+),\s*(\w+)\]\s*=\s*useState\s*\(',
)
# setState calls: setXxx(value)
_SETSTATE_CALL_RE = re.compile(r'\b(set[A-Z]\w*)\s*\(')
# useEffect calls: useEffect(() => { ... }, [deps])
_USEEFFECT_RE = re.compile(r'\buseEffect\s*\(')
# useMemo calls
_USEMEMO_RE = re.compile(r'\buseMemo\s*\(')
# useRef
_USEREF_RE = re.compile(r'\buseRef\s*\(')

# Function call extraction (best-effort, for branch actions)
_FUNC_CALL_RE = re.compile(r'\b([a-z]\w*(?:\.[a-zA-Z]\w*)*)\s*\(')


# ── Helpers ─────────────────────────────────────────────────────────────────

def _read(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _line_number_at(content: str, pos: int) -> int:
    """Return 1-based line number for character position `pos` in `content`."""
    return content.count("\n", 0, pos) + 1


def _find_matching_brace(content: str, open_brace_pos: int) -> int:
    """Find position AFTER the matching closing brace.

    Args:
        content: full file content
        open_brace_pos: position of the opening `{`

    Returns:
        Position immediately after the matching `}`. Returns -1 if no match.
    """
    if open_brace_pos >= len(content) or content[open_brace_pos] != "{":
        return -1
    depth = 1
    pos = open_brace_pos + 1
    # Track string literals to avoid counting braces inside strings
    in_string: Optional[str] = None  # `"`, `'`, or `` ` ``
    while pos < len(content) and depth > 0:
        ch = content[pos]
        # Handle string state
        if in_string:
            if ch == "\\":
                pos += 2  # skip escaped char
                continue
            if ch == in_string:
                in_string = None
            pos += 1
            continue
        # Not in string
        if ch in ('"', "'", "`"):
            in_string = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        pos += 1
    return pos if depth == 0 else -1


def _find_handler_functions(content: str) -> List[Tuple[str, int, int, int]]:
    """Find all handler function declarations in content.

    Returns:
        List of (handler_name, decl_start_pos, body_open_brace_pos, body_end_pos)
        body_end_pos is the position AFTER the closing brace.
    """
    handlers: List[Tuple[str, int, int, int]] = []
    for m in _HANDLER_DECL_RE.finditer(content):
        # Pick first non-None group (handler name)
        name = next((g for g in m.groups() if g), "")
        if not name:
            continue
        # Skip non-handler functions (filter by name prefix or capitalization)
        # Heuristic: handler names typically start with "handle" or are camelCase verbs
        # We're inclusive here — let consumers filter as needed
        decl_start = m.start()
        # Find the opening brace of the function body
        # The regex already matched up to `{`, so the last char of match is `{`
        body_open = m.end() - 1
        if body_open < 0 or content[body_open] != "{":
            continue
        body_end = _find_matching_brace(content, body_open)
        if body_end < 0:
            continue
        handlers.append((name, decl_start, body_open, body_end))
    return handlers


def _extract_guards(
    body: str,
    body_offset: int,
    full_content: str,
    handler_name: str,
    source_file: str,
) -> Tuple[List[GuardClause], Dict[str, bool]]:
    """Extract guard clauses from handler body.

    Returns (guards, preconditions_dict).
    """
    guards: List[GuardClause] = []
    preconditions: Dict[str, bool] = {}

    # Only scan the first 30% of the function body for guards (guards are
    # typically at the start of a handler, before the main logic)
    scan_end = min(len(body), max(500, len(body) // 3))

    for m in _GUARD_SUITE_RE.finditer(body, 0, scan_end):
        abs_pos = body_offset + m.start()
        line_no = _line_number_at(full_content, abs_pos)
        guards.append(GuardClause(
            handler_name=handler_name,
            condition=m.group(0).strip(),
            precondition="requires_suite",
            action="return",
            source_file=source_file,
            source_line=line_no,
        ))
        preconditions["requires_suite"] = True

    for m in _GUARD_CASE_RE.finditer(body, 0, scan_end):
        abs_pos = body_offset + m.start()
        line_no = _line_number_at(full_content, abs_pos)
        guards.append(GuardClause(
            handler_name=handler_name,
            condition=m.group(0).strip(),
            precondition="requires_case",
            action="return",
            source_file=source_file,
            source_line=line_no,
        ))
        preconditions["requires_case"] = True

    for m in _GUARD_PROJECT_RE.finditer(body, 0, scan_end):
        abs_pos = body_offset + m.start()
        line_no = _line_number_at(full_content, abs_pos)
        guards.append(GuardClause(
            handler_name=handler_name,
            condition=m.group(0).strip(),
            precondition="requires_project",
            action="return",
            source_file=source_file,
            source_line=line_no,
        ))
        preconditions["requires_project"] = True

    # P-OntologyCascade (2026-08-24): Cascade dependency guards.
    # See _GUARD_ROW_SELECTED_RE / _GUARD_FORM_OPEN_RE / _GUARD_DATA_LOADED_RE
    # above for pattern documentation and frontend evidence.
    for m in _GUARD_ROW_SELECTED_RE.finditer(body, 0, scan_end):
        abs_pos = body_offset + m.start()
        line_no = _line_number_at(full_content, abs_pos)
        guards.append(GuardClause(
            handler_name=handler_name,
            condition=m.group(0).strip(),
            precondition="requires_row_selected",
            action="return",
            source_file=source_file,
            source_line=line_no,
        ))
        preconditions["requires_row_selected"] = True

    for m in _GUARD_FORM_OPEN_RE.finditer(body, 0, scan_end):
        abs_pos = body_offset + m.start()
        line_no = _line_number_at(full_content, abs_pos)
        guards.append(GuardClause(
            handler_name=handler_name,
            condition=m.group(0).strip(),
            precondition="requires_form_open",
            action="return",
            source_file=source_file,
            source_line=line_no,
        ))
        preconditions["requires_form_open"] = True

    for m in _GUARD_DATA_LOADED_RE.finditer(body, 0, scan_end):
        abs_pos = body_offset + m.start()
        line_no = _line_number_at(full_content, abs_pos)
        guards.append(GuardClause(
            handler_name=handler_name,
            condition=m.group(0).strip(),
            precondition="requires_data_loaded",
            action="return",
            source_file=source_file,
            source_line=line_no,
        ))
        preconditions["requires_data_loaded"] = True

    return guards, preconditions


def _extract_branches(
    body: str,
    body_offset: int,
    full_content: str,
    handler_name: str,
    source_file: str,
) -> List[ConditionBranch]:
    """Extract top-level if/else branches from handler body (best-effort).

    Only extracts top-level branches (depth=1 in handler body). Nested branches
    inside nested functions/callbacks are skipped to reduce noise.
    """
    branches: List[ConditionBranch] = []

    # Walk the body tracking brace depth
    pos = 0
    depth = 0
    in_string: Optional[str] = None
    while pos < len(body):
        ch = body[pos]
        # String state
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
            pos += 1
            continue
        # Track brace depth (skip braces inside nested function callbacks)
        if ch == "{":
            depth += 1
            # Check if this brace opens an if/else branch at depth=1
            if depth == 1:
                # Match patterns at the END of the text immediately preceding `{`.
                # Using end-anchored regex avoids matching earlier if/else blocks
                # in the same handler body.
                before = body[:pos].rstrip()
                branch_type = ""
                condition = ""
                m_else_if = _ELSE_IF_TAIL_RE.search(before)
                m_if = _IF_TAIL_RE.search(before)
                m_else = _ELSE_TAIL_RE.search(before)
                if m_else_if:
                    branch_type = "else_if"
                    condition = f"else if ({m_else_if.group(1)})"
                elif m_if:
                    branch_type = "if"
                    condition = f"if ({m_if.group(1)})"
                elif m_else:
                    branch_type = "else"
                    condition = "else"
                if branch_type:
                    # Find matching close brace
                    branch_body_end = _find_matching_brace(body, pos)
                    if branch_body_end > 0:
                        branch_body = body[pos + 1:branch_body_end - 1]
                        # Extract function calls as actions (best-effort, top 5)
                        actions: List[str] = []
                        seen_actions: set = set()
                        for fc in _FUNC_CALL_RE.finditer(branch_body):
                            action = fc.group(1)
                            # Skip JS keywords and built-ins
                            if action in {"if", "for", "while", "return", "switch", "catch", "function"}:
                                continue
                            if action not in seen_actions:
                                seen_actions.add(action)
                                actions.append(action)
                            if len(actions) >= 5:
                                break
                        abs_pos = body_offset + pos
                        line_no = _line_number_at(full_content, abs_pos)
                        branches.append(ConditionBranch(
                            handler_name=handler_name,
                            condition=condition,
                            branch_type=branch_type,
                            actions=actions[:5],
                            source_file=source_file,
                            source_line=line_no,
                        ))
            pos += 1
            continue
        if ch == "}":
            depth -= 1
            if depth < 0:
                break  # malformed
            pos += 1
            continue
        pos += 1

    return branches


def _extract_state_deps(
    body: str,
    body_offset: int,
    full_content: str,
    handler_name: str,
    source_file: str,
) -> List[StateDep]:
    """Extract useState/useEffect references from handler body.

    Detects:
      - useState declarations (read access): `const [xxx, setXxx] = useState(...)`
      - setState calls (write access): `setXxx(value)`
      - useEffect references
      - useMemo references
    """
    deps: List[StateDep] = []
    seen: set = set()

    # useState declarations (usually not inside handler, but may be referenced)
    for m in _USESTATE_DECL_RE.finditer(body):
        state_var = m.group(1)
        setter = m.group(2)
        key = ("useState", state_var)
        if key in seen:
            continue
        seen.add(key)
        abs_pos = body_offset + m.start()
        deps.append(StateDep(
            handler_name=handler_name,
            state_var=state_var,
            state_type="useState",
            effect="read",
            source_file=source_file,
            source_line=_line_number_at(full_content, abs_pos),
        ))
        # Also record the setter as a write target
        key2 = ("setState", setter)
        if key2 not in seen:
            seen.add(key2)
            deps.append(StateDep(
                handler_name=handler_name,
                state_var=setter,
                state_type="setState",
                effect="write",
                source_file=source_file,
                source_line=_line_number_at(full_content, abs_pos),
            ))

    # setState calls (only those NOT preceded by `const [xxx, ` declaration)
    for m in _SETSTATE_CALL_RE.finditer(body):
        setter = m.group(1)
        key = ("setState_call", setter)
        if key in seen:
            continue
        # Skip if this setter was already declared via useState in this handler
        if ("setState", setter) in seen:
            continue
        seen.add(key)
        abs_pos = body_offset + m.start()
        deps.append(StateDep(
            handler_name=handler_name,
            state_var=setter,
            state_type="setState",
            effect="write",
            source_file=source_file,
            source_line=_line_number_at(full_content, abs_pos),
        ))

    # useEffect references
    for m in _USEEFFECT_RE.finditer(body):
        key = ("useEffect", m.start())
        if key in seen:
            continue
        seen.add(key)
        abs_pos = body_offset + m.start()
        deps.append(StateDep(
            handler_name=handler_name,
            state_var="",
            state_type="useEffect",
            effect="subscribe",
            source_file=source_file,
            source_line=_line_number_at(full_content, abs_pos),
        ))

    # useMemo references
    for m in _USEMEMO_RE.finditer(body):
        key = ("useMemo", m.start())
        if key in seen:
            continue
        seen.add(key)
        abs_pos = body_offset + m.start()
        deps.append(StateDep(
            handler_name=handler_name,
            state_var="",
            state_type="useMemo",
            effect="read",
            source_file=source_file,
            source_line=_line_number_at(full_content, abs_pos),
        ))

    return deps


# ── Main Probe Entry Point ──────────────────────────────────────────────────

def probe_handler_logic(fe_src_path: Path) -> List[HandlerLogic]:
    """Probe all .tsx/.ts files under fe_src_path for handler logic.

    Scans every .tsx and .ts file (excluding .test.ts/.test.tsx/.spec.ts) for
    handler function declarations. For each handler, extracts:
      - Guard clauses (requires_suite / requires_case / requires_project)
      - Top-level if/else branches (best-effort)
      - useState/useEffect/useMemo references

    Args:
        fe_src_path: FE src root directory

    Returns:
        List of HandlerLogic entries (one per handler function found).
    """
    all_handlers: List[HandlerLogic] = []
    if not fe_src_path.exists():
        return all_handlers

    # Glob all .tsx/.ts files (exclude tests)
    fe_files: List[Path] = []
    for pattern in ("**/*.tsx", "**/*.ts"):
        for p in fe_src_path.glob(pattern):
            if p.name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")):
                continue
            if "node_modules" in str(p):
                continue
            fe_files.append(p)

    logger.info("Probing %d FE files for handler logic", len(fe_files))

    for fe_file in fe_files:
        content = _read(fe_file)
        if not content:
            continue
        source_file = str(fe_file.resolve())

        for handler_name, decl_start, body_open, body_end in _find_handler_functions(content):
            body = content[body_open + 1:body_end - 1]
            body_offset = body_open + 1

            # Extract guards
            guards, preconditions = _extract_guards(
                body, body_offset, content, handler_name, source_file,
            )

            # Only keep handlers that have at least one guard OR are named handle*
            # (filter noise from arbitrary function declarations)
            is_handler_name = (
                handler_name.startswith("handle")
                or handler_name.startswith("on")
                or bool(guards)
            )
            if not is_handler_name:
                continue

            # Extract branches
            branches = _extract_branches(
                body, body_offset, content, handler_name, source_file,
            )

            # Extract state deps
            state_deps = _extract_state_deps(
                body, body_offset, content, handler_name, source_file,
            )

            start_line = _line_number_at(content, decl_start)
            end_line = _line_number_at(content, body_end - 1)
            line_range = f"{start_line}-{end_line}"

            all_handlers.append(HandlerLogic(
                handler_name=handler_name,
                source_file=source_file,
                source_line_range=line_range,
                guards=guards,
                branches=branches,
                state_deps=state_deps,
                preconditions=preconditions,
            ))

    logger.info(
        "Probed handler logic: %d handlers found (%d with guards)",
        len(all_handlers),
        sum(1 for h in all_handlers if h.guards),
    )
    return all_handlers


def attach_handler_logic_to_labels(
    labels: List[LabelEntry],
    handler_logic: List[HandlerLogic],
) -> None:
    """Attach handler logic to button labels (best-effort, by source file match).

    For each button label, look up HandlerLogic entries in the same source_file
    whose handler_name matches the button's onClick handler (if extractable).

    NOTE: This is a best-effort attachment. The fe_probe currently does not
    extract the onClick handler name from Button elements. Future enhancement:
    add `on_click_handler` field to LabelEntry, then attach precisely.

    For now, this function is a no-op stub — consumers query handler_logic
    by source_file + handler_name directly.
    """
    # No-op stub: handler_logic is consumed by Phase 4E precondition_analyzer
    # via direct lookup (not attached to LabelEntry)
    pass
