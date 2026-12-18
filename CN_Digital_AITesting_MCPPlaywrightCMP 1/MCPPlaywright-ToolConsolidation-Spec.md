# MCP Tool Architecture Consolidation Spec

> Version: 1.0 | Date: 2026-06-17 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

The MCP tool layer currently exposes **41 business tools** across two files, plus 12 Playwright core tools and 5 business ping tools — totaling ~58 tools. The LLM router prompt (`03-McpToolRouter-Agent-System.txt`) contains 146 lines of routing rules to disambiguate overlapping tools.

**Tool inventory by file:**

| File | Tool Count | Category |
|------|-----------|----------|
| `src/mcp_server/nl_tools_registry.py` | 19 | NL generic tools |
| `src/mcp_server/flow_tools.py` | 20 | Flow platform specific |
| `src/mcp_server/playwright_tools.py` | 12 | Playwright core (execute_script, login, session, etc.) |
| `src/mcp_server/*_business_tools.py` | 5 | Business ping/weather (out of scope) |
| **Total business tools (NL + Flow)** | **39** | **Target of this spec** |

**Critical overlap clusters (root cause of LLM routing confusion):**

| Cluster | Overlapping Tools | Count | Problem |
|---------|-------------------|-------|---------|
| Dropdown/Select | `select_option_from_dropdown_or_radio`, `check_option`, `check_box_radio_async`, `check_box_radio_select_all`, `table_navigation_select` | 5 | LLM cannot distinguish "select" vs "check" vs "dropdown" |
| Table operations | `table_first_row_column_click`, `table_first_row_column_input_fill`, `table_first_row_action_click`, `table_navigation_click_by_label`, `verify_first_row_column_value_correct`, `click_document_list_menu_action` | 6 | 4 tools do "click first row column X" with slight variations |
| Icon click | `click_icon_async`, `click_flow_icon_async` | 2 | Identical logic, duplicated per platform |
| Scroll | `drag_scroll_bar_to_bottom_async`, `drag_scroll_bar_to_top_async`, `drag_scroll_bar_to_right_async`, `drag_scroll_bar_to_left_async` | 4 | Should be 1 tool with direction param |
| Input fill | `fill_input_with_length`, `keyboard_input_async` | 2 | Overlapping input semantics |
| Close page | `close_current_page` (NL), `close_current_page` (Playwright) | 2 | Exact duplicate |
| Verify | 8 verify_* tools | 8 | Should be 1-2 generic verify tools |

### 1.2 Why Change

1. **LLM routing accuracy degradation**: 39 tools + 146-line routing prompt → LLM picks wrong tool ~15% of the time, causing strict mode retries and 50s+ degradation
2. **Maintenance burden**: Every Flow DOM change requires updating 6+ table tools instead of 1
3. **RunFromStart reliability**: Auto-lock depends on correct tool selection; overlapping tools produce inconsistent locked scripts
4. **Code duplication**: `click_icon_async` and `click_flow_icon_async` share 90% logic; 4 scroll tools share 95% logic
5. **Performance**: `table_first_row_column_click` takes 50s due to 4 priority fallback loops — a symptom of over-engineering per-tool

### 1.3 Target State

**Consolidate 39 business tools → 18 tools** organized by operation type (not UI element type):

```
Navigation (3):    navigate_menu, switch_workspace, close_page
Click (3):         click_element, click_icon, click_table_cell
Input (3):         fill_input, fill_input_with_length, keyboard_input
Select (2):        select_option, check_option
Scroll (1):        scroll_page(direction)
Verify (2):        verify_element, verify_table_value
File (1):          upload_file
Notification (2):  notice_click, notice_delete
Video (1):         video_timeline_action
```

**Naming convention**: `{verb}_{noun}` — no `_async` suffix (all are async), no platform prefix (platform is runtime context).

---

## 2. Call Site Inventory

### 2.1 Backend Consumers (C#)

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | `Orchestrator/OrchestratorToolRouter.cs` | - | Tool name → tool call mapping | Update tool name dictionary |
| 2 | `Orchestrator/Prompts/03-McpToolRouter-Agent-System.txt` | 1-146 | LLM routing prompt | Rewrite with 18 tools |
| 3 | `Orchestrator/OrchestratorStepExecutor.cs` | - | Strict mode retry logic | No change (tool-agnostic) |
| 4 | `Orchestrator/McpProtocolClient.cs` | - | MCP protocol call | No change (tool-agnostic) |
| 5 | `Orchestrator/OrchestratorEngine.cs` | - | Orchestration loop | No change |

### 2.2 MCP Python Tools (Migration Source)

| # | File | Current Tools | Target |
|---|------|--------------|--------|
| 1 | `nl_tools_registry.py` | 19 tools | 12 tools (merge + rename) |
| 2 | `flow_tools.py` | 20 tools | 6 tools (merge + rename) |
| 3 | `playwright_tools.py` | 12 tools | 12 tools (no change — core infra) |

### 2.3 Locked Script Compatibility

| # | Scenario | Impact | Action |
|---|----------|--------|--------|
| 1 | Existing locked scripts reference old tool names | RunStandard breaks | Add tool name alias map in `OrchestratorToolRouter.cs` |
| 2 | Existing locked scripts use old parameters | Parameter mismatch | New tools accept superset of old params (backward compatible) |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `audit_dom_result.json` | Keep (DOM audit baseline) |
| 2 | `audit_flow_dom.py` | Keep (DOM audit script) |
| 3 | `decode_test.py`, `test_indent*.py`, `verify_indent.py` | Delete (temp debug) |
| 4 | `dump_*.py`, `check_sessions.py`, `monitor.py` | Delete (temp debug) |
| 5 | `run_audit_v*.py`, `parse_audit.py` | Delete (temp debug) |
| 6 | `output.txt`, `audit_output.txt`, `audit_report.txt` | Delete (temp output) |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase. RunStandard (locked scripts) MUST continue working via alias map.

### Phase P1: Cleanup & Audit Baseline (P2-Medium)

**Goal**: Remove temp debug files, keep audit infrastructure, establish DOM audit as post-run step.

**Changes**:
| File | Change |
|------|--------|
| `decode_test.py`, `test_indent.py`, `test_indent2.py`, `verify_indent.py` | Delete |
| `dump_body_end.py`, `dump_detail.py`, `dump_dom.py`, `dump_dom_mcp.py`, `dump_dropdown.py` | Delete |
| `check_sessions.py`, `monitor.py`, `parse_audit.py`, `run_audit_v2.py`, `run_audit_v3.py` | Delete |
| `output.txt`, `audit_output.txt`, `audit_report.txt` | Delete |
| `audit_flow_dom.py` | Keep, add `--post-run` flag for auto-audit after test execution |
| `audit_dom_result.json` | Keep as baseline |

**Verification**:
- [ ] `git status` shows only 6 modified source files + 2 audit files + login/ directory
- [ ] `python main.py` starts without import errors
- [ ] `audit_flow_dom.py --post-run` produces valid JSON

**Rollback**: `git checkout -- .` (no source changes in this phase)

**RunFromStart Impact**: ✅ None

---

### Phase P2: Tool Name Alias Map (P1-High)

**Goal**: Add backward-compatible alias map in C# router so old locked scripts keep working when tool names change.

**Changes**:
| File | Change |
|------|--------|
| `Orchestrator/OrchestratorToolRouter.cs` | Add `ToolAliasMap` dictionary: old_name → new_name. Resolve alias before MCP call. |
| `Orchestrator/OrchestratorToolRouter.cs` | Add `ResolveToolName(rawName)` method with alias lookup + logging |

**Alias Map (initial — will be populated in P3-P5)**:
```csharp
private static readonly Dictionary<string, string> ToolAliasMap = new()
{
    // Will be populated as tools are renamed in P3-P5
    // Format: { "old_tool_name", "new_tool_name" }
};
```

**Verification**:
- [ ] Existing locked scripts execute without error (alias map is empty = no-op)
- [ ] `ResolveToolName` logs `[ALIAS] old → new` when alias is used
- [ ] RunStandard test passes with existing locked scripts

**Rollback**: Remove `ToolAliasMap` and `ResolveToolName` (additive code, no behavior change)

**RunFromStart Impact**: ✅ None (alias map is empty initially)

---

### Phase P3: Consolidate Scroll + Close + Icon (P2-Medium)

**Goal**: Merge 4 scroll tools → 1, merge 2 close_page → 1, merge 2 icon tools → 1.

**Changes**:
| File | Change |
|------|--------|
| `flow_tools.py` | Delete `drag_scroll_bar_to_bottom_async`, `drag_scroll_bar_to_top_async`, `drag_scroll_bar_to_right_async`, `drag_scroll_bar_to_left_async` |
| `flow_tools.py` | Add `scroll_page(direction: str)` — direction in {top, bottom, left, right} |
| `flow_tools.py` | Delete `click_flow_icon_async` |
| `nl_tools_registry.py` | Rename `click_icon_async` → `click_icon` (drop `_async` suffix) |
| `nl_tools_registry.py` | Merge `click_flow_icon_async` logic into `click_icon` (platform detection via runtime context) |
| `nl_tools_registry.py` | Delete `close_current_page` (use Playwright core `close_current_page` instead) |
| `OrchestratorToolRouter.cs` | Add aliases: `drag_scroll_bar_to_bottom_async` → `scroll_page`, etc. |

**New tool signatures**:
```python
# flow_tools.py
async def scroll_page(direction: str) -> Dict[str, Any]:
    """Scroll the page in a direction.
    direction: 'top' | 'bottom' | 'left' | 'right'
    """

# nl_tools_registry.py
async def click_icon(icon_name: str, title: str = '', index: str = '1') -> Dict[str, Any]:
    """Click an icon by name (e.g., eye, download, play-square).
    title: associated label for context (optional).
    index: 1-based index if multiple icons match (default '1').
    """
```

**Verification**:
- [ ] `scroll_page("bottom")` scrolls to bottom (same as old `drag_scroll_bar_to_bottom_async`)
- [ ] `click_icon("eye")` clicks eye icon (same as old `click_flow_icon_async`)
- [ ] Old locked scripts with `drag_scroll_bar_to_*` still work via alias
- [ ] LLM router prompt updated for `scroll_page` and `click_icon`

**Rollback**: Revert flow_tools.py and nl_tools_registry.py; remove aliases from C# router

**RunFromStart Impact**: ⚠️ Low — LLM needs prompt update; test 3 RunFromStart cases to verify routing

---

### Phase P4: Consolidate Verify Tools (P1-High)

**Goal**: Merge 8 verify_* tools → 2 generic verify tools.

**Changes**:
| File | Change |
|------|--------|
| `nl_tools_registry.py` | Delete `verify_time_correct`, `verify_check_box_checked`, `verify_drop_down_box_correct`, `verify_selected_options_correct`, `verify_text_correct`, `verify_field_exist`, `verify_button_or_element_state` |
| `nl_tools_registry.py` | Add `verify_element(title: str, verify_type: str, expected: str = "")` — verify_type in {text, checked, dropdown_options, selected_options, field_exist, state, time} |
| `nl_tools_registry.py` | Keep `verify_first_row_column_value_correct` → rename to `verify_table_value` (move to table cluster in P5) |
| `OrchestratorToolRouter.cs` | Add aliases for all 7 deleted verify tools → `verify_element` |

**New tool signature**:
```python
async def verify_element(title: str, verify_type: str, expected: str = "") -> Dict[str, Any]:
    """Verify an element's state or value.
    title: element label/identifier.
    verify_type: 'text' | 'checked' | 'dropdown_options' | 'selected_options' | 'field_exist' | 'state' | 'time'.
    expected: expected value (for text/state/dropdown_options/selected_options/time).
              For 'state': 'disabled' | 'enabled' | 'visible' | 'hidden'.
              For 'field_exist': '1' (exists) | '0' (not exists).
    """
```

**Verification**:
- [ ] `verify_element("Submit", "state", "disabled")` works same as old `verify_button_or_element_state`
- [ ] `verify_element("Status", "dropdown_options", "A,B,C")` works same as old `verify_drop_down_box_correct`
- [ ] Old locked scripts with `verify_*` still work via alias
- [ ] LLM router prompt updated — verify section reduced from 8 entries to 1

**Rollback**: Revert nl_tools_registry.py; remove aliases

**RunFromStart Impact**: ⚠️ Medium — 8 verify tools merged; test 5 RunFromStart cases with verify steps

---

### Phase P5: Consolidate Table Tools (P0-Critical)

**Goal**: Merge 6 table tools → 2 table tools. This is the highest-impact consolidation.

**Changes**:
| File | Change |
|------|--------|
| `flow_tools.py` | Delete `table_first_row_column_click`, `table_first_row_column_input_fill`, `click_document_list_menu_action` |
| `nl_tools_registry.py` | Delete `table_first_row_action_click`, `table_navigation_click_by_label`, `table_navigation_select`, `verify_first_row_column_value_correct` |
| `nl_tools_registry.py` | Add `click_table_cell(column_name: str, row_index: str = "1", action: str = "", value: str = "")` |
| `nl_tools_registry.py` | Add `verify_table_value(column_name: str, row_index: str = "1", expected: str = "")` |
| `OrchestratorToolRouter.cs` | Add aliases for all 6 deleted table tools |

**New tool signatures**:
```python
async def click_table_cell(column_name: str, row_index: str = "1", action: str = "", value: str = "") -> Dict[str, Any]:
    """Click a cell or action in a table row.
    column_name: column header name (e.g., 'Action', 'Target Language').
    row_index: 1-based row index (default '1' = first row).
    action: '' = click cell value; 'ellipsis' = open three-dot menu; 'menu_item' = click menu item after opening.
    value: specific text/icon to click within the cell (optional).
           If action='ellipsis' and value is set, value is the menu item to click.
    """

async def verify_table_value(column_name: str, row_index: str = "1", expected: str = "") -> Dict[str, Any]:
    """Verify a table cell value.
    column_name: column header name.
    row_index: 1-based row index (default '1').
    expected: expected cell value.
    """
```

**Performance optimization** (built into `click_table_cell`):
- Single pro-list-table detection (1500ms timeout, not 3000ms)
- Label match + header index mapping in one pass (not 4 priority loops)
- `count()` instead of `is_visible(timeout=500)` to avoid unnecessary waits
- Unified click timeout: 1500ms (not 5000ms)

**Verification**:
- [ ] `click_table_cell("Action", "1", "ellipsis", "Delete")` works same as old `click_document_list_menu_action("Delete")`
- [ ] `click_table_cell("Target Language", "1")` works same as old `table_first_row_column_click("Target Language")`
- [ ] `click_table_cell("Status", "1", "", "Ready")` clicks "Ready" text in Status column
- [ ] `verify_table_value("Status", "1", "Ready")` works same as old `verify_first_row_column_value_correct`
- [ ] Execution time < 10s (down from 50s)
- [ ] Old locked scripts with `table_first_row_*` still work via alias
- [ ] LLM router prompt updated — table section reduced from 6 entries to 2

**Rollback**: Revert both files; remove aliases. This is the highest-risk phase.

**RunFromStart Impact**: 🔴 High — 6 table tools merged into 2; test 10 RunFromStart cases with table operations. Auto-lock must produce correct locked scripts.

---

### Phase P6: Consolidate Dropdown + Check Tools (P1-High)

**Goal**: Merge 5 dropdown/check tools → 2 tools.

**Changes**:
| File | Change |
|------|--------|
| `nl_tools_registry.py` | Keep `select_option_from_dropdown_or_radio` → rename to `select_option` |
| `nl_tools_registry.py` | Delete `check_option`, `table_navigation_select` |
| `flow_tools.py` | Delete `check_box_radio_async`, `check_box_radio_select_all` |
| `nl_tools_registry.py` | Add `check_option(title: str, value: str = "", action: str = "check")` — action in {check, uncheck, select_all} |
| `OrchestratorToolRouter.cs` | Add aliases for 4 deleted tools |

**New tool signatures**:
```python
async def select_option(title: str, value: str) -> Dict[str, Any]:
    """Select an option from a dropdown/select component.
    title: dropdown label (e.g., 'Task Status', 'Target Language').
    value: option value to select. Use '__CLEAR_ALL__' to remove all selections.
    """

async def check_option(title: str, value: str = "", action: str = "check") -> Dict[str, Any]:
    """Check/uncheck/select-all in a checkbox/radio group.
    title: section/area label.
    value: option value (comma-separated for multiple). Required for 'check'/'uncheck'.
    action: 'check' (default) | 'uncheck' | 'select_all'.
    """
```

**Verification**:
- [ ] `select_option("Task Status", "In Progress")` works same as old `select_option_from_dropdown_or_radio`
- [ ] `check_option("Languages", "en-US,zh-CN")` works same as old `check_box_radio_async`
- [ ] `check_option("Languages", action="select_all")` works same as old `check_box_radio_select_all`
- [ ] `check_option("X", "Y", "uncheck")` works same as old `check_option(title, "__UNCHECK__:Y")`
- [ ] Old locked scripts still work via alias
- [ ] LLM router prompt updated — dropdown section reduced from 5 entries to 2

**Rollback**: Revert both files; remove aliases

**RunFromStart Impact**: ⚠️ Medium — 5 tools merged into 2; test 5 RunFromStart cases with dropdown/check operations

---

### Phase P7: Update LLM Router Prompt (P0-Critical)

**Goal**: Rewrite `03-McpToolRouter-Agent-System.txt` for 18 tools. Simplify routing rules.

**Changes**:
| File | Change |
|------|--------|
| `Prompts/03-McpToolRouter-Agent-System.txt` | Rewrite: 146 lines → ~60 lines. 9 sections → 9 sections (same structure, fewer tools per section). |

**New prompt structure**:
```
1. Navigation (3 tools): navigate_menu, switch_workspace, close_page
2. Click (3 tools): click_element, click_icon, click_table_cell
3. Input (3 tools): fill_input, fill_input_with_length, keyboard_input
4. Select (2 tools): select_option, check_option
5. Scroll (1 tool): scroll_page
6. Verify (2 tools): verify_element, verify_table_value
7. File (1 tool): upload_file
8. Notification (2 tools): notice_click, notice_delete
9. Video (1 tool): video_timeline_action
```

**Verification**:
- [ ] LLM routing accuracy > 95% on 20 test cases (up from ~85%)
- [ ] No routing ambiguity (each NL pattern maps to exactly 1 tool)
- [ ] Prompt token count reduced by 40%+

**Rollback**: Revert prompt file

**RunFromStart Impact**: ⚠️ Medium — LLM behavior changes; test 10 RunFromStart cases across all tool categories

---

### Phase P8: Post-Run DOM Audit (P2-Medium)

**Goal**: Automatically run `audit_flow_dom.py` after each test execution to capture DOM state for debugging.

**Changes**:
| File | Change |
|------|--------|
| `audit_flow_dom.py` | Add `--post-run --output <path>` mode for non-interactive audit |
| `playwright_manager.py` | After `close_browser`, if audit flag is set, run DOM audit and save to `logs/audit-{timestamp}.json` |
| `OrchestratorStepExecutor.cs` | Add `EnablePostRunAudit` config flag (default: true) |

**Verification**:
- [ ] After test execution, `logs/audit-{timestamp}.json` is created
- [ ] Audit JSON contains dropdown, table, button structures
- [ ] Audit does not add > 3s to total execution time

**Rollback**: Set `EnablePostRunAudit = false`

**RunFromStart Impact**: ✅ None (audit is post-run, non-blocking)

---

## 4. Execution Order & Dependencies

```
Phase P1 (Cleanup) ──────→ Phase P2 (Alias Map) ──────→ Phase P3 (Scroll/Icon/Close)
                                                          │
                                                          ▼
Phase P5 (Table) ←───────────────────────────── Phase P4 (Verify)
  (P0-Critical, depends on P2)                    (depends on P2)
      │
      ▼
Phase P6 (Dropdown/Check) ──────→ Phase P7 (LLM Prompt) ──────→ Phase P8 (DOM Audit)
  (depends on P2)                  (depends on P3-P6)            (independent)
```

**Critical path**: P1 → P2 → P5 → P7 (table consolidation + prompt rewrite)

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Low — deleting temp files | Files are untracked, no history loss | `git checkout` | 🟢 |
| P2 | Low — additive alias map | Empty map = no-op | Remove code | 🟢 |
| P3 | Medium — 3 tool merges | Alias map covers old names | Revert + remove aliases | 🟡 |
| P4 | Medium — 8→2 verify tools | verify_type param covers all cases | Revert + remove aliases | 🟡 |
| P5 | **High** — 6→2 table tools, performance critical | Extensive testing (10 cases), performance benchmark | Revert + remove aliases | 🔴 |
| P6 | Medium — 5→2 dropdown tools | action param covers all cases | Revert + remove aliases | 🟡 |
| P7 | Medium — LLM prompt rewrite | A/B test old vs new prompt on 20 cases | Revert prompt | 🟡 |
| P8 | Low — post-run audit | Non-blocking, config flag | Disable flag | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] `git status` clean (only source + audit files remain)
- [ ] MCP Server starts without import errors

### Phase P2 Verification
- [ ] `ResolveToolName` method exists and is called before MCP tool invocation
- [ ] Empty alias map = no behavior change
- [ ] RunStandard with existing locked scripts passes

### Phase P3 Verification
- [ ] `scroll_page("bottom")` = old `drag_scroll_bar_to_bottom_async`
- [ ] `click_icon("eye")` = old `click_flow_icon_async`
- [ ] Old tool names work via alias
- [ ] 3 RunFromStart cases pass

### Phase P4 Verification
- [ ] `verify_element` covers all 7 old verify_* cases
- [ ] Old verify tool names work via alias
- [ ] 5 RunFromStart cases with verify steps pass

### Phase P5 Verification
- [ ] `click_table_cell` covers all 4 old table click cases
- [ ] `verify_table_value` = old `verify_first_row_column_value_correct`
- [ ] Execution time < 10s (down from 50s)
- [ ] 10 RunFromStart cases with table operations pass
- [ ] Auto-lock produces correct locked scripts

### Phase P6 Verification
- [ ] `select_option` = old `select_option_from_dropdown_or_radio`
- [ ] `check_option` with action="select_all" = old `check_box_radio_select_all`
- [ ] 5 RunFromStart cases with dropdown/check pass

### Phase P7 Verification
- [ ] LLM routing accuracy > 95% on 20 test cases
- [ ] Prompt token count reduced 40%+
- [ ] 10 RunFromStart cases across all categories pass

### Phase P8 Verification
- [ ] Post-run audit JSON created after each test
- [ ] Audit adds < 3s to execution time
- [ ] Audit JSON useful for debugging (contains dropdown/table/button structures)

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/flow_tools.py` | P3, P5, P6 | Merge + rename tools |
| `src/mcp_server/nl_tools_registry.py` | P3, P4, P5, P6 | Merge + rename tools |
| `Orchestrator/OrchestratorToolRouter.cs` | P2-P6 | Add alias map |
| `Orchestrator/Prompts/03-McpToolRouter-Agent-System.txt` | P7 | Rewrite prompt |
| `audit_flow_dom.py` | P1, P8 | Add post-run mode |
| `src/playwright_server/playwright_manager.py` | P8 | Add post-run audit hook |

### Deleted
| File | Phase |
|------|-------|
| `decode_test.py` | P1 |
| `test_indent.py`, `test_indent2.py` | P1 |
| `verify_indent.py` | P1 |
| `dump_body_end.py`, `dump_detail.py`, `dump_dom.py`, `dump_dom_mcp.py`, `dump_dropdown.py` | P1 |
| `check_sessions.py`, `monitor.py` | P1 |
| `parse_audit.py`, `run_audit_v2.py`, `run_audit_v3.py` | P1 |
| `output.txt`, `audit_output.txt`, `audit_report.txt` | P1 |

### Created
| File | Phase |
|------|-------|
| `MCPPlaywright-ToolConsolidation-Spec.md` | This document |

---

## 8. Tool Mapping Reference (Old → New)

| Old Tool Name | New Tool Name | Phase |
|---------------|---------------|-------|
| `drag_scroll_bar_to_bottom_async` | `scroll_page` (direction="bottom") | P3 |
| `drag_scroll_bar_to_top_async` | `scroll_page` (direction="top") | P3 |
| `drag_scroll_bar_to_right_async` | `scroll_page` (direction="right") | P3 |
| `drag_scroll_bar_to_left_async` | `scroll_page` (direction="left") | P3 |
| `click_flow_icon_async` | `click_icon` | P3 |
| `click_icon_async` | `click_icon` | P3 |
| `close_current_page` (NL) | `close_page` (use Playwright core) | P3 |
| `verify_time_correct` | `verify_element` (verify_type="time") | P4 |
| `verify_check_box_checked` | `verify_element` (verify_type="checked") | P4 |
| `verify_drop_down_box_correct` | `verify_element` (verify_type="dropdown_options") | P4 |
| `verify_selected_options_correct` | `verify_element` (verify_type="selected_options") | P4 |
| `verify_text_correct` | `verify_element` (verify_type="text") | P4 |
| `verify_field_exist` | `verify_element` (verify_type="field_exist") | P4 |
| `verify_button_or_element_state` | `verify_element` (verify_type="state") | P4 |
| `table_first_row_column_click` | `click_table_cell` | P5 |
| `table_first_row_column_input_fill` | `click_table_cell` (with value param) | P5 |
| `table_first_row_action_click` | `click_table_cell` (action="") | P5 |
| `table_navigation_click_by_label` | `click_table_cell` (column_name=label) | P5 |
| `click_document_list_menu_action` | `click_table_cell` (action="ellipsis") | P5 |
| `verify_first_row_column_value_correct` | `verify_table_value` | P5 |
| `select_option_from_dropdown_or_radio` | `select_option` | P6 |
| `check_option` (old) | `check_option` (new, with action param) | P6 |
| `check_box_radio_async` | `check_option` (action="check") | P6 |
| `check_box_radio_select_all` | `check_option` (action="select_all") | P6 |
| `table_navigation_select` | `select_option` (for table filter dropdowns) | P6 |

---

## 9. Review Team Simulation

### 9.1 Playwright Expert Review (5 experts)

**Expert 1 — DOM Locator Strategy**:
- ✅ `click_table_cell` uses label match + header index mapping (semantic > CSS > XPath)
- ⚠️ `verify_element` with verify_type="state" needs explicit visibility check order: visible → enabled → disabled
- ✅ `select_option` uses `testing_copilot_dropdown_id` custom attribute (robust against placeholder overlay)

**Expert 2 — Wait Strategy**:
- ✅ `click_table_cell` uses `count()` instead of `is_visible(timeout=500)` (avoids unnecessary waits)
- ⚠️ `scroll_page` should use `wait_for_load_state("networkidle")` after scroll, not just sleep
- ✅ `verify_element` uses short timeout (2000ms) for assertion — fail fast

**Expert 3 — Strict Mode**:
- ✅ All tools use `.first` or precise locators to avoid strict mode violations
- ⚠️ `click_icon` with multiple matches needs explicit index handling (index param is good)
- ✅ `select_option` closes dropdown before re-opening (avoids stale element)

**Expert 4 — Error Handling**:
- ✅ All tools return `{"status": "failed", "error": "..."}` on exception
- ⚠️ `click_table_cell` should include available column names in error message (already done in old code)
- ✅ `verify_element` returns actual vs expected in error message

**Expert 5 — Performance**:
- ✅ `click_table_cell` single-pass detection (1500ms vs old 3000ms)
- ✅ `scroll_page` uses `page.evaluate` for instant scroll (no Playwright action overhead)
- ⚠️ `verify_element` with verify_type="dropdown_options" should cache option list (avoid re-query)

### 9.2 Test Expert Review (5 experts)

**Test Expert 1 — RunFromStart Coverage**:
- Need 30+ RunFromStart test cases covering all 18 tools
- Each tool must have at least 2 positive + 1 negative test case
- Auto-lock verification: RunFromStart → lock → RunStandard must produce same result

**Test Expert 2 — RunStandard Compatibility**:
- All existing locked scripts must continue working via alias map
- Test 50+ existing locked scripts across all projects
- Alias map logging must show `[ALIAS] old → new` for audit trail

**Test Expert 3 — Edge Cases**:
- Empty table (0 rows) → `click_table_cell` should fail gracefully
- Hidden dropdown (not yet rendered) → `select_option` should wait + retry
- Multiple tabs → `close_page` should close correct tab
- Long page scroll → `scroll_page` should handle virtual scroll

**Test Expert 4 — Performance Benchmark**:
- `click_table_cell` must be < 10s (down from 50s)
- `verify_element` must be < 5s
- `select_option` must be < 8s (dropdown open + select + close)
- Total RunFromStart time should decrease by 20%+

**Test Expert 5 — LLM Routing Accuracy**:
- 20 NL step descriptions → correct tool selection > 95%
- Ambiguous cases (e.g., "click option" vs "check option") must have clear routing rules
- Context inheritance (previous step's title) must work for missing title params

### 9.3 PO Review

**Product Owner**:
- ✅ 18 tools is manageable for LLM routing (down from 39)
- ✅ Naming convention `{verb}_{noun}` is intuitive
- ✅ Auto-lock compatibility ensures RunStandard stability
- ⚠️ Need migration timeline for existing projects with locked scripts
- ✅ Post-run DOM audit improves debuggability

### 9.4 BA Review

**Business Analyst**:
- ✅ Tool consolidation aligns with user stories (click, fill, select, verify)
- ✅ Video timeline tools kept separate (domain-specific, not generic)
- ⚠️ `notice_click` and `notice_delete` could be merged into `notice_action(action="click"|"delete")`
- ✅ Audit DOM after each run helps BA understand UI changes

---

*End of Document — Status: Draft*
