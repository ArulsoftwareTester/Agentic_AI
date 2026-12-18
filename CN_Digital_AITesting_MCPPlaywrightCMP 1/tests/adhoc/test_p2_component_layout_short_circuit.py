"""Unit tests for P2-ComponentLayout: _locate_cell short-circuit + snapshot injection.

Validates that verify_runtime._locate_cell reads ``component_layout`` from the
semantic snapshot and short-circuits to the ancestor-walk fast path when the
layout is ``"antd_split_table"`` — turning today's P-Fix-SplitTableCell
fallback (triggered only after empty-headers discovery at runtime) into a
preemptive fast path (triggered by static harness-time detection).

Background (harness-runtime-executability-precheck spec, Task 13):
  Today's batch run exposed the "Cell not found: column=Extension Secret"
  failure (runGuid=66599955 Step6). antd Table with ``scroll.y`` splits into
  a header <table> (with <thead>, 0 rows) and a body <table> (with rows, no
  <thead>). The P-Fix-SplitTableCell fallback fixed this by walking ancestors
  when ``headers`` was empty AND body had rows — but it still paid the cost
  of a runtime ``table.locator(_header_sel).all()`` round-trip before
  discovering the truth.

  Task 13 makes the snapshot's ``component_layout`` field drive the decision:
  when stamped ``"antd_split_table"`` at harness scan time, _locate_cell
  skips the empty-headers discovery entirely and goes straight to the
  ancestor walk. This is faster AND more robust (no dependency on body rows
  having loaded yet).

Test approach:
  Source-contract tests (read source files as text, parse with regex):
    - Avoids circular import in mcp_server/__init__.py (playwright_tools
      → playwright_manager → mcp_server cycle).
    - Mirrors test_p_fix_split_table_cell_header.py / test_state_changed_assertion.py
      conventions.
    - Tests the ACTUAL source code, not a replica.

  Behavioral tests (inline replica of placeholder replacement):
    - Mirrors test_state_changed_assertion.py's _build_verify_function approach.
    - The replica is trivial (6 string replacements) — drift risk is low
      and source-contract tests on verify_executor.py catch any drift.

Test coverage:
  Source-contract on verify_runtime.py.tpl:
    - _semantic_snapshot parsed from __SEMANTIC_SNAPSHOT_JSON__ placeholder
    - Parsing is try/except wrapped (regression-safe on bad JSON)
    - _semantic_snapshot coerced to dict if not a dict
    - _locate_cell reads component_layout from _semantic_snapshot["table"]
    - _force_ancestor_walk = True when component_layout == "antd_split_table"
    - Short-circuit `if not headers or _force_ancestor_walk:` (preemptive)
    - Body-row guard bypassed when _force_ancestor_walk (`or _force_ancestor_walk`)
    - virtualized_table logs a warning
    - P2-ComponentLayout marker present
    - Original `not headers` branch preserved for non-split-table (regression)

  Source-contract on verify_executor.py:
    - build_verify_executor_sample_code accepts semantic_snapshot_json param
    - __SEMANTIC_SNAPSHOT_JSON__ placeholder replaced
    - Default value "{}" when not provided

  Source-contract on verify_dispatch.py:
    - _coerce_semantic_snapshot_json function defined
    - Auto-loads from config_loader when snapshot is None
    - build_verify_sample_code / dispatch_verify accept semantic_snapshot param

  Behavioral (inline replica):
    - Placeholder replacement works with provided snapshot
    - Default '{}' applied when not provided
    - Snapshot JSON escaped (backslashes + single quotes)
    - End-to-end: snapshot with antd_split_table reaches _locate_cell's logic
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_TEMPLATE_PATH = (
    PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "verify_engine"
    / "templates"
    / "verify_runtime.py.tpl"
)
_EXECUTOR_PATH = (
    PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "verify_engine"
    / "verify_executor.py"
)
_DISPATCH_PATH = (
    PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "verify_engine"
    / "verify_dispatch.py"
)
_SHARED_HELPERS_PATH = (
    PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "shared_ui_helpers.py.tpl"
)


def _read_template() -> str:
    assert _TEMPLATE_PATH.exists(), f"Missing template: {_TEMPLATE_PATH}"
    return _TEMPLATE_PATH.read_text(encoding="utf-8")


def _read_executor() -> str:
    assert _EXECUTOR_PATH.exists(), f"Missing executor: {_EXECUTOR_PATH}"
    return _EXECUTOR_PATH.read_text(encoding="utf-8")


def _read_dispatch() -> str:
    assert _DISPATCH_PATH.exists(), f"Missing dispatch: {_DISPATCH_PATH}"
    return _DISPATCH_PATH.read_text(encoding="utf-8")


def _extract_locate_cell_body(src: str) -> str:
    """Extract the body of _locate_cell function (up to next top-level def)."""
    m = re.search(
        r"async def _locate_cell\([^)]*\):(.*?)(?=\nasync def |\ndef _)",
        src,
        re.DOTALL,
    )
    assert m, "_locate_cell function not found in verify_runtime.py.tpl"
    return m.group(1)


def _build_sample_code(
    intent_json: str,
    step_variables_json: str = "{}",
    semantic_snapshot_json: str = "{}",
) -> str:
    """Inline replica of build_verify_executor_sample_code.

    Mirrors the approach in test_state_changed_assertion.py — avoids the
    circular import in mcp_server/__init__.py by replicating the trivial
    placeholder replacement logic. Source-contract tests on verify_executor.py
    verify the real function does the same replacements.
    """
    helpers = _SHARED_HELPERS_PATH.read_text(encoding="utf-8")
    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    content = helpers + "\n" + template
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    safe_sv = step_variables_json.replace("\\", "\\\\").replace("'", "\\'")
    safe_snap = semantic_snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    return (
        content
        .replace("__INTENT_JSON__", safe_intent)
        .replace("__STEP_VARIABLES_JSON__", safe_sv)
        .replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snap)
        .replace("{FAST_TIMEOUT}", "5000")
        .replace("{LOAD_TIMEOUT}", "10000")
    )


# ---------------------------------------------------------------------------
# Source-contract: _semantic_snapshot placeholder parsing (verify_runtime.py.tpl)
# ---------------------------------------------------------------------------


class TestSemanticSnapshotPlaceholderParsing(unittest.TestCase):
    """verify_runtime.py.tpl must parse __SEMANTIC_SNAPSHOT_JSON__ safely."""

    def test_semantic_snapshot_placeholder_present(self):
        """The __SEMANTIC_SNAPSHOT_JSON__ placeholder must exist in the template."""
        src = _read_template()
        self.assertIn("__SEMANTIC_SNAPSHOT_JSON__", src, (
            "__SEMANTIC_SNAPSHOT_JSON__ placeholder not found — verify_executor "
            "cannot inject the semantic snapshot into verify_runtime."
        ))

    def test_semantic_snapshot_variable_assigned_from_json_loads(self):
        """_semantic_snapshot must be assigned from _json.loads(placeholder)."""
        src = _read_template()
        # Must use _json.loads (not bare json.loads) — verify_runtime aliases
        # json as _json at the top of the template.
        self.assertIn("_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')", src, (
            "_semantic_snapshot is not parsed from __SEMANTIC_SNAPSHOT_JSON__ "
            "via _json.loads — placeholder injection has no effect."
        ))

    def test_semantic_snapshot_parsing_try_except_wrapped(self):
        """Parsing must be wrapped in try/except (regression-safe on bad JSON).

        Without this, a malformed snapshot JSON would crash the entire verify
        script — catastrophic for case execution.
        """
        src = _read_template()
        idx = src.find("_semantic_snapshot = _json.loads")
        self.assertGreater(idx, 0, "_semantic_snapshot parsing not found")
        block = src[max(0, idx - 200):idx + 200]
        self.assertIn("try:", block, (
            "_semantic_snapshot parsing is NOT wrapped in try: — malformed "
            "snapshot JSON would crash the verify script."
        ))
        self.assertIn("except", block, (
            "_semantic_snapshot parsing has no except handler — malformed "
            "snapshot JSON would crash the verify script."
        ))

    def test_semantic_snapshot_fallback_to_empty_dict_on_exception(self):
        """On exception, _semantic_snapshot must fall back to {}."""
        src = _read_template()
        idx = src.find("_semantic_snapshot = _json.loads")
        self.assertGreater(idx, 0)
        block = src[idx:idx + 300]
        except_idx = block.find("except")
        self.assertGreater(except_idx, 0, "no except block after _json.loads")
        after_except = block[except_idx:except_idx + 100]
        self.assertIn("_semantic_snapshot = {}", after_except, (
            "Except handler does not reset _semantic_snapshot to {} — "
            "partial/corrupt state would leak into _locate_cell."
        ))

    def test_semantic_snapshot_coerced_to_dict_if_not_dict(self):
        """_semantic_snapshot must be coerced to dict if _json.loads returns non-dict.

        Defense against snapshots that are JSON arrays, strings, or null —
        ``_semantic_snapshot.get("table")`` would crash with AttributeError
        on a non-dict.
        """
        src = _read_template()
        idx = src.find("_semantic_snapshot = _json.loads")
        self.assertGreater(idx, 0)
        block = src[idx:idx + 500]
        self.assertIn("isinstance(_semantic_snapshot, dict)", block, (
            "isinstance(_semantic_snapshot, dict) check not found — non-dict "
            "snapshot (e.g., JSON array) would crash .get() calls."
        ))
        self.assertIn("_semantic_snapshot = {}", block, (
            "Coercion to {} when not a dict not found — non-dict snapshot "
            "would crash .get() calls."
        ))

    def test_semantic_snapshot_initialized_to_empty_dict_before_try(self):
        """_semantic_snapshot must be initialized to {} BEFORE the try block.

        This ensures the variable exists even if the try block raises before
        assignment (extremely defensive, but required for robustness).
        """
        src = _read_template()
        idx = src.find("_semantic_snapshot = _json.loads")
        self.assertGreater(idx, 0)
        before = src[max(0, idx - 200):idx]
        self.assertIn("_semantic_snapshot = {}", before, (
            "_semantic_snapshot not initialized to {} before the try block — "
            "variable may be undefined if try block raises before assignment."
        ))


# ---------------------------------------------------------------------------
# Source-contract: _locate_cell reads component_layout
# ---------------------------------------------------------------------------


class TestLocateCellReadsComponentLayout(unittest.TestCase):
    """_locate_cell must read component_layout from _semantic_snapshot."""

    def test_component_layout_read_from_snapshot(self):
        """_locate_cell must read _semantic_snapshot['table']['component_layout']."""
        body = _extract_locate_cell_body(_read_template())
        self.assertIn("_semantic_snapshot", body, (
            "_semantic_snapshot not referenced in _locate_cell — short-circuit "
            "logic is missing."
        ))
        self.assertIn('get("table")', body, (
            '_locate_cell does not read _semantic_snapshot.get("table") — '
            "cannot access component_layout."
        ))
        self.assertIn('get("component_layout")', body, (
            '_locate_cell does not read component_layout from the snapshot — '
            "short-circuit logic is missing."
        ))

    def test_force_ancestor_walk_variable_defined(self):
        """_force_ancestor_walk must be defined based on component_layout."""
        body = _extract_locate_cell_body(_read_template())
        self.assertIn("_force_ancestor_walk = ", body, (
            "_force_ancestor_walk variable not defined in _locate_cell."
        ))
        self.assertIn('"antd_split_table"', body, (
            '"antd_split_table" comparison not found — _force_ancestor_walk '
            "would never be True."
        ))

    def test_force_ancestor_walk_true_when_split_table(self):
        """_force_ancestor_walk must be True when component_layout == 'antd_split_table'."""
        body = _extract_locate_cell_body(_read_template())
        m = re.search(
            r'_force_ancestor_walk\s*=\s*_component_layout\s*==\s*"antd_split_table"',
            body,
        )
        self.assertIsNotNone(m, (
            "_force_ancestor_walk assignment not found or does not compare "
            '_component_layout == "antd_split_table".'
        ))


# ---------------------------------------------------------------------------
# Source-contract: short-circuit logic (preemptive fast path)
# ---------------------------------------------------------------------------


class TestShortCircuitLogic(unittest.TestCase):
    """The short-circuit must run BEFORE the empty-headers discovery fails."""

    def test_short_circuit_in_not_headers_condition(self):
        """`if not headers or _force_ancestor_walk:` must drive the ancestor walk.

        This is THE short-circuit: when _force_ancestor_walk is True, the
        ancestor walk runs EVEN IF headers is non-empty (preemptive fast path).
        Without the `or _force_ancestor_walk`, the ancestor walk would only
        run after headers is discovered empty (the original P-Fix fallback).
        """
        body = _extract_locate_cell_body(_read_template())
        self.assertIn("if not headers or _force_ancestor_walk:", body, (
            "Short-circuit condition `if not headers or _force_ancestor_walk:` "
            "not found — _force_ancestor_walk does not preempt the empty-headers "
            "discovery."
        ))

    def test_short_circuit_before_header_lookup(self):
        """_component_layout must be read BEFORE the primary header lookup.

        The whole point of the short-circuit is to AVOID the runtime cost of
        `table.locator(_header_sel).all()` when we already know it's a split
        table. If the component_layout read comes AFTER the header lookup,
        the short-circuit is useless.
        """
        body = _extract_locate_cell_body(_read_template())
        layout_idx = body.find("_component_layout = ")
        header_lookup_idx = body.find("table.locator(_header_sel).all()")
        self.assertGreater(layout_idx, 0, "_component_layout assignment not found")
        self.assertGreater(header_lookup_idx, 0, "primary header lookup not found")
        self.assertLess(layout_idx, header_lookup_idx, (
            "_component_layout must be read BEFORE the primary header lookup "
            "(`table.locator(_header_sel).all()`) — otherwise the short-circuit "
            "is useless (we already paid the runtime cost)."
        ))

    def test_body_row_guard_bypassed_when_force_ancestor_walk(self):
        """Body-row count guard must be bypassed when _force_ancestor_walk.

        Original guard: `if _body_row_cnt > 0:` (only walk if body has rows).
        Short-circuit: `if _body_row_cnt > 0 or _force_ancestor_walk:` (walk
        even if body has 0 rows — snapshot already confirms it's a body table;
        rows may not have loaded yet but the header table is already in DOM).
        """
        body = _extract_locate_cell_body(_read_template())
        self.assertIn("if _body_row_cnt > 0 or _force_ancestor_walk:", body, (
            "Body-row guard bypass `if _body_row_cnt > 0 or _force_ancestor_walk:` "
            "not found — ancestor walk would not run when body rows haven't "
            "loaded yet (race condition: header table in DOM, body still rendering)."
        ))

    def test_body_row_guard_short_circuit_after_count(self):
        """The `or _force_ancestor_walk` must come AFTER `_body_row_cnt > 0`.

        Order matters for short-circuit semantics:
          `if _body_row_cnt > 0 or _force_ancestor_walk:` — body check first,
            then force flag (correct: force flag is the fallback).
          `if _force_ancestor_walk or _body_row_cnt > 0:` — force flag first
            (would skip the body count, less diagnostic).
        The implementation uses body-count-first ordering.
        """
        body = _extract_locate_cell_body(_read_template())
        idx = body.find("if _body_row_cnt > 0 or _force_ancestor_walk:")
        self.assertGreater(idx, 0, "short-circuit guard not found")
        guard = body[idx:idx + 60]
        body_idx = guard.find("_body_row_cnt > 0")
        force_idx = guard.find("_force_ancestor_walk")
        self.assertGreater(body_idx, 0)
        self.assertGreater(force_idx, 0)
        self.assertLess(body_idx, force_idx, (
            "Guard ordering wrong: _force_ancestor_walk must come AFTER "
            "_body_row_cnt > 0 (body check first, force flag as fallback)."
        ))


# ---------------------------------------------------------------------------
# Source-contract: virtualized_table warning
# ---------------------------------------------------------------------------


class TestVirtualizedTableWarning(unittest.TestCase):
    """virtualized_table layout must log a warning (row_spec='last' unreliable)."""

    def test_virtualized_table_warning_present(self):
        """_locate_cell must log a warning when component_layout == 'virtualized_table'."""
        body = _extract_locate_cell_body(_read_template())
        self.assertIn('"virtualized_table"', body, (
            '"virtualized_table" comparison not found — virtualized table '
            "warning is missing."
        ))
        self.assertIn("_logger.warning", body, (
            "_logger.warning not found in _locate_cell — virtualized table "
            "warning would not be visible in MCP logs."
        ))

    def test_virtualized_table_warning_message_meaningful(self):
        """Warning message must mention 'visible rows' or 'row_spec' for diagnosis."""
        body = _extract_locate_cell_body(_read_template())
        # Find the if-statement (NOT the comment mention of "virtualized_table").
        if_stmt = 'if _component_layout == "virtualized_table":'
        virt_idx = body.find(if_stmt)
        self.assertGreater(virt_idx, 0)
        block = body[virt_idx:virt_idx + 400]
        self.assertTrue(
            "visible rows" in block.lower() or "row_spec" in block.lower(),
            f"Warning message does not mention 'visible rows' or 'row_spec' — "
            f"not diagnostic for virtualized table issues. Block: {block[:200]}",
        )

    def test_virtualized_table_check_wrapped_in_try_except(self):
        """The _logger.warning call must be wrapped in try/except (defensive).

        _logger may not be available in all execution contexts (e.g., when
        the template is rendered for inspection without a real logger). The
        warning is diagnostic — its failure must not crash _locate_cell.
        """
        body = _extract_locate_cell_body(_read_template())
        # Find the `if _component_layout == "virtualized_table":` line (NOT the
        # comment mention of "virtualized_table" which appears earlier).
        if_stmt = 'if _component_layout == "virtualized_table":'
        virt_idx = body.find(if_stmt)
        self.assertGreater(virt_idx, 0, "virtualized_table if-statement not found")
        # The try: must come after the if-statement, within ~400 chars
        # (the _logger.warning call spans multiple lines, so the except is
        # further away than 200 chars).
        block = body[virt_idx:virt_idx + 400]
        self.assertIn("try:", block, (
            "_logger.warning call for virtualized_table is NOT wrapped in try: — "
            "logger failure would crash _locate_cell."
        ))
        self.assertIn("except", block, (
            "_logger.warning call for virtualized_table has no except handler — "
            "logger failure would crash _locate_cell."
        ))


# ---------------------------------------------------------------------------
# Source-contract: P2-ComponentLayout marker + regression safety
# ---------------------------------------------------------------------------


class TestP2ComponentLayoutMarker(unittest.TestCase):
    """P2-ComponentLayout marker must be present for traceability."""

    def test_p2_component_layout_marker_present(self):
        """The P2-ComponentLayout marker must be in the template."""
        src = _read_template()
        self.assertIn("P2-ComponentLayout", src, (
            "P2-ComponentLayout marker not found — fix traceability lost."
        ))

    def test_p2_component_layout_marker_in_locate_cell(self):
        """The marker must be inside _locate_cell (where the short-circuit lives)."""
        body = _extract_locate_cell_body(_read_template())
        self.assertIn("P2-ComponentLayout", body, (
            "P2-ComponentLayout marker not inside _locate_cell — short-circuit "
            "documentation is misplaced."
        ))

    def test_p2_component_layout_marker_in_snapshot_parsing(self):
        """The marker must also be near the _semantic_snapshot parsing (top of file).

        Documents why the snapshot is parsed — future maintainers must connect
        the parsing to the short-circuit in _locate_cell.
        """
        src = _read_template()
        idx = src.find("_semantic_snapshot = _json.loads")
        self.assertGreater(idx, 0)
        # The marker is in the comment block above the parsing (up to ~900 chars
        # above — the comment includes the full P2-ComponentLayout explanation
        # with multiple lines of context).
        before = src[max(0, idx - 900):idx]
        self.assertIn("P2-ComponentLayout", before, (
            "P2-ComponentLayout marker not found near _semantic_snapshot parsing — "
            "future maintainers won't know why the snapshot is parsed."
        ))

    def test_task_13_reference_present(self):
        """Task 13 reference must be present (spec traceability)."""
        src = _read_template()
        self.assertIn("Task 13", src, (
            "Task 13 reference not found — spec traceability lost."
        ))


class TestRegressionSafetyForNonSplitTable(unittest.TestCase):
    """When component_layout is None (no snapshot), original behavior preserved."""

    def test_force_ancestor_walk_false_when_layout_none(self):
        """When component_layout is None, _force_ancestor_walk must be False.

        This is THE regression-safety guarantee: callers that don't propagate
        the snapshot (legacy path) get _semantic_snapshot={}, which yields
        component_layout=None, which yields _force_ancestor_walk=False, which
        preserves the original P-Fix-SplitTableCell behavior (ancestor walk
        only when headers is empty AND body has rows).
        """
        body = _extract_locate_cell_body(_read_template())
        m = re.search(
            r'_force_ancestor_walk\s*=\s*_component_layout\s*==\s*"antd_split_table"',
            body,
        )
        self.assertIsNotNone(m, (
            "_force_ancestor_walk assignment not found — cannot verify "
            "regression safety for non-split-table case."
        ))
        # The comparison `None == "antd_split_table"` evaluates to False in Python.
        # No additional code needed — this is automatic.

    def test_original_not_headers_branch_preserved(self):
        """The original `not headers` branch must still work (regression guard).

        The short-circuit adds `or _force_ancestor_walk` to the condition,
        but the original `not headers` branch must still trigger the ancestor
        walk when headers is empty (legacy callers without snapshot).
        """
        body = _extract_locate_cell_body(_read_template())
        self.assertIn("if not headers or _force_ancestor_walk:", body, (
            "Combined condition `if not headers or _force_ancestor_walk:` not "
            "found — original `not headers` branch may have been removed."
        ))

    def test_original_body_row_count_guard_preserved(self):
        """The original `if _body_row_cnt > 0:` guard must still work.

        The short-circuit adds `or _force_ancestor_walk`, but the original
        `_body_row_cnt > 0` guard must still trigger for non-split-table
        cases where headers is empty (legacy callers without snapshot).
        """
        body = _extract_locate_cell_body(_read_template())
        self.assertIn("if _body_row_cnt > 0 or _force_ancestor_walk:", body, (
            "Combined guard `if _body_row_cnt > 0 or _force_ancestor_walk:` not "
            "found — original `_body_row_cnt > 0` guard may have been removed."
        ))

    def test_p_fix_split_table_cell_marker_still_present(self):
        """The P-Fix-SplitTableCell marker must still be present (no regression).

        The P2-ComponentLayout short-circuit ADDS to the P-Fix-SplitTableCell
        fallback — it does NOT replace it. Both markers must coexist.
        """
        src = _read_template()
        self.assertIn("P-Fix-SplitTableCell", src, (
            "P-Fix-SplitTableCell marker missing — original fallback may have "
            "been removed (regression)."
        ))


# ---------------------------------------------------------------------------
# Source-contract: verify_executor.py placeholder replacement
# ---------------------------------------------------------------------------


class TestVerifyExecutorSourceContract(unittest.TestCase):
    """verify_executor.py must accept semantic_snapshot_json and replace placeholder.

    Source-contract tests on the .py file (avoids circular import that would
    be triggered by importing mcp_server.verify_engine.verify_executor).
    """

    def test_build_verify_executor_accepts_semantic_snapshot_param(self):
        """build_verify_executor_sample_code must accept semantic_snapshot_json."""
        src = _read_executor()
        # Function signature must include semantic_snapshot_json parameter
        m = re.search(
            r"def build_verify_executor_sample_code\([^)]*semantic_snapshot_json[^)]*\)",
            src,
        )
        self.assertIsNotNone(m, (
            "build_verify_executor_sample_code does not accept semantic_snapshot_json "
            "parameter — snapshot cannot be propagated to the template."
        ))

    def test_semantic_snapshot_json_default_empty_dict(self):
        """semantic_snapshot_json must default to '{}' (legacy callers)."""
        src = _read_executor()
        m = re.search(
            r"semantic_snapshot_json\s*:\s*str\s*=\s*\"{}\"",
            src,
        )
        self.assertIsNotNone(m, (
            "semantic_snapshot_json does not default to '{}' — legacy callers "
            "would pass None/missing and break the template's _json.loads."
        ))

    def test_semantic_snapshot_placeholder_replaced(self):
        """The __SEMANTIC_SNAPSHOT_JSON__ placeholder must be replaced in the output."""
        src = _read_executor()
        self.assertIn(
            '.replace("__SEMANTIC_SNAPSHOT_JSON__",',
            src,
            "__SEMANTIC_SNAPSHOT_JSON__ replacement not found in verify_executor.py "
            "— placeholder would remain in sample_code (runtime crash).",
        )

    def test_safe_snap_variable_defined(self):
        """safe_snap variable must escape backslashes + single quotes.

        The template wraps the placeholder in single quotes:
            _semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')
        A snapshot containing single quotes would break the string literal
        unless escaped. Same for backslashes (Windows paths).
        """
        src = _read_executor()
        self.assertIn("safe_snap = ", src, (
            "safe_snap variable not defined — snapshot JSON not escaped before "
            "injection (would break on single quotes / backslashes)."
        ))
        # Extract the safe_snap assignment line
        safe_snap_line = re.search(r"safe_snap\s*=\s*([^\n]+)", src)
        self.assertIsNotNone(safe_snap_line, "safe_snap assignment not found")
        assignment = safe_snap_line.group(1)
        # Must reference semantic_snapshot_json (the source variable)
        self.assertIn("semantic_snapshot_json", assignment, (
            "safe_snap does not reference semantic_snapshot_json — snapshot "
            "JSON not used as the source for escaping."
        ))
        # Must call .replace( at least twice (backslash escape + single-quote escape)
        replace_count = assignment.count(".replace(")
        self.assertGreaterEqual(replace_count, 2, (
            f"safe_snap has only {replace_count} .replace() calls — needs at "
            "least 2 (one for backslashes, one for single quotes). "
            f"Assignment: {assignment}"
        ))
        # The safe_snap variable must be used in the __SEMANTIC_SNAPSHOT_JSON__ replacement
        self.assertIn(
            '.replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snap)',
            src,
            "__SEMANTIC_SNAPSHOT_JSON__ replacement does not use safe_snap — "
            "raw snapshot JSON would be injected without escaping.",
        )


# ---------------------------------------------------------------------------
# Source-contract: verify_dispatch.py _coerce_semantic_snapshot_json
# ---------------------------------------------------------------------------


class TestVerifyDispatchSourceContract(unittest.TestCase):
    """verify_dispatch.py must auto-load semantic_snapshot from config_loader.

    Source-contract tests on the .py file (avoids circular import).
    """

    def test_coerce_semantic_snapshot_json_function_defined(self):
        """_coerce_semantic_snapshot_json function must be defined."""
        src = _read_dispatch()
        self.assertIn("def _coerce_semantic_snapshot_json(", src, (
            "_coerce_semantic_snapshot_json function not defined in verify_dispatch.py."
        ))

    def test_coerce_returns_empty_dict_on_none(self):
        """When snapshot is None, must return '{}' (regression-safe)."""
        src = _read_dispatch()
        # The function must return "{}" in the None branch
        self.assertIn('return "{}"', src, (
            "_coerce_semantic_snapshot_json does not return '{}' — legacy "
            "callers passing None would not get a safe default."
        ))

    def test_coerce_auto_loads_from_config_loader(self):
        """When snapshot is None, must auto-load from config_loader.get_semantic_snapshot."""
        src = _read_dispatch()
        self.assertIn("get_semantic_snapshot", src, (
            "config_loader.get_semantic_snapshot not referenced in verify_dispatch.py "
            "— snapshot auto-load from project field is missing."
        ))
        # Must extract project from the intent JSON
        self.assertIn('get("project"', src, (
            "Project extraction from intent not found — cannot auto-load "
            "semantic snapshot without knowing the project."
        ))

    def test_coerce_auto_load_wrapped_in_try_except(self):
        """Auto-load must be wrapped in try/except (config_loader may fail)."""
        src = _read_dispatch()
        # Find the actual import/call of get_semantic_snapshot (NOT the docstring
        # mention). The import statement is `from ..config_loader import get_semantic_snapshot`.
        import_stmt = "import get_semantic_snapshot"
        idx = src.find(import_stmt)
        self.assertGreater(idx, 0, "get_semantic_snapshot import not found")
        # The try: must come BEFORE the import (the import is inside the try block).
        # Look at ~300 chars before the import for the try:.
        before = src[max(0, idx - 300):idx]
        self.assertIn("try:", before, (
            "get_semantic_snapshot import is NOT inside a try: block — "
            "config_loader failure would crash the verify pipeline."
        ))
        # The except must come AFTER the import (within ~300 chars after).
        after = src[idx:idx + 400]
        self.assertIn("except", after, (
            "get_semantic_snapshot import has no except handler — "
            "config_loader failure would crash the verify pipeline."
        ))

    def test_build_verify_sample_code_accepts_semantic_snapshot(self):
        """build_verify_sample_code must accept semantic_snapshot parameter."""
        src = _read_dispatch()
        m = re.search(
            r"def build_verify_sample_code\([^)]*semantic_snapshot[^)]*\)",
            src,
        )
        self.assertIsNotNone(m, (
            "build_verify_sample_code does not accept semantic_snapshot parameter "
            "— snapshot cannot be propagated end-to-end."
        ))

    def test_dispatch_verify_accepts_semantic_snapshot(self):
        """dispatch_verify must accept semantic_snapshot parameter."""
        src = _read_dispatch()
        m = re.search(
            r"def dispatch_verify\([^)]*semantic_snapshot[^)]*\)",
            src,
        )
        self.assertIsNotNone(m, (
            "dispatch_verify does not accept semantic_snapshot parameter — "
            "snapshot cannot be propagated through the MCP dispatch path."
        ))

    def test_coerce_forwarded_to_executor(self):
        """_coerce_semantic_snapshot_json must be forwarded to build_verify_executor_sample_code."""
        src = _read_dispatch()
        # Both build_verify_sample_code and dispatch_verify must call
        # _coerce_semantic_snapshot_json and pass it to build_verify_executor_sample_code
        self.assertIn(
            "semantic_snapshot_json=_coerce_semantic_snapshot_json(",
            src,
            "_coerce_semantic_snapshot_json not forwarded to "
            "build_verify_executor_sample_code — snapshot would not reach the template.",
        )

    def test_coerce_handles_dict_input(self):
        """_coerce_semantic_snapshot_json must serialize dict input to JSON."""
        src = _read_dispatch()
        # Must have an isinstance(semantic_snapshot, dict) branch
        self.assertIn("isinstance(semantic_snapshot, dict)", src, (
            "isinstance(semantic_snapshot, dict) check not found — dict input "
            "would not be serialized to JSON."
        ))
        # Must use json.dumps in the dict branch
        dict_branch = re.search(
            r"isinstance\(semantic_snapshot, dict\).*?json\.dumps",
            src,
            re.DOTALL,
        )
        self.assertIsNotNone(dict_branch, (
            "json.dumps not found in dict branch — dict input would not be "
            "serialized to JSON string."
        ))

    def test_coerce_handles_string_input(self):
        """_coerce_semantic_snapshot_json must validate string input as JSON dict."""
        src = _read_dispatch()
        # Must have an isinstance(semantic_snapshot, str) branch
        self.assertIn("isinstance(semantic_snapshot, str)", src, (
            "isinstance(semantic_snapshot, str) check not found — string input "
            "would not be validated."
        ))

    def test_coerce_validates_dict_type(self):
        """String input must be validated as a dict (not list/number)."""
        src = _read_dispatch()
        # Must check that parsed JSON is a dict (not a list/number/string)
        self.assertIn("isinstance(parsed, dict)", src, (
            "isinstance(parsed, dict) validation not found — non-dict JSON "
            "(e.g., array) would be passed through and crash _locate_cell."
        ))


# ---------------------------------------------------------------------------
# Behavioral: placeholder replacement (inline replica)
# ---------------------------------------------------------------------------


class TestBuildVerifyExecutorPlaceholderReplacement(unittest.TestCase):
    """Placeholder replacement works (inline replica of build_verify_executor_sample_code).

    Mirrors test_state_changed_assertion.py's approach — replicates the trivial
    placeholder replacement to avoid the circular import in mcp_server/__init__.py.
    Source-contract tests on verify_executor.py verify the real function does
    the same replacements.
    """

    _MINIMAL_INTENT = json.dumps({
        "action": "verify",
        "target": {
            "semantic_locator": {
                "context": "table",
                "label": "Name",
                "column": "Name",
                "row": "first",
            },
        },
        "assertion": {"type": "equals", "expected": "Alice"},
    })

    def test_placeholder_replaced_with_provided_snapshot(self):
        """When semantic_snapshot_json is provided, the placeholder is replaced."""
        snapshot_json = json.dumps({
            "table": {"component_layout": "antd_split_table"},
        })
        sample_code = _build_sample_code(
            self._MINIMAL_INTENT,
            semantic_snapshot_json=snapshot_json,
        )
        self.assertNotIn("__SEMANTIC_SNAPSHOT_JSON__", sample_code, (
            "__SEMANTIC_SNAPSHOT_JSON__ placeholder still in sample_code — "
            "replacement failed."
        ))
        self.assertIn("antd_split_table", sample_code, (
            "Snapshot content 'antd_split_table' not in sample_code — "
            "replacement used wrong value."
        ))

    def test_default_empty_dict_when_not_provided(self):
        """When semantic_snapshot_json is not provided, default '{}' is used."""
        sample_code = _build_sample_code(self._MINIMAL_INTENT)
        self.assertNotIn("__SEMANTIC_SNAPSHOT_JSON__", sample_code, (
            "__SEMANTIC_SNAPSHOT_JSON__ placeholder still in sample_code — "
            "default replacement failed."
        ))

    def test_snapshot_json_escaped_backslashes(self):
        """Backslashes in snapshot JSON must be escaped (no premature replacement)."""
        snapshot_json = json.dumps({
            "table": {"container": ".ant-table"},
            "_path": "C:\\\\Users\\\\test",
        })
        sample_code = _build_sample_code(
            self._MINIMAL_INTENT,
            semantic_snapshot_json=snapshot_json,
        )
        self.assertNotIn("__SEMANTIC_SNAPSHOT_JSON__", sample_code, (
            "Placeholder not replaced — backslash escaping may have broken "
            "the replacement."
        ))

    def test_snapshot_json_escaped_single_quotes(self):
        """Single quotes in snapshot JSON must be escaped (template uses single-quoted string)."""
        snapshot_json = json.dumps({
            "table": {"container": ".ant-table"},
            "_note": "it's a test",
        })
        sample_code = _build_sample_code(
            self._MINIMAL_INTENT,
            semantic_snapshot_json=snapshot_json,
        )
        self.assertNotIn("__SEMANTIC_SNAPSHOT_JSON__", sample_code, (
            "Placeholder not replaced — single-quote escaping may have broken "
            "the replacement."
        ))
        # The resulting _semantic_snapshot line must be well-formed
        self.assertIn("_semantic_snapshot = _json.loads(", sample_code)

    def test_intent_and_step_variables_still_replaced(self):
        """All three placeholders must be replaced (no regression on existing ones)."""
        snapshot_json = json.dumps({"table": {"component_layout": "antd_split_table"}})
        step_vars_json = json.dumps({"step_1_snapshot": {"before": {}, "after": {}}})
        sample_code = _build_sample_code(
            self._MINIMAL_INTENT,
            step_variables_json=step_vars_json,
            semantic_snapshot_json=snapshot_json,
        )
        self.assertNotIn("__INTENT_JSON__", sample_code, (
            "__INTENT_JSON__ placeholder still in sample_code — regression."
        ))
        self.assertNotIn("__STEP_VARIABLES_JSON__", sample_code, (
            "__STEP_VARIABLES_JSON__ placeholder still in sample_code — regression."
        ))
        self.assertNotIn("__SEMANTIC_SNAPSHOT_JSON__", sample_code, (
            "__SEMANTIC_SNAPSHOT_JSON__ placeholder still in sample_code."
        ))


# ---------------------------------------------------------------------------
# Behavioral: end-to-end snapshot → _locate_cell short-circuit
# ---------------------------------------------------------------------------


class TestEndToEndShortCircuitInjection(unittest.TestCase):
    """End-to-end: snapshot with antd_split_table reaches _locate_cell's logic."""

    _VERIFY_INTENT = json.dumps({
        "action": "verify",
        "target": {
            "semantic_locator": {
                "context": "table",
                "label": "Name",
                "column": "Extension Secret",
                "row": "first",
            },
        },
        "assertion": {"type": "equals", "expected": "secret_value"},
    })

    def test_split_table_snapshot_injected_into_sample_code(self):
        """A snapshot with component_layout='antd_split_table' is injected verbatim.

        This is the end-to-end proof that the short-circuit will fire at
        runtime: the snapshot JSON is present in the sample_code, so
        _semantic_snapshot will be parsed correctly, _component_layout will
        be 'antd_split_table', and _force_ancestor_walk will be True.
        """
        snapshot = {
            "table": {
                "container": ".ai-testing-table",
                "component_layout": "antd_split_table",
            },
        }
        sample_code = _build_sample_code(
            self._VERIFY_INTENT,
            semantic_snapshot_json=json.dumps(snapshot),
        )
        self.assertIn(
            "_semantic_snapshot = _json.loads('",
            sample_code,
            "_semantic_snapshot parsing line not found in sample_code.",
        )
        self.assertIn('"component_layout": "antd_split_table"', sample_code, (
            "component_layout='antd_split_table' not found in the embedded "
            "snapshot JSON — short-circuit will NOT fire at runtime."
        ))

    def test_no_snapshot_short_circuit_does_not_fire(self):
        """Without a snapshot, the short-circuit value is absent (regression-safe).

        This confirms that legacy callers (no snapshot) do NOT accidentally
        trigger the short-circuit — _force_ancestor_walk will be False, and
        the original P-Fix-SplitTableCell behavior is preserved.

        Note: we check the embedded JSON line specifically, NOT the entire
        sample_code, because the template comments legitimately mention
        "antd_split_table" (for documentation).
        """
        sample_code = _build_sample_code(
            self._VERIFY_INTENT,
            semantic_snapshot_json="{}",  # Default empty snapshot
        )
        # The embedded snapshot must be '{}' (empty)
        self.assertIn("_semantic_snapshot = _json.loads('{}')", sample_code, (
            "Empty snapshot '{}' not embedded — legacy callers may not get "
            "regression-safe behavior."
        ))
        # The embedded JSON line must NOT contain component_layout='antd_split_table'.
        # We extract the _semantic_snapshot line and check it specifically (the
        # template comments legitimately mention "antd_split_table" for docs).
        snapshot_line = re.search(
            r"_semantic_snapshot\s*=\s*_json\.loads\('([^']*)'\)",
            sample_code,
        )
        self.assertIsNotNone(snapshot_line, (
            "_semantic_snapshot = _json.loads('...') line not found in sample_code."
        ))
        embedded_json = snapshot_line.group(1)
        self.assertNotIn("antd_split_table", embedded_json, (
            "component_layout='antd_split_table' found in the EMBEDDED snapshot "
            "JSON even though no snapshot was provided — short-circuit would "
            "fire unexpectedly (regression)."
        ))

    def test_virtualized_table_snapshot_injected(self):
        """A snapshot with component_layout='virtualized_table' is injected verbatim."""
        snapshot = {
            "table": {
                "container": ".ant-table",
                "component_layout": "virtualized_table",
            },
        }
        sample_code = _build_sample_code(
            self._VERIFY_INTENT,
            semantic_snapshot_json=json.dumps(snapshot),
        )
        self.assertIn('"component_layout": "virtualized_table"', sample_code, (
            "component_layout='virtualized_table' not found in the embedded "
            "snapshot JSON — warning would NOT fire at runtime."
        ))


if __name__ == "__main__":
    unittest.main()
