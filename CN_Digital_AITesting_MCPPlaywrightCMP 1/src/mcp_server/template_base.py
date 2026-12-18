"""ExecutorBase — 平台 executor 的抽象接入契约。

设计目标
========
统一 page / form / table / intune_* 六个 executor 的 P3.3 裁剪接入方式，
消除每个 executor 重复的样板代码（_TEMPLATE_LINES、_HEADER_END、
_HELPER_* 常量、_compose_*_v2 函数、register_action_builder 调用）。

子类只需声明 6 个类属性：
  - CONTEXT          — 路由 context（如 "page" / "intune_page"）
  - SAMPLE_TEMPLATE   — 全量模板字符串
  - HELPER_NAMES      — 本平台所有 helper 函数名列表
  - ACTION_BLOCKS     — action → 归一化后的 ACTION_BLOCK 字符串
  - ACTION_HELPERS    — action → 该 action 所需 helper 名列表（含间接依赖）
  - FALLBACK_BLOCK    — else fallback 分支字符串

ExecutorBase 自动完成：
  - 模板行切片（_TEMPLATE_LINES）
  - 定位 HEADER 结束行（_HEADER_END）
  - 提取所有 helper 代码块（_HELPER_BLOCKS: Dict[name, code]）
  - 构建 HEADER_BASE（剔除所有 helper 定义）
  - 提供 build(action, intent_json) 统一入口
  - 提供 register() 一次性注册所有 action builder

平台差异化（继承 + 覆写）
========================
子类可继承父类并覆写部分属性：

    class IntunePageExecutor(DefaultPageExecutor):
        CONTEXT = "intune_page"
        SAMPLE_TEMPLATE = _INTUNE_SAMPLE_TEMPLATE   # 覆写模板
        # 复用 default 的 ACTION_BLOCKS 结构，只覆写差异 helper
        HELPER_NAMES = [...]
        ACTION_HELPERS = {...}

    IntunePageExecutor.register()

与现有 module-level 代码的关系
=============================
本契约是 Task 3+4 重构的目标形态。现有 executor 的 module-level
_SAMPLE_CODE_TEMPLATE / _HELPER_* / _build_*_v2_* / register_action_builder
代码将被重构为 ExecutorBase 子类，但 build() 输出的 sample_code 完全一致
（行为不变）。

参考实现
========
- page_executor.py / form_executor.py / table_executor.py（已完成 P3.3 module-level 改造）
- tests/test_*_executor_p3_action_codegen.py（361 测试通过）

P5 (v6 Spec): TemplateHash stale-cache detection
================================================
This module also computes a SHA-256 hash of every loaded template (shared
helpers + each executor's SAMPLE_TEMPLATE). The combined hash is exposed via
``get_current_template_hash()`` and used by:

  - ``capability_learned_writer.py``: stamps new CapabilityLearned records with
    the current template hash on insert.
  - ``OrchestratorStepExecutor`` FastPath: filters cached capabilities whose
    stored hash differs from the current hash (forces re-sediment when a
    template changes).

The hash is recomputed at every call (cheap: SHA-256 over a few KB of text),
so a hot-reload of templates would automatically invalidate stale caches.

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
"""

import ast
import hashlib
import json
import re
from abc import ABC
from datetime import datetime, timezone
from pathlib import Path
from typing import ClassVar, Dict, List, Optional, Tuple
import logging

from .base_executor import BaseExecutor
from .action_codegen import register_action_builder

logger = logging.getLogger(__name__)


def _record_script_size(context: str, action: str, target_type: str,
                         script_size_bytes: int, inline_helpers: bool,
                         project: str = "") -> None:
    """Append a record to per-project script_size_manifest.json.

    Spec: harness-alignment-with-script-externalization-and-routing
    MCP is the single source of truth for script sizes — harness reads
    this manifest, does NOT replicate AST slicing.
    """
    from datetime import datetime, timezone
    from pathlib import Path
    import json as _json

    # P-Fix-ManifestPath: write to repo-root .runtime_state/ (parents[2] of
    # src/mcp_server/template_base.py = CMP repo root). The old parents[1]
    # resolved to src/.runtime_state/ — but harness's run_pipeline.py reads
    # from repo-root .runtime_state/ (config.repo_root / ".runtime_state").
    # Both ends MUST point to the same directory.
    # Spec: harness-alignment-with-script-externalization-and-routing
    runtime_state = Path(__file__).resolve().parents[2] / ".runtime_state"
    runtime_state.mkdir(exist_ok=True)
    # Use project name if available, otherwise fall back to context
    manifest_name = f"script_size_manifest_{project}.json" if project else f"script_size_manifest_{context}.json"
    manifest = runtime_state / manifest_name
    record = {
        "context": context,
        "action": action,
        "target_type": target_type or "",
        "script_size_bytes": script_size_bytes,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "inline_helpers": inline_helpers,
    }
    existing = []
    if manifest.exists():
        try:
            existing = _json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(existing, list):
                existing = []
        except _json.JSONDecodeError:
            existing = []
    existing.append(record)
    manifest.write_text(_json.dumps(existing, indent=2), encoding="utf-8")


def _extract_project_from_intent(intent_json: str) -> str:
    """Extract project name from intent JSON for manifest filename."""
    import json as _json
    try:
        intent = _json.loads(intent_json)
        return intent.get("project", "")
    except (_json.JSONDecodeError, AttributeError):
        return ""


# P3-PhaseC2 (header-base-externalization-plan.md Phase C'.2):
# AST-based ACTION_BLOCK branch slicing. Reduces sample_code by keeping only
# the _target_type branch that matches the current intent, plus the else fallback.
#
# Implementation note (2026-08-12 rewrite): The original implementation used
# ast.unparse() + string regex matching, which had three bugs:
#   1. startswith("_target_type") matched "_target_type_for_verify" too
#   2. elif chain iteration used stmt.orelse (first if's orelse) instead of
#      walking to the tail else — caused code duplication (sliced > original)
#   3. ast.literal_eval failed on compound conditions like
#      `_target_type == "menu_item" and (...)`
# The rewrite works entirely on AST nodes (no string parsing) for robustness.


def _extract_target_type_from_intent(intent_json: str) -> Optional[str]:
    """Extract target.type from intent JSON. Returns None if not found."""
    try:
        intent = json.loads(intent_json)
        target = intent.get("target", {})
        tt = target.get("type", "")
        return str(tt) if tt else None
    except Exception:
        return None


def _is_target_type_test(test_node: ast.expr) -> bool:
    """Check if an AST test node is a ``_target_type`` comparison.

    Matches:
        - ``_target_type == "X"``
        - ``_target_type in ("X", "Y")``
        - ``_target_type == "X" and (...)``  (compound — first operand is _target_type)

    Does NOT match:
        - ``_target_type_for_verify == "cell"``  (different variable name)
        - ``_verify_type == "cell_text"``         (different variable name)
    """
    # Direct comparison: _target_type == "X"  /  _target_type in (...)
    if isinstance(test_node, ast.Compare):
        return (isinstance(test_node.left, ast.Name)
                and test_node.left.id == "_target_type")
    # Compound: _target_type == "X" and (...)  — BoolOp(And, [Compare, ...])
    if isinstance(test_node, ast.BoolOp):
        return _is_target_type_test(test_node.values[0])
    return False


def _match_target_type_test(test_node: ast.expr, target_type: str) -> bool:
    """Check if an AST test node matches the given target_type.

    Handles:
        - ``_target_type == "button"``  → matches target_type="button"
        - ``_target_type in ("button", "dropdown")``  → matches either
        - ``_target_type == "menu_item" and (...)``  → matches target_type="menu_item"
          (compound: first operand must be a _target_type comparison that matches)
    """
    # Direct comparison: _target_type == "X"  /  _target_type in (...)
    if isinstance(test_node, ast.Compare):
        if not (isinstance(test_node.left, ast.Name)
                and test_node.left.id == "_target_type"):
            return False
        for op, comp in zip(test_node.ops, test_node.comparators):
            if isinstance(op, ast.Eq) and isinstance(comp, ast.Constant):
                if comp.value == target_type:
                    return True
            elif isinstance(op, ast.In) and isinstance(comp, (ast.Tuple, ast.List)):
                for elt in comp.elts:
                    if isinstance(elt, ast.Constant) and elt.value == target_type:
                        return True
        return False
    # Compound: _target_type == "X" and ...  — only check first operand
    if isinstance(test_node, ast.BoolOp):
        if isinstance(test_node.op, ast.And):
            return _match_target_type_test(test_node.values[0], target_type)
        return False
    return False


def _walk_elif_chain_to_tail(if_node: ast.If) -> list:
    """Walk the elif chain to find the tail else body (final orelse).

    The elif chain in Python AST is nested If nodes in orelse:
        If(test1, body1, orelse=[If(test2, body2, orelse=[...])])
    The tail else is the orelse of the LAST If in the chain (which is either
    an empty list or contains the else body statements).
    """
    current = if_node
    visited = set()
    while True:
        if id(current) in visited:
            break  # safety: prevent infinite loop on malformed AST
        visited.add(id(current))
        if (current.orelse and len(current.orelse) == 1
                and isinstance(current.orelse[0], ast.If)):
            current = current.orelse[0]
        else:
            return current.orelse or []


def _slice_action_block_by_target_type(action_block: str, target_type: str) -> str:
    """Slice an ACTION_BLOCK to keep only the matching _target_type branch + else.

    The ACTION_BLOCK has structure::

        if _action == "click":
            # pre-dispatch code (variable setup, etc.)
            if _target_type in ("button", "dropdown"):
                ...  # button branch
            elif _target_type == "link":
                ...  # link branch
            elif _target_type == "icon":
                ...  # icon branch
            else:
                ...  # fallback
            # post-dispatch code (rare)
        else:
            return _json.dumps({"status": "failed", ...})

    After slicing for target_type="button"::

        if _action == "click":
            # pre-dispatch code (kept)
            if _target_type in ("button", "dropdown"):  # matching branch only
                ...  # button branch
            else:
                ...  # fallback (kept for safety)
            # post-dispatch code (kept)
        else:
            return _json.dumps({"status": "failed", ...})

    Semantics: ALL branches whose test matches the target_type are kept, in
    original order, as an if/elif chain with the tail else attached (see
    P-Fix-SlicerAllMatchingBranches below). Templates may declare several
    branches for the same target type (e.g. a hierarchical menu_item branch
    followed by a shared text/menu_item branch); dropping later ones broke
    fall-through when an earlier compound condition was False at runtime.
    Non-matching branches are removed — their tests reference other type
    values, so they can never execute for the requested target_type. The
    else fallback is always kept for safety.

    Args:
        action_block: The ACTION_BLOCK source code
        target_type: The target type to keep (e.g., 'button'). If None or
            empty, the original block is returned unchanged.

    Returns:
        Sliced action block source code. If slicing fails (e.g., AST parse
        error, no _target_type dispatch found), returns the original
        action_block unchanged (defensive fallback).
    """
    if not target_type:
        return action_block

    try:
        tree = ast.parse(action_block)
    except SyntaxError as e:
        logger.warning(
            "[P3-PhaseC2] AST parse failed for target_type=%s: %s — keeping full block",
            target_type, e.msg,
        )
        return action_block

    if not tree.body:
        return action_block

    # Find the top-level If statement (if _action == "click":)
    top_if = None
    for node in tree.body:
        if isinstance(node, ast.If):
            top_if = node
            break
    if top_if is None:
        return action_block

    # Find the _target_type dispatch inside top_if.body (by index)
    dispatch_idx = None
    dispatch_if = None
    for i, stmt in enumerate(top_if.body):
        if isinstance(stmt, ast.If) and _is_target_type_test(stmt.test):
            dispatch_idx = i
            dispatch_if = stmt
            break

    if dispatch_if is None:
        # No _target_type dispatch — return original (e.g., fill action has
        # no _target_type branches)
        return action_block

    # P-Fix-SlicerAllMatchingBranches (2026-09-24): collect ALL branches whose
    # test matches the target_type, not just the first. Templates legitimately
    # declare multiple branches for the same target type (e.g. oneforma /
    # testing_coworker page click have a hierarchical menu_item branch followed
    # by a shared `in ("text", "menu_item", "breadcrumb")` branch). The old
    # first-match-only strategy silently dropped later branches from composed
    # scripts, so when the first branch's compound condition evaluated False at
    # runtime (single-level label, no menu_path), execution fell through to the
    # tail else and failed with "Unsupported target type for page click:
    # menu_item". Evidence: runGuid=410f81d8-7d61 step 1 (label=导航栏).
    matching_nodes = []
    current = dispatch_if
    visited = set()
    while True:
        if id(current) in visited:
            break  # safety: prevent infinite loop on malformed AST
        visited.add(id(current))
        if _match_target_type_test(current.test, target_type):
            matching_nodes.append(current)
        if (current.orelse and len(current.orelse) == 1
                and isinstance(current.orelse[0], ast.If)):
            current = current.orelse[0]
        else:
            break

    # Find the tail else (walking from the last matching node — or from the
    # dispatch head when nothing matched — reaches the same final else)
    walk_start = matching_nodes[-1] if matching_nodes else dispatch_if
    tail_else = _walk_elif_chain_to_tail(walk_start)

    # Build the replacement for the dispatch if
    if matching_nodes:
        # Rebuild the matching branches as a nested if/elif chain in their
        # original order, with the tail else attached at the end:
        #   if match_1: body_1
        #   elif match_2: body_2
        #   else: tail_else
        # Fall-through semantics are preserved: if an earlier compound test
        # evaluates False at runtime (e.g. menu_item without a menu_path),
        # execution continues into the next matching branch.
        new_dispatch = None
        for node in reversed(matching_nodes):
            orelse = tail_else if new_dispatch is None else [new_dispatch]
            new_dispatch = ast.If(
                test=node.test,
                body=node.body,
                orelse=orelse,
            )
        ast.fix_missing_locations(new_dispatch)
        new_body = list(top_if.body)
        new_body[dispatch_idx] = new_dispatch
    else:
        # No matching branch — promote tail else to top-level (replace dispatch)
        if tail_else:
            new_body = list(top_if.body)
            new_body[dispatch_idx:dispatch_idx + 1] = tail_else
        else:
            # No else fallback — remove dispatch entirely
            new_body = [s for i, s in enumerate(top_if.body) if i != dispatch_idx]

    # Rebuild the top-level If with modified body
    new_top_if = ast.If(
        test=top_if.test,
        body=new_body,
        orelse=top_if.orelse,  # keep the else: fallback (unsupported action)
    )
    ast.fix_missing_locations(new_top_if)

    try:
        return ast.unparse(new_top_if)
    except Exception as e:
        logger.warning(
            "[P3-PhaseC2] ast.unparse failed for target_type=%s: %s — keeping full block",
            target_type, e,
        )
        return action_block


# ============================================================
# P3-PhaseC2-Verify: _verify_type dispatch slicing for verify action
# ============================================================
# The verify ACTION_BLOCK has a two-level dispatch:
#   1. Setup (L46-75): derive _verify_type from target.type and expected
#   2. Standalone preparation blocks:
#      - if _verify_type == "cell_text": <set _row_el_v, no return>
#      - if _verify_type == "table_header": <return inside>
#   3. MAIN dispatch if-elif chain (the big one, ~15KB):
#      if _verify_type == "empty" or ...:
#          ...
#      elif _verify_type == "row_count":
#          ...
#      elif _verify_type == "cell_text":
#          ... (uses _row_el_v from standalone prep above)
#      elif _verify_type == "column_text":
#          ...
#      elif _verify_type == "cell_not_highlighted":
#          ...
#
# This slicer finds the MAIN dispatch chain (the if with elif) and keeps
# only the matching branch. Standalone preparation blocks are kept as-is
# because:
#   - They're small (~1KB each)
#   - The cell_text prep block sets _row_el_v needed by the cell_text
#     branch in the main dispatch — removing it would break cell_text
#   - Non-matching standalone blocks (e.g., table_header when slicing
#     for cell_text) are dead code at runtime (condition is False) but
#     safe to keep
#
# Savings: ~11KB for cell_text intent (removes empty/row_count/column_text/
# cell_not_highlighted branches from the main dispatch).


def _extract_verify_type_from_intent(intent_json: str) -> Optional[str]:
    """Derive _verify_type from intent, matching the runtime derivation logic.

    Runtime logic (table_template.py.tpl verify branch):
      1. verify_type = target.get("verify_type", "")
      2. if target.type == "cell" and not verify_type: → "cell_text"
      3. if target.type == "column" and not verify_type: → "column_text"
      4. if (not verify_type or verify_type == "cell_text") and
         len(expected_tokens) >= 3: → "table_header"
      5. if (not verify_type or verify_type == "cell_text") and
         "not highlighted" in expected: → "cell_not_highlighted"
      6. if verify_type == "empty" or (not verify_type and expected.lower()
         in ("no data", "no rows", "empty", "")): → "empty"
      7. elif verify_type == "row_count": (explicit or numeric expected)

    Returns None if verify_type cannot be derived (defensive — no slicing).
    """
    try:
        intent = json.loads(intent_json)
        target = intent.get("target", {})
        verify_type = target.get("verify_type", "")
        if verify_type:
            return str(verify_type)

        target_type = target.get("type", "")
        expected = str(target.get("expected", target.get("value", "")))
        expected_tokens = [t.strip() for t in expected.split(",") if t.strip()]

        # Step 4: table_header (3+ comma-separated tokens)
        if target_type in ("cell", "") and len(expected_tokens) >= 3:
            return "table_header"

        # Step 5: cell_not_highlighted
        _highlight_keywords = (
            "not highlighted", "未高亮", "不高亮", "未突出显示",
            "不突出显示", "非高亮", "没有高亮", "未选中",
        )
        if any(k in expected.lower() for k in _highlight_keywords):
            return "cell_not_highlighted"

        # Step 2: cell → cell_text
        if target_type == "cell":
            return "cell_text"

        # Step 3: column → column_text
        if target_type == "column":
            return "column_text"

        # Step 6: empty
        if expected.lower() in ("no data", "no rows", "empty", ""):
            return "empty"

        # Step 7: row_count (numeric expected)
        if expected.strip().isdigit():
            return "row_count"

        return None
    except Exception:
        return None


def _is_verify_type_test(test_node: ast.expr) -> bool:
    """Check if an AST test node is a ``_verify_type`` comparison.

    Matches:
        - ``_verify_type == "X"``
        - ``_verify_type == "empty" or (...)``  (compound — first operand)
    """
    if isinstance(test_node, ast.Compare):
        return (isinstance(test_node.left, ast.Name)
                and test_node.left.id == "_verify_type")
    if isinstance(test_node, ast.BoolOp):
        # Or/And with first operand being _verify_type test
        return _is_verify_type_test(test_node.values[0])
    return False


def _match_verify_type_test(test_node: ast.expr, verify_type: str) -> bool:
    """Check if an AST test node matches the given verify_type.

    Handles:
        - ``_verify_type == "cell_text"``  → matches verify_type="cell_text"
        - ``_verify_type == "empty" or (...)``  → matches verify_type="empty"
          (compound: first operand must be a _verify_type comparison that matches)
    """
    if isinstance(test_node, ast.Compare):
        if (isinstance(test_node.left, ast.Name)
                and test_node.left.id == "_verify_type"):
            for comp in test_node.comparators:
                if isinstance(comp, ast.Constant) and comp.value == verify_type:
                    return True
    if isinstance(test_node, ast.BoolOp):
        # Or/And: first operand is _verify_type == "X"
        return _match_verify_type_test(test_node.values[0], verify_type)
    return False


def _slice_action_block_by_verify_type(action_block: str, verify_type: str) -> str:
    """Slice verify ACTION_BLOCK to keep only matching _verify_type branch.

    Finds the MAIN _verify_type dispatch (the if-elif chain, not standalone
    preparation blocks) and slices it to keep only the matching branch.

    The main dispatch is typically nested inside a ``try:`` block within the
    verify branch (the verify branch wraps the dispatch in try/except for
    error handling). This slicer recursively searches through try/with blocks
    to find the main dispatch.

    See _extract_verify_type_from_intent docstring for the verify block
    structure and rationale for keeping standalone blocks.

    Args:
        action_block: The verify ACTION_BLOCK source (starts with
            ``if _action == "verify":``)
        verify_type: The verify_type to keep (e.g., 'cell_text')

    Returns:
        Sliced action block. If slicing fails (AST parse error, no main
        dispatch found, etc.), returns the original action_block unchanged.
    """
    if not verify_type:
        return action_block

    try:
        tree = ast.parse(action_block)
    except SyntaxError as e:
        logger.warning(
            "[P3-PhaseC2-Verify] AST parse failed for verify_type=%s: %s — keeping full block",
            verify_type, e.msg,
        )
        return action_block

    if not tree.body:
        return action_block

    # Find top-level If (if _action == "verify":)
    top_if = None
    for node in tree.body:
        if isinstance(node, ast.If):
            top_if = node
            break
    if top_if is None:
        return action_block

    # Recursively find the MAIN _verify_type dispatch (if-elif chain).
    # The dispatch may be nested inside try/with blocks, so we search
    # recursively through the AST. We're looking for an If statement where:
    #   1. The test is a _verify_type comparison
    #   2. It has an elif chain (orelse with single If)
    # We track the parent (and its index in the parent's body) so we can
    # replace the dispatch in-place.
    dispatch_parent = None  # the AST node whose body contains the dispatch
    dispatch_idx = None
    dispatch_if = None

    def _find_main_dispatch(node, parent=None):
        """Recursively search for the main _verify_type dispatch."""
        nonlocal dispatch_parent, dispatch_idx, dispatch_if
        if dispatch_if is not None:
            return  # already found
        if isinstance(node, ast.If) and _is_verify_type_test(node.test):
            # Check if this is the main dispatch (has elif chain)
            if (node.orelse and len(node.orelse) == 1
                    and isinstance(node.orelse[0], ast.If)):
                dispatch_parent = parent
                dispatch_if = node
                return
            # Standalone if (no elif) — skip, keep as dead code
        # Recurse into children that may contain the dispatch
        if isinstance(node, ast.If):
            for i, child in enumerate(node.body):
                _find_main_dispatch(child, node)
                if dispatch_if is not None:
                    if dispatch_parent is None:
                        dispatch_parent = node
                        dispatch_idx = i
                    return
            if dispatch_if is None:
                for i, child in enumerate(node.orelse):
                    _find_main_dispatch(child, node)
                    if dispatch_if is not None:
                        if dispatch_parent is None:
                            dispatch_parent = node
                            dispatch_idx = i
                        return
        elif isinstance(node, (ast.Try, ast.With)):
            body = node.body if isinstance(node, ast.Try) else node.body
            for i, child in enumerate(body):
                _find_main_dispatch(child, node)
                if dispatch_if is not None:
                    if dispatch_parent is None or dispatch_parent is node:
                        dispatch_parent = node
                        dispatch_idx = i
                    return
            if isinstance(node, ast.Try) and dispatch_if is None:
                for handler in node.handlers:
                    for i, child in enumerate(handler.body):
                        _find_main_dispatch(child, node)
                        if dispatch_if is not None:
                            if dispatch_parent is None or dispatch_parent is node:
                                dispatch_parent = node
                                dispatch_idx = i
                            return

    # Search inside top_if.body (the verify branch)
    for i, stmt in enumerate(top_if.body):
        _find_main_dispatch(stmt, top_if)
        if dispatch_if is not None:
            if dispatch_parent is top_if:
                dispatch_idx = i
            break

    if dispatch_if is None:
        # No main dispatch chain found — return original
        return action_block

    # Walk elif chain to find matching branch
    matching_node = None
    current = dispatch_if
    visited = set()
    while True:
        if id(current) in visited:
            break
        visited.add(id(current))
        if _match_verify_type_test(current.test, verify_type):
            matching_node = current
            break
        if (current.orelse and len(current.orelse) == 1
                and isinstance(current.orelse[0], ast.If)):
            current = current.orelse[0]
        else:
            break

    # Find tail else (from matching node if found, else from dispatch)
    walk_start = matching_node if matching_node is not None else dispatch_if
    tail_else = _walk_elif_chain_to_tail(walk_start)

    # Build replacement for the main dispatch
    if matching_node is not None:
        new_dispatch = ast.If(
            test=matching_node.test,
            body=matching_node.body,
            orelse=tail_else,
        )
        ast.fix_missing_locations(new_dispatch)
    else:
        # No matching branch — use tail else as replacement (or remove)
        if tail_else:
            new_dispatch = tail_else[0]  # promote first tail-else statement
            # Note: tail_else is a list of statements; we wrap them in a
            # single statement to fit the single-slot replacement. If there's
            # only one, use it directly; otherwise, this is an edge case.
            if len(tail_else) == 1:
                new_dispatch = tail_else[0]
            else:
                # Multiple tail-else statements — keep dispatch with empty body
                # (rare edge case; defensive)
                new_dispatch = ast.If(
                    test=dispatch_if.test,
                    body=[],
                    orelse=tail_else,
                )
            ast.fix_missing_locations(new_dispatch)
        else:
            # No tail else — replace with pass (can't just remove due to try block)
            new_dispatch = ast.Pass()
            ast.fix_missing_locations(new_dispatch)

    # Replace dispatch_if with new_dispatch in dispatch_parent's body
    # dispatch_parent is the node whose body contains dispatch_if at dispatch_idx
    if dispatch_parent is top_if:
        new_body = list(top_if.body)
        new_body[dispatch_idx] = new_dispatch
        new_top_if = ast.If(
            test=top_if.test,
            body=new_body,
            orelse=top_if.orelse,
        )
        ast.fix_missing_locations(new_top_if)
    else:
        # dispatch is nested inside try/with — replace in the parent's body
        # We need to modify the nested parent's body in-place, then unparse top_if
        if isinstance(dispatch_parent, (ast.Try, ast.With)):
            body = dispatch_parent.body
            body[dispatch_idx] = new_dispatch
        elif isinstance(dispatch_parent, ast.ExceptHandler):
            body = dispatch_parent.body
            body[dispatch_idx] = new_dispatch
        elif isinstance(dispatch_parent, ast.If):
            # Could be in body or orelse — check both
            if dispatch_if in dispatch_parent.body:
                dispatch_parent.body[dispatch_idx] = new_dispatch
            elif dispatch_if in dispatch_parent.orelse:
                dispatch_parent.orelse[dispatch_idx] = new_dispatch
        new_top_if = top_if  # top_if was modified in-place

    try:
        return ast.unparse(new_top_if)
    except Exception as e:
        logger.warning(
            "[P3-PhaseC2-Verify] ast.unparse failed for verify_type=%s: %s — keeping full block",
            verify_type, e,
        )
        return action_block


def _remove_non_matching_verify_type_standalone_ifs(
    action_block: str, verify_type: str
) -> str:
    """Remove standalone ``if _verify_type == "X":`` blocks where X != verify_type.

    Second pass after main dispatch slicing. Removes dead-code standalone
    if blocks (e.g., the ``table_header`` block when verify_type is
    ``cell_text``). These blocks are safe to remove because:

    1. Blocks that return inside (e.g., ``table_header``) are dead code
       for non-matching verify_type — the condition is False at runtime.
    2. Blocks that don't return (e.g., ``cell_text`` preparation setting
       ``_row_el_v``) set variables only used by the matching branch in
       the main dispatch — which is removed when slicing for a different
       verify_type. So removing the preparation block is also safe.

    Standalone if blocks that MATCH verify_type are kept (e.g., the
    ``cell_text`` preparation block when slicing for ``cell_text``).

    Replaces removed blocks with ``pass`` (safe for try/with bodies that
    need at least one statement). Savings: ~2-3 KB per removed block.
    """
    if not verify_type:
        return action_block

    try:
        tree = ast.parse(action_block)
    except SyntaxError:
        return action_block

    modified = False

    def _process_body(body):
        nonlocal modified
        new_body = []
        for stmt in body:
            if (isinstance(stmt, ast.If)
                    and _is_verify_type_test(stmt.test)
                    and not (stmt.orelse and len(stmt.orelse) == 1
                             and isinstance(stmt.orelse[0], ast.If))
                    and not _match_verify_type_test(stmt.test, verify_type)):
                # Non-matching standalone if — replace with pass
                new_body.append(ast.Pass())
                modified = True
            else:
                # Keep and recurse into children
                if isinstance(stmt, ast.If):
                    _process_body(stmt.body)
                    if stmt.orelse:
                        _process_body(stmt.orelse)
                elif isinstance(stmt, (ast.Try, ast.With)):
                    _process_body(stmt.body)
                    if isinstance(stmt, ast.Try):
                        for h in stmt.handlers:
                            _process_body(h.body)
                        if stmt.orelse:
                            _process_body(stmt.orelse)
                        for f in stmt.finalbody:
                            _process_body([f] if isinstance(f, list) else [f])
                new_body.append(stmt)
        body[:] = new_body

    for node in tree.body:
        if isinstance(node, ast.If):
            _process_body(node.body)
            if node.orelse:
                _process_body(node.orelse)

    if not modified:
        return action_block

    try:
        return ast.unparse(tree)
    except Exception as e:
        logger.warning(
            "[P3-PhaseC2-Verify] standalone-if removal unparse failed for "
            "verify_type=%s: %s — keeping pre-removal block",
            verify_type, e,
        )
        return action_block

# P-SharedHelpersWiring (2026-07-17): load shared_ui_helpers.py.tpl ONCE at
# module import time. This file defines project-agnostic helpers used by
# multiple executors (page/table/form/modal) — e.g. _wait_for_content_ready,
# _locate_control_in_container, _locate_button_in_row, _locate_icon_button.
#
# Before this wiring, the file existed (created 2026-07-13 ~ 2026-07-17 by spec
# template-common-logic-extraction) but was NEVER loaded by any executor.
# Step11 regression root cause: LLM routed "Delete combination" to
# CentrifugeTableExecutor (table_template.py.tpl) which has no row_match_values
# support → fell back to row="first" → deleted the wrong row.
#
# Wiring strategy: prepend shared helpers to the FINAL sample_code (before
# HEADER_BASE), so all executors can call them. Action-specific helpers from
# SAMPLE_TEMPLATE are spliced AFTER shared helpers (so a project can override
# a shared helper by defining the same name in its own template).
_SHARED_HELPERS_PATH = Path(__file__).parent / "shared_ui_helpers.py.tpl"
_SHARED_HELPERS_STR: str = ""
if _SHARED_HELPERS_PATH.exists():
    _SHARED_HELPERS_STR = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
else:
    logger.warning(
        f"shared_ui_helpers.py.tpl not found at {_SHARED_HELPERS_PATH}; "
        f"shared helpers unavailable (page/table executors may regress)"
    )


# ============================================================
# P-SelectiveSharedHelpers: Extract individual shared helper blocks
# ============================================================
# Before this fix, build() prepended the ENTIRE shared_ui_helpers.py.tpl
# (3547 lines) to every script, even for actions needing only 2-3 helpers.
# This caused scripts to be 8189+ lines (422KB), exceeding the 60s timeout.
#
# Now, shared async def helpers are extracted individually at module load
# time. build() computes a transitive dependency closure and includes
# only the needed subset, reducing scripts from 8189 to ~500-1000 lines.
#
# Key insight: all 14 executors prepend shared helpers to their
# _SAMPLE_CODE_TEMPLATE, so _HEADER_BASE already includes shared non-helper
# content (imports, constants, sync def helpers). We only need to selectively
# include shared ASYNC DEF helpers not already in _HELPER_BLOCKS.
#
# Sync def helpers (e.g., _css_prefix_from_snapshot, _resolve_value_and_column)
# are intentionally NOT extracted — they stay in _HEADER_BASE (always included),
# matching the discover_helpers() design.
_SHARED_TEMPLATE_LINES: List[str] = _SHARED_HELPERS_STR.split('\n') if _SHARED_HELPERS_STR else []

# Regex for discovering helper references (same pattern as manifest scanner)
_HELPER_REF_RE = re.compile(r'\b(_[a-zA-Z_]\w*)\b')

# Cache for P-Fix-SkipRevPrecise: per-executor-class reverse-reference maps
# ({helper_name: set(ast.Name loads)}) used by the skip-list reverse closure.
# Keyed by id(cls); parse cost is O(helper blocks) once per class.
_SKIP_REFS_CACHE: dict = {}

# Auto-discover async def helper names from shared file
# (sync def helpers stay in _HEADER_BASE — always included)
_SHARED_ASYNC_NAMES: List[str] = []
if _SHARED_HELPERS_STR:
    for _line in _SHARED_TEMPLATE_LINES:
        _m = re.match(r'^async def (_\w+)\(', _line)
        if _m:
            _SHARED_ASYNC_NAMES.append(_m.group(1))

# Extract individual shared async def helper blocks
_SHARED_HELPER_BLOCKS_DICT: Dict[str, str] = {}
if _SHARED_HELPERS_STR:
    _shared_end = len(_SHARED_TEMPLATE_LINES)
    for _hname in _SHARED_ASYNC_NAMES:
        try:
            _SHARED_HELPER_BLOCKS_DICT[_hname] = BaseExecutor.find_helper_block(
                _SHARED_TEMPLATE_LINES, _hname, _shared_end
            )
        except ValueError:
            logger.warning(f"Shared helper '%s' not found (skipping)" % _hname)

# Build shared helper dependency graph (which shared helpers call which).
# Scans each helper's body for references to other shared helpers.
_SHARED_HELPER_DEPS: Dict[str, set] = {}
for _hname, _hblock in _SHARED_HELPER_BLOCKS_DICT.items():
    _deps: set = set()
    for _hline in _hblock.split('\n'):
        if _hline.strip().startswith('#'):
            continue
        for _rm in _HELPER_REF_RE.finditer(_hline):
            _ref = _rm.group(1)
            if _ref != _hname and _ref in _SHARED_HELPER_BLOCKS_DICT:
                _deps.add(_ref)
    _SHARED_HELPER_DEPS[_hname] = _deps


# ============================================================
# P5 (v6 Spec): TemplateHash registry
# ============================================================
# Tracks (context_name, sha256_hex) for every loaded template at import time.
# Populated by:
#   1. _register_template_hash() below — for shared_ui_helpers.py.tpl
#   2. ExecutorBase.__init_subclass__() — for each executor's SAMPLE_TEMPLATE
# The combined hash (exposed via get_current_template_hash()) is used by the
# backend FastPath to detect stale cached capabilities.
#
# Determinism: the combined hash sorts entries by context name so template
# registration order doesn't affect the hash value.
_TEMPLATE_HASHES: List[Tuple[str, str]] = []


def _register_template_hash(context: str, template_text: str) -> str:
    """Register a template's SHA-256 hash and return the hex digest (truncated
    to 64 hex chars for storage in the CapabilityLearnedEntity.TemplateHash
    column — nvarchar(64)).

    Called from:
      - This module's import block (for shared_ui_helpers.py.tpl, context="__shared__")
      - ExecutorBase.__init_subclass__ (for each executor's SAMPLE_TEMPLATE)

    Args:
        context: Stable identifier for this template (e.g. "__shared__",
                 "page", "form", "table", "intune_page", ...).
        template_text: Raw template text (UTF-8 encoded for hashing).

    Returns:
        64-char hex SHA-256 digest (lowercase).
    """
    if not template_text:
        return ""
    h = hashlib.sha256(template_text.encode("utf-8")).hexdigest()[:64]
    # P-Fix-IdempotentHashRegistry (2026-09-09): REPLACE any existing entry
    # for this context instead of appending. Re-registration is routine (the
    # verify executor re-registers on every template self-heal/refresh); a
    # duplicate tuple would change get_current_template_hash()'s sorted
    # combination and churn the FastPath hash mid-run — capabilities
    # sedimented under H1 would spuriously mismatch H2 after one refresh.
    for _i in range(len(_TEMPLATE_HASHES)):
        if _TEMPLATE_HASHES[_i][0] == context:
            _TEMPLATE_HASHES[_i] = (context, h)
            return h
    _TEMPLATE_HASHES.append((context, h))
    return h


# Register shared helpers hash immediately (at module import time).
_SHARED_HELPERS_HASH: str = ""
if _SHARED_HELPERS_STR:
    _SHARED_HELPERS_HASH = _register_template_hash("__shared__", _SHARED_HELPERS_STR)


def get_current_template_hash() -> str:
    """Compute the combined template hash for stale-cache detection (P5).

    Combines the SHA-256 hashes of:
      - shared_ui_helpers.py.tpl (shared by all executors)
      - every executor's SAMPLE_TEMPLATE (registered via ExecutorBase subclasses)

    The combined hash = SHA-256 of the sorted "|"-joined "context:hash" pairs.
    Sorting ensures the hash is deterministic regardless of import order.

    Returns:
        64-char lowercase hex digest, or "" if no templates are registered
        (e.g. called before any executor module is imported — very unlikely).

    Usage:
      - ``capability_learned_writer.py`` stamps this hash on every new record.
      - C# FastPath passes this hash to QueryAsync(templateHash=...) to filter
        out cached capabilities whose stored hash differs from the current one.

    Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
    """
    if not _TEMPLATE_HASHES:
        return ""
    parts = sorted(f"{ctx}:{h}" for ctx, h in _TEMPLATE_HASHES)
    combined = "|".join(parts)
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()[:64]


def list_registered_templates() -> List[Tuple[str, str]]:
    """Return a snapshot of currently registered (context, hash) pairs.

    Used for diagnostics / testing — confirms which templates contributed to
    the current combined hash.
    """
    return list(_TEMPLATE_HASHES)


# ============================================================
# P7 (v6 Spec): Auto-generated helper manifest
# P8 (v6 Spec): Auto-generated test impact map
# ============================================================
# P9-C readability refactor (2026-07-19): P7+P8 generators were extracted
# into the ``src/mcp_server/manifest/`` package (one layer per concern):
#
#   manifest/
#     ├── __init__.py          — public API re-exports
#     ├── backends.py          — HTTP I/O layer (port 5001 fetchers)
#     ├── helper_manifest.py   — P7 generator (scans .py.tpl templates)
#     └── test_impact_map.py   — P8 generator (maps helper → case_ids)
#
# This file keeps a backward-compat re-export so existing imports
# (``from src.mcp_server.template_base import write_helper_manifest``)
# keep working without touching call sites. New code should import directly
# from ``src.mcp_server.manifest`` for clarity.
#
# Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P7 (L407-475) + P8 (L478-557)
from .manifest.helper_manifest import (
    generate_helper_manifest,
    write_helper_manifest,
    template_key,
    scan_template_for_helpers,
    _find_all_template_files,
    _DEF_RE,
    _REF_RE,
    _OVERRIDE_MARKER_RE,
    _OVERRIDE_LOOKBACK_LINES,
)
from .manifest.test_impact_map import (
    generate_test_impact_map,
    write_test_impact_map,
    parse_template_key_to_project_context,
)
from .manifest.backends import (
    fetch_capability_learned_list,
    fetch_project_list,
    fetch_testcase_list,
    get_backend_base_url,
)

# Backward-compat aliases (old private names with leading underscore).
# These existed in template_base.py before P9-C; tests and call sites may
# still reference them. Remove after one release cycle (2026-08-19).
_template_key = template_key
_scan_template_for_helpers = scan_template_for_helpers
_parse_template_key_to_project_context = parse_template_key_to_project_context
_fetch_capability_learned_list = fetch_capability_learned_list
_fetch_project_list = fetch_project_list
_fetch_testcase_list = fetch_testcase_list
_p8_get_backend_base_url = get_backend_base_url


class ExecutorBase(ABC):
    """平台 executor 抽象基类。

    子类必须声明以下 6 个 ClassVar：
        CONTEXT, SAMPLE_TEMPLATE, HELPER_NAMES,
        ACTION_BLOCKS, ACTION_HELPERS, FALLBACK_BLOCK

    ExecutorBase 通过 __init_subclass__ 自动计算派生属性：
        _TEMPLATE_LINES, _HEADER_END, _HEADER_BASE, _HELPER_BLOCKS

    P-SharedHelpersWiring: shared_ui_helpers.py.tpl is prepended to every
    build() output. Shared helper names (auto-discovered from the shared
    file) are added to HELPER_NAMES so they can be referenced by
    ACTION_HELPERS. A project template can override a shared helper by
    defining the same `async def _xxx(...)` name in its SAMPLE_TEMPLATE
    (the template's definition comes later in the spliced code, so Python
    uses the override).
    """

    # ============================================================
    # 子类必须声明的属性（抽象契约）
    # ============================================================

    CONTEXT: ClassVar[str]                       # "page" / "form" / "table" / "intune_page" / ...
    SAMPLE_TEMPLATE: ClassVar[str]               # 全量模板字符串（含 __INTENT_JSON__ 占位符）
    HELPER_NAMES: ClassVar[List[str]]            # 本平台所有 helper 函数名
    ACTION_BLOCKS: ClassVar[Dict[str, str]]      # action → 归一化后的 ACTION_BLOCK（首行已从 elif 改为 if）
    ACTION_HELPERS: ClassVar[Dict[str, List[str]]]  # action → 所需 helper 名列表（含间接依赖，不含 fallback）
    FALLBACK_BLOCK: ClassVar[str]                # else fallback 分支字符串

    # ============================================================
    # __init_subclass__ 自动计算的派生属性
    # ============================================================

    _TEMPLATE_LINES: ClassVar[List[str]]         # SAMPLE_TEMPLATE.split('\n')
    _HEADER_END: ClassVar[int]                   # 第一个 action 起始行（HEADER 区域结束）
    _HEADER_BASE: ClassVar[str]                   # HEADER 减去所有 helper 定义
    _HELPER_BLOCKS: ClassVar[Dict[str, str]]     # {helper_name: helper_code_block}
    _SHARED_HELPER_NAMES: ClassVar[List[str]]    # shared_ui_helpers.py.tpl 的 helper 名列表
    _HELPER_DEPS: ClassVar[Dict[str, set]]       # P-SelectiveSharedHelpers: helper → set of dependencies
    _TEMPLATE_HASH: ClassVar[str]                # P5: SHA-256 of SAMPLE_TEMPLATE (for stale-cache detection)
    # P3-PhaseC2: cache for AST-sliced ACTION_BLOCKs, keyed by (action, target_type).
    # Per-class cache (each ExecutorBase subclass has its own). AST parsing only
    # happens once per (action, target_type) combination — subsequent calls
    # reuse the cached sliced block.
    _SLICED_ACTION_CACHE: ClassVar[Dict[Tuple[str, str], str]] = {}

    # ============================================================
    # 派生属性计算（在子类定义时自动执行）
    # ============================================================

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # 跳过未完整声明 6 个必需属性的子类（如中间抽象类）
        required = [
            'CONTEXT', 'SAMPLE_TEMPLATE', 'HELPER_NAMES',
            'ACTION_BLOCKS', 'ACTION_HELPERS', 'FALLBACK_BLOCK',
        ]
        for attr in required:
            if not hasattr(cls, attr):
                return  # 中间抽象类，跳过

        # 1. 模板行切片
        template_lines = cls.SAMPLE_TEMPLATE.split('\n')

        # P3-PhaseC2: initialize per-class cache for AST-sliced ACTION_BLOCKs.
        # Each subclass gets its own dict (avoids shared mutable state across
        # executors — e.g., table "click"+"cell" must not collide with page
        # "click"+"cell").
        cls._SLICED_ACTION_CACHE = {}

        # 2. 定位 HEADER 结束行（第一个 if/elif _action == 行）
        header_end = cls._find_first_action_line(template_lines)

        # P-SharedHelpersWiring: auto-discover shared helper names from
        # shared_ui_helpers.py.tpl (loaded once at module import). These
        # helpers are PREPENDED to every build() output, so they are always
        # callable by any action block. A project template can override a
        # shared helper by defining the same `async def _xxx(...)` name in
        # its own SAMPLE_TEMPLATE — the template's version appears later
        # in the spliced code, so Python uses it (shadowing the shared one).
        shared_names: List[str] = []
        if _SHARED_HELPERS_STR:
            shared_names = cls.discover_helpers(_SHARED_HELPERS_STR)
        cls._SHARED_HELPER_NAMES = shared_names

        # 3. 提取所有 helper 代码块（来自 SAMPLE_TEMPLATE，含 shared + project-local
        #    helper，因为 _SAMPLE_CODE_TEMPLATE = shared_code + project_template）
        helper_blocks = {}
        for name in cls.HELPER_NAMES:
            helper_blocks[name] = BaseExecutor.find_helper_block(
                template_lines, name, header_end
            )

        # 4. 构建 HEADER_BASE（剔除所有 helper 定义）
        # P2-HelperBundle: when externalization is enabled, strip ALL helper
        # definitions (not just HELPER_NAMES) — they are injected at exec() time.
        # P3-HeaderExternalization (Phase A'): also strip comments + blank lines.
        # P3-PhaseB: strip externalized constant tables (e.g., _ICON_ALIASES).
        import os as _os_p2_reg
        _strip_all = _os_p2_reg.environ.get("INLINE_HELPERS", "") != "1"
        _strip_constants = None
        if _strip_all:
            # Phase B': externalize constant tables to helper_bundle namespace
            try:
                from .helper_bundle import _EXTERNALIZE_CONSTANTS
                _strip_constants = _EXTERNALIZE_CONSTANTS
            except ImportError:
                pass
        header_base = BaseExecutor.build_header_base(
            template_lines, cls.HELPER_NAMES, header_end,
            strip_all_helpers=_strip_all,
            strip_comments=_strip_all,  # Phase A': strip comments when externalized
            strip_constants=_strip_constants,  # Phase B': strip externalized constants
        )

        # P-SelectiveSharedHelpers: Build project-local helper dependency graph.
        # Scans each helper's body for references to other helpers (both
        # project-local and shared). Used by build() to compute the transitive
        # closure of needed helpers — so we include only what's needed instead
        # of prepending ALL 3547 lines of shared_ui_helpers.py.tpl.
        _all_known_helpers = set(helper_blocks.keys()) | set(_SHARED_HELPER_BLOCKS_DICT.keys())
        _cls_helper_deps: Dict[str, set] = {}
        for _hn, _hb in helper_blocks.items():
            _deps = set()
            for _hline in _hb.split('\n'):
                if _hline.strip().startswith('#'):
                    continue
                for _rm in _HELPER_REF_RE.finditer(_hline):
                    _ref = _rm.group(1)
                    if _ref != _hn and _ref in _all_known_helpers:
                        _deps.add(_ref)
            _cls_helper_deps[_hn] = _deps
        # Also include shared helper deps for helpers not in project template
        for _sn, _sdeps in _SHARED_HELPER_DEPS.items():
            if _sn not in _cls_helper_deps:
                _cls_helper_deps[_sn] = _sdeps

        # 5. 缓存到类属性
        cls._TEMPLATE_LINES = template_lines
        cls._HEADER_END = header_end
        cls._HEADER_BASE = header_base
        cls._HELPER_BLOCKS = helper_blocks
        cls._HELPER_DEPS = _cls_helper_deps

        # P5 (v6 Spec): register this executor's SAMPLE_TEMPLATE hash for
        # stale-cache detection. Combined with shared_ui_helpers.py.tpl hash
        # (registered at module import) and all other executors' hashes via
        # get_current_template_hash(). When any template changes, the combined
        # hash changes, so cached CapabilityLearned records (with old hash) no
        # longer match the FastPath query → MISS → LLM routing → re-sediment
        # with new hash on success.
        # Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        cls._TEMPLATE_HASH = _register_template_hash(cls.CONTEXT, cls.SAMPLE_TEMPLATE)

        # TrimSafety P2: 模板加载预检 — 启动时 compile 整个模板，语法错误立即暴露
        # 模板是 async function 体片段（含顶层 await），需包装进 async def 后 compile
        # 必须替换所有占位符为合法占位值，否则 compile 可能误判或漏判
        #   __INTENT_JSON__            → '{}'  (空 JSON 对象字符串)
        #   __SEMANTIC_SNAPSHOT_JSON__ → '{}'  (同上，intune/flow/oneforma form/table 使用)
        #   {FAST_TIMEOUT}/{LOAD_TIMEOUT}/{NAV_TIMEOUT} → 5000/10000/15000 (超时常量)
        import textwrap as _tw
        _template_check = (
            cls.SAMPLE_TEMPLATE
            .replace("__INTENT_JSON__", "{}")
            .replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
            .replace("{FAST_TIMEOUT}", "5000")
            .replace("{LOAD_TIMEOUT}", "10000")
            .replace("{NAV_TIMEOUT}", "15000")
        )
        _wrapped = "async def __exec__():\n" + _tw.indent(_template_check, "    ")
        try:
            compile(_wrapped, f"<{cls.CONTEXT}:template>", "exec")
        except SyntaxError as e:
            raise ValueError(
                f"TrimSafety P2: template syntax error [{cls.CONTEXT}] "
                f"at line {e.lineno}: {e.msg}"
            ) from e

        # P-SharedHelpersWiring: also compile-check shared helpers at startup
        # (so a typo in shared_ui_helpers.py.tpl surfaces immediately, not
        # only when an action first tries to call it).
        if _SHARED_HELPERS_STR:
            _shared_check = (
                _SHARED_HELPERS_STR
                .replace("{FAST_TIMEOUT}", "5000")
                .replace("{LOAD_TIMEOUT}", "10000")
                .replace("{NAV_TIMEOUT}", "15000")
            )
            _wrapped_shared = "async def __exec__():\n" + _tw.indent(_shared_check, "    ")
            try:
                compile(_wrapped_shared, "<shared_ui_helpers:template>", "exec")
            except SyntaxError as e:
                raise ValueError(
                    f"TrimSafety P2: shared_ui_helpers syntax error "
                    f"at line {e.lineno}: {e.msg}"
                ) from e

    # ============================================================
    # 静态工具：查找第一个 action 起始行
    # ============================================================

    @staticmethod
    def _find_first_action_line(template_lines: List[str]) -> int:
        """查找模板中第一个 top-level `if/elif _action == "X":` 行号（0-based）。

        action 分支位于 column 0（无缩进），所以用 startswith 精确匹配。

        Returns:
            行号（0-based）

        Raises:
            ValueError: 未找到任何 action 分支
        """
        for i, line in enumerate(template_lines):
            if line.startswith('if _action == ') or line.startswith('elif _action == '):
                return i
        raise ValueError(
            "ExecutorBase: no `if/elif _action ==` branch found in SAMPLE_TEMPLATE"
        )

    # ============================================================
    # Auto-discovery: scan template for async def _ helper names
    # ============================================================

    # Pre-compiled regex: matches top-level "async def _xxx(" lines.
    # Only async helpers are discovered; sync "def _xxx" utilities stay in
    # HEADER_BASE (always included) and are intentionally excluded from the
    # trimmable helper list.
    _HELPER_DEF_RE = re.compile(r'^async def (_\w+)\(')

    @classmethod
    def discover_helpers(cls, template_text: str) -> List[str]:
        """Auto-discover helper function names by scanning the template's
        async def _ definitions, eliminating the need for manual
        _ALL_HELPERS maintenance.

        Scans each line of template_text for the pattern ``async def _xxx(``
        and returns the captured function names in template order. Only
        ``async def`` definitions are matched; plain ``def _xxx`` utility
        functions are intentionally left out so they remain in HEADER_BASE
        (always present) rather than becoming trimmable helpers.

        Args:
            template_text: Full template string (e.g. _SAMPLE_CODE_TEMPLATE).

        Returns:
            List of helper function names (strings) in the order they
            appear in the template.
        """
        names: List[str] = []
        for line in template_text.split('\n'):
            m = cls._HELPER_DEF_RE.match(line)
            if m:
                names.append(m.group(1))
        return names

    # ============================================================
    # build: 统一 sample_code 构建入口
    # ============================================================

    @classmethod
    def build(cls, action: str, intent_json: str) -> str:
        """按 action 拼接最小 sample_code。

        拼接顺序：HEADER_BASE + 必要 helper 块 + ACTION_BLOCK + FALLBACK
        + intent_json 转义注入

        Args:
            action: action 名（如 "click" / "fill" / "verify"）
            intent_json: intent JSON 字符串

        Returns:
            sample_code 字符串

        Raises:
            KeyError: action 不在 ACTION_BLOCKS 中
        """
        if action not in cls.ACTION_BLOCKS:
            raise KeyError(
                f"ExecutorBase[{cls.CONTEXT}]: action '{action}' not in ACTION_BLOCKS "
                f"(available: {list(cls.ACTION_BLOCKS.keys())})"
            )

        helper_names = cls.ACTION_HELPERS.get(action, [])

        # P-SelectiveSharedHelpers: Compute transitive closure of needed helpers
        # instead of prepending ALL shared helpers (3547 lines). This reduces
        # script size from 8189 to ~500-1000 lines, preventing 60s timeout.
        #
        # Seeds: action helpers + helpers called by ACTION_BLOCK/FALLBACK.
        # HEADER_BASE is NOT scanned — it only calls sync helpers (always in
        # HEADER_BASE) and constants, not async helpers. Scanning HEADER_BASE
        # would pick up false positives from comments/docstrings referencing
        # helper names, causing the closure to include nearly all 50+ helpers.
        #
        # P2-HelperBundle (spec: mcp-script-size-reduction-layered-externalization):
        # When helper externalization is ENABLED (default, INLINE_HELPERS != "1"),
        # helper_blocks is EMPTY — helpers are injected into exec() globals by
        # helper_bundle.inject_helpers_to_exec_env() at execution time.
        # This reduces sample_code from 188KB to ~5KB (-97%).
        # Set INLINE_HELPERS=1 to fall back to legacy inline behavior.
        import os as _os_p2
        _inline_helpers = _os_p2.environ.get("INLINE_HELPERS", "") == "1"
        # NOTE: _FORCE_INLINE_FALLBACK is observability-only (spec:
        # fix-fingerprint-fallback-breaks-helper-injection) — HEADER_BASE was
        # already stripped at import time, so forcing inline here cannot make
        # scripts self-contained. INLINE_HELPERS is the only inline switch.

        if _inline_helpers:
            # Legacy path: inline helpers into sample_code
            _seed_set = set(helper_names)
            for _text in [cls.ACTION_BLOCKS[action], cls.FALLBACK_BLOCK]:
                for _line in _text.split('\n'):
                    if _line.strip().startswith('#'):
                        continue
                    for _rm in _HELPER_REF_RE.finditer(_line):
                        _ref = _rm.group(1)
                        if _ref in cls._HELPER_BLOCKS or _ref in _SHARED_HELPER_BLOCKS_DICT:
                            _seed_set.add(_ref)

            # Compute transitive closure
            _closure: set = set()
            _to_process = list(_seed_set)
            while _to_process:
                _n = _to_process.pop()
                if _n in _closure:
                    continue
                _closure.add(_n)
                _deps = cls._HELPER_DEPS.get(_n, set()) | _SHARED_HELPER_DEPS.get(_n, set())
                for _d in _deps:
                    if _d not in _closure:
                        _to_process.append(_d)

            # Build helper_blocks: shared first (for shadowing), then project-local.
            # P-Fix-DupInline: track appended names to prevent duplicate inlining
            # when a helper is defined in BOTH shared_ui_helpers.py.tpl AND a
            # project template (OVERRIDDEN case). discover_helpers() does not
            # deduplicate, so cls.HELPER_NAMES may contain the same name twice
            # (once for shared, once for project). Without this guard, the loop
            # appends the same helper block twice, inflating sample_code by the
            # helper's size (e.g., _click_with_spa_wait ~7KB duplicated).
            # Evidence: testing_coworker_table/click sample_code was 13.3KB
            # instead of expected ~6KB; both copies were the project version
            # (find_helper_block scans backwards, returning the OVERRIDDEN def).
            helper_blocks = []
            _appended_names: set = set()
            for _name in _SHARED_ASYNC_NAMES:
                if _name in _closure and _name not in cls._HELPER_BLOCKS and _name not in _appended_names:
                    helper_blocks.append(_SHARED_HELPER_BLOCKS_DICT[_name])
                    _appended_names.add(_name)
            for _name in cls.HELPER_NAMES:
                if _name in _closure and _name in cls._HELPER_BLOCKS and _name not in _appended_names:
                    helper_blocks.append(cls._HELPER_BLOCKS[_name])
                    _appended_names.add(_name)
        else:
            # P2 path: helpers externalized — sample_code has NO inline helpers
            # EXCEPT those in _SKIP_NAMES (helpers with incompatible return types
            # across modal/page/table templates — e.g., _click_with_spa_wait
            # returns None/JSON in modal but dict in page). These MUST be inlined
            # per-template so each template uses its own correct version.
            # See B16 in case-fail-diagnostic-sop.md.
            from .helper_bundle import _SKIP_NAMES as _P2_SKIP
            _skip_in_action = set(helper_names) & _P2_SKIP
            if _skip_in_action:
                # Compute closure for skip-list helpers + their dependencies.
                # P-Fix-SkipReverseClosure (2026-09-23): the closure gains a
                # REVERSE reference pass. Externalized helpers resolve free
                # names in the bundle namespace (ns), which holds the SHARED
                # minimal version of a skip-list helper — not the per-template
                # OVERRIDDEN one (that is exactly WHY the helper is
                # skip-listed). Evidence: externalized _navigate_menu resolved
                # _click_with_spa_wait to the shared bool-return version; the
                # page template's _nav_leaf_click_and_wait then evaluated
                # _r["ok"] on True → TypeError, swallowed by bare excepts →
                # every leaf-click strategy died silently → "Menu item 'X' not
                # found" on all nav-family precheck cases. Inlining any helper
                # that (transitively) references a skip-list name keeps the
                # call inside __exec__ where the per-template version binds
                # via closure (LOAD_DEREF) instead of ns (LOAD_GLOBAL).
                _closure_skip: set = set()
                _to_proc = list(_skip_in_action)
                while _to_proc:
                    _n = _to_proc.pop()
                    if _n in _closure_skip:
                        continue
                    _closure_skip.add(_n)
                    _deps = cls._HELPER_DEPS.get(_n, set()) | _SHARED_HELPER_DEPS.get(_n, set())
                    for _d in _deps:
                        if _d not in _closure_skip:
                            _to_proc.append(_d)
                # Reverse reference pass — bounded to this action's helper set
                # so unrelated helpers referencing a skip name are NOT pulled
                # in. Deps of reverse-added helpers stay externalized: they
                # are not skip-listed, so the ns versions are correct and the
                # inlined caller resolves them via exec-env globals.
                # P-Fix-SkipRevPrecise: scan AST Name loads, not raw text —
                # docstring/comment mentions (e.g. _find_clickable_link's
                # docstring references _click_with_spa_wait without calling
                # it) must NOT trigger inlining. Helper blocks still carry
                # {FAST_TIMEOUT}-style placeholders → substitute before
                # parsing; unparseable fragments fall back to the raw-text
                # scan (over-inclusion is the safe direction).
                _rev_blocks: dict = {}
                _rev_blocks.update(_SHARED_HELPER_BLOCKS_DICT)
                _rev_blocks.update(cls._HELPER_BLOCKS)
                _rev_refs = _SKIP_REFS_CACHE.get(id(cls))
                if _rev_refs is None:
                    def _block_refs(_src):
                        try:
                            _tree = ast.parse(re.sub(r"\{[A-Z_0-9]+\}", "0", _src))
                            return {
                                _n.id for _n in ast.walk(_tree)
                                if isinstance(_n, ast.Name) and isinstance(_n.ctx, ast.Load)
                            }
                        except SyntaxError:
                            return set(re.findall(r"\b(_[a-zA-Z_]\w*)\b", _src))
                    _rev_refs = {_hn: _block_refs(_hb) for _hn, _hb in _rev_blocks.items()}
                    _SKIP_REFS_CACHE[id(cls)] = _rev_refs
                _rev_candidates = set(helper_names) | _closure_skip
                _rev_seen: set = set()
                _to_rev = list(_skip_in_action)
                while _to_rev:
                    _n = _to_rev.pop()
                    if _n in _rev_seen:
                        continue
                    _rev_seen.add(_n)
                    for _hn in _rev_candidates:
                        if _hn not in _rev_seen and _n in _rev_refs.get(_hn, ()):
                            _to_rev.append(_hn)
                _closure_skip |= _rev_seen
                # Inline skip-list helpers + deps (shared first for shadowing).
                # P-Fix-DupInline: same dedup guard as inline path above —
                # cls.HELPER_NAMES may contain _click_with_spa_wait twice
                # (shared + project OVERRIDDEN), but find_helper_block scans
                # backwards so both lookups return the project version.
                # Without _appended_names, the project block is appended twice.
                helper_blocks = []
                _appended_names: set = set()
                for _name in _SHARED_ASYNC_NAMES:
                    if _name in _closure_skip and _name not in cls._HELPER_BLOCKS and _name not in _appended_names:
                        helper_blocks.append(_SHARED_HELPER_BLOCKS_DICT[_name])
                        _appended_names.add(_name)
                for _name in cls.HELPER_NAMES:
                    if _name in _closure_skip and _name in cls._HELPER_BLOCKS and _name not in _appended_names:
                        helper_blocks.append(cls._HELPER_BLOCKS[_name])
                        _appended_names.add(_name)
                logger.info(
                    "[P2-HelperBundle] %s/%s: inlining skip-closure helpers: %s",
                    cls.CONTEXT, action, sorted(_closure_skip),
                )
            else:
                helper_blocks = []
            # Still log that non-skip helpers are externalized
            logger.info(
                "[P2-HelperBundle] %s/%s: inline_helpers=False, "
                "helper_blocks=%d (skip-list inlined, rest externalized via helper_bundle)",
                cls.CONTEXT, action, len(helper_blocks),
            )

        # P-Fix-SnapshotInjection: fetch semantic_snapshot from config_loader
        # and pass to compose_action_sample_code_v2. Without this, the trimmed
        # script gets _semantic_snapshot = _json.loads('{}') (empty), causing
        # _css_prefix_from_snapshot to return ".ant-" default for ALL projects.
        # Root cause: ExecutorBase.register() builders call cls.build() which
        # previously hardcoded "{}" — bypassing the fallback builders that
        # correctly inject the snapshot.
        #
        # P-Fix-ContextProjectFallback (Task 2): when intent_json lacks the
        # "project" field (e.g., caller forgot to inject it, or intent was
        # constructed by a different code path), derive the project from
        # cls.CONTEXT (e.g., "testing_coworker_table" → "testing_coworker").
        # Without this fallback, _project="" → snapshot stays "{}" →
        # _css_prefix_from_snapshot({}) returns ".ant-" default for ALL
        # projects, breaking projects with custom prefixCls (testing_coworker's
        # .ai-testing-* DOM never matches .ant-* selectors → "No row found").
        _snapshot_json_str = "{}"
        try:
            import json as _snap_json_mod
            _intent_dict = _snap_json_mod.loads(intent_json)
            _project = _intent_dict.get("project", "")
            _project_source = "intent"
            if not _project:
                # Fallback: derive project from CONTEXT (e.g.,
                # "testing_coworker_table" → "testing_coworker"). Reuses the
                # _detect_project helper from action_codegen which already
                # handles all registered project name prefixes correctly.
                from .action_codegen import _detect_project
                _derived = _detect_project(cls.CONTEXT)
                if _derived and _derived != "unknown":
                    _project = _derived
                    _project_source = "context-fallback"
                    logger.info(
                        f"[InjectTrace] step=ExecutorBase.build, context={cls.CONTEXT}, "
                        f"action={action}, project missing in intent → derived from CONTEXT: "
                        f"{_project}"
                    )
            # P-Fix-ProjectBackflow: write derived project BACK into intent_json
            # so extract_project_from_script() at runtime (playwright_manager.py)
            # can detect it and inject the correct helper_bundle namespace.
            # Without this, sample_code lacks "project": "xxx" → helpers NOT
            # injected → "name '_navigate_menu' is not defined" (13+ batch
            # failures, 0% pass rate on 2026-08-19 batch v7).
            # Root cause: IntentHints in DB lack "project" field; build() only
            # used _project to fetch snapshot but didn't propagate it to the
            # embedded intent_json, so runtime extraction returned "".
            #
            # P-Fix-EmptyProjectValue (V9 fix): the original condition
            # `"project" not in _intent_dict` only checked KEY PRESENCE. When
            # the LLM/IntentHint source emits `"project": ""` (empty string),
            # the key IS present so backflow is skipped — but the value is
            # falsy, so extract_project_from_script still finds nothing →
            # helpers NOT injected → 134 V8 cases all failed (0% pass rate,
            # 2026-08-19 batch v8). Fix: check VALUE is non-empty (covers both
            # missing-key and empty-string cases).
            if _project and not _intent_dict.get("project"):
                _intent_dict["project"] = _project
                intent_json = _snap_json_mod.dumps(_intent_dict, ensure_ascii=False)
                logger.info(
                    f"[InjectTrace] step=ExecutorBase.build, context={cls.CONTEXT}, "
                    f"action={action}, project={_project} backflowed into intent_json "
                    f"→ runtime helper injection will succeed"
                )
            if _project:
                from .config_loader import get_semantic_snapshot as _get_snap
                _snap = _get_snap(_project)
                _snapshot_json_str = _snap_json_mod.dumps(_snap or {}, ensure_ascii=False)
                _snap_keys = list((_snap or {}).keys())
                logger.info(
                    f"[InjectTrace] step=ExecutorBase.build, context={cls.CONTEXT}, "
                    f"action={action}, project={_project} (source={_project_source}), "
                    f"snapshot_keys={_snap_keys}"
                )
            else:
                logger.warning(
                    f"[InjectTrace] step=ExecutorBase.build, context={cls.CONTEXT}, "
                    f"action={action}, project=EMPTY (no intent field, no CONTEXT match) "
                    f"→ snapshot will be {{}} → .ant- prefix fallback"
                )
        except Exception as _snap_err:
            logger.warning(f"ExecutorBase.build: snapshot injection failed: {_snap_err}")

        # P3-PhaseC2: AST-based ACTION_BLOCK branch slicing.
        # Slice the ACTION_BLOCK to keep only the _target_type branch that
        # matches the current intent's target.type. This reduces ACTION_BLOCK
        # size by 60-95% (e.g., table click: 28KB → 1-10KB depending on branch),
        # significantly reducing per-step sample_code size.
        #
        # Caching: sliced blocks are cached per (action, target_type) on the
        # class — AST parsing only happens once per combination. The cache is
        # safe because ACTION_BLOCKS is a class variable computed at import
        # time and never changes during the process lifetime.
        #
        # Defensive: if slicing fails (AST parse error, no _target_type
        # dispatch, etc.), the original ACTION_BLOCKS[action] is used.
        # See _slice_action_block_by_target_type for details.
        _target_type = _extract_target_type_from_intent(intent_json)
        # P3-PhaseC2-Verify: also slice verify ACTION_BLOCK by _verify_type.
        # The verify branch has a main _verify_type if-elif chain (~15KB)
        # that handles empty/row_count/cell_text/column_text/cell_not_highlighted.
        # Slicing keeps only the matching branch, saving ~11KB for cell_text.
        _verify_type = (_extract_verify_type_from_intent(intent_json)
                        if action == "verify" else None)
        _slice_cache_key = (action, _target_type or "", _verify_type or "")
        if _slice_cache_key not in cls._SLICED_ACTION_CACHE:
            _orig_block = cls.ACTION_BLOCKS[action]
            _sliced = _orig_block
            if _target_type:
                _sliced = _slice_action_block_by_target_type(_sliced, _target_type)
            if _verify_type:
                _sliced = _slice_action_block_by_verify_type(_sliced, _verify_type)
                _sliced = _remove_non_matching_verify_type_standalone_ifs(_sliced, _verify_type)
            cls._SLICED_ACTION_CACHE[_slice_cache_key] = _sliced
        _action_block = cls._SLICED_ACTION_CACHE[_slice_cache_key]

        code = BaseExecutor.compose_action_sample_code_v2(
            header_base=cls._HEADER_BASE,
            action_helpers=helper_blocks,
            action_block=_action_block,
            fallback_block=cls.FALLBACK_BLOCK,
            intent_json=intent_json,
            semantic_snapshot_json=_snapshot_json_str,
        )

        # TrimSafety P1: post-trim compile() 校验 — 裁剪后立即检测语法错误
        # trimmed code 是 async function body 片段（含顶层 await），需包装进
        # async def 后再 compile，否则会报 'await' outside function
        import textwrap as _tw_p1
        _wrapped_code = "async def __exec__():\n" + _tw_p1.indent(code, "    ")
        try:
            compile(_wrapped_code, f"<{cls.CONTEXT}:{action}>", "exec")
        except SyntaxError as e:
            logger.error(
                f"TrimSafety P1: SyntaxError in trimmed {cls.CONTEXT}:{action} "
                f"at line {e.lineno}: {e.msg}"
            )
            raise ValueError(
                f"TrimSafety P1: trimmed sample_code syntax error "
                f"[{cls.CONTEXT}:{action}] at line {e.lineno}: {e.msg}"
            ) from e

        # P-ScriptSizeManifest: record this build's script size for harness
        # Stage 7.6 (Template Size Budget Audit). MCP is the single source
        # of truth for script sizes — harness reads this manifest, does NOT
        # replicate AST slicing.
        try:
            _record_script_size(
                context=cls.CONTEXT,
                action=action,
                target_type=_extract_target_type_from_intent(intent_json),
                script_size_bytes=len(code.encode("utf-8")),
                inline_helpers=_inline_helpers,
                project=_extract_project_from_intent(intent_json),
            )
        except Exception as _e:
            logger.warning(f"[ScriptSizeManifest] failed to record: {_e}")

        return code

    # ============================================================
    # register: 一次性注册所有 action builder
    # ============================================================

    @classmethod
    def register(cls):
        """将所有 ACTION_BLOCKS 中的 action 注册到 action_codegen 路由表。

        每个 action 注册一个闭包 builder，调用 cls.build(action, intent)。
        后注册的会覆盖先注册的（与现有 register_action_builder 行为一致）。
        """
        for action in cls.ACTION_BLOCKS:
            # 闭包捕获 action 变量，避免延迟绑定问题
            def _builder(intent: str, _action: str = action) -> str:
                return cls.build(_action, intent)
            _builder.__name__ = f"_build_{cls.CONTEXT}_action_v2_{action}"
            register_action_builder(cls.CONTEXT, action, _builder)

    # ============================================================
    # 便捷查询方法（供单元测试和调试使用）
    # ============================================================

    @classmethod
    def get_helper_block(cls, helper_name: str) -> str:
        """查询单个 helper 的代码块。"""
        return cls._HELPER_BLOCKS[helper_name]

    @classmethod
    def list_actions(cls) -> List[str]:
        """列出所有支持的 action。"""
        return list(cls.ACTION_BLOCKS.keys())
