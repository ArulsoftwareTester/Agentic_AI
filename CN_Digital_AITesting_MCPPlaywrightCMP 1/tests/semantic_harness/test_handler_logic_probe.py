"""Unit tests for handler_logic_probe.py — Phase 1C.

Covers:
  - Guard clause extraction (requires_suite / requires_case / requires_project)
  - Condition branch extraction (if / else_if / else, top-level only)
  - State dependency extraction (useState / setState / useEffect / useMemo)
  - Handler function detection (useCallback / function decl / arrow fn)
  - HandlerLogic.to_dict() serialization
  - probe_handler_logic() end-to-end on a temp directory
  - Filtering: only handle* / on* named handlers are kept
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from semantic_harness._10_source_probe.handler_logic_probe import (
    ConditionBranch,
    GuardClause,
    HandlerLogic,
    StateDep,
    _extract_branches,
    _extract_guards,
    _extract_state_deps,
    _find_handler_functions,
    _find_matching_brace,
    probe_handler_logic,
)


# ── Fixtures: synthetic FE source snippets ─────────────────────────────────

# Handler with all three guard types + branches + state deps
COMPLEX_HANDLER_TSX = '''import React, { useState, useEffect, useMemo } from 'react';

const Page = () => {
  const [currentSuiteId, setCurrentSuiteId] = useState<string>('');
  const [currentCaseId, setCurrentCaseId] = useState<number>(0);
  const [selectedProject, setSelectedProject] = useState<any>(null);
  const [showModal, setShowModal] = useState(false);
  const [rows, setRows] = useState([]);

  useEffect(() => {
    if (currentSuiteId) {
      fetchCases(currentSuiteId);
    }
  }, [currentSuiteId]);

  // Handler with all three guard types
  const handleExport = useCallback(async () => {
    if (!currentSuiteId) {
      message.warning('Please select a suite');
      return;
    }
    if (!currentCaseId) {
      message.warning('Please select a case');
      return;
    }
    if (!selectedProject) {
      message.warning('Please select a project');
      return;
    }
    if (rows.length === 0) {
      downloadEmptyTemplate();
    } else {
      exportRows(rows);
    }
  }, [currentSuiteId, currentCaseId, selectedProject, rows]);

  // Simple handler — single guard
  const handleSave = () => {
    if (!currentSuiteId) return;
    setShowModal(true);
    saveData();
  };

  // Handler with no guards but with branches
  const handleToggle = () => {
    if (showModal) {
      setShowModal(false);
    } else {
      setShowModal(true);
    }
  };

  // Non-handler function (should be filtered out by name)
  const computeTotal = (items) => {
    return items.reduce((acc, i) => acc + i.value, 0);
  };

  // Handler with state deps but no guards
  const handleRefresh = async () => {
    setRows([]);
    const data = await fetchRows();
    setRows(data);
  };

  // Classic function declaration
  function handleClick() {
    if (!currentCaseId) return;
    submitForm();
  }

  return <div>Page</div>;
};

export default Page;
'''


# ── Tests: _find_matching_brace ─────────────────────────────────────────────

class TestFindMatchingBrace:
    """Verify brace matching with string-aware tracking."""

    def test_simple_braces(self):
        content = "{abc}"
        assert _find_matching_brace(content, 0) == 5

    def test_nested_braces(self):
        content = "{a{b}c}"
        assert _find_matching_brace(content, 0) == 7

    def test_braces_inside_string_ignored(self):
        # Content: {a"{"b}  (length 7)
        # _find_matching_brace returns position AFTER matching `}`, so 7 (not 6)
        content = '{a"{"b}'
        assert _find_matching_brace(content, 0) == len(content)

    def test_braces_inside_template_string_ignored(self):
        content = '{a`{`b}'
        assert _find_matching_brace(content, 0) == len(content)

    def test_braces_inside_single_quote_ignored(self):
        content = "{a'{'b}"
        assert _find_matching_brace(content, 0) == len(content)

    def test_escaped_quote_inside_string(self):
        content = '{a"\\\""b}'
        # String: "  -> escaped quote -> " -> b -> "
        # The matching brace should be the last }
        assert _find_matching_brace(content, 0) == len(content)

    def test_unbalanced_returns_minus_one(self):
        content = "{abc"
        assert _find_matching_brace(content, 0) == -1

    def test_not_open_brace_returns_minus_one(self):
        assert _find_matching_brace("abc", 0) == -1


# ── Tests: _find_handler_functions ──────────────────────────────────────────

class TestFindHandlerFunctions:
    """Verify detection of various handler function declaration patterns."""

    def test_useCallback_arrow(self):
        content = "const handleX = useCallback(() => { body });"
        handlers = _find_handler_functions(content)
        assert len(handlers) == 1
        name, decl_start, body_open, body_end = handlers[0]
        assert name == "handleX"
        assert content[body_open] == "{"
        assert content[body_end - 1] == "}"

    def test_async_useCallback(self):
        content = "const handleX = useCallback(async () => { body });"
        handlers = _find_handler_functions(content)
        assert len(handlers) == 1
        assert handlers[0][0] == "handleX"

    def test_plain_arrow_function(self):
        content = "const handleX = () => { body };"
        handlers = _find_handler_functions(content)
        assert len(handlers) == 1
        assert handlers[0][0] == "handleX"

    def test_async_arrow_function(self):
        content = "const handleX = async () => { body };"
        handlers = _find_handler_functions(content)
        assert len(handlers) == 1
        assert handlers[0][0] == "handleX"

    def test_function_declaration(self):
        content = "function handleClick() { body }"
        handlers = _find_handler_functions(content)
        assert len(handlers) == 1
        assert handlers[0][0] == "handleClick"

    def test_function_expression(self):
        content = "const handleX = function() { body };"
        handlers = _find_handler_functions(content)
        assert len(handlers) == 1
        assert handlers[0][0] == "handleX"

    def test_multiple_handlers(self):
        content = '''
        const handleA = () => { a };
        const handleB = () => { b };
        function handleC() { c }
        '''
        handlers = _find_handler_functions(content)
        names = [h[0] for h in handlers]
        assert "handleA" in names
        assert "handleB" in names
        assert "handleC" in names

    def test_skips_non_function_braces(self):
        content = "const obj = { key: 'value' };"
        handlers = _find_handler_functions(content)
        # Should not pick up object literals
        assert len(handlers) == 0


# ── Tests: _extract_guards ──────────────────────────────────────────────────

class TestExtractGuards:
    """Verify extraction of guard clauses (suite/case/project)."""

    def test_requires_suite(self):
        body = "if (!currentSuiteId) return;\n doSomething();"
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 1
        assert guards[0].precondition == "requires_suite"
        assert guards[0].action == "return"
        assert preconditions == {"requires_suite": True}

    def test_requires_suite_getter(self):
        body = "if (!getEffectiveSuiteId()) return;\n doSomething();"
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 1
        assert guards[0].precondition == "requires_suite"
        assert preconditions == {"requires_suite": True}

    def test_requires_case(self):
        body = "if (!currentCaseId) return;\n doSomething();"
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 1
        assert guards[0].precondition == "requires_case"
        assert preconditions == {"requires_case": True}

    def test_requires_case_getter(self):
        body = "if (!getEffectiveCaseId()) return;\n doSomething();"
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 1
        assert guards[0].precondition == "requires_case"

    def test_requires_project(self):
        body = "if (!selectedProject) return;\n doSomething();"
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 1
        assert guards[0].precondition == "requires_project"
        assert preconditions == {"requires_project": True}

    def test_requires_project_getter(self):
        body = "if (!getSelectedProject()) return;\n doSomething();"
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 1
        assert guards[0].precondition == "requires_project"

    def test_multiple_guards(self):
        body = '''
        if (!currentSuiteId) return;
        if (!currentCaseId) return;
        if (!selectedProject) return;
        doSomething();
        '''
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 3
        assert preconditions == {
            "requires_suite": True,
            "requires_case": True,
            "requires_project": True,
        }

    def test_no_guards(self):
        body = "doSomething();\n doOther();"
        guards, preconditions = _extract_guards(
            body, 0, body, "handleX", "test.tsx",
        )
        assert len(guards) == 0
        assert preconditions == {}

    def test_guard_at_end_of_long_body_skipped(self):
        """Guards after the first 1/3 of body (and beyond 500 chars) may be missed."""
        # Build a body where guard is past 500 chars but in first 1/3
        prefix = "x" * 600
        body = f"{prefix}\nif (!currentSuiteId) return;\n doSomething();"
        # Body length is ~640, 1/3 = ~213, max(500, 213) = 500
        # Guard is at position 601, which is > 500 → should be skipped
        guards, _ = _extract_guards(body, 0, body, "handleX", "test.tsx")
        assert len(guards) == 0

    def test_guard_within_first_500_chars(self):
        """Guards within first 500 chars of body are detected."""
        body = "if (!currentSuiteId) return;\n" + "x" * 600 + "\ndoSomething();"
        guards, _ = _extract_guards(body, 0, body, "handleX", "test.tsx")
        assert len(guards) == 1

    def test_guard_line_number(self):
        body = "line1\nline2\nif (!currentSuiteId) return;\n doSomething();"
        guards, _ = _extract_guards(body, 0, body, "handleX", "test.tsx")
        assert len(guards) == 1
        assert guards[0].source_line == 3  # 1-based


# ── Tests: _extract_branches ────────────────────────────────────────────────

class TestExtractBranches:
    """Verify top-level if/else branch extraction."""

    def test_simple_if_branch(self):
        body = "if (cond) { doA(); doB(); }"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        assert len(branches) == 1
        assert branches[0].branch_type == "if"
        assert "cond" in branches[0].condition
        assert "doA" in branches[0].actions
        assert "doB" in branches[0].actions

    def test_if_else_branches(self):
        body = "if (cond) { doA(); } else { doB(); }"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        assert len(branches) == 2
        types = [b.branch_type for b in branches]
        assert "if" in types
        assert "else" in types

    def test_if_elseif_else(self):
        body = "if (a) { doA(); } else if (b) { doB(); } else { doC(); }"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        assert len(branches) == 3
        types = [b.branch_type for b in branches]
        assert "if" in types
        assert "else_if" in types
        assert "else" in types

    def test_nested_branches_skipped(self):
        """Only top-level branches are extracted; nested ones skipped."""
        body = "if (a) { if (b) { doB(); } doA(); }"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        # Only the outer if (a) branch should be detected at top level
        # The inner if (b) is at depth 2 inside the outer if's body
        # However, our depth tracking treats the first `{` after if as depth=1
        # Then the nested `{` becomes depth=2, so inner if is NOT at depth=1
        assert len(branches) == 1
        assert branches[0].branch_type == "if"

    def test_branch_actions_deduped_and_limited(self):
        """Actions are deduped and limited to 5 entries."""
        body = "if (a) { doA(); doA(); doB(); doC(); doD(); doE(); doF(); }"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        assert len(branches) == 1
        actions = branches[0].actions
        # Deduped: doA appears once
        assert actions.count("doA") == 1
        # Limited to 5
        assert len(actions) <= 5

    def test_branch_actions_skip_keywords(self):
        """JS keywords (if/for/while/return/etc.) are skipped from actions."""
        body = "if (a) { if (b) return; for (let i=0; i<n; i++) {} while(x) {} }"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        assert len(branches) == 1
        actions = branches[0].actions
        assert "if" not in actions
        assert "for" not in actions
        assert "while" not in actions
        assert "return" not in actions

    def test_no_branches(self):
        body = "doA(); doB();"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        assert len(branches) == 0

    def test_branch_line_number(self):
        body = "line1\nif (a) {\n doA();\n}"
        branches = _extract_branches(body, 0, body, "handleX", "test.tsx")
        assert len(branches) == 1
        # The branch's source_line points to the `{` position (line 2)
        assert branches[0].source_line == 2


# ── Tests: _extract_state_deps ──────────────────────────────────────────────

class TestExtractStateDeps:
    """Verify useState/setState/useEffect/useMemo extraction."""

    def test_useState_declaration(self):
        body = "const [showModal, setShowModal] = useState(false);"
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        # Should record: showModal (read) + setShowModal (write)
        types = [d.state_type for d in deps]
        assert "useState" in types
        assert "setState" in types
        read_dep = next(d for d in deps if d.state_type == "useState")
        assert read_dep.state_var == "showModal"
        assert read_dep.effect == "read"
        write_dep = next(d for d in deps if d.state_type == "setState")
        assert write_dep.state_var == "setShowModal"
        assert write_dep.effect == "write"

    def test_setState_call_only(self):
        body = "setShowModal(true);"
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        assert len(deps) == 1
        assert deps[0].state_var == "setShowModal"
        assert deps[0].state_type == "setState"
        assert deps[0].effect == "write"

    def test_useEffect_reference(self):
        body = "useEffect(() => { fetch(); }, []);"
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        assert len(deps) == 1
        assert deps[0].state_type == "useEffect"
        assert deps[0].effect == "subscribe"

    def test_useMemo_reference(self):
        body = "const val = useMemo(() => compute(), [dep]);"
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        assert len(deps) == 1
        assert deps[0].state_type == "useMemo"
        assert deps[0].effect == "read"

    def test_multiple_state_deps(self):
        body = '''
        const [a, setA] = useState(0);
        const [b, setB] = useState('');
        setA(1);
        useEffect(() => {}, []);
        '''
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        # Should have: a (read), setA (write), b (read), setB (write),
        # setA_call (skipped — already seen via useState decl), useEffect
        state_vars = [d.state_var for d in deps]
        assert "a" in state_vars
        assert "setA" in state_vars
        assert "b" in state_vars
        assert "setB" in state_vars
        types = [d.state_type for d in deps]
        assert "useEffect" in types

    def test_setState_call_skipped_if_declared_via_useState(self):
        """If setXxx is already recorded via useState decl, skip the call."""
        body = "const [x, setX] = useState(0); setX(1);"
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        # x (read), setX (write) from useState — the setX(1) call should NOT add a new entry
        setX_entries = [d for d in deps if d.state_var == "setX"]
        assert len(setX_entries) == 1

    def test_dedup_useState_declarations(self):
        body = "const [x, setX] = useState(0); const [x, setX] = useState(0);"
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        # Should dedup by (state_type, state_var)
        x_reads = [d for d in deps if d.state_type == "useState" and d.state_var == "x"]
        assert len(x_reads) == 1

    def test_no_state_deps(self):
        body = "doSomething(); computeValue();"
        deps = _extract_state_deps(body, 0, body, "handleX", "test.tsx")
        assert len(deps) == 0


# ── Tests: HandlerLogic.to_dict ─────────────────────────────────────────────

class TestHandlerLogicSerialization:
    """Verify HandlerLogic.to_dict() produces JSON-serializable output."""

    def test_to_dict_structure(self):
        logic = HandlerLogic(
            handler_name="handleX",
            source_file="/abs/path.tsx",
            source_line_range="10-20",
            guards=[
                GuardClause(
                    handler_name="handleX",
                    condition="!currentSuiteId",
                    precondition="requires_suite",
                    action="return",
                    source_file="/abs/path.tsx",
                    source_line=11,
                ),
            ],
            branches=[
                ConditionBranch(
                    handler_name="handleX",
                    condition="if (a)",
                    branch_type="if",
                    actions=["doA"],
                    source_file="/abs/path.tsx",
                    source_line=15,
                ),
            ],
            state_deps=[
                StateDep(
                    handler_name="handleX",
                    state_var="showModal",
                    state_type="useState",
                    effect="read",
                    source_file="/abs/path.tsx",
                    source_line=12,
                ),
            ],
            preconditions={"requires_suite": True},
        )
        d = logic.to_dict()
        assert d["handler_name"] == "handleX"
        assert d["source_file"] == "/abs/path.tsx"
        assert d["source_line_range"] == "10-20"
        assert len(d["guards"]) == 1
        assert d["guards"][0]["precondition"] == "requires_suite"
        assert len(d["branches"]) == 1
        assert d["branches"][0]["branch_type"] == "if"
        assert len(d["state_deps"]) == 1
        assert d["state_deps"][0]["state_type"] == "useState"
        assert d["preconditions"] == {"requires_suite": True}

    def test_to_dict_json_serializable(self):
        logic = HandlerLogic(
            handler_name="handleX",
            source_file="/abs/path.tsx",
            source_line_range="1-2",
        )
        d = logic.to_dict()
        # Should not raise
        json.dumps(d)

    def test_empty_handler_logic_to_dict(self):
        logic = HandlerLogic(
            handler_name="handleX",
            source_file="/abs/path.tsx",
            source_line_range="1-2",
        )
        d = logic.to_dict()
        assert d["guards"] == []
        assert d["branches"] == []
        assert d["state_deps"] == []
        assert d["preconditions"] == {}


# ── Tests: probe_handler_logic (end-to-end) ─────────────────────────────────

class TestProbeHandlerLogic:
    """End-to-end tests on a temporary FE source directory."""

    def test_probes_tsx_file(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        # Expected handlers (filtered by name: handle* / on* prefix):
        #   handleExport, handleSave, handleToggle, handleRefresh, handleClick
        # Filtered out: computeTotal (no handle/on prefix, no guards)
        names = [h.handler_name for h in results]
        assert "handleExport" in names
        assert "handleSave" in names
        assert "handleToggle" in names
        assert "handleRefresh" in names
        assert "handleClick" in names
        assert "computeTotal" not in names

    def test_handleExport_has_all_three_guards(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        export_handler = next(h for h in results if h.handler_name == "handleExport")
        # Should have all three guard types
        assert export_handler.preconditions == {
            "requires_suite": True,
            "requires_case": True,
            "requires_project": True,
        }
        assert len(export_handler.guards) == 3

    def test_handleSave_has_suite_guard(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        save_handler = next(h for h in results if h.handler_name == "handleSave")
        assert save_handler.preconditions == {"requires_suite": True}
        assert len(save_handler.guards) == 1

    def test_handleToggle_has_branches_no_guards(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        toggle_handler = next(h for h in results if h.handler_name == "handleToggle")
        # No guards
        assert len(toggle_handler.guards) == 0
        assert toggle_handler.preconditions == {}
        # Has if + else branches
        branch_types = [b.branch_type for b in toggle_handler.branches]
        assert "if" in branch_types
        assert "else" in branch_types

    def test_handleRefresh_has_state_deps(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        refresh_handler = next(h for h in results if h.handler_name == "handleRefresh")
        # Should have setRows setState calls
        state_vars = [d.state_var for d in refresh_handler.state_deps]
        assert "setRows" in state_vars

    def test_handleClick_function_declaration(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        click_handler = next(h for h in results if h.handler_name == "handleClick")
        assert click_handler.preconditions == {"requires_case": True}

    def test_handler_line_range_populated(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        for h in results:
            assert h.source_line_range
            assert "-" in h.source_line_range
            start, end = h.source_line_range.split("-")
            assert int(start) > 0
            assert int(end) >= int(start)

    def test_handler_source_file_is_absolute(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        assert len(results) > 0
        for h in results:
            assert Path(h.source_file).is_absolute()
            assert h.source_file.endswith("Page.tsx")

    def test_skips_test_files(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        fe_src.mkdir()
        (fe_src / "Page.test.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")
        (fe_src / "Page.spec.ts").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        assert len(results) == 0

    def test_skips_node_modules(self, tmp_path: Path):
        fe_src = tmp_path / "src"
        node_modules = fe_src / "node_modules" / "lib"
        node_modules.mkdir(parents=True)
        (node_modules / "Page.tsx").write_text(COMPLEX_HANDLER_TSX, encoding="utf-8")

        results = probe_handler_logic(fe_src)
        assert len(results) == 0

    def test_nonexistent_path_returns_empty(self, tmp_path: Path):
        results = probe_handler_logic(tmp_path / "nonexistent")
        assert results == []

    def test_empty_directory_returns_empty(self, tmp_path: Path):
        results = probe_handler_logic(tmp_path)
        assert results == []


# ── Tests: attach_handler_logic_to_labels (no-op stub) ──────────────────────

class TestAttachHandlerLogicToLabels:
    """The attach function is a no-op stub — verify it doesn't crash."""

    def test_no_op_does_not_crash(self):
        from semantic_harness._10_source_probe.handler_logic_probe import (
            attach_handler_logic_to_labels,
        )
        attach_handler_logic_to_labels([], [])
