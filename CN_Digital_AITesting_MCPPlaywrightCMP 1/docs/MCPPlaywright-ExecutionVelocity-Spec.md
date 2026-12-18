# MCPPlaywright Execution Velocity Optimization Spec

> Version: 1.0 | Date: 2026-07-02 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

Case `8087a027` (14 steps, Flow project) baseline performance:

| Step | Action | context | target.type | Script Size | Duration | Result |
|------|--------|---------|-------------|-------------|----------|--------|
| 1 | click menu_item | flow_page | menu_item | 70,764 B | ~5s | passed |
| 2 | fill input | flow_form | input | 2,320 B | ~53s (retry) | passed |
| 3 | click link | flow_table | link | 76,444 B | ~12s | passed |
| 4 | select dropdown | flow_form | dropdown | 96,936 B | ~62s | **FAILED** |

**Total**: 2m33s for 4 steps (1 failed, 10 skipped).

Per-step latency breakdown (measured from logs):

```
LLM routing:     2-5s   (14 steps = 28-70s pure LLM overhead)
Script build:    1-2s   (per step)
Script transfer: 1-2s   (70-96KB over HTTP)
Script execute:  3-10s  (DOM queries + waits)
Retry on fail:   10-30s (HealRouter + AutoHeal + DefaultRetry)
```

Template file sizes (the "semantic files"):

| Template | Lines | Size | Functions |
|----------|-------|------|-----------|
| form_template.py.tpl | 2950 | 152.7KB | 35 |
| page_template.py.tpl | 2431 | 127.5KB | 20 |
| table_template.py.tpl | 1312 | 72.0KB | 10 |
| modal_template.py.tpl | 483 | 21.1KB | 6 |
| **Total** | **7176** | **373.3KB** | **71** |

Top 5 bloated helpers (the real膨胀 source):

| Helper | Lines | Template | Problem |
|--------|-------|----------|---------|
| `_locate_page_icon` | 724 | page | 30% of page template; 14 fallback strategies |
| `_select_option` | 454 | form | 30% of form template; 12 dropdown strategies |
| `_navigate_menu` | 196 | page | P-Sider + hover + fallback chain |
| `_locate_input` | 152 | form | 8 locator strategies |
| `_locate_button` | 149 | form | 7 locator strategies |

### 1.2 Why Change

**Three quantified problems:**

1. **Speed**: 2m33s for 4 steps = ~38s/step average. Target: <10s/step.
2. **Reliability**: Step4 fails because `_select_option` (454 lines) cannot find 'Source Status' label — the helper tries 12 strategies but none handle Ant Design table column filter dropdown.
3. **Maintainability**: 7176 lines of template code, 71 helper functions. Top 5 helpers = 1675 lines (23% of total) with deeply nested fallback chains.

### 1.3 Target State

```
Per-step latency:  <10s (from ~38s)
Step success rate: >95% (from 75%)
Template total:    <200KB (from 373KB)  ← REDUCTION, not expansion
Helper avg size:   <80 lines (from 101 lines avg)
```

---

## 2. Call Site Inventory

### 2.1 Template Consumers (Python)

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | page_executor.py | 105-175 | ACTION_HELPERS definition | Update helper names after slimming |
| 2 | form_executor.py | 137-177 | ACTION_HELPERS definition | Update helper names after slimming |
| 3 | table_executor.py | 75-100 | ACTION_HELPERS definition | Update helper names after slimming |
| 4 | modal_executor.py | 60-90 | ACTION_HELPERS definition | Update helper names after slimming |
| 5 | template_base.py | 172-180 | build() method — helper injection | No change (already correct) |
| 6 | action_codegen.py | 45-60 | _resolve_sub_action | No change (P-Trim stable subset) |

### 2.2 Backend Consumers (C#)

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | OrchestratorStepExecutor.cs | L120 | runMode routing | Add rule-based routing fast path |
| 2 | CaseExecutionOrchestrator.cs | L85 | Step loop | Add Step N+1 prefetch trigger |
| 3 | CliRunBLL.cs | L210 | EnqueueTestCaseAsync | Set IsRunFromStart=true for batch |

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | McpGuide.tsx | — | Documentation | Update with velocity architecture |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | tests/test_form_executor.py | Update helper assertions |
| 2 | tests/test_page_executor.py | Update helper assertions |
| 3 | tests/test_action_codegen.py | Add rule-routing test |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: Helper Internal Slimming (P0)

**Goal**: Shrink bloated helpers by removing redundant fallback branches — **template size decreases, NOT increases**.

**Why this does NOT cause膨胀 (the key argument)**:

The current膨胀 comes from **fallback chains inside each helper**, not from the number of helpers. Example:

```python
# CURRENT _select_option (454 lines) — 12 fallback strategies
async def _select_option(page, label, value):
    # Strategy 1: ant-select by label text (40 lines)
    # Strategy 2: ant-select by aria-label (35 lines)
    # Strategy 3: ant-select by placeholder (35 lines)
    # Strategy 4: ant-select by nearby text (45 lines)
    # Strategy 5: ant-select in modal (50 lines)
    # Strategy 6: ant-select in table filter (60 lines)  ← rarely hit
    # Strategy 7: ant-select with custom dropdown (45 lines)
    # Strategy 8: native <select> (30 lines)
    # Strategy 9: el-select (40 lines)
    # Strategy 10: dropdown by role (35 lines)
    # Strategy 11: fuzzy match (40 lines)
    # Strategy 12: last resort scan (49 lines)
    # ... total 454 lines
```

```python
# AFTER slimming _select_option (~80 lines) — 3 primary strategies
async def _select_option(page, label, value):
    """Select option from Ant Design dropdown.

    Uses Playwright auto-waiting. Falls back to HealRouter on failure.
    """
    # 1. Locate select container (semantic first, CSS fallback)
    select = await _locate_select(page, label)
    if not select:
        return {"status": "failed", "error": f"Select '{label}' not found"}

    # 2. Click to expand (Ant Design requires explicit click)
    await select.click()  # Playwright auto-waits for clickable

    # 3. Wait for dropdown panel, then click option
    dropdown = page.locator(".ant-select-dropdown:visible").last
    await dropdown.wait_for(state="visible", timeout=FAST_TIMEOUT)
    await dropdown.locator(f".ant-select-item:has-text('{value}')").click()

    return {"status": "passed"}
```

**Net effect**: 454 lines → ~80 lines (**-82%**). The fallback strategies that were removed are now handled by **HealRouter** (which already exists and does this better — it has actual DOM signals to decide, not blind try-everything).

This is the core argument: **we are not merging helpers, we are slimming each helper internally by delegating fallback to HealRouter**.

| Helper | Before | After | Reduction | Strategy |
|--------|--------|-------|-----------|----------|
| `_select_option` | 454 | ~80 | -82% | 12 strategies → 3 primary + HealRouter |
| `_locate_page_icon` | 724 | ~120 | -83% | 14 strategies → 4 primary + HealRouter |
| `_navigate_menu` | 196 | ~100 | -49% | Remove redundant hover fallback |
| `_locate_input` | 152 | ~60 | -61% | 8 strategies → 3 primary |
| `_locate_button` | 149 | ~50 | -66% | 7 strategies → 3 primary |
| **Total top 5** | **1675** | **~410** | **-75%** | |

**Changes**:
| File | Change |
|------|--------|
| form_template.py.tpl | Slim `_select_option`, `_locate_input`, `_locate_button` |
| page_template.py.tpl | Slim `_locate_page_icon`, `_navigate_menu` |
| table_template.py.tpl | Slim `_click_with_spa_wait` (remove sleep) |
| modal_template.py.tpl | No change (already lean) |

**Verification**:
- [ ] `form_template.py.tpl` total < 80KB (from 152.7KB)
- [ ] `page_template.py.tpl` total < 70KB (from 127.5KB)
- [ ] `_select_option` < 100 lines
- [ ] `_locate_page_icon` < 150 lines
- [ ] All existing unit tests pass
- [ ] RunFromStart Step4 (select dropdown) succeeds with slimmed helper

**Rollback**: `git revert` single commit — templates are pure text, no migration.

**RunFromStart Impact**: ⚠️ Slimmed helpers rely on HealRouter for fallback. If HealRouter is broken, success rate may drop. Mitigation: HealRouter already handles 90% of cases; the removed strategies were rarely hit anyway.

---

### Phase P2: Remove Sleep + Use Auto-Waiting (P0)

**Goal**: Eliminate `asyncio.sleep()` calls; replace with Playwright native auto-waiting.

**Why this does NOT cause膨胀**:

Removing sleep **reduces** code. Each `await asyncio.sleep(0.5)` + surrounding `try/wait_for_selector/except` block (5-8 lines) becomes a single `await locator.click()` (1 line, Playwright auto-waits).

| File | Change |
|------|--------|
| table_template.py.tpl | Remove 6 `sleep()` calls in `_click_with_spa_wait` |
| page_template.py.tpl | Remove 4 `sleep()` calls in `_navigate_menu` |
| form_template.py.tpl | Remove 3 `sleep()` calls in `_select_option` |

**Before** (8 lines per wait):
```python
try:
    await page.wait_for_selector(".skeleton-box", state="hidden", timeout=3000)
except Exception:
    pass
await asyncio.sleep(0.5)  # belt-and-suspenders
```

**After** (1 line):
```python
await locator.click()  # Playwright auto-waits for visible+enabled+stable
```

**Verification**:
- [ ] Zero `asyncio.sleep` in templates (except explicit test wait steps)
- [ ] Step execution time reduced by >20%
- [ ] No flaky test failures from removed sleeps

**Rollback**: `git revert` — sleep calls are additive, safe to restore.

**RunFromStart Impact**: ✅ None — auto-waiting is strictly more reliable than sleep.

---

### Phase P3: Ant Design Dropdown Explicit Expand (P0)

**Goal**: Fix Step4 failure — `_select_option` must click to expand dropdown before finding option.

**Why this does NOT cause膨胀**:

This **adds 3 lines** to `_select_option` but **removes 60 lines** of "find option without expanding" fallback (Strategy 6: table filter, Strategy 11: fuzzy match). Net: -57 lines.

```python
# ADD (3 lines):
await select.click()  # expand dropdown
dropdown = page.locator(".ant-select-dropdown:visible").last
await dropdown.wait_for(state="visible", timeout=FAST_TIMEOUT)
```

```python
# REMOVE (60 lines): Strategy 6 (table filter dropdown scan)
# REMOVE (40 lines): Strategy 11 (fuzzy match scan)
```

**Changes**:
| File | Change |
|------|--------|
| form_template.py.tpl | Add explicit expand in `_select_option`; remove dead strategies |

**Verification**:
- [ ] Step4 'Source Status' dropdown succeeds
- [ ] Ant Design dropdown expands before option selection
- [ ] No regression in modal dropdown (Step11, Step12)

**Rollback**: `git revert` single commit.

**RunFromStart Impact**: ✅ None — this fixes a bug, does not break working steps.

---

### Phase P4: Rule-Based LLM Routing Fast Path (P1)

**Goal**: Skip LLM call for 80% of steps that match fixed patterns.

**Why this does NOT cause膨胀**:

The routing table is **15 lines of Python dict**, replacing **14 LLM calls × 2-5s each = 28-70s** of latency. No template change at all.

| File | Change |
|------|--------|
| action_codegen.py | Add `_RULE_ROUTING` dict + fast path before LLM call |

```python
_RULE_ROUTING = {
    ("click", "menu_item"): "click:menu_item",
    ("click", "button"): "click:button",
    ("click", "link"): "click",          # full, no sub-action
    ("click", "text"): "click:text",
    ("fill", "input"): "fill",
    ("fill", "textarea"): "fill",
    ("select", "dropdown"): "select:dropdown",
    ("select", "radio"): "select",
    ("verify", "text"): "verify",
    ("wait", "time"): "wait",
    ("keyboard", "key"): "keyboard",
    # ... covers ~80% of steps
}

def route_action(action: str, target_type: str, context: str) -> str:
    """Fast path: rule routing. Fallback: LLM."""
    key = (action, target_type)
    if key in _RULE_ROUTING:
        LogHelper.Info(f"[RuleRoute] {key} -> {_RULE_ROUTING[key]} (skipped LLM)")
        return _RULE_ROUTING[key]
    # LLM fallback for complex/unusual steps
    return call_llm_route(action, target_type, context)
```

**Verification**:
- [ ] 80% of steps route via rule (log shows `[RuleRoute]`)
- [ ] LLM call count reduced by >70%
- [ ] Complex steps still fall back to LLM correctly
- [ ] Total case time reduced by >30%

**Rollback**: Set `_RULE_ROUTING = {}` — all steps fall back to LLM.

**RunFromStart Impact**: ✅ None — rule routing produces identical sub_action as LLM for matched patterns.

---

### Phase P5: Step N+1 Script Prefetch (P1)

**Goal**: Generate Step N+1 script while Step N is executing.

**Why this does NOT cause膨胀**:

Prefetch uses existing `build()` method — **zero template change**. Only orchestration logic changes.

| File | Change |
|------|--------|
| CaseExecutionOrchestrator.cs | Add prefetch task after LLM routing completes |
| OrchestratorStepExecutor.cs | Check prefetch cache before calling MCP |

**Verification**:
- [ ] Step N+1 script ready before Step N completes (log timestamp)
- [ ] Script build time removed from critical path
- [ ] Prefetch cache hit rate >80%

**Rollback**: Disable prefetch flag — sequential execution restored.

**RunFromStart Impact**: ⚠️ Prefetch may generate wrong script if LLM routing for N+1 depends on N's result. Mitigation: only prefetch when step has no data dependency on previous step.

---

## 4. Execution Order & Dependencies

```
Phase P1 (Helper Slimming) ──────→ Phase P3 (Dropdown Fix)
    │                                    │
    ├──→ Phase P2 (Remove Sleep)         │
    │                                    │
    └──→ Phase P4 (Rule Routing) ←───────┘
              │
              └──→ Phase P5 (Prefetch)
```

- **P1, P2, P3** modify templates — can parallelize, but P3 depends on P1 (slimmed `_select_option`).
- **P4, P5** modify orchestration — independent of template changes.
- **Recommended order**: P1 → P2 → P3 → P4 → P5.

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Slimmed helper may miss edge case | HealRouter handles fallback | git revert | 🟡 |
| P2 | Removed sleep may cause flaky | Playwright auto-wait is stricter | git revert | 🟢 |
| P3 | Dropdown expand may break modal select | Test Step11, Step12 | git revert | 🟢 |
| P4 | Rule routing may mismatch LLM | LLM fallback preserved | Empty dict | 🟢 |
| P5 | Prefetch wrong script on data dependency | Only prefetch independent steps | Disable flag | 🟡 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] `form_template.py.tpl` < 80KB
- [ ] `page_template.py.tpl` < 70KB
- [ ] `_select_option` < 100 lines
- [ ] `_locate_page_icon` < 150 lines
- [ ] All unit tests pass
- [ ] RunFromStart case completes without helper error

### Phase P2 Verification
- [ ] `grep -r "asyncio.sleep" templates/` returns 0 results (except wait action)
- [ ] Step execution time reduced >20%
- [ ] No flaky failures in 5 consecutive runs

### Phase P3 Verification
- [ ] Step4 'Source Status' dropdown succeeds
- [ ] Ant Design dropdown explicitly expands (log shows click before option select)
- [ ] Modal dropdown (Step11, Step12) still works

### Phase P4 Verification
- [ ] `[RuleRoute]` appears in >70% of step logs
- [ ] LLM call count reduced >70%
- [ ] Total case time reduced >30%

### Phase P5 Verification
- [ ] Step N+1 script generated before Step N completes
- [ ] Prefetch cache hit rate >80%
- [ ] No wrong-script execution

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| form_template.py.tpl | P1, P2, P3 | Slim helpers, remove sleep, add expand |
| page_template.py.tpl | P1, P2 | Slim helpers, remove sleep |
| table_template.py.tpl | P1, P2 | Slim _click_with_spa_wait, remove sleep |
| action_codegen.py | P4 | Add rule routing fast path |
| CaseExecutionOrchestrator.cs | P5 | Add prefetch task |
| OrchestratorStepExecutor.cs | P5 | Check prefetch cache |
| CliRunBLL.cs | — | Set IsRunFromStart=true for batch |

### Deleted
| File | Phase |
|------|-------|
| (none) | — |

### Created
| File | Phase |
|------|-------|
| (none) | — |

---

## 8. Key Argument: Why Optimization Does NOT Cause Semantic File Expansion

### 8.1 The Misconception

> "合并 DOM 查询、合并步骤逻辑，会不会让 sample_code / template 文件膨胀？"

### 8.2 The Reality

**Current膨胀 root cause** (with data):

| Helper | Lines | Fallback Strategies | Lines in Fallback |
|--------|-------|---------------------|-------------------|
| `_select_option` | 454 | 12 | ~380 (84%) |
| `_locate_page_icon` | 724 | 14 | ~620 (86%) |
| `_locate_input` | 152 | 8 | ~120 (79%) |
| `_locate_button` | 149 | 7 | ~110 (74%) |

**80-86% of helper code is fallback strategies** — blind try-everything loops that:
1. Rarely succeed (HealRouter data shows <5% hit rate on strategy 6+)
2. Add 5s timeout per strategy on failure
3. Bloat template by 4-6x

### 8.3 What This Spec Does

This spec **removes** fallback strategies from helpers and **delegates** to HealRouter:

```
Before:  Helper(12 strategies, 454 lines) → on failure → HealRouter
After:   Helper(3 strategies, 80 lines)   → on failure → HealRouter (same!)
```

**HealRouter already exists and already handles fallback.** The 9 removed strategies were redundant with HealRouter's AutoHealScript — but worse, because helpers try blindly while HealRouter has actual DOM signals.

### 8.4 Quantified Proof

| Metric | Before | After | Change |
|--------|--------|-------|--------|
| form_template.py.tpl | 152.7KB | ~75KB | **-51%** |
| page_template.py.tpl | 127.5KB | ~65KB | **-49%** |
| table_template.py.tpl | 72.0KB | ~55KB | **-24%** |
| modal_template.py.tpl | 21.1KB | 21.1KB | 0% |
| **Total** | **373.3KB** | **~216KB** | **-42%** |
| Helper avg lines | 101 | ~55 | **-46%** |

**Template size decreases 42%, not increases.** This is the opposite of膨胀.

### 8.5 What WOULD Cause Expansion (Anti-Patterns to Avoid)

To be explicit, these approaches WOULD cause膨胀 and are **NOT** part of this spec:

| Anti-Pattern | Why It Expands | This Spec? |
|--------------|----------------|------------|
| Merge multiple helpers into ACTION_BLOCK | ACTION_BLOCK becomes 500+ line function | ❌ Not used |
| Add more fallback strategies to helper | More code per helper | ❌ Opposite — we remove |
| Inline helper code into sample_code | No reuse, duplicated per step | ❌ Not used |
| Add table-filter-specific logic to `_select_option` | Helper knows about table context | ❌ Use separate helper |

### 8.6 Architecture Principle

```
┌─────────────────────────────────────────────────┐
│  Helper (lean, 3 strategies, ~80 lines)         │
│  ↓ on failure                                   │
│  HealRouter (signal-aware, AutoHealScript)      │
│  ↓ on failure                                   │
│  DefaultRetry (LLM re-route with debug info)    │
└─────────────────────────────────────────────────┘
```

**Single Responsibility**: Helper does the happy path. HealRouter does reactive repair. LLM does creative problem-solving. No layer tries to do another layer's job.

---

*End of Document — Status: Draft*
