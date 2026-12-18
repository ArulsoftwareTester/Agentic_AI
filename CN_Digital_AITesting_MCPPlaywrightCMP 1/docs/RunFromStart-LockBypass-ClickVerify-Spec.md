# RunFromStart Lock Bypass & Click Verification Spec

> Version: 1.0 | Date: 2026-06-20 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

Two critical bugs cause RunFromStart to silently use stale locked scripts and pass steps without actual navigation:

**Bug A — RunFromStart may execute locked scripts**

- [CaseExecutionOrchestrator.cs L433](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/CaseExecutionOrchestrator.cs#L433): `runMode == "start"` correctly forces `RouteType.AIRoute`
- [OrchestratorPhaseExecutor.cs L210-240](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorPhaseExecutor.cs#L210): AIRoute branch does NOT call `PopulateLockedStepScriptsAsync` (correct)
- **BUT** [OrchestratorStepParser.cs L22](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepParser.cs#L22): `LockedStepScript = s["lockedStepScript"]?.Value<string>() ?? ""` blindly parses `lockedStepScript` from JSON
- [OrchestratorStepExecutor.cs L369](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs#L369): `if (!string.IsNullOrEmpty(step.LockedStepScript))` uses it WITHOUT checking runMode
- **Gap**: If `testStepComplete` JSON (from DB or standardization) contains `lockedStepScript` field, RunFromStart silently executes locked scripts. No defense-in-depth.

**Bug B — Empty span click returns passed without URL change**

Log evidence (2026-06-20 08:31:58):
```
脚本执行结果：{"status": "passed", "clicked_link": {"text": "", "tag": "span", "href": "", "selector": "span"}}
```
- No `nav_transition` field in response → either stale locked script or MCP server not restarted
- [table_executor.py L208-260](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py#L208): `_find_clickable_link` Priority 4 fallback matches empty `<span>` (selector="span")
- [table_executor.py L499-504](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py#L499): Latest code returns `warning` when URL unchanged, but log shows `passed` → stale script or MCP not restarted
- **Gap**: No simple verification at the executor contract level — a click that doesn't navigate can still return `passed`

### 1.2 Why Change

| Issue | Impact | Frequency |
|-------|--------|-----------|
| A (locked script in RunFromStart) | RunFromStart semantics violated; stale scripts mask real bugs; defeats "re-standardize all steps" purpose | Intermittent — depends on DB state |
| B (empty span passes) | Step 4 reports success but URL unchanged; downstream steps fail on wrong page; 100-round monitoring cannot detect it | Every run with empty span fallback |

### 1.3 Target State

After this spec:
- RunFromStart (`runMode == "start"`) **guarantees** zero locked script execution, enforced at 3 layers
- Any `click` action with `wait_navigation=True` that doesn't change URL returns `warning` (not `passed`), with `nav_transition` field always present
- Empty-text elements are never selected as clickable links

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|---------------------|
| 1 | `OrchestratorStepParser.cs` | L22 | Parses `lockedStepScript` from JSON | P0: Strip field when runMode==start |
| 2 | `OrchestratorStepExecutor.cs` | L369 | Uses `step.LockedStepScript` if non-empty | P0: Add runMode guard |
| 3 | `CaseExecutionOrchestrator.cs` | L433 | Forces AIRoute for runMode==start | Keep (already correct) |
| 4 | `OrchestratorPhaseExecutor.cs` | L210 | AIRoute skips PopulateLockedStepScripts | Keep (already correct) |

### 2.2 MCP Server (Python)

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|---------------------|
| 1 | `table_executor.py` | L208 | `_find_clickable_link` Priority 4 fallback | P0: Reject empty-text elements |
| 2 | `table_executor.py` | L499 | Returns warning if URL unchanged | P0: Enforce nav_transition always present |
| 3 | `page_executor.py` | L208 | Duplicate of table_executor | P0: Sync changes |
| 4 | `table_executor.py` | L481 | `_find_clickable_link` call site | P1: Add post-click assertion |

### 2.3 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `tests/test_nvr_extensibility.py` | Add test: runMode==start strips lockedStepScript |
| 2 | `tests/test_nvr_extensibility.py` | Add test: empty-text span not selected as link |
| 3 | `tests/test_nvr_extensibility.py` | Add test: nav_transition always present in click link response |

---

## 3. Phased Migration Plan

### Phase P0: RunFromStart Lock Bypass Guard (Critical)

**Goal**: Guarantee RunFromStart never executes locked scripts, with defense-in-depth at 3 layers.

**Changes**:

| File | Change |
|------|--------|
| `OrchestratorStepExecutor.cs` L369 | Add `runMode` parameter; when `runMode == "start"`, skip locked script even if `step.LockedStepScript` is non-empty. Log warning. |
| `OrchestratorStepParser.cs` L22 | Add `stripLockedScript` parameter; when true (RunFromStart), set `LockedStepScript = ""` regardless of JSON content |
| `CaseExecutionOrchestrator.cs` L221 | Pass `runMode` to `ParseStandardizedSteps` call |

**Verification**:
- [ ] RunFromStart with DB containing lockedStepScript in testStepComplete → step executes via MCP/LLM, not locked
- [ ] Log shows `[StepExecutor] runGuid=X, StepN: RunFromStart mode, ignoring locked script`
- [ ] RunStandard still uses locked scripts when available

**Rollback**: Revert 3-file change (additive guard, no schema change)

**RunFromStart Impact**: ✅ None — strengthens existing intent

---

### Phase P1: Click Verification Contract (Critical)

**Goal**: Any click action with `wait_navigation=True` must include `nav_transition` field; empty-text elements never selected as links.

**Changes**:

| File | Change |
|------|--------|
| `table_executor.py` L208-260 | Priority 4: skip elements where `inner_text.strip() == ""` (already partially done, but enforce earlier) |
| `table_executor.py` L499-504 | Always include `nav_transition` in response JSON, even on failure. If `changed == False`, return `warning` (not `passed`) |
| `page_executor.py` L208-260 | Sync identical changes |
| `table_executor.py` L481 | After `_find_clickable_link`, if selector is `"span"` and text is empty, return `failed` with diagnostic |

**Verification**:
- [ ] Click on empty span → returns `failed` with error "No clickable link with text found in cell"
- [ ] Click on real link with URL change → returns `passed` with `nav_transition.changed == true`
- [ ] Click on real link without URL change → returns `warning` with `nav_transition.changed == false`
- [ ] `nav_transition` field always present when `wait_navigation=True`

**Rollback**: Revert executor changes (additive field, no contract break)

**RunFromStart Impact**: ✅ None — improves detection

---

### Phase P2: MCP Server Restart Protocol (Medium)

**Goal**: Ensure MCP server runs latest code after executor changes.

**Changes**:

| File | Change |
|------|--------|
| `monitor-100rounds.ps1` | Add pre-check: verify `nav_transition` appears in recent click_link responses; alert if missing (stale code) |

**Verification**:
- [ ] After restart, click link responses include `nav_transition` field
- [ ] Monitor alerts if `nav_transition` absent for 3 consecutive click_link steps

**Rollback**: Remove pre-check (monitoring only)

**RunFromStart Impact**: ✅ None

---

## 4. Execution Order & Dependencies

```
Phase P0 (Lock Bypass) ──────→ Phase P2 (Restart Protocol)
                                      ↑
Phase P1 (Click Verify) ──────────────┘
                              (P1 requires restart to take effect)
```

P0 and P1 can be developed in parallel, but P1 requires MCP server restart to activate.

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P0 | runMode not propagated to StepExecutor | Pass via method parameter, not global state | Revert 3 files | 🟢 |
| P0 | ParseStandardizedSteps signature change | Add optional param with default false | Revert 1 file | 🟢 |
| P1 | Empty span rejection breaks valid hover-link cases | Only reject when text is empty AND tag is span/div | Revert executor | 🟡 |
| P1 | warning status not handled by Orchestrator | OrchestratorStepExecutor already handles warning (retry) | Revert executor | 🟡 |
| P2 | False positive monitor alerts | Tune threshold to 3 consecutive misses | Remove check | 🟢 |

---

## 6. Verification Checklist

### Phase P0 Verification
- [ ] Unit test: `ParseStandardizedSteps(json, stripLockedScript=true)` returns empty `LockedStepScript`
- [ ] Unit test: `ParseStandardizedSteps(json, stripLockedScript=false)` preserves `LockedStepScript`
- [ ] Integration: RunFromStart log shows "ignoring locked script" when DB has lockedStepScript
- [ ] Integration: RunStandard still uses locked scripts

### Phase P1 Verification
- [ ] Unit test: `_find_clickable_link` returns None for empty-text span
- [ ] Unit test: click link response always includes `nav_transition` when `wait_navigation=True`
- [ ] Unit test: URL unchanged → status is `warning` (not `passed`)
- [ ] Integration: Step 4 click link with URL change → `passed` + `nav_transition.changed=true`

### Phase P2 Verification
- [ ] Monitor detects stale MCP server (no `nav_transition` in responses)
- [ ] Monitor alerts within 3 rounds of stale code

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `OrchestratorStepExecutor.cs` | P0 | Add runMode guard |
| `OrchestratorStepParser.cs` | P0 | Add stripLockedScript param |
| `CaseExecutionOrchestrator.cs` | P0 | Pass runMode to parser |
| `table_executor.py` | P1 | Enforce nav_transition + reject empty span |
| `page_executor.py` | P1 | Sync changes |
| `monitor-100rounds.ps1` | P2 | Add stale code detection |

### Deleted

| File | Phase |
|------|-------|
| (none) | |

### Created

| File | Phase |
|------|-------|
| (none) | |

---

*End of Document — Status: Draft*
