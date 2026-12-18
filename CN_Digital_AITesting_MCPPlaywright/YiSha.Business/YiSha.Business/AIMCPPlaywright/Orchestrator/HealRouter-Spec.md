# HealRouter — Unified Self-Healing Dispatcher Spec

> Version: 1.0 | Date: 2026-07-01 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

Today there are **two isolated self-healing paths**, each blind to the other:

| Path | Trigger | What It Heals | What It Misses |
|------|---------|---------------|----------------|
| **AutoHeal** ([OrchestratorStepExecutor.cs:1185](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs#L1185)) | Step execute failed → retry once | Script-level defects: dropdown closed, skeleton visible, label mismatch | **Routing errors** — always regenerates Playwright script via `GeneratePlaywrightScript`, never re-routes via `RouteViaLlmAsync` |
| **LMSL** ([OrchestratorStepExecutor.cs:BuildSemanticMemoryJsonAsync](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs#L186)) | Next run's LLM routing | Context routing errors (e.g. Confirm button → modal not form) | **Same-run healing** — requires a failed Run #1 to populate DB before Run #2 can self-heal |

**The gap**: `audit_dom` already collects rich diagnostics (modals / buttons / dropdowns / skeleton / table_headers / menu_items), but the current code **hardcodes** AutoHeal as the only same-run healing path. When the root cause is a **routing error** (e.g. Step9 Confirm button routed to `form` but actually in `.ant-modal-footer`), AutoHeal regenerates a form-scoped script 3 times and never recovers — because the script generator inherits the wrong context.

### 1.2 Why Change

**Quantified impact** (from 2026-07-01 monitoring session):

- Step9 "Click Confirm button" failed 3 consecutive retries × 40s timeout = **2 minutes wasted per case**
- Root cause: `audit_dom` summary clearly shows `modals: [{selector: '.ant-modal-wrap', buttons: ['Confirm','Cancel']}]`, but AutoHeal ignores this signal and keeps generating form-scoped scripts
- LMSL can fix this on Run #2, but **Run #1 is doomed to fail** — unacceptable for CI/CD pipelines

**Core insight (from user)**: `audit_dom` information is sufficient to decide WHICH heal path to take. The system should not blindly trigger AutoHeal or LMSL — it should **classify the failure** and dispatch to the right healer.

### 1.3 Target State

```
Step Failed
    │
    ▼
audit_dom 采集 DOM 诊断
    │
    ▼
┌─────────────────────────────────────┐
│  HealRouter (新诊断分类器)           │
│  Analyze audit_dom summary          │
│  → Classify failure root cause      │
└──────────────┬──────────────────────┘
               │
    ┌──────────┼──────────┬───────────────┐
    ▼          ▼          ▼               ▼
┌────────┐ ┌────────┐ ┌─────────────┐ ┌────────┐
│AutoHeal│ │LMSL    │ │AutoHeal     │ │Default │
│Script  │ │ReRoute │ │LabelReplace │ │Retry   │
│(state) │ │(context)│ │(semantic)   │ │(LLM)   │
└────────┘ └────────┘ └─────────────┘ └────────┘
```

**HealRouter** sits between audit_dom collection and the heal dispatch. It classifies the failure into one of 4 strategies based on audit_dom signals, enabling **same-run routing self-heal** (the "iron palm water skimming" goal — step-by-step pass without a second run).

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|---------------------|
| 1 | OrchestratorStepExecutor.cs | 1153 | AutoHeal retry entry — calls `McpAuditDom` then `GeneratePlaywrightScript` | **Inject HealRouter** between audit_dom and script generation |
| 2 | OrchestratorStepExecutor.cs | 1828 | `ExtractAuditClueForRetry` — extracts text clue from summary | **Refactor** into HealRouter classifier (reuse logic) |
| 3 | OrchestratorStepExecutor.cs | 1948 | `BuildMandatoryPreambleFromAuditClue` — builds preamble script | **Keep** — invoked by AutoHeal-Script path only |
| 4 | OrchestratorStepExecutor.cs | 670 | `RouteViaLlmAsync` — LLM routing (with LMSL memory) | **Reuse** — invoked by LMSL-ReRoute path |
| 5 | OrchestratorStepExecutor.cs | 186 | `BuildSemanticMemoryJsonAsync` — reads AuditDom from DB | **Extend** — add overload that accepts inline summary (same-run) |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | /api/auditdom/record | POST | AuditDomRecordController | Write AuditDom (unchanged) |
| 2 | MCP: audit_dom | tool | playwright_tools.py | Collect DOM (unchanged) |

### 2.3 Frontend Consumers

None — HealRouter is pure backend orchestration logic.

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | tests/test_heal_router.py (new) | Unit test classifier decisions |
| 2 | tests/test_modal_executor.py | Verify LMSL-ReRoute path integration |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: HealRouter Classifier — Diagnostic-Only (P0)

**Goal**: Create HealRouter that classifies failure cause from audit_dom summary, without changing existing heal flow.

**Changes**:
| File | Change |
|------|--------|
| `Orchestrator/HealRouter.cs` (new) | Create `HealRouter.Classify(summary, stepAction, errorMsg) → HealStrategy` |
| `Orchestrator/OrchestratorStepExecutor.cs` | Log classification result at line 1153, but still call existing AutoHeal path |

**HealStrategy enum**:
```csharp
public enum HealStrategy
{
    AutoHealScript,     // dropdown closed / skeleton visible / spinner — preamble fix
    AutoHealLabel,      // actual_label mismatch — replace label and retry
    LmslReRoute,        // modals exist + target button in modal footer — re-route context
    DefaultRetry        // fallback — LLM regenerate script
}
```

**Classification rules** (the "judgment criteria" collected from audit_dom):

| audit_dom Signal | HealStrategy | Rationale |
|------------------|--------------|-----------|
| `modals` non-empty AND step target is generic button (Confirm/Cancel/OK/Submit/Save/Delete) AND button text not found in `forms[].buttons` | **LmslReRoute** | Button is in modal footer, not form — context routing error |
| `selectors.el-select > 0 AND selectors.el-select-dropdown == 0` | **AutoHealScript** | Dropdown closed — needs click to expand |
| `selectors.ant-select > 0 AND selectors.ant-select-dropdown == 0` | **AutoHealScript** | Dropdown closed — needs click to expand |
| `selectors.skeleton-box > 0` | **AutoHealScript** | Page not loaded — wait for skeleton |
| `selectors.ms-Spinner > 0` | **AutoHealScript** | Page loading — wait for spinner |
| `selectors.ant-modal > 0` AND target not in modal (blocking popup) | **AutoHealScript** | Dismiss blocking modal, then retry |
| `exploration_trail.actual_label` != original label | **AutoHealLabel** | Label mismatch — use real label |
| `selectors` shows no table AND step is `table_*` | **AutoHealScript** | Table not rendered — wait |
| `menu_items` does not contain target AND step is navigate | **LmslReRoute** | Wrong page — re-route |
| None of above | **DefaultRetry** | Unknown — LLM regenerate |

**Verification**:
- [ ] HealRouter.Classify returns correct strategy for each signal type
- [ ] 10+ unit tests covering all classification rules
- [ ] Existing AutoHeal flow unchanged (log-only mode)

**Rollback**: Delete HealRouter.cs, remove log line — zero impact.

**RunFromStart Impact**: ✅ None — diagnostic only.

---

### Phase P2: Dispatch to AutoHeal-Script / AutoHeal-Label (P1)

**Goal**: HealRouter dispatches to the two AutoHeal variants (existing logic, just routed).

**Changes**:
| File | Change |
|------|--------|
| `Orchestrator/OrchestratorStepExecutor.cs` | At line 1185, replace direct `GeneratePlaywrightScript` with HealRouter dispatch: AutoHealScript → existing path with preamble; AutoHealLabel → existing label-replace path |

**Verification**:
- [ ] AutoHealScript path still works for dropdown/skeleton scenarios
- [ ] AutoHealLabel path still works for label mismatch
- [ ] No regression in existing AutoHeal test cases

**Rollback**: Revert dispatch to direct GeneratePlaywrightScript call.

**RunFromStart Impact**: ⚠️ Low — same heal actions, just routed decision.

---

### Phase P3: LMSL Same-Run ReRoute — The "Iron Palm" (P0)

**Goal**: When HealRouter classifies as `LmslReRoute`, re-invoke `RouteViaLlmAsync` with the **inline audit_dom summary** injected as semantic memory (no DB round-trip — same-run healing).

**Changes**:
| File | Change |
|------|--------|
| `Orchestrator/OrchestratorStepExecutor.cs` | Add `LmslReRoute` branch: build inline memory JSON from current audit_dom summary, call `RouteViaLlmAsync` with `semanticMemoryJson` param, then execute via structured_intent_executor |
| `Orchestrator/OrchestratorToolRouter.cs` | `BuildUserPrompt` already accepts `semanticMemoryJson` — no change needed (P0-LMSL already shipped) |

**Key difference from cross-run LMSL**:
- Cross-run LMSL (Phase P0-LMSL, already shipped): reads AuditDom from DB → next run's routing
- **Same-run LMSL-ReRoute (this phase)**: uses **current run's** audit_dom summary → immediate re-route within same retry

**Flow**:
```
Step9 failed (context=form, Confirm not found)
    │
    ▼
audit_dom → summary.modals = [{selector: '.ant-modal-wrap', buttons: ['Confirm']}]
    │
    ▼
HealRouter.Classify → LmslReRoute
    │  (modals exist + Confirm is generic button + Confirm not in forms)
    ▼
Build inline memory: { modals: [...], route_hint: "context=modal" }
    │
    ▼
RouteViaLlmAsync(step.Action, ..., semanticMemoryJson=inline_memory)
    │
    ▼
LLM sees modals → routes context=modal → ModalExecutor
    │
    ▼
ModalExecutor finds Confirm in .ant-modal-footer → passed ✓
```

**Verification**:
- [ ] Step9 "Click Confirm" heals in same run (no Run #2 needed)
- [ ] LMSL-ReRoute produces context=modal when modals signal present
- [ ] Fallback to DefaultRetry if re-route also fails
- [ ] No infinite loop (max 1 re-route per step)

**Rollback**: Disable LmslReRoute branch → falls back to DefaultRetry.

**RunFromStart Impact**: ⚠️ Medium — new heal path, but fallback exists.

---

### Phase P4: Telemetry & Tuning (P2)

**Goal**: Log HealRouter decisions for analytics; tune classification rules based on real data.

**Changes**:
| File | Change |
|------|--------|
| `Orchestrator/HealRouter.cs` | Emit structured log: `{strategy, signal, step, caseId, outcome}` |
| `Orchestrator/OrchestratorStepExecutor.cs` | Record heal outcome (passed/failed) per strategy |

**Verification**:
- [ ] Logs sufficient to compute heal success rate per strategy
- [ ] Can identify misclassifications (e.g. LmslReRoute triggered but AutoHealScript was correct)

**Rollback**: Remove logging — no functional impact.

**RunFromStart Impact**: ✅ None — observability only.

---

## 4. Execution Order & Dependencies

```
Phase P1 ──────→ Phase P2 ──────→ Phase P3
(Classifier)    (AutoHeal dispatch)   (LMSL same-run)
  (can test)      (depends on P1)      (depends on P1)
                                           │
                                           ▼
                                       Phase P4
                                       (Telemetry)
```

- **P1 is the foundation** — classifier must exist before any dispatch
- **P2 and P3 both depend on P1** but are independent of each other
- **P3 is the strategic prize** — enables "step-by-step pass" same-run healing
- **P4 is observability** — can ship anytime after P1

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Classification rules too aggressive | Log-only mode first, tune rules from real data | Delete file | 🟢 |
| P2 | AutoHeal dispatch regression | Keep existing GeneratePlaywrightScript as DefaultRetry fallback | Revert dispatch | 🟡 |
| P3 | Re-route infinite loop | Max 1 re-route per step; fallback to DefaultRetry | Disable branch | 🟡 |
| P3 | Re-route produces same wrong context | Compare new route result with original; if same context, skip to DefaultRetry | Same as above | 🟡 |
| P4 | Log volume increase | Sample 10% if needed | Remove logging | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] HealRouter.Classify returns AutoHealScript for dropdown-closed signal
- [ ] HealRouter.Classify returns AutoHealScript for skeleton-visible signal
- [ ] HealRouter.Classify returns LmslReRoute when modals exist + generic button target
- [ ] HealRouter.Classify returns AutoHealLabel when actual_label != original
- [ ] HealRouter.Classify returns DefaultRetry for unknown signals
- [ ] 10+ unit tests pass

### Phase P2 Verification
- [ ] Existing dropdown-closed scenario still heals via AutoHealScript
- [ ] Existing skeleton-visible scenario still heals via AutoHealScript
- [ ] Label-mismatch scenario still heals via AutoHealLabel
- [ ] No regression in modal_executor unit tests

### Phase P3 Verification
- [ ] Step9 "Click Confirm" heals in **same run** (the iron palm test)
- [ ] Re-route produces context=modal when modals signal present
- [ ] Max 1 re-route per step (no infinite loop)
- [ ] Fallback to DefaultRetry if re-route fails
- [ ] RunFromStart end-to-end: Step1-9 all pass in single run

### Phase P4 Verification
- [ ] Heal decision logs include strategy + signal + outcome
- [ ] Can compute heal success rate per strategy from logs

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| Orchestrator/OrchestratorStepExecutor.cs | P1 | Add classification log |
| Orchestrator/OrchestratorStepExecutor.cs | P2 | Replace direct GeneratePlaywrightScript with HealRouter dispatch |
| Orchestrator/OrchestratorStepExecutor.cs | P3 | Add LmslReRoute branch |
| Orchestrator/OrchestratorStepExecutor.cs | P4 | Add outcome logging |

### Deleted
| File | Phase |
|------|-------|
| (none) | |

### Created
| File | Phase |
|------|-------|
| Orchestrator/HealRouter.cs | P0 |
| Orchestrator/HealSignal.cs | P0 |
| tests/test_heal_router.py (or .cs) | P1 |

---

## 8. Phase P0: Pre-Step DOM Signal Collection (Critical Foundation)

> Status: Approved 2026-07-01
> Insight source: User review — audit_dom is currently fail-after only, but HealRouter's LmslReRoute decision needs the DOM state **before** step execution.

### 8.1 Problem Recap

Current audit_dom call sites:

| Timing | Caller | Purpose | State Captured |
|--------|--------|---------|----------------|
| After step success | `McpVerifyPage` (P1-VerifyGate, line 1575) | Verify page correctness + write DB | ✅ Correct post-step state (== next step's pre-state) |
| After step failure | `McpAuditDom` (AutoHeal, line 1153) | Diagnose failure + write DB | ⚠️ **Error state** — wrong page for navigation failures |

**Gap**: When Step N+1 fails due to routing error (e.g. navigate to wrong page, or Confirm button in modal), the AutoHeal-path audit_dom sees the **error state**, not the state HealRouter needs to decide. For navigation routing errors, the error page may have no modal at all — defeating the classification rule.

### 8.2 Solution: In-Memory HealSignal (No New Table)

**Decision**: Do NOT create a new table. Use **in-memory signal** passed between steps.

**Rationale**:
- HealRouter is a **same-run** decision — use-once, discard, no cross-run persistence needed
- Cross-run memory already served by `AuditDomRecordEntity` (fail-after full snapshot, with StepNo + SnapshotJson)
- In-memory transfer = zero DB overhead, < 1ms decision time
- Avoid polluting existing table semantics (AuditDomRecordEntity stays "fail-after full snapshot")

### 8.3 HealSignal Schema (Simplified — Collection Budget < 200ms)

```csharp
public class HealSignal
{
    public bool HasModal { get; set; }
    public List<string> ModalButtons { get; set; }   // buttons inside visible modals (max 10)
    public bool HasForm { get; set; }
    public List<string> FormButtons { get; set; }    // buttons inside forms (max 10)
    public int AntSelectCount { get; set; }
    public int AntSelectDropdownOpenCount { get; set; }
    public int ElSelectCount { get; set; }
    public int ElSelectDropdownOpenCount { get; set; }
    public int SkeletonCount { get; set; }
    public int SpinnerCount { get; set; }
    public int TableCount { get; set; }
    public List<string> MenuItems { get; set; }       // visible menu texts (max 10)
    public List<string> VisibleButtons { get; set; }  // all visible button texts (max 20)
    public string PageUrl { get; set; }
    public DateTime CapturedAt { get; set; }
}
```

**Size**: typically < 1 KB. **Collection cost**: < 200 ms (single JS eval, no DB write).

### 8.4 Collection Strategy — Reuse Verify Snapshot + Edge Cases

```
Step N execute → success
   │
   ▼
McpVerifyPage (existing) → audit_dom summary
   │
   ▼
ExtractHealSignal(summary) → _lastStepHealSignal  (in-memory, same run only)
   │
   ▼
Step N+1 execute → failed
   │
   ▼
HealRouter.Classify(_lastStepHealSignal, step.Action, errorMsg) → strategy
```

**Edge cases**:

| Scenario | Handling |
|----------|----------|
| Step 1 (no prior verify) | Quick `McpCollectHealSignal` call before step execute (< 200 ms) |
| Prior step verify failed (case aborted) | `_lastStepHealSignal = null` → HealRouter falls back to DefaultRetry |
| Prior step success but verify skipped | `_lastStepHealSignal = null` → DefaultRetry |
| Cross-run (next run's pre-route LMSL) | Use existing AuditDomRecordEntity from DB (unchanged) |

### 8.5 MCP Tool Addition

Add a lightweight MCP tool `collect_heal_signal` (distinct from full `audit_dom`):

| Aspect | `audit_dom` (existing) | `collect_heal_signal` (new) |
|--------|------------------------|------------------------------|
| Purpose | Fail-after diagnosis + DB write | Pre-step routing decision |
| Collection | Full snapshot (modals/forms/tables/buttons/dropdowns/toolbar_icons/menu_items...) | **Simplified** — only HealSignal fields |
| DB write | ✅ AuditDomRecordEntity | ❌ None (in-memory only) |
| Cost | 1-2 s | < 200 ms |
| Caller | AutoHeal path | Step pre-execute / verify reuse |

**Why a separate tool instead of reusing audit_dom**:
- `audit_dom` writes to DB and collects full snapshot (heavyweight)
- `collect_heal_signal` is read-only, in-memory, minimal fields
- Keeps concerns separated; no risk of double-writing DB

### 8.6 HealRouter Classification Rules (Updated with HealSignal)

| HealSignal Field | Condition | HealStrategy | Rationale |
|------------------|-----------|--------------|-----------|
| `HasModal` + `ModalButtons` | HasModal=true AND target is generic button (Confirm/Cancel/OK/Submit/Save/Delete) AND target NOT in FormButtons | **LmslReRoute** | Button in modal footer, not form — context routing error |
| `AntSelectCount` / `AntSelectDropdownOpenCount` | AntSelectCount>0 AND AntSelectDropdownOpenCount=0 | **AutoHealScript** | Dropdown closed — click to expand |
| `ElSelectCount` / `ElSelectDropdownOpenCount` | ElSelectCount>0 AND ElSelectDropdownOpenCount=0 | **AutoHealScript** | Dropdown closed — click to expand |
| `SkeletonCount` | > 0 | **AutoHealScript** | Page not loaded — wait for skeleton |
| `SpinnerCount` | > 0 | **AutoHealScript** | Loading — wait for spinner |
| `MenuItems` + step is navigate | Target menu NOT in MenuItems | **LmslReRoute** | Navigation routing error — wrong page |
| `TableCount` + step is `table_*` | TableCount=0 | **AutoHealScript** | Table not rendered — wait |
| (none match) | — | **DefaultRetry** | Fallback — LLM regenerate script |

### 8.7 P0 Phase Plan

**Goal**: Collect pre-step HealSignal in memory; expose to HealRouter (P1).

**Changes**:
| File | Change |
|------|--------|
| `Orchestrator/HealSignal.cs` (new) | Define HealSignal class + ExtractHealSignal(audit_summary) helper |
| `Orchestrator/OrchestratorStepExecutor.cs` | (1) Store `_lastStepHealSignal` field; (2) After McpVerifyPage success, call ExtractHealSignal and store; (3) Before Step 1 execute, call McpCollectHealSignal |
| `CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/playwright_tools.py` | Add `collect_heal_signal` MCP tool (simplified JS eval, no DB) |

**Verification**:
- [ ] `_lastStepHealSignal` populated after each step success
- [ ] Step 1 has HealSignal populated via quick pre-collect
- [ ] No DB writes from `collect_heal_signal`
- [ ] Collection time < 300 ms (relaxed from 200 ms to absorb cold start)

**Rollback**: Remove `_lastStepHealSignal` field + collect_heal_signal tool — zero downstream impact.

**RunFromStart Impact**: ✅ None — additive in-memory state, no existing flow changed.

---

## 9. Revised Phase Order

```
Phase P0 ──────→ Phase P1 ──────→ Phase P2 ──────→ Phase P3
(HealSignal     (HealRouter      (AutoHeal         (LMSL Same-Run
 collection)    classifier)       dispatch)         ReRoute — iron palm)
  (foundation)   (depends P0)     (depends P1)      (depends P1)
                                                       │
                                                       ▼
                                                   Phase P4
                                                   (Telemetry)
```

- **P0 is now the foundation** — without pre-step signal, HealRouter cannot make routing-error decisions
- P1, P2, P3 sequence unchanged but all depend on P0
- P3 remains the strategic prize — "iron palm water skimming" same-run pass

---

*End of Document — Status: Draft (P0 added)*
