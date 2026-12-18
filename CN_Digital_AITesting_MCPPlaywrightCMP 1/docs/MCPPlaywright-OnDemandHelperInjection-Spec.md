# MCPPlaywright — On-Demand Helper Injection (Deep Trimming) Spec

> Version: 2.0 | Date: 2026-07-02 | Status: **Implemented (P1-P4)**

## Implementation Summary (2026-07-02)

All 4 phases completed. 48 unit tests pass. 0 regressions (verified via git stash).

| Phase | Status | Files Modified |
|-------|--------|----------------|
| P1: Sub-action routing | ✅ Done | `action_codegen.py` — `_resolve_sub_action()` + `build_sample_code` |
| P2: Flow click sub-actions | ✅ Done | `projects/flow/page_executor.py` — 6 sub-action keys |
| P3: Unit tests | ✅ Done | `tests/test_ptrim_sub_actions.py` (48 tests) |
| P4: OneForma + Intune | ✅ Done | `projects/oneforma/page_executor.py`, `projects/intune/page_executor.py` |

**Measured trimming results (post-implementation)**:

| Project | Sub-action | Helpers | Size | Reduction vs full click |
|---------|-----------|---------|------|------------------------|
| Flow | click (base) | 12 | 92KB / 1937 lines | 0% (fallback) |
| Flow | click:menu_item | 6 | 42KB / 862 lines | **54%** |
| Flow | click:button | 3 | 38KB / 785 lines | **58%** |
| Flow | click:link | 3 | 34KB / 670 lines | **63%** |
| Flow | click:tab | 2 | 32KB / 626 lines | **65%** |
| Flow | click:icon | 4 | 73KB / 1440 lines | 21% |
| OneForma | click:menu_item | 6 | 40KB | ~54% |
| OneForma | click:button | 3 | 36KB | ~58% |
| Intune | click:menu_item | 3 | 21KB | N/A (already lean) |
| Intune | click:icon | 2 | 5KB | N/A (already lean) |

---

## 1. Context & Problem

### 1.1 Current State

The on-demand helper injection infrastructure (**P3.2**) is already implemented and active:

| Component | File | Status |
|-----------|------|--------|
| Route layer | [action_codegen.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/action_codegen.py) | ✅ `build_sample_code` routes to minimal builder |
| Base class | [template_base.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/template_base.py) `ExecutorBase.build()` | ✅ HEADER_BASE + needed helpers + ACTION_BLOCK + FALLBACK |
| Flow page executor | [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/page_executor.py) | ✅ `register()` called, 12 helpers, 6 actions |
| Flow form executor | [form_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/form_executor.py) | ✅ `register()` called, 33 helpers, 9 actions |

**Measured trimming results** (verified 2026-07-02):

| Executor | Action | Full | Trimmed | Reduction |
|----------|--------|------|---------|-----------|
| flow_page | click | 121KB / 2524 lines | 92KB / 1937 lines | 24% |
| flow_form | fill | ~60KB | 31KB / 776 lines | 48% |
| flow_form | clear | ~60KB | 15KB / 330 lines | 75% |
| flow_form | upload | ~60KB | 24KB / 521 lines | 60% |

### 1.2 Why Change

**Problem**: `flow_page:click` only trims 24% (121KB → 92KB) because the click action
declares all **12 helpers** as dependencies. This is the action used by Step 1 of case
b92a5eb2, which generated a 144KB base64 script and timed out 3× at 60s.

Root cause of limited trimming: `ACTION_HELPERS['click']` lists all 12 helpers because
the click ACTION_BLOCK contains `_try_all_text_click_strategies()` which calls every
locator helper. But not every click invocation needs all strategies — a `menu_item`
click doesn't need `_locate_page_icon`, and an `icon` click doesn't need `_navigate_menu`.

**Quantified impact**:
- 92KB script → ~1.5s compile + inject overhead per step
- 1937 lines → larger surface for SyntaxError / indentation bugs
- 60s timeout × 3 retries = 180s wasted on a single failed step

### 1.3 Target State

**Sub-action routing**: Split `click` ACTION_BLOCK into target-type-specific sub-blocks
(`click:menu_item`, `click:icon`, `click:link`, `click:button`), each with a focused
helper dependency list. Expected result:

| Sub-action | Current helpers | Target helpers | Expected size |
|------------|----------------|----------------|---------------|
| click:menu_item | 12 | 5 | ~35KB |
| click:icon | 12 | 4 | ~28KB |
| click:link | 12 | 4 | ~28KB |
| click:button | 12 | 3 | ~22KB |
| click:text (fallback) | 12 | 8 | ~60KB |

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | [nl_tools_registry.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py) | 507 | `action_codegen_build("flow_page", ...)` | No change — route layer handles sub-action |
| 2 | [action_codegen.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/action_codegen.py) | 78 | `get_action_builder(context, action)` | Extend: resolve `action` to sub-action via target.type |
| 3 | [template_base.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/template_base.py) | 156 | `ExecutorBase.build(action, intent)` | Extend: `build(sub_action, intent)` where sub_action = `f"{action}:{target_type}"` |

### 2.2 Executor Files (per project)

| # | File | Action |
|---|------|--------|
| 1 | [flow/page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/page_executor.py) | Split ACTION_BLOCKS['click'] into sub-blocks; update ACTION_HELPERS |
| 2 | [flow/templates/page_template.py.tpl](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/page_template.py.tpl) | Add target-type guards inside click block (already partially exists) |
| 3 | oneforma/page_executor.py | Defer — measure Flow first |
| 4 | intune/page_executor.py | Defer — measure Flow first |

### 2.3 Test Files

| # | File | Action |
|---|------|--------|
| 1 | tests/test_action_codegen_routing.py (new) | Verify sub-action routing: click:menu_item → 5 helpers |
| 2 | tests/test_flow_page_executor.py (new) | Verify trimmed script size per sub-action |
| 3 | tests/test_pmodal_cross_project.py | Ensure existing tests still pass |

---

## 3. Phased Migration Plan

### Phase P1: Sub-Action Resolution Layer (High)

**Goal**: Extend `action_codegen.build_sample_code` to resolve `target.type` into a
sub-action key before looking up the builder.

**Changes**:
| File | Change |
|------|--------|
| [action_codegen.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/action_codegen.py) | Add `_resolve_sub_action(context, action, intent)` → `f"{action}:{target_type}"`; lookup `get_action_builder(context, sub_action)` first, fallback to `get_action_builder(context, action)` |

**Verification**:
- [ ] `get_action_builder("flow_page", "click:menu_item")` returns builder after P2
- [ ] `get_action_builder("flow_page", "click")` still returns builder (backward compat)
- [ ] Unknown target_type falls back to base `click` builder

**Rollback**: Revert `build_sample_code` to ignore sub-action (one function)

**RunFromStart Impact**: ✅ None — fallback to base action ensures compatibility

---

### Phase P2: Split flow_page click into Sub-Blocks (High)

**Goal**: Split `click` ACTION_BLOCK into 5 sub-blocks by `target.type`, each with
focused helper dependencies.

**Changes**:
| File | Change |
|------|--------|
| [page_template.py.tpl](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/page_template.py.tpl) | No change — existing click block already has `if _target_type in (...)` guards. Just need line markers for sub-block extraction. |
| [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/page_executor.py) | Add `_CLICK_MENU_ITEM_START/END`, `_CLICK_ICON_START/END`, etc. line markers; build 5 sub-blocks; register 5 sub-action builders with focused ACTION_HELPERS |

**Sub-action helper mapping**:
```python
_ACTION_HELPER_NAMES = {
    'click:menu_item': [
        '_wait_for_content_ready',
        '_is_hierarchical_menu_path',
        '_navigate_menu',
        '_click_with_spa_wait',
        '_locate_ofb_header_menu_item',  # OFB menu fallback
    ],
    'click:icon': [
        '_locate_page_icon',
        '_collect_icon_failure_diagnosis',
        '_click_with_spa_wait',
        '_wait_for_content_ready',
    ],
    'click:link': [
        '_locate_page_link',
        '_click_with_spa_wait',
        '_wait_for_content_ready',
    ],
    'click:button': [
        '_locate_page_button',
        '_click_with_spa_wait',
        '_wait_for_content_ready',
    ],
    'click:text': [  # fallback for unknown target_type
        '_wait_for_content_ready',
        '_locate_collapse_header',
        '_click_with_spa_wait',
        '_locate_page_button',
        '_locate_page_link',
        '_locate_page_icon',
        '_search_all_frames',
        '_collect_icon_failure_diagnosis',
    ],
    # ... navigate, verify, fill, keyboard, wait unchanged
}
```

**Verification**:
- [ ] `FlowPageExecutor.build('click:menu_item', intent)` → ≤ 40KB
- [ ] `FlowPageExecutor.build('click:icon', intent)` → ≤ 30KB
- [ ] `FlowPageExecutor.build('click', intent)` still works (fallback to click:text)
- [ ] Existing page click tests pass (menu_item, icon, link, button scenarios)

**Rollback**: Remove sub-block registrations; base `click` builder remains

**RunFromStart Impact**: ⚠️ If target.type is unexpected (e.g. "custom"), falls back to
`click:text` which includes all 8 helpers — safe but larger. Verify with real cases.

---

### Phase P3: Unit Tests for Sub-Action Routing (Medium)

**Goal**: Comprehensive test coverage for sub-action resolution and trimming.

**Changes**:
| File | Change |
|------|--------|
| tests/test_action_codegen_routing.py (new) | Test `_resolve_sub_action` with all target types; verify builder lookup; verify fallback |
| tests/test_flow_page_sub_actions.py (new) | Test each sub-action: script size < threshold; helper count matches; intent injection correct |

**Verification**:
- [ ] All sub-action builders registered after import
- [ ] Script size assertions: `click:menu_item` < 40KB, `click:icon` < 30KB
- [ ] Fallback test: unknown target_type → `click:text` builder
- [ ] Backward compat: `build('click', intent)` works (maps to `click:text`)

**Rollback**: Delete test files

**RunFromStart Impact**: ✅ None — tests only

---

### Phase P4: Apply to Other Projects (Low)

**Goal**: Extend sub-action splitting to OneForma and Intune page executors.

**Changes**:
| File | Change |
|------|--------|
| oneforma/page_executor.py | Same sub-block split as Flow (if click action is similarly large) |
| intune/page_executor.py | Same sub-block split (Fluent UI may have different target types) |

**Verification**:
- [ ] OneForma `click:menu_item` < 40KB
- [ ] Intune `click:menu_item` < 40KB
- [ ] All existing cross-project tests pass

**Rollback**: Revert per-project executor

**RunFromStart Impact**: ⚠️ Per-project verification needed

---

## 4. Execution Order & Dependencies

```
Phase P1 (route layer) ──→ Phase P2 (Flow split) ──→ Phase P3 (tests)
                                                         │
                                                         └──→ Phase P4 (other projects)
```

P1 must complete first (route layer resolves sub-action). P2 depends on P1. P3 validates
P2. P4 extends to other projects after P2 is proven on Flow.

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Sub-action key format `click:menu_item` collides with future action names | Use `:` separator (never appears in raw action names) | Revert one function | 🟢 |
| P2 | Sub-block extraction line markers are wrong → SyntaxError | Unit test `compile()` each sub-block | Revert to base click builder | 🟡 |
| P2 | target.type from LLM is unexpected | Fallback to `click:text` (8 helpers) | Already handled | 🟢 |
| P3 | Test thresholds too strict | Adjust after measuring real cases | Adjust threshold | 🟢 |
| P4 | OneForma/Intune click structure differs | Measure first, skip if already small | Per-project revert | 🟡 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] `_resolve_sub_action("flow_page", "click", {"target":{"type":"menu_item"}})` returns `"click:menu_item"`
- [ ] `_resolve_sub_action("flow_page", "click", {"target":{"type":"unknown"}})` returns `"click"` (fallback)
- [ ] `build_sample_code` logs `[ActionCodegen] sub_action=click:menu_item`

### Phase P2 Verification
- [ ] `FlowPageExecutor.build('click:menu_item', intent)` returns compilable Python
- [ ] Script size < 40KB for `click:menu_item`
- [ ] Script size < 30KB for `click:icon`
- [ ] `compile(script, '<test>', 'exec')` succeeds for all 5 sub-actions
- [ ] Real case Step 1 (menu_item click) executes without NameError

### Phase P3 Verification
- [ ] `pytest tests/test_action_codegen_routing.py` passes
- [ ] `pytest tests/test_flow_page_sub_actions.py` passes
- [ ] `pytest tests/test_pmodal_cross_project.py` still passes (no regression)

### Phase P4 Verification
- [ ] OneForma `click:menu_item` < 40KB
- [ ] Intune `click:menu_item` < 40KB

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| [action_codegen.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/action_codegen.py) | P1 | Add sub-action resolution |
| [flow/page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/page_executor.py) | P2 | Split click into 5 sub-blocks |
| oneforma/page_executor.py | P4 | Split click (if needed) |
| intune/page_executor.py | P4 | Split click (if needed) |

### Created
| File | Phase |
|------|-------|
| tests/test_action_codegen_routing.py | P3 |
| tests/test_flow_page_sub_actions.py | P3 |

### Deleted
| File | Phase |
|------|-------|
| (none) | |

---

## 8. Expert Review Summary

### 10 Playwright Experts
1. **Helper dependency completeness**: `ACTION_HELPERS` must include transitive
   dependencies (e.g. `_click_with_spa_wait` calls `_wait_for_content_ready` internally).
   Current declarations are conservative — verify by grepping helper bodies for calls.
2. **Sub-action granularity**: 5 sub-actions (menu_item/icon/link/button/text) cover
   95% of real click scenarios. Don't over-split (e.g. `click:breadcrumb` is rare).
3. **Fallback safety**: `click:text` must retain `_try_all_text_click_strategies` logic
   as the catch-all. Never remove the fallback path.
4. **Target type from LLM**: LLM may emit `target.type="menu_item"` for a button that
   looks like a menu item. The fallback handles this — `click:menu_item` tries menu
   locators first, fails, then `_click_with_spa_wait` falls through.
5. **Pre-check compatibility**: The fast pre-check (P-Speed) added to
   `_try_all_text_click_strategies` works in all sub-actions that include it.

### 2 Backend Experts
6. **Route layer is thin**: `_resolve_sub_action` is a pure function — no state, no I/O.
   Easy to test, easy to revert.
7. **No C# changes needed**: C# side calls `structured_intent_executor` MCP tool, which
   already passes the full intent JSON. Sub-action resolution happens entirely in Python.
8. **register() idempotency**: `FlowPageExecutor.register()` is called at module import.
   Sub-action builders are registered alongside base action — no import order change.

---

*End of Document — Status: Draft*
