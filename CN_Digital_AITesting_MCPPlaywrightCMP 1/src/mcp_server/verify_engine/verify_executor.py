"""Universal VerifyEngine — build Playwright sample_code for verification + highlight.

P-VerifySlice (Phase C' for verify_runtime): AST-slice the ``_assert_type``
if/elif/else dispatch chain in verify_runtime.py.tpl to keep only the matching
branch + else fallback. This removes ~3000 lines of dead code (29 non-matching
branches) per verify step, reducing the verify sample_code size by ~40%.

Architecture:
    verify_runtime.py.tpl has a top-level dispatch (L2513-L6331):
        if _assert_type == "text": ... elif _assert_type == "visible": ... else: ...
    Each branch ends with ``return``, so only one branch ever executes for a
    given step. Slicing away non-matching branches is behavior-preserving.

Challenge:
    The template uses top-level ``return`` / ``await`` (valid only inside an
    async function at runtime). ast.parse rejects top-level return. We wrap
    the template in ``async def __verify_slicer__():`` before parsing, then
    strip the wrapper after ast.unparse.

Defensive fallback:
    If AST parsing or slicing fails (syntax error, no dispatch found, etc.),
    the original template is returned unchanged (regression-safe).
"""

import ast
import io
import json
import logging
import tokenize
from pathlib import Path

logger = logging.getLogger(__name__)

# P-VerifyExternalize (Task 3): import BaseExecutor lazily inside
# _strip_verify_constants to avoid a circular import at module load
# (verify_engine is imported by mcp_server.__init__ which is imported by
# base_executor's package). The lazy import keeps verify_executor.py
# importable standalone (e.g., for unit tests).

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "verify_runtime.py.tpl"
# B2: Prepend shared UI helpers (radio/checkbox unified checked-state _is_choice_checked)
# verify_engine does NOT go through ExecutorBase, uses string concatenation, so shared
# helpers must be explicitly prepended.
_SHARED_HELPERS_PATH = Path(__file__).parent.parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
_RAW_TEMPLATE_CONTENT = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")

# P-Fix-VerifyHashRegistry (2026-09-09): verify_runtime.py.tpl was NOT in the
# TemplateHash registry (template_base._TEMPLATE_HASHES covers only
# __shared__ + executor SAMPLE_TEMPLATEs). Editing the verify template alone
# therefore never changed get_current_template_hash(), so the backend FastPath
# kept matching stale cached verify capabilities and serving pre-fix scripts
# even after MCP restarts (P8/P9 evidence: 0/30 twice with fix markers absent
# from the executed 504-line verify script). Register the verify template so
# verify-only edits invalidate FastPath caches too.
from ..template_base import _register_template_hash as _reg_verify_hash  # noqa: E402

_reg_verify_hash("__verify__", _RAW_TEMPLATE_CONTENT)

# P-Fix-PrecheckSameSource (2026-09-05): track template freshness so a
# long-lived process (MCP server / pipeline) self-heals when the template is
# edited on disk. Previously the template was read ONCE at import time —
# editing verify_runtime.py.tpl mid-run made precheck validate OLD semantics
# while fresh processes picked up the NEW ones (precheck verdicts diverged
# from runtime behavior). _refresh_template_if_changed() (called by
# build_verify_executor_sample_code) re-reads + re-strips and clears the
# derived caches whenever the fingerprint changes.
from .template_fingerprint import get_verify_template_fingerprint  # noqa: E402

_TEMPLATE_FINGERPRINT = get_verify_template_fingerprint()

# Phase A': strip comments and docstrings to reduce template size.
# Comments stripped via tokenize (handles # inside strings).
# Docstrings stripped via AST (finds first-statement string literals in
# function/class bodies, removes the line range from source).
# Falls back gracefully: comment-only strip if AST fails, original if tokenize fails.
_TEMPLATE_CONTENT = _RAW_TEMPLATE_CONTENT


def _strip_comments_and_docstrings(source: str) -> str:
    """Strip comments and docstrings from Python source (Phase A').

    Reduces template size by removing:
    1. Pure comment lines (lines starting with #)
    2. Inline comments (text after # on code lines)
    3. Docstrings (first-statement string literals in function/class bodies)

    Uses tokenize for comment stripping (correctly handles # inside strings).
    Uses AST for docstring identification (wraps in async function to handle
    top-level return/await, finds docstring nodes, removes their line ranges).

    Defensive: falls back to comment-only stripping if AST parse fails,
    or original source if tokenize fails.
    """
    lines = source.split("\n")

    # ── Step 1: Strip comments using tokenize ──
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        logger.debug("[PhaseA] tokenization failed — skipping comment strip")
        tokens = []

    comment_rows = set()
    comment_cols = {}
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            row_0 = tok.start[0] - 1
            comment_rows.add(row_0)
            comment_cols[row_0] = tok.start[1]

    stripped_lines = []
    for i, line in enumerate(lines):
        if i in comment_rows:
            stripped = line.lstrip()
            if stripped.startswith("#"):
                if stripped.startswith("#!") or "coding:" in stripped or "coding=" in stripped:
                    stripped_lines.append(line)
                continue
            else:
                col = comment_cols[i]
                new_line = line[:col].rstrip()
                if new_line:
                    stripped_lines.append(new_line)
        else:
            if line.strip():
                stripped_lines.append(line)

    comment_stripped = "\n".join(stripped_lines)

    # ── Step 2: Strip docstrings using AST ──
    # Inline indent (4 spaces) to avoid dependency on _indent_block defined later
    _indented = "\n".join("    " + line if line else line for line in comment_stripped.split("\n"))
    wrapped = "async def __wrapper__():\n" + _indented
    try:
        tree = ast.parse(wrapped)
    except SyntaxError:
        logger.debug("[PhaseA] AST parse failed for docstring strip — keeping comments-stripped")
        return comment_stripped

    docstring_ranges = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                expr = node.body[0]
                if isinstance(expr.value, ast.Constant) and isinstance(expr.value.value, str):
                    start = expr.lineno - 2
                    end = expr.end_lineno - 2
                    docstring_ranges.append((start, end))

    if not docstring_ranges:
        return comment_stripped

    docstring_ranges.sort(key=lambda r: r[0], reverse=True)
    result_lines = comment_stripped.split("\n")
    for start, end in docstring_ranges:
        if start < 0 or start >= len(result_lines):
            continue
        first_line = result_lines[start].strip()
        if first_line.startswith('"""') or first_line.startswith("'''") or first_line == "":
            del result_lines[start : end + 1]

    return "\n".join(result_lines)


# Apply Phase A' stripping at module load time
try:
    _TEMPLATE_CONTENT = _strip_comments_and_docstrings(_RAW_TEMPLATE_CONTENT)
    _phase_a_reduction = (1 - len(_TEMPLATE_CONTENT) / len(_RAW_TEMPLATE_CONTENT)) * 100
    logger.info(
        f"[PhaseA] template stripped: {len(_RAW_TEMPLATE_CONTENT)} -> {len(_TEMPLATE_CONTENT)} bytes "
        f"({_phase_a_reduction:.1f}% reduction)"
    )
except Exception as e:
    logger.warning(f"[PhaseA] stripping failed, using raw template: {e}")
    _TEMPLATE_CONTENT = _RAW_TEMPLATE_CONTENT

# P-VerifySlice cache: {assert_type -> sliced_template}
# Keyed by assert_type since the same assert_type produces the same slice.
_SLICE_CACHE: dict = {}


def _refresh_template_if_changed() -> None:
    """P-Fix-PrecheckSameSource (2026-09-05): self-heal template caches.

    Compares the current on-disk fingerprint of verify_runtime.py.tpl +
    shared_ui_helpers.py.tpl against the one captured at load time. On a
    mismatch, re-reads both files, re-applies Phase A' stripping, and
    clears every cache derived from the old content (_SLICE_CACHE and
    _STRIPPED_CACHE) so the next sample_code build uses the NEW template.

    Called by build_verify_executor_sample_code (the single consumption
    site of _TEMPLATE_CONTENT) — cheap (two stat calls) in the steady
    state. A fingerprint of "" (stat failure) is treated as "no change"
    to avoid spurious rebuilds.

    Globals mutated: _SHARED_HELPERS_CODE, _RAW_TEMPLATE_CONTENT,
    _TEMPLATE_CONTENT, _TEMPLATE_FINGERPRINT. Not thread-synchronized —
    worst case under concurrency is a redundant rebuild (dict assignment
    is GIL-atomic), matching the unsynchronized _SLICE_CACHE precedent.
    """
    global _SHARED_HELPERS_CODE, _RAW_TEMPLATE_CONTENT, _TEMPLATE_CONTENT
    global _TEMPLATE_FINGERPRINT

    fp = get_verify_template_fingerprint()
    if not fp or fp == _TEMPLATE_FINGERPRINT:
        return
    logger.info(
        "[P-Fix-PrecheckSameSource] verify template changed on disk "
        "(fingerprint %s -> %s) — reloading template and clearing "
        "_SLICE_CACHE/_STRIPPED_CACHE",
        _TEMPLATE_FINGERPRINT, fp,
    )
    _SHARED_HELPERS_CODE = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
    _RAW_TEMPLATE_CONTENT = _SHARED_HELPERS_CODE + "\n" + _TEMPLATE_PATH.read_text(encoding="utf-8")
    try:
        _TEMPLATE_CONTENT = _strip_comments_and_docstrings(_RAW_TEMPLATE_CONTENT)
    except Exception as e:  # noqa: BLE001 — mirror module-load fallback
        logger.warning(f"[PhaseA] re-stripping failed, using raw template: {e}")
        _TEMPLATE_CONTENT = _RAW_TEMPLATE_CONTENT
    _SLICE_CACHE.clear()
    _STRIPPED_CACHE.clear()
    # P-Fix-VerifyHashRegistry: keep the FastPath hash registry in sync with
    # the refreshed template so mid-run verify edits also invalidate the
    # backend capability cache on the next /api/template_hash read.
    _reg_verify_hash("__verify__", _RAW_TEMPLATE_CONTENT)
    _TEMPLATE_FINGERPRINT = fp


# ── AST helpers for _assert_type dispatch slicing ──


def _is_assert_type_test(test_node: ast.expr) -> bool:
    """Check if an AST test node is an ``_assert_type`` comparison.

    Matches:
        - ``_assert_type == "visible"``
        - ``_assert_type in ("visible", "hidden")``
        - ``_assert_type == "visible" and (...)``  (compound — first operand)

    Does NOT match:
        - ``_target_type == "button"``  (different variable)
        - ``_verify_type == "cell_text"``  (different variable)
    """
    if isinstance(test_node, ast.Compare):
        return (isinstance(test_node.left, ast.Name)
                and test_node.left.id == "_assert_type")
    if isinstance(test_node, ast.BoolOp):
        return _is_assert_type_test(test_node.values[0])
    return False


def _match_assert_type_test(test_node: ast.expr, assert_type: str) -> bool:
    """Check if an AST test node matches the given assert_type.

    Handles:
        - ``_assert_type == "visible"``  → matches assert_type="visible"
        - ``_assert_type in ("visible", "hidden")``  → matches either
        - ``_assert_type == "visible" and ...``  → matches (compound, first operand)
    """
    if isinstance(test_node, ast.Compare):
        if not (isinstance(test_node.left, ast.Name)
                and test_node.left.id == "_assert_type"):
            return False
        for op, comp in zip(test_node.ops, test_node.comparators):
            if isinstance(op, ast.Eq) and isinstance(comp, ast.Constant):
                if comp.value == assert_type:
                    return True
            elif isinstance(op, ast.In) and isinstance(comp, (ast.Tuple, ast.List)):
                for elt in comp.elts:
                    if isinstance(elt, ast.Constant) and elt.value == assert_type:
                        return True
        return False
    if isinstance(test_node, ast.BoolOp):
        if isinstance(test_node.op, ast.And):
            return _match_assert_type_test(test_node.values[0], assert_type)
        return False
    return False


def _walk_elif_chain_to_tail(if_node: ast.If) -> list:
    """Walk the elif chain to find the tail else body (final orelse).

    The elif chain in Python AST is nested If nodes in orelse:
        If(test1, body1, orelse=[If(test2, body2, orelse=[...])])
    The tail else is the orelse of the LAST If in the chain.
    """
    current = if_node
    visited = set()
    while True:
        if id(current) in visited:
            break
        visited.add(id(current))
        if (current.orelse and len(current.orelse) == 1
                and isinstance(current.orelse[0], ast.If)):
            current = current.orelse[0]
        else:
            return current.orelse or []


def _indent_block(text: str, spaces: int = 4) -> str:
    """Indent every line of text by the given number of spaces."""
    prefix = " " * spaces
    return "\n".join(prefix + line if line else line for line in text.split("\n"))


def _unindent_block(text: str, spaces: int = 4) -> str:
    """Remove leading indentation from every line."""
    prefix = " " * spaces
    return "\n".join(
        line[spaces:] if line.startswith(prefix) else line
        for line in text.split("\n")
    )


def _slice_verify_dispatch(template_content: str, assert_type: str) -> str:
    """Slice the ``_assert_type`` if/elif/else dispatch in verify_runtime.py.tpl.

    Wraps the template in ``async def __verify_slicer__():`` (to allow top-level
    return/await), parses as AST, finds the top-level ``_assert_type`` dispatch
    If, walks the elif chain to find the matching branch, replaces the dispatch
    with: ``if <matching_test>: <body> else: <tail_else>``, then strips the
    wrapper.

    Args:
        template_content: The full verify_runtime template string (with shared
            helpers prepended).
        assert_type: The assertion type to keep (e.g., 'visible', 'text',
            'table_cell'). If None or empty, returns the original unchanged.

    Returns:
        Sliced template with only the matching branch + else fallback. If
        slicing fails, returns the original template (defensive fallback).
    """
    if not assert_type:
        return template_content

    # Check cache
    cache_key = assert_type
    if cache_key in _SLICE_CACHE:
        return _SLICE_CACHE[cache_key]

    # Wrap template in async function to allow top-level return/await
    wrapped = "async def __verify_slicer__():\n" + _indent_block(template_content)

    try:
        tree = ast.parse(wrapped)
    except SyntaxError as e:
        logger.warning(
            "[P-VerifySlice] AST parse failed for assert_type=%s: %s — keeping full template",
            assert_type, e.msg,
        )
        return template_content

    if not tree.body:
        return template_content

    # Find the async function body
    func_def = tree.body[0]
    if not isinstance(func_def, (ast.AsyncFunctionDef, ast.FunctionDef)):
        return template_content

    func_body = func_def.body

    # Find the top-level If with _assert_type test
    dispatch_idx = None
    dispatch_if = None
    for i, stmt in enumerate(func_body):
        if isinstance(stmt, ast.If) and _is_assert_type_test(stmt.test):
            dispatch_idx = i
            dispatch_if = stmt
            break

    if dispatch_if is None:
        # No _assert_type dispatch found — return original
        return template_content

    # Walk elif chain to find the FIRST matching branch
    matching_node = None
    current = dispatch_if
    visited = set()
    while True:
        if id(current) in visited:
            break
        visited.add(id(current))
        if _match_assert_type_test(current.test, assert_type):
            matching_node = current
            break
        if (current.orelse and len(current.orelse) == 1
                and isinstance(current.orelse[0], ast.If)):
            current = current.orelse[0]
        else:
            break

    # Find the tail else (from matching node if found, else from dispatch)
    walk_start = matching_node if matching_node is not None else dispatch_if
    tail_else = _walk_elif_chain_to_tail(walk_start)

    # P-Fix-ColumnValueProbeSlice (2026-09-18): the runtime probe block just
    # above the dispatch converts _assert_type "text" → "column_values" for
    # table-column probes ("Verify the 'X' column contains text/numeric/date
    # values", target_type=table_column). P-Fix-RowFilterProbeRewrite
    # (2026-09-18) extended the same rewrite to build-time type
    # "row_filter_match" (the standardizer encodes the identical column probe
    # as row_filter_match + placeholder token, e.g. expected=["text values"]).
    # When the dispatch is sliced for "text" or "row_filter_match", the
    # converted type ("column_values") falls through to the tail else and
    # fails with "Unsupported assertion type: column_values" — the sliced
    # script no longer contains the column_values arm. Evidence: batch
    # 2026-09-18 A-cluster 13 cases (guids 652ada6c / 12145f3c et al.,
    # step-level {"status":"failed","error":"Unsupported assertion type:
    # column_values"}). When slicing for either type, keep the column_values
    # arm ahead of the matched arm so the runtime-converted type still
    # dispatches.
    probe_arm = None
    # P-Fix-TableCellProbeRewrite (2026-09-20): "table_cell" also gains the
    # probe arm — the runtime rewrite now converts table_cell + placeholder
    # expected ("numeric values") to column_values (verify_runtime.py.tpl),
    # so the converted type must still find its arm in the sliced script.
    if assert_type in ("text", "row_filter_match", "table_cell"):
        current = dispatch_if
        visited = set()
        while True:
            if id(current) in visited:
                break
            visited.add(id(current))
            if _match_assert_type_test(current.test, "column_values"):
                probe_arm = current
                break
            if (current.orelse and len(current.orelse) == 1
                    and isinstance(current.orelse[0], ast.If)):
                current = current.orelse[0]
            else:
                break

    # Build the replacement for the dispatch if
    if matching_node is not None:
        # Replace dispatch with: if <matching_test>: <body> else: <tail_else>
        new_dispatch = ast.If(
            test=matching_node.test,
            body=matching_node.body,
            orelse=tail_else,
        )
        # P-Fix-ColumnValueProbeSlice: prepend the column_values arm
        # (if <column_values test>: <probe body> elif <matched test>: ...)
        # so the runtime probe conversion ("text" → "column_values") still
        # reaches its branch in the sliced script.
        if probe_arm is not None and probe_arm is not matching_node:
            new_dispatch = ast.If(
                test=probe_arm.test,
                body=probe_arm.body,
                orelse=[new_dispatch],
            )
        ast.fix_missing_locations(new_dispatch)
        new_body = list(func_body)
        new_body[dispatch_idx] = new_dispatch
    else:
        # No matching branch — promote tail else to top-level (replace dispatch)
        if tail_else:
            new_body = list(func_body)
            new_body[dispatch_idx:dispatch_idx + 1] = tail_else
        else:
            # No else fallback — remove dispatch entirely
            new_body = [s for i, s in enumerate(func_body) if i != dispatch_idx]

    # Rebuild function with modified body
    new_func = ast.AsyncFunctionDef(
        name=func_def.name,
        args=func_def.args,
        body=new_body,
        decorator_list=func_def.decorator_list,
        returns=func_def.returns,
    )
    ast.fix_missing_locations(new_func)

    # Unparse and strip wrapper
    try:
        result = ast.unparse(new_func)
        # First line is "async def __verify_slicer__():", rest is indented body
        lines = result.split("\n")
        body_lines = lines[1:]
        # Unindent by 4 spaces
        unindented = _unindent_block("\n".join(body_lines))
        # Cache and return
        _SLICE_CACHE[cache_key] = unindented
        return unindented
    except Exception as e:
        logger.warning(
            "[P-VerifySlice] ast.unparse failed for assert_type=%s: %s — keeping full template",
            assert_type, e,
        )
        return template_content


def _extract_assert_type(intent_json: str) -> str:
    """Extract the assertion type from the verify intent JSON.

    The intent JSON has structure: {"assertion": {"type": "visible", ...}, ...}
    Some intents may use {"assertion": "visible"} (string form) — handle both.

    Args:
        intent_json: VerifyIntent JSON string.

    Returns:
        The assertion type string (e.g., 'visible', 'text', 'table_cell'),
        or empty string if extraction fails.
    """
    try:
        intent = json.loads(intent_json)
        assertion = intent.get("assertion")
        if isinstance(assertion, dict):
            return str(assertion.get("type", "") or "")
        if isinstance(assertion, str):
            return assertion
        # Some intents use top-level _assert_type or assertion_type
        return str(intent.get("_assert_type", "") or intent.get("assertion_type", "") or "")
    except (json.JSONDecodeError, AttributeError, TypeError):
        return ""


# P-VerifyExternalize (Task 3 — batch-run-first-step-latency spec):
# Cache the helper-stripped template per assert_type. Stripping is
# deterministic (pure line-filter), so caching avoids re-scanning the
# ~7000-line template on every verify step. Keyed by assert_type because
# the upstream _slice_verify_dispatch cache is also keyed by assert_type.
_STRIPPED_CACHE: dict = {}


# P-Fix-FindInContextNameError (2026-09-07): top-level verify helpers that must
# stay INLINE in the sample_code (NOT stripped/externalized). _find_in_context
# and _text_candidates are invoked directly by the sliced dispatch branches;
# when runtime helper injection is skipped the sample would raise
# "name '_find_in_context' is not defined" / "name '_text_candidates' is not
# defined". _pick_visible is _find_in_context's only callee and must stay
# inline with it. Single source of truth: verify_keep_list.py (the static test
# tests/verify_engine/test_verify_runtime_keep_list.py enforces closure under
# callees so the NameError class cannot recur with a new helper name).
from .verify_keep_list import VERIFY_INLINE_KEEP_HELPERS as _VERIFY_INLINE_KEEP_HELPERS  # noqa: E402


def _strip_verify_helpers(template: str) -> str:
    """Strip top-level (column 0) helper definitions from the verify template.

    Mirrors the helper-stripping logic in ``BaseExecutor.build_header_base``
    (``strip_all_helpers=True`` parameter, base_executor.py L221-246), but
    specialized for ``verify_runtime.py.tpl``:

    - Strips ALL top-level ``def _*`` and ``async def _*`` function
      definitions (the 48 verify helpers + the shared_ui_helpers helpers
      prepended by ``_RAW_TEMPLATE_CONTENT`` at module load time).
      137 functions total are stripped (~260KB → ~10KB).
    - Does NOT strip ``_semantic_snapshot = _json.loads(...)`` lines,
      because the verify template wraps them in a ``try/except`` block
      (L120-126). Stripping just the ``_json.loads`` line would leave
      ``try:`` with no body → SyntaxError. Page templates use a single-
      line ``_semantic_snapshot = _json.loads(...)`` (no try/except), so
      ``build_header_base``'s ``_SNAPSHOT_STRIP_PATTERNS`` is safe for
      page templates but NOT for verify. The verify script's local
      ``_semantic_snapshot`` var is preserved (set from
      ``__SEMANTIC_SNAPSHOT_JSON__`` placeholder, replaced before exec).
    - Preserves the dispatch chain (top-level ``if/elif/else`` on
      ``_assert_type``, L2595-6929) — this is bare top-level code, NOT
      a function, so it's not matched by ``def _*`` / ``async def _*``.
    - Preserves nested function definitions inside the dispatch chain
      (e.g., ``def _verify_candidates(ctx)`` at L2707,
      ``async def _resolve_col_idx(_col_name)`` at L5188,
      ``async def _collect_rows()`` at L5204). These are nested inside
      ``if/elif`` blocks (4-space indent), so they don't match
      ``line.startswith('def _')`` (column 0 only).
    - Preserves the post-dispatch logic (L6931-7084): element_required
      check, highlight, captured_value extraction, return JSON.

    The stripped helpers are externalized via the helper_bundle
    verify_engine namespace (project key ``"__verify__"``, see
    helper_bundle._build_namespace_uncached) and injected at runtime by
    ``inject_helpers_to_exec_env(loc, project, verify=True)``.

    Reuses the same line-scanning pattern as
    ``BaseExecutor.build_header_base`` (``strip_all_helpers=True``):
    walk lines, on ``def _*`` / ``async def _*`` at column 0 skip until
    the next non-blank line at column 0. Does NOT reinvent the strip
    logic — same algorithm, just scoped to verify's structure.

    Args:
        template: Full verify_runtime template string (after AST slicing
            via ``_slice_verify_dispatch``, before placeholder replacement).

    Returns:
        Template with all top-level helper definitions removed. The
        returned string is <15KB (down from ~267KB before stripping).
        Defensive: if stripping produces an empty/None template (unexpected),
        returns the original template unchanged (regression-safe).
    """
    if not template:
        return template
    lines = template.split('\n')
    keep_lines = []
    i = 0
    while i < len(lines):
        line = lines[i]
        # Only match top-level (column 0) helper definitions.
        # Nested defs inside the dispatch chain (4-space indent) are NOT
        # matched — they reference closure variables and must stay inline.
        if line.startswith('async def _') or line.startswith('def _'):
            # P-Fix-FindInContextNameError (2026-09-07): keep-listed helpers
            # stay INLINE in the sample_code. _find_in_context is called
            # directly by the sliced dispatch (e.g. the "visible" branch) and
            # is the first externalized helper a verify step executes; when
            # runtime helper injection is skipped (project detection failure
            # or missing plan), the sample ran with no definitions at all →
            # "name '_find_in_context' is not defined" (executor_name_error
            # signature, Pipeline & Risk batch). Inlining it plus its only
            # callee _pick_visible makes that call injection-independent;
            # both are tiny and self-contained (no other helper references).
            _kept_name = (line[len('async def '):] if line.startswith('async def ')
                          else line[len('def '):]).split('(', 1)[0].strip()
            if _kept_name in _VERIFY_INLINE_KEEP_HELPERS:
                keep_lines.append(line)
                i += 1
                continue
            # Skip the helper function definition + its body.
            # Body = all subsequent lines until the next top-level statement
            # (non-blank line at column 0). Same algorithm as
            # BaseExecutor.build_header_base(strip_all_helpers=True).
            i += 1
            while i < len(lines):
                next_line = lines[i]
                # Stop at next top-level statement (no leading whitespace).
                # Blank lines (empty string) are part of the body — skip them.
                if next_line and not next_line.startswith(' ') and not next_line.startswith('\t'):
                    break
                i += 1
            continue
        keep_lines.append(line)
        i += 1
    result = '\n'.join(keep_lines)
    # Defensive: if stripping removed everything (shouldn't happen — the
    # dispatch chain is non-helper code that's always preserved), fall back
    # to the original template to avoid breaking the verify pipeline.
    if not result.strip():
        logger.warning(
            "[P-VerifyExternalize] _strip_verify_helpers produced empty "
            "result — falling back to original template"
        )
        return template
    return result


# P-VerifyExternalize (Task 3): top-level constant definitions to strip
# from the verify template. These are externalized to the verify_engine
# namespace (helper_bundle.build_helper_namespace("__verify__")):
#   - Shared constants (_ICON_ALIASES, _DROPDOWN_*_SELECTORS,
#     _UPLOAD_*_SELECTORS, _MODAL_SELECTORS, _LOCATE_INPUT_DOM_PROBE_JS):
#     compiled from shared_ui_helpers.py.tpl via the existing
#     _EXTERNALIZE_CONSTANTS path in helper_bundle._build_namespace_uncached.
#   - Verify-specific constants (_COLOR_MATCH_JS): compiled from
#     verify_runtime.py.tpl via _VERIFY_EXTERNALIZE_CONSTANTS in
#     helper_bundle._build_namespace_uncached.
# Stripping these constants from the verify template reduces sample_code
# by ~14KB (8KB _COLOR_MATCH_JS + 4KB _LOCATE_INPUT_DOM_PROBE_JS + ~2KB
# _ICON_ALIASES and other selector tuples).
_VERIFY_STRIP_CONSTANTS = (
    # Shared constants (externalized via _EXTERNALIZE_CONSTANTS in helper_bundle):
    "_ICON_ALIASES",
    "_DROPDOWN_PANEL_SELECTORS",
    "_DROPDOWN_OPTION_SELECTORS",
    "_UPLOAD_WRAPPER_SELECTORS",
    "_UPLOAD_INPUT_SELECTORS",
    "_MODAL_SELECTORS",
    "_LOCATE_INPUT_DOM_PROBE_JS",
    # Verify-specific constants (externalized via _VERIFY_EXTERNALIZE_CONSTANTS):
    "_COLOR_MATCH_JS",
    "_CAPTURE_KEYS",
    # Small constants that _extract_constant_source can't externalize to the
    # namespace (simple string / _re.compile() calls), but are safe to strip
    # from the sample because they're only referenced by externalized helpers
    # (not by the dispatch code). Pre-existing: helpers access these via
    # __globals__=ns where they may be absent (caught by try/except in the
    # bridge). Stripping them from the sample does not change this behavior.
    "_CSS_PREFIX_DEFAULT",
    "_SEMANTIC_OP_RE",
    "_ACTUAL_NUM_RE",
)

# P-VerifyExternalize: lazily-resolved BaseExecutor cache for
# _strip_verify_constants. None until first resolved by _get_base_executor().
_CACHED_BASE_EXECUTOR = None


def _get_base_executor():
    """Lazily resolve BaseExecutor for constant stripping.

    Tries the in-package relative import first (normal runtime, where
    verify_engine is loaded as ``mcp_server.verify_engine.verify_executor``).
    Falls back to loading ``base_executor.py`` by file path when the relative
    import fails (standalone loading via ``spec_from_file_location`` where
    ``__package__`` is empty, e.g. smoke tests). ``base_executor.py`` imports
    only stdlib, so file-path loading is safe.

    Caches the resolved class at module level to avoid repeated loads.
    """
    global _CACHED_BASE_EXECUTOR
    if _CACHED_BASE_EXECUTOR is not None:
        return _CACHED_BASE_EXECUTOR
    try:
        from ..base_executor import BaseExecutor  # type: ignore
        _CACHED_BASE_EXECUTOR = BaseExecutor
        return BaseExecutor
    except ImportError:
        pass
    import importlib.util as _ilu
    import sys as _sys
    _be_path = Path(__file__).resolve().parent.parent / "base_executor.py"
    if not _be_path.exists():
        logger.warning(
            "[P-VerifyExternalize] base_executor.py not found at %s — "
            "keeping constants inline", _be_path,
        )
        return None
    try:
        _spec = _ilu.spec_from_file_location(
            "mcp_server.base_executor", str(_be_path)
        )
        _mod = _ilu.module_from_spec(_spec)
        _sys.modules.setdefault("mcp_server.base_executor", _mod)
        _spec.loader.exec_module(_mod)
        _CACHED_BASE_EXECUTOR = _mod.BaseExecutor
        return _mod.BaseExecutor
    except Exception as e:
        logger.warning(
            "[P-VerifyExternalize] failed to load base_executor by file "
            "path: %s — keeping constants inline", e,
        )
        return None


def _strip_verify_constants(template: str) -> str:
    """Strip externalized top-level constant definitions from the verify template.

    Uses ``BaseExecutor.build_header_base``'s bracket-matching scanner
    (base_executor.py L287-413) to correctly handle multi-line constants:
    - Bracket-style: ``_NAME = { ... }`` / ``_NAME = ( ... )`` / ``_NAME = [ ... ]``
      — uses depth-counting with multi-line string state tracking.
    - Triple-quoted: ``_NAME = \"\"\"...\"\"\"`` — uses closing delimiter search.

    Strips constants listed in ``_VERIFY_STRIP_CONSTANTS``. These constants
    are externalized to the verify_engine namespace via:
    - helper_bundle._EXTERNALIZE_CONSTANTS (shared constants compiled from
      shared_ui_helpers.py.tpl into ns).
    - helper_bundle._VERIFY_EXTERNALIZE_CONSTANTS (verify-specific constants
      compiled from verify_runtime.py.tpl into ns).

    Args:
        template: verify template string (after AST slicing + helper stripping).

    Returns:
        Template with named constants removed. Defensive: if stripping
        produces empty/None, returns original (regression-safe).
    """
    if not template:
        return template
    # Lazy import to avoid circular import at module load (verify_engine
    # is imported by mcp_server.__init__ which is imported by base_executor).
    # Fallback: load base_executor.py by file path when the relative import
    # fails (e.g., standalone loading via spec_from_file_location in smoke
    # tests where __package__ is empty). base_executor.py imports only
    # stdlib, so file-path loading is safe.
    BaseExecutor = _get_base_executor()
    if BaseExecutor is None:
        return template
    lines = template.split('\n')
    try:
        result = BaseExecutor.build_header_base(
            template_lines=lines,
            helper_names=[],
            header_end=len(lines),
            strip_all_helpers=False,  # helpers already stripped by _strip_verify_helpers
            strip_comments=False,
            strip_constants=list(_VERIFY_STRIP_CONSTANTS),
        )
    except Exception as e:
        logger.warning(
            "[P-VerifyExternalize] _strip_verify_constants failed: %s — "
            "keeping constants inline", e,
        )
        return template
    if not result.strip():
        logger.warning(
            "[P-VerifyExternalize] _strip_verify_constants produced empty "
            "result — falling back to original template"
        )
        return template
    return result


def build_verify_executor_sample_code(
    intent_json: str,
    step_variables_json: str = "{}",
    semantic_snapshot_json: str = "{}",
) -> str:
    """Build universal verify executor sample_code from VerifyIntent JSON.

    Args:
        intent_json: Normalized VerifyIntent JSON string. The caller (e.g.
            ``verify_dispatch.prepare_verify_intent``) is responsible for
            normalization via ``normalize_verify_intent``.
        step_variables_json: JSON object string carrying the StepVariables
            context (P-StateChanged). Each action step stores a snapshot at
            ``step_<N>_snapshot = {before: {...}, after: {...}}``. The
            ``state_changed`` assertion reads these snapshots to compare
            before/after element state. Defaults to ``"{}"`` for callers that
            do not propagate step variables (legacy path / first step with no
            prior action). Task 5 (OrchestratorStepExecutor) is responsible for
            passing the real StepVariables here.
        semantic_snapshot_json: JSON object string carrying the project's
            semantic snapshot (P2-ComponentLayout, Task 13). The snapshot
            carries ``table.component_layout`` ("antd_split_table" |
            "virtualized_table" | None) which ``_locate_cell`` reads to
            short-circuit the empty-headers check and go straight to the
            ancestor-walk fast path. Defaults to ``"{}"`` for callers that
            do not propagate the snapshot (legacy path) — ``_locate_cell``
            falls back to its original behavior (regression-safe).

    Returns:
        Playwright script body text with all template placeholders replaced.

    P-VerifyExternalize (Task 3): when helper externalization is enabled
    (default, INLINE_HELPERS != "1"), the 48 verify helpers + shared_ui_helpers
    helpers are stripped from the template via ``_strip_verify_helpers`` and
    externalized via the helper_bundle verify_engine namespace. They are
    injected at runtime by ``inject_helpers_to_exec_env(loc, project,
    verify=True)``. Reduces sample_code from ~267KB to <15KB (-94%+).
    Set INLINE_HELPERS=1 to fall back to legacy inline behavior.
    """
    # P-Fix-PrecheckSameSource (2026-09-05): self-heal before consuming the
    # template — if verify_runtime.py.tpl / shared_ui_helpers.py.tpl changed
    # on disk since this process loaded them, reload + clear derived caches
    # so this build reflects the CURRENT template (precheck and runtime stay
    # same-source even inside one long-lived process).
    _refresh_template_if_changed()

    # P-VerifySlice: AST-slice the _assert_type dispatch to remove dead branches
    assert_type = _extract_assert_type(intent_json)
    template = _slice_verify_dispatch(_TEMPLATE_CONTENT, assert_type) if assert_type else _TEMPLATE_CONTENT

    # P-VerifyExternalize (Task 3): strip top-level helper definitions
    # (def _* / async def _*) AND externalized constant definitions
    # (_ICON_ALIASES, _COLOR_MATCH_JS, etc.) from the template when helper
    # externalization is enabled. Stripped helpers + constants are injected
    # at runtime by inject_helpers_to_exec_env(verify=True) from the
    # verify_engine namespace (helper_bundle.build_helper_namespace("__verify__")).
    # Defensive: if externalization is disabled (INLINE_HELPERS=1), keep
    # helpers + constants inline (regression-safe).
    import os as _os_ext_check
    _externalize_enabled = _os_ext_check.environ.get("INLINE_HELPERS", "") != "1"
    if _externalize_enabled:
        # Cache the stripped template per assert_type — stripping is
        # deterministic (pure line-filter + bracket-matching), so caching
        # avoids re-scanning the ~7000-line template on every verify step.
        _cache_key = assert_type or "__full__"
        if _cache_key not in _STRIPPED_CACHE:
            _stripped = _strip_verify_helpers(template)
            _stripped = _strip_verify_constants(_stripped)
            _STRIPPED_CACHE[_cache_key] = _stripped
        template = _STRIPPED_CACHE[_cache_key]

    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    safe_sv = step_variables_json.replace("\\", "\\\\").replace("'", "\\'")
    safe_snap = semantic_snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    return (
        template
        .replace("__INTENT_JSON__", safe_intent)
        .replace("__STEP_VARIABLES_JSON__", safe_sv)
        .replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snap)
        .replace("{FAST_TIMEOUT}", "5000")
        .replace("{LOAD_TIMEOUT}", "10000")
    )
