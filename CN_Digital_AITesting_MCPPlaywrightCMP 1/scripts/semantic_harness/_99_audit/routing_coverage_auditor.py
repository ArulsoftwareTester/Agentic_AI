"""Stage 7.5: Routing Coverage Auditor.

AST-scans each project template's if/elif/else chains on `_action`
(Layer 2) and `_target_type` (Layer 3), cross-references with generated
cases, and emits:
  - routing_coverage_matrix.json  (supported tuples)
  - routing_coverage_gaps.json    (tuples in cases but missing from templates)

Three-layer gap classification:
  - Layer 1 (context):    missing context (e.g. "sidebar") → error, blocking
  - Layer 2 (action):     missing action in template         → error, blocking
  - Layer 3 (target_type): missing target_type in action     → error, blocking
    (Task 3: upgraded from warn→error on 2026-08-17. The tail-else
    fallback in templates silently swallows unsupported target_types,
    causing the executor to do nothing for those cases. Blocking the
    pipeline forces the gap to be fixed rather than masked.)

Spec: harness-alignment-with-script-externalization-and-routing
"""
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from loguru import logger

# 4 contexts aligned with nl_tools_registry.py structured_intent_executor
SUPPORTED_CONTEXTS = ("page", "modal", "table", "form")

# Template filenames per context (relative to project templates dir)
_TEMPLATE_FILES = {
    "page": "page_template.py.tpl",
    "modal": "modal_template.py.tpl",
    "table": "table_template.py.tpl",
    "form": "form_template.py.tpl",
}


@dataclass
class RoutingGap:
    """A single routing coverage gap."""
    context: str
    action: str
    target_type: str
    case_ids: List[str] = field(default_factory=list)
    severity: str = ""       # "error" | "warn"
    extension_layer: int = 0  # 1 | 2 | 3
    fix_files: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "context": self.context,
            "action": self.action,
            "target_type": self.target_type,
            "case_ids": self.case_ids,
            "severity": self.severity,
            "extension_layer": self.extension_layer,
            "fix_files": self.fix_files,
        }


def audit_routing_coverage(project: str, output_dir: Path) -> Dict[str, Any]:
    """Main entry. Returns {"matrix": {...}, "gaps": [...]}.

    Args:
        project: Project name (e.g., "testing_coworker").
        output_dir: Directory containing generated_cases_v2.json and where
                    routing_coverage_matrix.json / routing_coverage_gaps.json
                    will be written.
    """
    # Step 1: AST-scan templates → build matrix
    matrix = _scan_templates_for_tuples(project)

    # Step 2: Read cases → extract tuples
    case_tuples = _scan_cases_for_tuples(output_dir, project)

    # Step 3: Cross-reference → classify gaps
    gaps = _classify_gaps(case_tuples, matrix)

    # Step 4: Write output files
    _write_matrix(output_dir, matrix)
    _write_gaps(output_dir, gaps)

    has_errors = any(g.severity == "error" for g in gaps)
    # Task 3: Layer 3 upgraded from warn→error, so all gaps are now errors.
    # The warn count is kept for forward-compat (future non-blocking severities).
    _warn_count = sum(1 for g in gaps if g.severity == "warn")
    logger.info(
        f"[RoutingCoverage] project={project}, contexts={len(matrix)}, "
        f"tuples_in_cases={len(case_tuples)}, gaps={len(gaps)} "
        f"({sum(1 for g in gaps if g.severity == 'error')} error, "
        f"{_warn_count} warn)"
    )

    return {"matrix": matrix, "gaps": [g.to_dict() for g in gaps]}


# ── Layer 2+3: AST-scan templates ───────────────────────────────────────────

def _scan_templates_for_tuples(project: str) -> Dict[str, Dict[str, List[str]]]:
    """AST-scan project templates. Returns {context: {action: [target_types]}}.

    For each template file (page/modal/table/form):
      - Layer 2: find if/elif chain on `_action` → extract action strings
      - Layer 3: within each action branch, find if/elif chain on
        `_target_type` → extract target_type strings
    """
    # Resolve project template directory
    repo_root = Path(__file__).resolve().parents[3]  # CN_Digital_AITesting_MCPPlaywrightCMP/
    tpl_dir = repo_root / "src" / "mcp_server" / "projects" / project / "templates"

    matrix: Dict[str, Dict[str, List[str]]] = {}

    for context, filename in _TEMPLATE_FILES.items():
        tpl_path = tpl_dir / filename
        if not tpl_path.exists():
            logger.warning(f"[RoutingCoverage] template not found: {tpl_path}")
            continue

        source = tpl_path.read_text(encoding="utf-8", errors="ignore")
        actions_map = _extract_action_branches(source)
        matrix[context] = actions_map

    return matrix


def _extract_action_branches(source: str) -> Dict[str, List[str]]:
    """Parse template source, extract {action: [target_types]} mapping.

    Looks for top-level if/elif chains comparing `_action == "xxx"`.
    Within each action branch, looks for if/elif chains comparing
    `_target_type == "yyy"`.

    Returns:
        Dict mapping action string → list of target_type strings found
        in that action's code block. If no _target_type chain found,
        returns empty list (action supports all target_types via else).
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        logger.warning(f"[RoutingCoverage] AST parse failed: {e}")
        return {}

    result: Dict[str, List[str]] = {}

    # Walk the top-level if/elif chain on _action.
    # In Python AST, `if/elif/else` is represented as:
    #   If(test=..., body=[...], orelse=[If(test=..., body=[...], orelse=[...])])
    # So we follow orelse to get the elif chain.
    # We only look at Module-level statements (depth 0), not nested ones.
    for stmt in tree.body:
        if not isinstance(stmt, ast.If):
            continue
        # Follow the if/elif chain
        _walk_action_elif_chain(stmt, result)

    return result


def _walk_action_elif_chain(if_node: ast.If, result: Dict[str, List[str]]) -> None:
    """Follow an if/elif chain on _action, extracting target_types per branch.

    The first If node tests `_action == "xxx"`. Its orelse contains the
    next elif (another If node testing `_action == "yyy"`), and so on.
    We extract target_types from each branch's body (NOT orelse — that's
    the next elif, which belongs to a different action).
    """
    current: ast.If | None = if_node
    while current is not None:
        action_str = _extract_action_from_test(current)
        if action_str is not None:
            # Extract target_types from this branch's body only (not orelse)
            target_types = _extract_target_types_from_body(current.body)
            result[action_str] = target_types

        # Follow orelse to next elif
        if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
            current = current.orelse[0]
        else:
            # orelse is either empty (no elif) or contains the else block
            # (non-If statements) — stop
            current = None


def _extract_action_from_test(if_node: ast.If) -> str | None:
    """Check if `if_node.test` is `_action == "xxx"`.

    Returns the string literal if matched, None otherwise.
    """
    test = if_node.test
    if isinstance(test, ast.Compare):
        if (isinstance(test.left, ast.Name)
                and test.left.id == "_action"
                and len(test.ops) == 1
                and isinstance(test.ops[0], ast.Eq)
                and len(test.comparators) == 1
                and isinstance(test.comparators[0], ast.Constant)):
            return test.comparators[0].value
    return None


def _extract_comparison_target(if_node: ast.If) -> str | None:
    """Check if `if_node.test` is `_action == "xxx"` or `_target_type == "xxx"`.

    Returns the string literal if matched, None otherwise.
    """
    test = if_node.test

    # Handle `if _action == "click":`
    if isinstance(test, ast.Compare):
        if (isinstance(test.left, ast.Name)
                and test.left.id == "_action"
                and len(test.ops) == 1
                and isinstance(test.ops[0], ast.Eq)
                and len(test.comparators) == 1
                and isinstance(test.comparators[0], ast.Constant)):
            return test.comparators[0].value

    return None


def _extract_target_types_from_body(body: List[ast.stmt]) -> List[str]:
    """Within an action branch body, find `_target_type == "yyy"` chain.

    Only scans the direct body statements (not nested into sub-if blocks
    that belong to different _action branches). Follows the if/elif chain
    on _target_type within this body.

    Note: a single action body may contain MULTIPLE independent
    _target_type if/elif chains (e.g., form select has both
    `if _pb_anchor and _target_type == "radio":` and
    `if _target_type in ("radio", "checkbox"):` as separate top-level
    statements). We scan ALL of them, not just the first.
    """
    target_types: List[str] = []

    # Scan ALL If statements in body that test _target_type (not just first).
    # Each independent if/elif chain on _target_type contributes target_types.
    for stmt in body:
        if not isinstance(stmt, ast.If):
            continue
        tt = _extract_target_type_from_test(stmt)
        if tt is None:
            continue

        # Follow the _target_type if/elif chain
        current: ast.If | None = stmt
        while current is not None:
            tt_val = _extract_target_type_from_test(current)
            if tt_val is not None:
                # tt_val may be "type1,type2,..." (from `in` tests) or single "type"
                for t in tt_val.split(","):
                    if t and t not in target_types:
                        target_types.append(t)
            # Follow orelse to next elif
            if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
                current = current.orelse[0]
            else:
                current = None

    return target_types


def _extract_target_type_from_test(if_node: ast.If) -> str | None:
    """Check if `if_node.test` is `_target_type == "yyy"` or `_target_type in (...)`.

    Returns a comma-joined string of target_types if matched, None otherwise.
    For `in` tests, returns "type1,type2,..." so the caller can split.

    Handles 3 AST shapes:
      1. `_target_type == "yyy"`                → ast.Compare (Eq)
      2. `_target_type in ("yyy", "zzz", ...)`   → ast.Compare (In, Tuple)
      3. `_target_type == "yyy" and ...`          → ast.BoolOp(And, [Compare, ...])
         (extracts the _target_type comparison from within the BoolOp)
    """
    test = if_node.test

    # Case 3: compound condition — `_target_type == "yyy" and ...`
    # AST: BoolOp(op=And, values=[Compare(...), ...])
    # We scan all values in the BoolOp for a _target_type comparison.
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        for value in test.values:
            tt = _extract_from_compare(value)
            if tt is not None:
                return tt
        return None

    # Cases 1 & 2: direct comparison
    return _extract_from_compare(test)


def _extract_from_compare(node: ast.expr) -> str | None:
    """Extract target_type from an ast.Compare node.

    Handles:
      - `_target_type == "yyy"`     → returns "yyy"
      - `_target_type in (...)`     → returns "yyy,zzz,..."
    """
    if not isinstance(node, ast.Compare):
        return None

    if not (isinstance(node.left, ast.Name) and node.left.id == "_target_type"):
        return None

    if len(node.ops) != 1 or len(node.comparators) != 1:
        return None

    # Case 1: _target_type == "yyy"
    if isinstance(node.ops[0], ast.Eq) and isinstance(node.comparators[0], ast.Constant):
        return node.comparators[0].value

    # Case 2: _target_type in ("yyy", "zzz", ...)
    if isinstance(node.ops[0], ast.In) and isinstance(node.comparators[0], ast.Tuple):
        values = []
        for elt in node.comparators[0].elts:
            if isinstance(elt, ast.Constant):
                values.append(str(elt.value))
        if values:
            return ",".join(values)

    return None


# ── Case tuple extraction ──────────────────────────────────────────────────

def _scan_cases_for_tuples(output_dir: Path, project: str) -> Dict[Tuple[str, str, str], List[str]]:
    """Read generated_cases_v2.json, extract (context, action, target_type) per step.

    Returns:
        Dict mapping (context, action, target_type) → list of case_ids that use it.
    """
    cases_path = output_dir / "generated_cases_v2.json"
    if not cases_path.exists():
        logger.warning(f"[RoutingCoverage] cases file not found: {cases_path}")
        return {}

    data = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = data.get("cases", [])

    tuple_map: Dict[Tuple[str, str, str], List[str]] = {}

    for case in cases:
        case_id = case.get("case_id", case.get("case_name", ""))
        # Determine context from template_type or page_name
        context = _infer_context_from_case(case)
        for step in case.get("steps", []):
            action_text = step.get("action", "")
            intent_hint = step.get("intent_hint", {})
            action_verb = intent_hint.get("action", "")
            if not action_verb:
                # Fallback: extract from action text
                action_verb = _extract_verb_from_text(action_text)
            target_type = ""
            target = intent_hint.get("target", {})
            if isinstance(target, dict):
                target_type = target.get("type", "")

            key = (context, action_verb, target_type)
            if case_id not in tuple_map.setdefault(key, []):
                tuple_map[key].append(case_id)

    return tuple_map


def _infer_context_from_case(case: Dict[str, Any]) -> str:
    """Infer context (page/modal/table/form) from case metadata."""
    template_type = case.get("template_type", "") or case.get("template", "")
    tt = template_type.lower()
    if "table" in tt:
        return "table"
    if "form" in tt:
        return "form"
    if "modal" in tt:
        return "modal"
    return "page"


def _extract_verb_from_text(action_text: str) -> str:
    """Extract action verb from action text (fallback when intent_hint missing)."""
    text = action_text.strip().lower()
    for verb in ("click", "fill", "navigate", "verify", "select", "submit", "close", "wait"):
        if text.startswith(verb):
            return verb
    return ""


# ── Gap classification ─────────────────────────────────────────────────────

def _classify_gaps(
    case_tuples: Dict[Tuple[str, str, str], List[str]],
    matrix: Dict[str, Dict[str, List[str]]],
) -> List[RoutingGap]:
    """Classify each case tuple against the matrix.

    - context not in matrix           → Layer 1, error
    - action not in matrix[context]    → Layer 2, error
    - target_type not in matrix[ctx][act] → Layer 3, error
      (Task 3: upgraded from warn→error — tail-else fallback masks gaps)
    """
    gaps: List[RoutingGap] = []

    for (context, action, target_type), case_ids in case_tuples.items():
        # Layer 1: context missing
        if context not in matrix:
            gaps.append(RoutingGap(
                context=context, action=action, target_type=target_type,
                case_ids=case_ids, severity="error", extension_layer=1,
                fix_files=[
                    "src/mcp_server/nl_tools_registry.py",
                    f"src/mcp_server/projects/<project>/{context}_executor.py (NEW)",
                    f"src/mcp_server/projects/<project>/templates/{context}_template.py.tpl (NEW)",
                ],
            ))
            continue

        actions_map = matrix[context]

        # Layer 2: action missing
        if action not in actions_map:
            fix_file = f"src/mcp_server/projects/<project>/templates/{context}_template.py.tpl"
            gaps.append(RoutingGap(
                context=context, action=action, target_type=target_type,
                case_ids=case_ids, severity="error", extension_layer=2,
                fix_files=[fix_file],
            ))
            continue

        # Layer 3: target_type missing (only if target_type is non-empty)
        # Task 3 (2026-08-17): severity upgraded from "warn" to "error".
        # The tail-else fallback in templates silently swallows unsupported
        # target_types → the executor does nothing for those cases, masking
        # the gap. Blocking the pipeline forces the fix.
        supported_types = actions_map[action]
        if target_type and supported_types and target_type not in supported_types:
            fix_file = f"src/mcp_server/projects/<project>/templates/{context}_template.py.tpl"
            gaps.append(RoutingGap(
                context=context, action=action, target_type=target_type,
                case_ids=case_ids, severity="error", extension_layer=3,
                fix_files=[fix_file],
            ))

    return gaps


# ── Output writers ─────────────────────────────────────────────────────────

def _write_matrix(output_dir: Path, matrix: Dict[str, Dict[str, List[str]]]) -> None:
    """Write routing_coverage_matrix.json."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "routing_coverage_matrix.json"
    path.write_text(json.dumps(matrix, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info(f"[RoutingCoverage] matrix written to {path}")


def _write_gaps(output_dir: Path, gaps: List[RoutingGap]) -> None:
    """Write routing_coverage_gaps.json."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "routing_coverage_gaps.json"
    data = [g.to_dict() for g in gaps]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info(f"[RoutingCoverage] gaps written to {path} ({len(gaps)} gaps)")


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    import argparse
    from semantic_harness._00_config.project_config import ProjectConfig

    parser = argparse.ArgumentParser(description="Stage 7.5: Routing Coverage Auditor")
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument("--output-dir", default=None, help="Output directory")
    args = parser.parse_args()

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()
    output_dir = Path(args.output_dir) if args.output_dir else config.output_dir

    result = audit_routing_coverage(args.project, output_dir)

    has_errors = any(g["severity"] == "error" for g in result["gaps"])
    if has_errors:
        print(f"\n=== Routing Coverage Audit for {args.project} ===")
        print(f"  FAIL: {len(result['gaps'])} gaps found ({sum(1 for g in result['gaps'] if g['severity'] == 'error')} error)")
        for g in result["gaps"]:
            if g["severity"] == "error":
                print(f"   - Layer {g['extension_layer']}: ({g['context']}, {g['action']}, {g['target_type']})")
                print(f"     Fix: {g['fix_files']}")
        sys.exit(1)
    else:
        print(f"\n=== Routing Coverage Audit for {args.project} ===")
        print(f"  PASS: {len(result['matrix'])} contexts covered, {len(result['gaps'])} non-blocking gaps")
        sys.exit(0)


if __name__ == "__main__":
    main()
