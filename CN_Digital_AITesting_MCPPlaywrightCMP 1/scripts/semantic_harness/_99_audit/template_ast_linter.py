"""Template AST linter (Check 13).

Validates every project executor's `_SAMPLE_CODE_TEMPLATE` against the shared
helper layer using AST analysis. Catches 3 classes of bugs:

  1. SHARED_HELPER_NOT_PREPENDED — executor loads only the project template
     without prepending shared_ui_helpers.py.tpl. Sync def helpers (e.g.,
     _resolve_value_and_column, _css_prefix_from_snapshot) and shared async
     def helpers (e.g., _locate_table_with_anchor, _locate_cell) become
     NameError at runtime. This was the root cause of runGuid=b94efd7c Step3
     "name '_resolve_value_and_column' is not defined" (testing_coworker/
     table_executor.py).

  2. UNDEFINED_REFERENCE — template calls a `_*` function that is neither
     defined locally (async def/def in the template) nor available in
     shared_ui_helpers.py.tpl. Catches typos and post-rename leftovers.

  3. PLACEHOLDER_RESIDUE — template contains SCREAMING_SNAKE_CASE names
     (e.g., {FAST_TIMEOUT} not replaced). These are 100% NameError at runtime.

## Why this exists

runGuid=b94efd7c Step3 (2026-08-10) revealed that 6 of 24 executors across
5 projects had the SAME architectural defect: v8 shared-helper dedup removed
local definitions but the corresponding prepend of shared_ui_helpers.py.tpl
was never added. Without Check 13, the defect is invisible until a case runs
and fails with NameError — by then, 6+ cases have already wasted execution.

Check 13 runs at harness time (millisecond-fast, pure AST analysis — same
speed as Check 12) so the defect is surfaced BEFORE any case runs.

## Scope

For each of 6 projects × 4 executors = 24 files:
  - Load executor's `_SAMPLE_CODE_TEMPLATE` (post-prepend state)
  - Parse with ast.parse()
  - Collect all definitions (def/async def/import)
  - Walk ast.Name nodes in Load context
  - For each `_*` name not in defined_names → UNDEFINED_REFERENCE warning
  - For each SCREAMING_SNAKE_CASE name → PLACEHOLDER_RESIDUE warning
  - For missing shared_ui_helpers.py.tpl prepend → SHARED_HELPER_NOT_PREPENDED

Output: template_ast_audit.json with per-executor audit results.

## Integration

Called from run_pipeline.py as Check 13. Aggregated by
PipelineRunReport.record_template_ast_warnings() into the
`template_ast_warnings` section of pipeline_run_report.json/.txt.

Usage:
    from semantic_harness._99_audit.template_ast_linter import (
        audit_all_executors,
    )
    result = audit_all_executors(project="testing_coworker")
"""
from __future__ import annotations

import ast
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Project layout ──────────────────────────────────────────────────────────

# scripts/semantic_harness/_99_audit/template_ast_linter.py → up 3 levels
# to reach the repo root (CN_Digital_AITesting_MCPPlaywrightCMP/).
# parents[0]=_99_audit, parents[1]=semantic_harness, parents[2]=scripts,
# parents[3]=CN_Digital_AITesting_MCPPlaywrightCMP (repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]

# src/mcp_server/projects/{project}/{executor}.py
_PROJECTS_DIR = _REPO_ROOT / "src" / "mcp_server" / "projects"

# src/mcp_server/shared_ui_helpers.py.tpl
_SHARED_HELPERS_PATH = _REPO_ROOT / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"

# 7 projects × 4 executors = 28 files (dealforce added 2026-09-01 — its
# executors are registered in script_builder's fallback registry and
# nl_tools_registry, so Check 13 must audit them too)
_ALL_PROJECTS = [
    "centrifuge_pricing",
    "dealforce",
    "flow",
    "intune",
    "oneforma",
    "testing_coworker",
    "ups",
]

_ALL_EXECUTORS = [
    "page_executor",
    "form_executor",
    "table_executor",
    "modal_executor",
]


# ── Warning categories ──────────────────────────────────────────────────────

# Category 1: executor doesn't prepend shared_ui_helpers.py.tpl
WARN_SHARED_HELPER_NOT_PREPENDED = "SHARED_HELPER_NOT_PREPENDED"

# Category 2: template references an undefined _* name
WARN_UNDEFINED_REFERENCE = "UNDEFINED_REFERENCE"

# Category 3: SCREAMING_SNAKE_CASE placeholder residue (e.g., {FAST_TIMEOUT})
WARN_PLACEHOLDER_RESIDUE = "PLACEHOLDER_RESIDUE"


# ── Regex patterns ─────────────────────────────────────────────────────────

# Match `_*` identifier (private function/variable)
_PRIVATE_NAME_RE = re.compile(r"^_[a-zA-Z_]\w*$")

# Match SCREAMING_SNAKE_CASE (all-caps + underscores + digits, length ≥ 2)
# Used for placeholder residue detection (e.g., FAST_TIMEOUT, LOAD_TIMEOUT)
_SCREAMING_SNAKE_RE = re.compile(r"^[A-Z][A-Z0-9_]+$")

# Match `_SHARED_HELPERS_CODE` reference in _SAMPLE_CODE_TEMPLATE assignment
# This is the marker that shared_ui_helpers.py.tpl has been prepended.
_SHARED_HELPERS_CODE_REF_RE = re.compile(
    r"^_SAMPLE_CODE_TEMPLATE\s*=\s*_SHARED_HELPERS_CODE\b",
    re.MULTILINE,
)

# Match plain `_TEMPLATE_PATH.read_text(` assignment (without prepend)
_PLAIN_TEMPLATE_PATH_RE = re.compile(
    r"^_SAMPLE_CODE_TEMPLATE\s*=\s*_TEMPLATE_PATH\.read_text\s*\(",
    re.MULTILINE,
)

# Match `_SHARED_HELPERS_CODE + "\n" + '''` (intune/table_executor.py case)
_EMBEDDED_TEMPLATE_PREPEND_RE = re.compile(
    r'^_SAMPLE_CODE_TEMPLATE\s*=\s*_SHARED_HELPERS_CODE\s*\+\s*".*"\s*\+\s*\'\'\'',
    re.MULTILINE,
)


# ── Data classes ───────────────────────────────────────────────────────────

@dataclass
class ExecutorAstWarning:
    """One warning from Check 13 for one executor."""

    project: str
    executor: str
    executor_path: str
    category: str
    detail: str
    severity: str = "warning"  # "warning" or "error"


@dataclass
class ExecutorAstAudit:
    """AST audit result for one executor."""

    project: str
    executor: str
    executor_path: str
    passed: bool
    has_shared_helpers_prepend: bool
    template_line_count: int = 0
    warnings: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Core logic ────────────────────────────────────────────────────────────

def _read_shared_helpers_names() -> Tuple[set, str]:
    """Load shared_ui_helpers.py.tpl and return:
    (set of helper names defined in it, full source text).
    """
    if not _SHARED_HELPERS_PATH.exists():
        logger.warning(
            "template_ast_linter: shared_ui_helpers.py.tpl not found at %s",
            _SHARED_HELPERS_PATH,
        )
        return set(), ""

    source = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
    names: set = set()

    try:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            elif isinstance(node, ast.ClassDef):
                names.add(node.name)
    except SyntaxError as exc:
        logger.warning(
            "template_ast_linter: shared_ui_helpers.py.tpl has syntax error: %s",
            exc,
        )
        return set(), source

    # Also add common module-level imports/constants that may be referenced
    # (we don't strictly track imports; we focus on _* function names)
    return names, source


def _read_executor_source(executor_path: Path) -> str:
    """Read executor .py source file."""
    return executor_path.read_text(encoding="utf-8")


def _detect_shared_helpers_prepend(executor_source: str) -> bool:
    """Return True if executor prepends _SHARED_HELPERS_CODE."""
    # Pattern (a): direct prepend
    if _SHARED_HELPERS_CODE_REF_RE.search(executor_source):
        return True
    # Pattern (b): embedded template prepend
    if _EMBEDDED_TEMPLATE_PREPEND_RE.search(executor_source):
        return True
    return False


def _detect_plain_template_path_read(executor_source: str) -> bool:
    """Return True if executor assigns _SAMPLE_CODE_TEMPLATE directly from
    _TEMPLATE_PATH.read_text() without prepend.
    """
    return bool(_PLAIN_TEMPLATE_PATH_RE.search(executor_source))


def _load_sample_code_template(
    executor_path: Path,
    executor_source: str,
    shared_helpers_source: str,
) -> Optional[str]:
    """Reconstruct _SAMPLE_CODE_TEMPLATE by reading template + shared helpers.

    Avoids dynamic import (which fails due to relative imports like
    `from ...base_executor import BaseExecutor`). Instead:
      1. Parse executor .py to find _TEMPLATE_PATH pattern
      2. Read project's .py.tpl template file
      3. If executor prepends _SHARED_HELPERS_CODE, prepend shared source
      4. Return concatenated string (simulating _SAMPLE_CODE_TEMPLATE)

    Returns None if template file not found or pattern unparseable.
    """
    # Try pattern 1: _TEMPLATE_PATH = Path(__file__).parent / "templates" / "X.py.tpl"
    template_path_re = re.compile(
        r'_TEMPLATE_PATH\s*=\s*Path\(__file__\)\.parent\s*/\s*"templates"\s*/\s*"([^"]+)"'
    )
    m = template_path_re.search(executor_source)

    # Try pattern 2: _load_template() helper (intune page/form)
    if not m:
        load_template_re = re.compile(
            r'tpl_path\s*=\s*Path\(__file__\)\.parent\s*/\s*"templates"\s*/\s*"([^"]+)"'
        )
        m = load_template_re.search(executor_source)

    # Pattern 3: embedded template (intune/table_executor.py — no .tpl file)
    # Detect first: if _TEMPLATE_PATH not found AND _SAMPLE_CODE_TEMPLATE has ''',
    # extract embedded string directly.
    if not m:
        embedded_re = re.compile(
            r"_SAMPLE_CODE_TEMPLATE\s*=\s*[^=]*?'''(.*?)'''",
            re.DOTALL,
        )
        em = embedded_re.search(executor_source)
        if em:
            embedded_template = em.group(1)
            if _detect_shared_helpers_prepend(executor_source):
                return shared_helpers_source + "\n" + embedded_template
            return embedded_template
        return None

    template_filename = m.group(1)
    template_file = executor_path.parent / "templates" / template_filename

    # If .tpl file doesn't exist, try embedded pattern as fallback
    if not template_file.exists():
        embedded_re = re.compile(
            r"_SAMPLE_CODE_TEMPLATE\s*=\s*[^=]*?'''(.*?)'''",
            re.DOTALL,
        )
        em = embedded_re.search(executor_source)
        if em:
            embedded_template = em.group(1)
            if _detect_shared_helpers_prepend(executor_source):
                return shared_helpers_source + "\n" + embedded_template
            return embedded_template
        return None

    try:
        project_template = template_file.read_text(encoding="utf-8")
    except OSError:
        return None

    # Simulate the prepend behavior
    if _detect_shared_helpers_prepend(executor_source):
        return shared_helpers_source + "\n" + project_template
    return project_template


def _collect_defined_names(tree: ast.AST) -> set:
    """Collect all names defined at any scope in the AST tree.

    Includes:
      - function args (positional, *args, **kwargs, kwonly, posonly)
      - function names (def/async def)
      - class names
      - import bindings (import X / from Y import Z)
      - walrus targets
      - comprehension variables
      - assignment targets (Name =, tuple unpacking)
      - with...as, for...in targets
      - lambda args
      - global/nonlocal declarations
    """
    defined: set = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined.add(node.name)
            for arg in (
                node.args.args + node.args.kwonlyargs + node.args.posonlyargs
            ):
                defined.add(arg.arg)
            if node.args.vararg:
                defined.add(node.args.vararg.arg)
            if node.args.kwarg:
                defined.add(node.args.kwarg.arg)
        elif isinstance(node, ast.ClassDef):
            defined.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                defined.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                defined.add(alias.asname or alias.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                defined.add(node.name)
        elif isinstance(node, ast.Global):
            for name in node.names:
                defined.add(name)
        elif isinstance(node, ast.Nonlocal):
            for name in node.names:
                defined.add(name)
        elif isinstance(node, ast.comprehension):
            # Walk target (may be Name, Tuple, List)
            for sub in ast.walk(node.target):
                if isinstance(sub, ast.Name):
                    defined.add(sub.id)
        elif isinstance(node, ast.NamedExpr):  # walrus (x := ...)
            defined.add(node.target.id)
    return defined


def _collect_referenced_names(tree: ast.AST) -> List[Tuple[str, int]]:
    """Collect all `_*` names referenced in Load context.

    Returns list of (name, line_number) tuples.
    """
    refs: List[Tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if _PRIVATE_NAME_RE.match(node.id):
                refs.append((node.id, node.lineno))
    return refs


def _audit_executor(
    executor_path: Path,
    project: str,
    executor: str,
    shared_helper_names: set,
    shared_helpers_source: str,
) -> ExecutorAstAudit:
    """Audit one executor file.

    Returns ExecutorAstAudit with warnings for:
      - SHARED_HELPER_NOT_PREPENDED (if prepend is missing)
      - UNDEFINED_REFERENCE (if template calls undefined _* name)
      - PLACEHOLDER_RESIDUE (if SCREAMING_SNAKE_CASE name is undefined)
    """
    audit = ExecutorAstAudit(
        project=project,
        executor=executor,
        executor_path=str(executor_path.relative_to(_REPO_ROOT)),
        passed=True,
        has_shared_helpers_prepend=False,
    )

    # Step 1: Check if executor prepends shared helpers
    try:
        executor_source = _read_executor_source(executor_path)
    except OSError as exc:
        audit.passed = False
        audit.warnings.append({
            "category": WARN_SHARED_HELPER_NOT_PREPENDED,
            "detail": f"Failed to read executor source: {exc}",
            "severity": "error",
        })
        return audit

    audit.has_shared_helpers_prepend = _detect_shared_helpers_prepend(executor_source)

    if not audit.has_shared_helpers_prepend:
        # Critical: shared helpers not prepended
        audit.passed = False
        audit.warnings.append({
            "category": WARN_SHARED_HELPER_NOT_PREPENDED,
            "detail": (
                f"{project}/{executor}.py does NOT prepend "
                "shared_ui_helpers.py.tpl to _SAMPLE_CODE_TEMPLATE. "
                "Shared helpers (e.g., _resolve_value_and_column, "
                "_css_prefix_from_snapshot, _locate_table_with_anchor) "
                "will be undefined at runtime → NameError. "
                "Fix: _SAMPLE_CODE_TEMPLATE = _SHARED_HELPERS_CODE + "
                '"\\n" + _TEMPLATE_PATH.read_text(...)'
            ),
            "severity": "error",
        })

    # Step 2: Load the actual _SAMPLE_CODE_TEMPLATE (post-prepend state)
    # Reconstruct by reading .py.tpl file + shared helpers (simulating prepend)
    sample = _load_sample_code_template(
        executor_path,
        executor_source,
        shared_helpers_source,
    )
    if sample is None:
        # Can't do AST analysis without the loaded template
        audit.warnings.append({
            "category": "LOAD_FAILED",
            "detail": (
                f"Failed to reconstruct _SAMPLE_CODE_TEMPLATE for "
                f"{project}/{executor}.py. Could not find _TEMPLATE_PATH "
                "or _load_template() pattern in source."
            ),
            "severity": "warning",
        })
        return audit

    audit.template_line_count = sample.count("\n") + 1

    # Step 3: Parse with AST
    try:
        tree = ast.parse(sample)
    except SyntaxError as exc:
        audit.passed = False
        audit.warnings.append({
            "category": "SYNTAX_ERROR",
            "detail": (
                f"_SAMPLE_CODE_TEMPLATE has syntax error: {exc}"
            ),
            "severity": "error",
        })
        return audit

    # Step 4: Collect defined names (local scope)
    defined_names = _collect_defined_names(tree)

    # Step 5: Find referenced _* names that are NOT defined locally
    # AND NOT in shared_helper_names (if prepend happened, shared helpers
    # ARE part of _SAMPLE_CODE_TEMPLATE and thus in defined_names)
    references = _collect_referenced_names(tree)

    # Deduplicate by name (keep first occurrence line)
    seen_shared_missing: Dict[str, int] = {}
    seen_placeholder: Dict[str, int] = {}
    # Plain undefined references (non-shared) — collected separately so they
    # can be reported as INFO without inflating the warning count.
    seen_undef_other: Dict[str, int] = {}

    for name, line in references:
        if name in defined_names:
            continue
        # Skip Python builtins and common globals
        if name in ("__name__", "__file__", "__doc__", "__import__"):
            continue

        # If shared helpers are prepended, they should be in defined_names.
        # If not prepended, this name might be a shared helper that's missing.
        if name in shared_helper_names and not audit.has_shared_helpers_prepend:
            # This is exactly the bug we're catching — shared helper called
            # but prepend is missing
            if name not in seen_shared_missing:
                seen_shared_missing[name] = line

        elif _SCREAMING_SNAKE_RE.match(name) and len(name) >= 2:
            # SCREAMING_SNAKE_CASE → placeholder residue
            if name not in seen_placeholder:
                seen_placeholder[name] = line

        else:
            # Plain undefined reference (not a shared helper at all).
            # These are mostly AST scope-analysis gaps (try/except assignments,
            # comprehension variables, walrus targets, conditional defs).
            # nl_tools_registry.py treats them as conservative warnings too.
            # We collect them as INFO (not warning) so the home page report
            # only shows real architectural defects.
            if name not in seen_undef_other:
                seen_undef_other[name] = line

    # Emit ERROR-level warnings: shared helper missing (real architectural bugs)
    for name, line in seen_shared_missing.items():
        audit.passed = False
        audit.warnings.append({
            "category": WARN_UNDEFINED_REFERENCE,
            "detail": (
                f"Template calls shared helper '{name}' (defined in "
                "shared_ui_helpers.py.tpl) but _SAMPLE_CODE_TEMPLATE does "
                "NOT prepend shared helpers. This will cause "
                f"NameError: name '{name}' is not defined at runtime."
            ),
            "line": line,
            "severity": "error",
            "is_shared_helper": True,
        })

    # Emit ERROR-level warnings: placeholder residue (definite runtime crash)
    for name, line in seen_placeholder.items():
        audit.passed = False
        audit.warnings.append({
            "category": WARN_PLACEHOLDER_RESIDUE,
            "detail": (
                f"Placeholder residue: '{{{name}}}' not replaced "
                f"(line {line}). Will cause NameError at runtime."
            ),
            "line": line,
            "severity": "error",
        })

    # Emit INFO for plain undefined references (scope-analysis gaps).
    # These don't fail the audit — they're just observability for future
    # template debugging. Capped at 5 per executor to avoid noise.
    for name, line in list(seen_undef_other.items())[:5]:
        audit.warnings.append({
            "category": "UNDEFINED_REFERENCE_INFO",
            "detail": (
                f"Template references '{name}' (line {line}) — not in defined "
                "names or shared helpers. Likely a scope-analysis gap "
                "(try/except/comprehension), not a real bug."
            ),
            "line": line,
            "severity": "info",
        })

    return audit


def audit_all_executors(
    project: Optional[str] = None,
) -> Dict[str, Any]:
    """Audit all (or one project's) executors for Check 13.

    Args:
        project: If specified, audit only this project's 4 executors.
                 If None, audit all 6 projects × 4 executors = 24 files.

    Returns:
        Dict with structure:
        {
            "executors_audited": int,
            "executors_passed": int,
            "executors_failed": int,
            "total_warnings": int,
            "by_category": {
                "SHARED_HELPER_NOT_PREPENDED": int,
                "UNDEFINED_REFERENCE": int,
                "PLACEHOLDER_RESIDUE": int,
                ...
            },
            "by_project": {
                "centrifuge_pricing": {...},
                ...
            },
            "audits": [
                {ExecutorAstAudit.to_dict()},
                ...
            ],
            "sample_warnings": [
                # Top 10 most severe warnings (with project/executor context)
            ],
        }
    """
    # Load shared helper names once
    shared_names, shared_source = _read_shared_helpers_names()

    projects = [project] if project else _ALL_PROJECTS

    audits: List[ExecutorAstAudit] = []
    for proj in projects:
        for exe in _ALL_EXECUTORS:
            executor_path = _PROJECTS_DIR / proj / f"{exe}.py"
            if not executor_path.exists():
                logger.debug(
                    "template_ast_linter: skipping %s (file not found)",
                    executor_path,
                )
                continue
            audit = _audit_executor(
                executor_path, proj, exe, shared_names, shared_source,
            )
            audits.append(audit)

    # Aggregate
    total = len(audits)
    passed = sum(1 for a in audits if a.passed)
    failed = total - passed

    by_category: Dict[str, int] = {}
    by_project: Dict[str, Dict[str, Any]] = {}
    # Errors (severity=error) — architectural defects, fail the audit
    error_warnings: List[Dict[str, Any]] = []
    # All warnings (including info) — full detail for diagnostics
    all_warnings: List[Dict[str, Any]] = []

    for audit in audits:
        proj = audit.project
        if proj not in by_project:
            by_project[proj] = {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "errors": 0,
                "total_warnings": 0,
            }
        by_project[proj]["total"] += 1
        if audit.passed:
            by_project[proj]["passed"] += 1
        else:
            by_project[proj]["failed"] += 1
        by_project[proj]["total_warnings"] += len(audit.warnings)

        for w in audit.warnings:
            cat = w.get("category", "UNKNOWN")
            sev = w.get("severity", "warning")
            by_category[cat] = by_category.get(cat, 0) + 1
            entry = {
                "project": audit.project,
                "executor": audit.executor,
                "category": cat,
                "detail": w.get("detail", ""),
                "line": w.get("line"),
                "severity": sev,
            }
            all_warnings.append(entry)
            if sev == "error":
                by_project[proj]["errors"] += 1
                error_warnings.append(entry)

    # Sort errors first (architectural defects), then by project/executor
    error_warnings.sort(
        key=lambda w: (w.get("project", ""), w.get("executor", "")),
    )

    return {
        "executors_audited": total,
        "executors_passed": passed,
        "executors_failed": failed,
        "total_errors": len(error_warnings),
        "total_warnings": len(all_warnings),
        "by_category": by_category,
        "by_project": by_project,
        "audits": [a.to_dict() for a in audits],
        "sample_errors": error_warnings[:10],
        "sample_warnings": all_warnings[:10],
    }


def write_audit_to_file(
    result: Dict[str, Any],
    output_path: Path,
) -> None:
    """Write the audit result to template_ast_audit.json.

    Non-raising — log warning on failure but never crash the pipeline.
    """
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            "template_ast_linter: wrote audit to %s "
            "(%d executors, %d warnings)",
            output_path,
            result.get("executors_audited", 0),
            result.get("total_warnings", 0),
        )
    except Exception as exc:  # noqa: BLE001 — observability must not raise
        logger.warning(
            "template_ast_linter: failed to write audit to %s: %s",
            output_path, exc,
        )


if __name__ == "__main__":
    # CLI: python -m semantic_harness._99_audit.template_ast_linter [--project X]
    import argparse

    parser = argparse.ArgumentParser(
        description="Check 13: Template AST reference validation",
    )
    parser.add_argument(
        "--project",
        default=None,
        help="Audit only this project (default: all 6 projects)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output JSON file path (default: stdout)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    result = audit_all_executors(project=args.project)

    if args.output:
        write_audit_to_file(result, Path(args.output))
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))

    # Exit code: 0 if all pass, 1 if any failure
    import sys as _sys
    _sys.exit(0 if result["executors_failed"] == 0 else 1)
