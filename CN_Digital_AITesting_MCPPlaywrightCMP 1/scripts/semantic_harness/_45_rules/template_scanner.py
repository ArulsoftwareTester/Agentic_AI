"""Template Scanner — statically extracts executor capabilities and anti-patterns
from `.py.tpl` (Python template) files.

This module is part of Task 2 (P-ExecutorCapabilities). It scans project
templates produced by the harness pipeline to surface three classes of
information that the AST linter (Check 13) cannot express:

  1. **resolved_url position** — When the project executor's `_navigate_menu`
     helper checks `_resolved_url = target.get("resolved_url")` ONLY AFTER
     many label-click / hover attempts, cases that lack a real menu item
     waste time clicking fallbacks before falling back to the URL. The
     "good" pattern checks `resolved_url` FIRST. The "bad" pattern (current
     testing_coworker/page_template.py.tpl, ~L1738) is the bug template that
     every new project inherits if no one notices.

  2. **Shared variable definitions** — Whether shared helpers like
     `_container_first_column` and `_highlight` are defined in the
     template (or in `shared_ui_helpers.py.tpl` once prepended).
     A reference (e.g. `await _container_first_column.hover()`) does NOT
     count; only an assignment or `def` counts.

  3. **Hover anti-patterns** — `await <locator>.hover(timeout=N)` used for
     existence probing (inside a for/while/try-except chain that looks like
     probing) WITHOUT a preceding `count() > 0` check on the same locator.
     The correct idiom is `if await locator.count() > 0:` then act; using
     `.hover(timeout=N)` directly relies on Playwright raising TimeoutError
     which is slower and obscures intent.

The scanner is intentionally regex/line-based (not AST) because the inputs
are template files that may contain Jinja-style `{FAST_TIMEOUT}` placeholders
— `ast.parse` would fail on the unreplaced placeholders.

Usage:
    from scripts.semantic_harness._45_rules.template_scanner import (
        scan_resolved_url_position,
        scan_shared_vars,
        scan_hover_anti_patterns,
        scan_template,
    )
    from pathlib import Path
    r = scan_template(
        Path("src/mcp_server/projects/testing_coworker/templates/page_template.py.tpl")
    )
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Project layout ──────────────────────────────────────────────────────────
# scripts/semantic_harness/_45_rules/template_scanner.py → up 3 levels
# to reach the repo root (CN_Digital_AITesting_MCPPlaywrightCMP/).
# parents[0]=_45_rules, parents[1]=semantic_harness, parents[2]=scripts,
# parents[3]=CN_Digital_AITesting_MCPPlaywrightCMP (repo root)
_REPO_ROOT = Path(__file__).resolve().parents[3]


# ── Regex patterns ──────────────────────────────────────────────────────────

# resolved_url assignment. Matches BOTH single and double quote variants:
#   _resolved_url = target.get("resolved_url")
#   _resolved_url = target.get('resolved_url')
# We allow whitespace flexibility around `=` and inside the call.
_RESOLVED_URL_RE = re.compile(
    r"_resolved_url\s*=\s*target\.get\(\s*[\"']resolved_url[\"']\s*\)"
)

# Label-click attempt patterns. A line is considered a "label-click attempt"
# if (after stripping comments) it contains any of these patterns.
#
# Patterns are intentionally broad — we'd rather over-collect and let the
# downstream rule apply a tighter filter than miss real attempts. Pure
# comment lines (starting with `#` after leading whitespace) are excluded
# by the caller before pattern matching.
_LABEL_CLICK_PATTERNS = [
    re.compile(r"\.get_by_text\s*\("),
    # `.get_by_role("menuitem"` or `.get_by_role('menuitem'` — match both
    # quote styles. We don't require the closing paren so this also matches
    # multi-line calls like:
    #   _btn = page.get_by_role("button", name=_name).first
    re.compile(r"\.get_by_role\(\s*[\"']menuitem[\"']"),
    re.compile(r"\.get_by_role\(\s*[\"']button[\"']"),
    # Hover on locator variables (e.g. _submenu/_item/_btn/_sm/_ht).
    # `_submenu.hover(`, `_item.hover(`, `_btn.hover(` — these are the
    # menu-navigation hover calls that try to expand submenus.
    re.compile(r"_[a-zA-Z]+\b\s*\.hover\s*\("),
    # Leaf-click helper call (project-local helper for SPA-aware click).
    re.compile(r"_nav_leaf_click_and_wait\s*\("),
    # Plain `.click(` calls on locator vars.
    re.compile(r"_[a-zA-Z]+\b\s*\.click\s*\("),
]


# Shared variable definition patterns.
# A definition is either a module-level assignment or a `def` statement.
# A bare reference like `await _container_first_column.hover()` does NOT
# match because it has no `=` after the var name and no `def` keyword.
def _make_var_def_re(var_name: str) -> re.Pattern:
    """Build a regex that matches a definition of `var_name`.

    Matches either:
      - `^\\s*{var_name}\\s*=` (module-level assignment)
      - `def\\s+{var_name}\\b` (function definition)

    The assignment pattern uses `\\s*=\\s*[^=]` to reject `==` comparisons.
    """
    escaped = re.escape(var_name)
    return re.compile(
        rf"(?:(?:^[ \t]*){escaped}[ \t]*=[ \t]*[^=])"
        rf"|(?:def[ \t]+{escaped}\b)",
        re.MULTILINE,
    )


# Hover call with timeout. Captures the timeout argument.
# Matches `.hover(timeout=2000)` and `.hover(timeout={FAST_TIMEOUT})`.
_HOVER_TIMEOUT_RE = re.compile(
    r"\.hover\(\s*timeout\s*=\s*([^)\s]+)\s*\)"
)

# Literal integer (for timeout extraction).
_LITERAL_INT_RE = re.compile(r"^\d+$")

# count() guard check on a locator variable.
# Matches `if await _sm.count() > 0:` or `await _sm.count() > 0`.
_COUNT_GUARD_RE_TEMPLATE = r"await\s+{var}\.count\(\)\s*[<>=!]"


# Loop / try-except probing context indicators.
_PROBING_CONTEXT_RES = [
    re.compile(r"^\s*for\s+[A-Za-z_]\w*\s+in\s+", re.MULTILINE),
    re.compile(r"^\s*while\s+", re.MULTILINE),
    re.compile(r"^\s*try\s*:", re.MULTILINE),
]


# ── Helpers ────────────────────────────────────────────────────────────────

def _read_lines(path: Path) -> Optional[List[str]]:
    """Read a template file and return its lines (1-indexed via offset).

    Returns None if the file cannot be read; callers should treat None as
    "file not found" and emit an empty-result dict with an `error` field.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.warning("template_scanner: failed to read %s: %s", path, exc)
        return None
    # Use splitlines() to avoid trailing-empty-line inflation; we keep
    # the original line content (no trailing newline) and reconstruct
    # 1-based indexing by offsetting list indices by 1.
    return text.splitlines()


def _strip_inline_comment(line: str) -> str:
    """Strip a trailing `# ...` comment from a line.

    Walks the line character-by-character, tracking single/double quote
    state, and cuts at the first `#` that is NOT inside a string literal.
    Triple-quoted strings are not handled (templates rarely have those
    on a single line that also contains a `#` comment).
    """
    in_single = False
    in_double = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and (in_single or in_double):
            # Skip escaped char inside string.
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:i]
        i += 1
    return line


def _is_pure_comment_line(line: str) -> bool:
    """True if the line (after leading whitespace) starts with `#`."""
    stripped = line.lstrip()
    return stripped.startswith("#")


# ── scan_resolved_url_position ─────────────────────────────────────────────

def scan_resolved_url_position(template_path: Path) -> Dict[str, Any]:
    """Scan a template file to find where `resolved_url` is checked.

    Returns:
        {
            "resolved_url_line": int | None,
            "prior_label_click_lines": List[int],
            "total_label_click_attempts": int,
            "error": str | None,  # present only if the file couldn't be read
        }

    Detection logic:
        - resolved_url_line: search for `_resolved_url = target.get(...)`
          (both single and double quote variants).
        - prior_label_click_lines: lines BEFORE resolved_url_line that
          contain label-click patterns (.get_by_text, .get_by_role, hover
          on locator vars, _nav_leaf_click_and_wait, .click on locator
          vars). Pure comment lines are skipped.
    """
    result: Dict[str, Any] = {
        "resolved_url_line": None,
        "prior_label_click_lines": [],
        "total_label_click_attempts": 0,
        "error": None,
    }

    lines = _read_lines(template_path)
    if lines is None:
        result["error"] = f"File not found or unreadable: {template_path}"
        return result

    # 1) Find resolved_url line (1-based)
    resolved_url_line: Optional[int] = None
    for idx, line in enumerate(lines):
        if _RESOLVED_URL_RE.search(line):
            resolved_url_line = idx + 1
            break
    result["resolved_url_line"] = resolved_url_line

    # 2) Collect label-click attempt lines BEFORE resolved_url_line
    prior_lines: List[int] = []
    cutoff = resolved_url_line if resolved_url_line is not None else len(lines) + 1
    for idx in range(min(cutoff - 1, len(lines))):
        line = lines[idx]
        if _is_pure_comment_line(line):
            continue
        # Strip inline comments before matching
        code_part = _strip_inline_comment(line)
        for pat in _LABEL_CLICK_PATTERNS:
            if pat.search(code_part):
                prior_lines.append(idx + 1)
                break
    result["prior_label_click_lines"] = prior_lines
    result["total_label_click_attempts"] = len(prior_lines)
    return result


# ── scan_shared_vars ───────────────────────────────────────────────────────

def scan_shared_vars(
    template_path: Path,
    var_names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    r"""Scan a template file for shared variable definitions.

    Args:
        template_path: Path to the template file.
        var_names: List of variable names to check. Default:
            `["_container_first_column", "_highlight"]`.

    Returns:
        {
            "defined": bool,  # True if ALL vars are defined
            "vars": {var_name: {"defined": bool, "line": int | None}},
            "missing": List[str],  # var names not defined
            "error": str | None,
        }

    Detection logic:
        - For each var_name, search for `^\s*{var_name}\s*=` (assignment at
          module level) OR `def\s+{var_name}` (function definition — also
          counts as "defined").
        - A reference like `_container_first_column = page.locator(...)`
          counts as definition.
        - A usage like `await _container_first_column.hover()` does NOT
          count (it's not assignment).
    """
    if var_names is None:
        var_names = ["_container_first_column", "_highlight"]

    result: Dict[str, Any] = {
        "defined": False,
        "vars": {},
        "missing": [],
        "error": None,
    }

    lines = _read_lines(template_path)
    if lines is None:
        result["error"] = f"File not found or unreadable: {template_path}"
        for name in var_names:
            result["vars"][name] = {"defined": False, "line": None}
        result["missing"] = list(var_names)
        return result

    # Strip comments before applying the definition regex — otherwise
    # docstring/comment text like "# async def _highlight(el):" would
    # falsely match. Pure comment lines become empty (preserving line
    # numbers); inline comments are stripped from code lines.
    code_lines = [
        "" if _is_pure_comment_line(line) else _strip_inline_comment(line)
        for line in lines
    ]
    code_text = "\n".join(code_lines)

    all_defined = True
    missing: List[str] = []

    for name in var_names:
        pattern = _make_var_def_re(name)
        m = pattern.search(code_text)
        if m:
            # Compute 1-based line number from match position.
            line_no = code_text[: m.start()].count("\n") + 1
            result["vars"][name] = {"defined": True, "line": line_no}
        else:
            result["vars"][name] = {"defined": False, "line": None}
            missing.append(name)
            all_defined = False

    result["defined"] = all_defined
    result["missing"] = missing
    return result


# ── scan_hover_anti_patterns ───────────────────────────────────────────────

def _extract_locator_var_from_hover(line: str) -> Optional[str]:
    """Extract the locator variable name from a hover call line.

    For `await _btn.hover(timeout=2000)` returns `_btn`.
    For `await _sm.hover(timeout=2000)` returns `_sm`.
    Returns None if no locator variable can be extracted (e.g. a chained
    call like `await page.locator(...).first.hover(timeout=2000)`).
    """
    # Look for `_<identifier>.hover(` pattern
    m = re.search(r"(?<!\w)(_[a-zA-Z][a-zA-Z0-9_]*)\s*\.hover\s*\(", line)
    if m:
        return m.group(1)
    return None


def _has_count_guard_before(
    lines: List[str],
    hover_line_idx: int,
    locator_var: Optional[str],
    window: int = 8,
) -> bool:
    """Check if the hover call is preceded by `count() > 0` on the same locator.

    Looks back up to `window` lines (0-indexed). If `locator_var` is None
    (we couldn't extract a variable name), we look for ANY `count() > 0`
    check in the window — this is more permissive but still useful.
    """
    if locator_var is None:
        # Look for any `.count()` guard in the window
        guard_re = re.compile(r"\.count\(\)\s*[<>=!]")
    else:
        escaped = re.escape(locator_var)
        guard_re = re.compile(_COUNT_GUARD_RE_TEMPLATE.format(var=escaped))

    start = max(0, hover_line_idx - window)
    for i in range(hover_line_idx - 1, start - 1, -1):
        if i < 0 or i >= len(lines):
            continue
        line = lines[i]
        if guard_re.search(line):
            return True
    return False


def _in_probing_context(
    lines: List[str],
    hover_line_idx: int,
    window: int = 10,
) -> bool:
    """Check if the hover call is inside a loop (for/while) or try-except block.

    Looks backwards up to `window` lines. Stops at function boundary
    (a `def` line) or class boundary — we don't want to match a loop that's
    in a sibling function above. We also stop at `except`/`finally`/`else`
    lines that belong to a different try-except.
    """
    start = max(0, hover_line_idx - window)
    for i in range(hover_line_idx - 1, start - 1, -1):
        if i < 0 or i >= len(lines):
            continue
        line = lines[i]
        stripped = line.lstrip()
        # Function boundary — stop scanning
        if stripped.startswith("def ") or stripped.startswith("async def "):
            return False
        # Class boundary
        if stripped.startswith("class "):
            return False
        for pat in _PROBING_CONTEXT_RES:
            if pat.search(line):
                return True
    return False


def _extract_timeout(raw: str) -> int:
    """Extract a literal integer timeout value from the regex capture group.

    Returns 0 if the value is a template variable (e.g. `{FAST_TIMEOUT}`)
    or cannot be parsed as a literal int. Per spec: "literal only, skip
    template vars".
    """
    if raw is None:
        return 0
    # Strip whitespace and surrounding braces
    raw = raw.strip()
    if _LITERAL_INT_RE.match(raw):
        try:
            return int(raw)
        except ValueError:
            return 0
    # Template variable like {FAST_TIMEOUT} — skip per spec.
    return 0


def scan_hover_anti_patterns(template_path: Path) -> Dict[str, Any]:
    """Scan a template for hover() anti-patterns (existence probing).

    Returns:
        {
            "anti_patterns": [
                {
                    "line": int,
                    "pattern": "hover_in_find_phase",
                    "timeout": int,  # literal int (0 if template var)
                    "context": str,
                },
                ...
            ],
            "total_hovers": int,
            "error": str | None,
        }

    Detection logic:
        - Find all `.hover(timeout=N)` calls.
        - Classify as anti-pattern if:
            (a) NOT preceded by `count() > 0` check on the same locator
                (within ~8 lines backwards), AND
            (b) Inside a for/while loop OR a try-except block
                (within ~10 lines backwards).
        - Extract timeout value from `timeout=N` (literal int only —
          template vars like `{FAST_TIMEOUT}` are reported as 0).
    """
    result: Dict[str, Any] = {
        "anti_patterns": [],
        "total_hovers": 0,
        "error": None,
    }

    lines = _read_lines(template_path)
    if lines is None:
        result["error"] = f"File not found or unreadable: {template_path}"
        return result

    anti_patterns: List[Dict[str, Any]] = []
    total_hovers = 0

    for idx, line in enumerate(lines):
        if _is_pure_comment_line(line):
            continue
        # Match all hover(timeout=...) calls on this line.
        for m in _HOVER_TIMEOUT_RE.finditer(line):
            total_hovers += 1
            timeout_raw = m.group(1)
            timeout_val = _extract_timeout(timeout_raw)
            locator_var = _extract_locator_var_from_hover(line)

            has_guard = _has_count_guard_before(lines, idx, locator_var)
            in_probing = _in_probing_context(lines, idx)

            if (not has_guard) and in_probing:
                # Build trimmed context (3 lines before + 1 after, capped)
                start = max(0, idx - 3)
                end = min(len(lines), idx + 2)
                snippet_lines = []
                for j in range(start, end):
                    marker = ">>" if j == idx else "  "
                    snippet_lines.append(f"{marker} L{j+1}: {lines[j]}")
                context = "\n".join(snippet_lines).strip()

                anti_patterns.append({
                    "line": idx + 1,
                    "pattern": "hover_in_find_phase",
                    "timeout": timeout_val,
                    "context": context,
                })

    result["anti_patterns"] = anti_patterns
    result["total_hovers"] = total_hovers
    return result


# ── scan_template ──────────────────────────────────────────────────────────

def scan_template(template_path: Path) -> Dict[str, Any]:
    """Convenience: run all three scans on a template file.

    Returns:
        {
            "template_path": str,
            "resolved_url_position": {...},     # scan_resolved_url_position
            "shared_vars": {...},              # scan_shared_vars
            "hover_anti_patterns": {...},      # scan_hover_anti_patterns
        }
    """
    return {
        "template_path": str(template_path),
        "resolved_url_position": scan_resolved_url_position(template_path),
        "shared_vars": scan_shared_vars(template_path),
        "hover_anti_patterns": scan_hover_anti_patterns(template_path),
    }


if __name__ == "__main__":  # pragma: no cover — manual CLI usage
    import argparse
    import json

    parser = argparse.ArgumentParser(
        description="Task 2: Template Scanner — extract capabilities "
                    "and anti-patterns from .py.tpl files",
    )
    parser.add_argument(
        "template_path",
        type=Path,
        help="Path to a .py.tpl template file",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Pretty-print result as JSON (default: human-readable)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    res = scan_template(args.template_path)

    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(f"Template: {res['template_path']}")
        r = res["resolved_url_position"]
        print(
            f"  resolved_url_line={r['resolved_url_line']}, "
            f"prior_label_clicks={r['total_label_click_attempts']}"
        )
        s = res["shared_vars"]
        print(f"  shared_vars defined={s['defined']} missing={s['missing']}")
        h = res["hover_anti_patterns"]
        print(
            f"  hover anti-patterns: {len(h['anti_patterns'])} "
            f"(total hovers={h['total_hovers']})"
        )
