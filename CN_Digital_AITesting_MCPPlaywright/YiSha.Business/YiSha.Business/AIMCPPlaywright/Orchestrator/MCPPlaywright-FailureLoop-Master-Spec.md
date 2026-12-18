# MCPPlaywright-FailureLoop-Master-Spec

> Version: 2.0 | Date: 2026-07-05 | Status: Approved
> Author: OpenSpec review — replaces v1.0 (which contained incorrect B1 root cause)

---

## 1. Context & Problem

### 1.1 Current State

The failure-handling loop in `OrchestratorStepExecutor.cs` has three disconnected subsystems:

1. **Strict mode retry** (L1574) — when a step fails with `strict mode violation` / `no-navigation warning` / `MCP tool failure` / `false-pass`, it regenerates a script via LLM and retries once. This path **bypasses** `HealRouter.Classify` (L1736).
2. **HealRouter** (L1736) — classifies failure signals into strategies (`AutoHealScript`, `LmslReRoute`, `AutoHealLabel`, `DefaultRetry`). Only invoked after retry failure, not before.
3. **AutoLockHealedStepsAsync** (BatchLockProcessor.cs L531) — promotes healed scripts to locked scripts after 2 successful runs. **Never called by any caller** (dead code).

### 1.2 Why Change — Re-Verified Breakpoints

| # | Breakpoint | Status | Evidence |
|---|-----------|--------|----------|
| B1 | CapabilityGap `project` field inconsistency (pid_xxx vs oneforma) | ✅ **Fixed** | `CapabilityGapBLL.NormalizeProjectKey` (L41-69) converts pid_xxx → project name. DB query confirms all rows have `project=oneforma`. The log string `project=pid_xxx` is the pre-normalize input, not the stored value. |
| B2 | strict mode retry bypasses HealRouter | 🔴 **Unfixed** | L1574 simple retry path; `HealRouter.Classify` only at L1736 (after retry fails). Grep confirms only 1 call site. |
| B3 | cascaded_failure does not trigger early-fail | 🔴 **Unfixed** | L2395-2416 only marks `IsCascadedFailure` on Gap record. Does not influence retry strategy at L1574. |
| B4 | AutoLockHealedStepsAsync is dead code | 🔴 **Unfixed — worse than expected** | Grep `\.AutoLockHealedStepsAsync\(` returns 0 call sites. `ClosedLoopService.cs` L141 only calls `AutoLockPassedStepsAsync`. The entire heal-lock promotion flow is disconnected. |

### 1.3 Target State

```
Step Fails
   ↓
[L1574] ──→ HealRouter.Classify ──→ strategy?
              ↓                       ↓
          [cascaded?]            [AutoHealScript / LmslReRoute / ...]
              ↓                       ↓
          fail fast             heal + retry once
          (skip retry)               ↓
                              success?
                                 ↓ yes
                          [collect healedStepNos]
                                 ↓
                          [end of case]
                                 ↓
                  ClosedLoopService → AutoLockPassedStepsAsync
                                   → AutoLockHealedStepsAsync (NEW CALL)
```

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|---------------------|
| 1 | `OrchestratorStepExecutor.cs` | L1574 | strict mode retry entry | **B2/B3**: inject HealRouter.Classify + cascaded check before retry |
| 2 | `OrchestratorStepExecutor.cs` | L1736 | HealRouter.Classify call (post-retry) | Keep — secondary fallback after retry fails |
| 3 | `OrchestratorStepExecutor.cs` | L1979 | `retryStatus == "success"` branch | **B4**: collect stepNo into `_healedStepNos` |
| 4 | `OrchestratorStepExecutor.cs` | L2395-2416 | cascaded_failure marking | **B3**: extract to helper, also call from L1574 |
| 5 | `ClosedLoopService.cs` | L141 | AutoLockPassedStepsAsync call | **B4**: add AutoLockHealedStepsAsync call after |
| 6 | `BatchLockProcessor.cs` | L531 | AutoLockHealedStepsAsync definition | No change — already implemented |
| 7 | `IBatchLockProcessor.cs` | L23 | interface method | No change |
| 8 | `CaseExecutionOrchestrator.cs` | (TBD) | case-level orchestrator | Pass `_healedStepNos` to ClosedLoopService |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/capabilitygap/list` | GET | TestCaseController | Query Gap records (used for verification) |
| 2 | `/Cli/Run` | POST | CliController | Trigger batch run (used for verification) |

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | `TroubleShootSOP.tsx` | (new) | Display SOP + breakpoint status | Update breakpoint status table after each phase |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | (manual) | Run case cc194877 — verify B2 HealRouter log appears |
| 2 | (manual) | Run case with cascaded failure — verify B3 skip-retry log appears |
| 3 | (manual) | Run case with strict mode retry success — verify B4 trial record in LockTestCaseQuery table |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: Wire up AutoLockHealedStepsAsync (B4) — Priority P0 Critical

**Goal**: Connect the dead-code `AutoLockHealedStepsAsync` to `ClosedLoopService`, and collect `healedStepNos` from strict mode retry successes.

**Why P0**: This is the simplest fix (just add a call), and it unlocks the entire heal-lock promotion flow that's been broken since inception.

**Changes**:
| File | Line | Change |
|------|------|--------|
| `OrchestratorStepExecutor.cs` | L1979 (retry success branch) | Add `_healedStepNos.Add(step.StepNo)` when retry succeeds |
| `OrchestratorStepExecutor.cs` | (new field) | Add `private readonly List<int> _healedStepNos = new();` |
| `OrchestratorStepExecutor.cs` | (case end) | Expose `_healedStepNos` via property or return value |
| `CaseExecutionOrchestrator.cs` | (case end) | Pass `healedStepNos` to `ClosedLoopService.FinalizeCaseAsync` |
| `ClosedLoopService.cs` | L141 (after AutoLockPassedStepsAsync) | Add `await _batchLockProcessor.AutoLockHealedStepsAsync(testCaseId, suiteId, runGuid, testStepCompleteEncoded, healedStepNos)` |

**Verification**:
- [ ] After a case with strict mode retry success, log shows `[AutoLockHealedStepsAsync] START`
- [ ] `LockTestCaseQuery` table has new row with `LockVersion=1, IsStepLock=false` for retried step
- [ ] After 2nd successful run, row updated to `LockVersion=2, IsStepLock=true`
- [ ] Case without retry-success: no new rows, no errors

**Rollback**: 🟢 Single-commit revert — remove the new call + field. Existing `AutoLockPassedStepsAsync` flow unaffected.

**RunFromStart Impact**: ✅ None — additive only. Existing retry logic unchanged.

---

### Phase P2: Inject HealRouter into strict mode retry (B2) — Priority P1 High

**Goal**: Before strict mode retry at L1574, call `HealRouter.Classify` and route by the returned strategy.

**Why P1**: Unlocks HealRouter rules for all retries. Required before B3 (cascaded check needs HealRouter context).

**Changes**:
| File | Line | Change |
|------|------|--------|
| `OrchestratorStepExecutor.cs` | L1560-1574 (before retry block) | Insert `var healStrategy = HealRouter.Classify(_lastStepHealSignal, step.Action, errorMsg, hintForHeal);` and log `[HealRouter] strategy=xxx` |
| `OrchestratorStepExecutor.cs` | L1574 (retry block) | Branch by `healStrategy`: `AutoHealScript` → existing retry; `LmslReRoute` → invoke LMSL re-route; `DefaultRetry` → existing retry; `FailFast` → skip retry, mark fail |
| `HealRouter.cs` | (existing) | No change — already returns strategy enum |

**Verification**:
- [ ] Strict mode retry failure now logs `[HealRouter] strategy=AutoHealScript` (or other)
- [ ] When modal is open + generic button target, strategy = `LmslReRoute`
- [ ] When skeleton visible, strategy = `AutoHealScript`
- [ ] Unknown signal → `DefaultRetry` (no regression)

**Rollback**: 🟡 Single-file revert — retry path returns to simple LLM regen. HealRouter at L1736 (post-retry) still works.

**RunFromStart Impact**: ⚠️ Retry path now branches by strategy. If HealRouter misclassifies, retry may skip or take wrong branch. Mitigated by `DefaultRetry` fallback.

---

### Phase P3: cascaded_failure early-fail (B3) — Priority P1 High

**Goal**: When Step N fails and its URL equals Step N-1's NVR warning URL, skip retry and fail fast.

**Why P1**: Eliminates useless retries. Depends on P2 (cascaded check should happen inside HealRouter.Classify).

**Changes**:
| File | Line | Change |
|------|------|--------|
| `HealRouter.cs` | (Classify method) | Add cascaded check: if `_caseContext.LastNavWarningStepNo.HasValue && url == _caseContext.LastNavWarningUrlBefore`, return `FailFast` strategy |
| `OrchestratorStepExecutor.cs` | L1574 (after P2 change) | When strategy = `FailFast`, skip retry, log `cascaded failure, skip retry`, mark step as failed with `IsCascadedFailure=true` |
| `OrchestratorStepExecutor.cs` | L2395-2416 (existing cascaded marking) | Keep — defense in depth. P3 check at L1574 is the primary; L2395 is the safety net. |

**Verification**:
- [ ] When Step N URL == Step N-1 NVR URL, log shows `cascaded failure, skip retry`
- [ ] Step N marked as `IsCascadedFailure=true` in Gap record
- [ ] No retry attempted (saves ~30s per cascaded failure)
- [ ] When Step N URL != Step N-1 NVR URL, normal retry proceeds (no regression)

**Rollback**: 🟡 Single-file revert — remove `FailFast` strategy branch in HealRouter. Existing L2395 marking still works.

**RunFromStart Impact**: ⚠️ Some cases that previously retried (and maybe succeeded) will now fail fast. **This is intended** — those retries were useless anyway. But if the URL comparison is too aggressive, valid retries may be skipped. Mitigated by strict `string.Equals(..., OrdinalIgnoreCase)` check.

---

## 4. Execution Order & Dependencies

```
Phase P1 (B4 wire-up) ─────→ Phase P2 (B2 HealRouter inject) ─────→ Phase P3 (B3 cascaded early-fail)
   (independent)                (independent)                          (depends on P2 — uses HealRouter)
```

- **P1 is independent** — can deploy first, verify, then proceed.
- **P2 is independent** — can deploy after P1 (or in parallel if confident).
- **P3 depends on P2** — cascaded check is a new `FailFast` strategy inside `HealRouter.Classify`, so P2 must land first.

**Recommended sequence**: P1 → P2 → P3 (serial, with verification between each).

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | `healedStepNos` may include false positives (steps that would have passed anyway) | Trial-period mechanism in `AutoLockHealedStepsAsync` (LockVersion=1 → 2) acts as 2-run confirmation | 🟢 Single-commit revert | 🟢 Low |
| P2 | HealRouter misclassification causes retry to skip or take wrong branch | `DefaultRetry` fallback for unknown signals; existing L1736 HealRouter call still runs as safety net | 🟡 Single-file revert | 🟡 Medium |
| P3 | URL comparison too aggressive, skips valid retries | Strict `string.Equals(OrdinalIgnoreCase)` check; only triggers when URL exactly matches previous step's NVR URL | 🟡 Single-file revert | 🟡 Medium |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] Code compiles, no warnings related to new field
- [ ] Case without retry-success: `ClosedLoopService` log shows `auto-lock completed` (no error)
- [ ] Case with strict mode retry success: log shows `[AutoLockHealedStepsAsync] START ... healedStepNos=[N]`
- [ ] `LockTestCaseQuery` table has new row: `LockVersion=1, IsStepLock=false` for retried step
- [ ] 2nd successful run: row updated to `LockVersion=2, IsStepLock=true`

### Phase P2 Verification
- [ ] Strict mode retry failure logs `[HealRouter] strategy=xxx`
- [ ] Modal-open + generic-button scenario: strategy = `LmslReRoute`
- [ ] Skeleton-visible scenario: strategy = `AutoHealScript`
- [ ] Unknown signal: strategy = `DefaultRetry` (no regression)
- [ ] No new errors in backend log

### Phase P3 Verification
- [ ] Cascaded failure scenario: log shows `cascaded failure, skip retry`
- [ ] Step marked `IsCascadedFailure=true` in Gap record
- [ ] No retry attempted (timing: case completes ~30s faster)
- [ ] Non-cascaded failure: normal retry proceeds (no regression)

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `OrchestratorStepExecutor.cs` | P1, P2, P3 | Add field, inject HealRouter, add cascaded check |
| `CaseExecutionOrchestrator.cs` | P1 | Pass healedStepNos to ClosedLoopService |
| `ClosedLoopService.cs` | P1 | Add AutoLockHealedStepsAsync call |
| `HealRouter.cs` | P3 | Add cascaded check returning FailFast |

### Deleted
| File | Phase |
|------|-------|
| (none) | — |

### Created
| File | Phase |
|------|-------|
| (none — all changes are edits to existing files) | — |

---

## 8. B1 Clarification — Why It's Marked Fixed

The original v1.0 spec incorrectly diagnosed B1 as "project field inconsistency". Re-verification on 2026-07-05 confirmed:

1. **Log output** shows `project=pid_852574561168793600` — this is the **input** to `CapabilityGapBLL.UpsertAsync`.
2. **DB query** `GET /api/capabilitygap/list?project=oneforma` returns rows with `Project=oneforma` — this is the **stored** value after normalization.
3. `CapabilityGapBLL.NormalizeProjectKey` (L41-69) converts `pid_xxx` → project name via `_projectKeyCache` + `ProjectBLL.GetEntity`.

**Conclusion**: B1 is a logging cosmetic issue, not a data issue. No code change required. The log message in `FailureAnalysisBLL.cs L122` could optionally be updated to log the normalized key, but this is low priority.

---

## 9. Post-Migration: Update SOP Rule

After all phases complete, update `.trae/rules/case-fail-diagnostic-sop.md` breakpoint table:

| # | Breakpoint | Status | Fix |
|---|-----------|--------|-----|
| B1 | CapabilityGap project field inconsistency | ✅ Fixed | Already normalized in BLL |
| B2 | strict mode retry bypasses HealRouter | ✅ Fixed (P2) | HealRouter.Classify injected at L1574 |
| B3 | cascaded_failure does not trigger early-fail | ✅ Fixed (P3) | FailFast strategy in HealRouter |
| B4 | AutoLockHealedStepsAsync is dead code | ✅ Fixed (P1) | Wired up in ClosedLoopService |

Also update `TroubleShootSOP.tsx` Known Breakpoints tab to reflect new statuses.

---

*End of Document — Status: Approved, ready for execution*
