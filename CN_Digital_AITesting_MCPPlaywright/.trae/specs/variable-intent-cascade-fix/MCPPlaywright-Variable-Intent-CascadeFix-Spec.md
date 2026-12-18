# Variable Cascade & Intent Parsing Fix Spec

> Version: 1.0 | Date: 2026-07-06 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

Three independent bugs surfaced during Run Standard of TestCase `956215485303627776` (Suite `951479632161415168`, RunGuid `510fcea9-0537-4597-bbc6-5c37032fbc3f`):

**Bug A — Out variable ResolvedValue mutated on cascade (P0)**
- File: `YiSha.Business/YiSha.Business/AIMCPPlaywright/PreprocessService.cs` L340-355, L468-525
- `ProcessContractsAsync` always calls `ResolveOutVariableAsync` for every Out variable in scope, which regenerates `{timestamp}` via `BuiltinVariableManager.ReplaceBuiltinVariables`, then writes the new value to DB via `SaveResolvedValueAtomic`.
- When a single case with only In variables is run (Run Standard), `PreprocessScopeResolver` cascades the Out-defining case into scope. The Out variable's ResolvedValue is regenerated (timestamp changes from `...37` to `...41`) and persisted, even though the user only intended to read the existing Out value to resolve the In variable.
- Evidence: `Out variable resolved: UserVarName=jb0013, OriginalValue={'HQ Job'-{timestamp}}, ResolvedValue='HQ Job'-1783293641` — value changed between two runs.

**Bug B — Compound step not split + keyboard keyword gap (P1)**
- File: `YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/Prompts/01-StandardizeTestSteps-System.txt` L80
- File: `YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/Prompts/03-McpToolRouter-Agent-System.txt` L38
- Standardization prompt rule 80 requires splitting compound steps, but the example only covers "click menu, then switch tab". The pattern "input X, then click key enter" is not covered, so LLM keeps it as a single step.
- McpToolRouter rule 4 keyword list (`keyboard/键盘/simulate keyboard/press key/按下`) does not include `click key` / `key enter` / `press enter`, so "click key enter" is not routed to `action=keyboard`.
- Evidence: `[ToolRouter-P0A-Verify] step="find 'Search By Project Name' input 'HQ Job'-1783293641, the" | intentHint=NULL` — single compound step, no keyboard action generated.

**Bug C — Single-quote in variable value breaks LLM value parsing (P1)**
- Variable ResolvedValue `'HQ Job'-1783293641` contains single quotes. LLM treats the single quotes as string delimiters, extracts only `HQ Job` as value, and discards `-1783293641` suffix.
- Evidence: Run result JSON shows `"value":"HQ Job"` (correct value should be `'HQ Job'-1783293641`).

**Bug D — Run Standard missing intent_hint (P2, analysis only)**
- File: `YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorPhaseExecutor.cs` L112-171
- `Phase1_ParseStandardizedStepsAsync` only parses TestStepComplete JSON; it does not generate `intent_hint`. intent_hint is generated only in `Phase1_StandardizeAsync` (Run From Start path).
- When Run Standard's TestStepComplete JSON lacks `intent_hint` field (e.g. saved before intent_hint feature, or manually edited), Router falls back to keyword matching.
- For `IsLockQuery=true` cases: LockRoute uses locked scripts exclusively, intent_hint is never consumed by Router LLM →补跑 intent_hint 无意义.
- For `IsLockQuery=false` cases: non-locked steps go through Router LLM, intent_hint has value, but regenerating it requires full LLM standardization call (cost concern).

### 1.2 Why Change

| Bug | Impact | Frequency |
|-----|--------|-----------|
| A | Out variable value changes every run, breaking cross-run reproducibility and causing locked steps to use stale variable values | Every Run Standard with In variables |
| B | Compound "input + enter" steps never execute the Enter keypress, search never triggers | Any case with "input X, then click key enter" pattern |
| C | Variable value truncated by LLM, wrong text filled into input | Any case where Out variable ResolvedValue contains single quotes |
| D | Router falls back to keyword matching, less accurate intent routing | Run Standard when TestStepComplete lacks intent_hint |

### 1.3 Target State

- Out variables are read-only during cascade resolution for non-target cases (Bug A)
- Compound "input + keyboard" steps are split into two atomic steps (Bug B)
- Variable values with single quotes are preserved intact through LLM parsing (Bug C)
- Run Standard does NOT regenerate intent_hint; instead, TestStepComplete persistence guarantees intent_hint presence (Bug D — no code change, documentation only)

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | `PreprocessService.cs` | L340 | Out variable resolve | Add `isReadOnly` guard: skip regeneration if case is cascade-pulled and ResolvedValue exists |
| 2 | `PreprocessService.cs` | L468 | `ResolveOutVariableAsync` | Add early-return: if `isReadOnly && contract.ResolvedValue` non-empty, return existing value |
| 3 | `PreprocessService.cs` | L345 | `ProcessContractsAsync` Out loop | Pass `isTargetCase` flag to `ResolveOutVariableAsync` |
| 4 | `01-StandardizeTestSteps-System.txt` | L80 | Compound step split rule | Add "input X, then click key enter" example |
| 5 | `03-McpToolRouter-Agent-System.txt` | L38 | Keyboard keyword rule | Add `click key` / `key enter` / `press enter` to keyword list |
| 6 | `01-StandardizeTestSteps-System.txt` | (new) | Value parsing rule | Add rule: variable values containing quotes must be preserved verbatim |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/TestCase/CreateTestCaseStandardRun` | POST | `TestCaseController` | Run Standard entry — calls `PreprocessAsync` (Bug A fix point) |

### 2.3 Frontend Consumers

None — all fixes are backend/prompt-level.

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `YiSha.Test/YiSha.BusinessTest/AIMCPPlaywright/PreprocessServiceTests.cs` | Add: cascade Out variable not regenerated when ResolvedValue exists |
| 2 | `YiSha.Test/YiSha.BusinessTest/AIMCPPlaywright/OrchestratorStepParserTests.cs` | Add: compound step "input + enter" split verification (prompt-level, integration test) |

---

## 3. Phased Migration Plan

### Phase P1: Out Variable Cascade Read-Only (P0)

**Goal**: Prevent Out variable ResolvedValue regeneration when case is cascade-pulled for In variable resolution.

**Changes**:
| File | Change |
|------|--------|
| `PreprocessService.cs` L340-355 | In `ProcessContractsAsync`, determine `isTargetCase` (whether this case is the actively-run case vs cascade-pulled). Pass to `ResolveOutVariableAsync`. |
| `PreprocessService.cs` L468-525 | In `ResolveOutVariableAsync`, add `bool isReadOnly` parameter. If `isReadOnly && !string.IsNullOrEmpty(contract.ResolvedValue)`, return existing value without calling `BuiltinVariableManager.ReplaceBuiltinVariables`. |
| `PreprocessService.cs` L207-260 | In `BatchPreprocessAsync`, pass `isTargetCase = targetCaseIdSet.Contains(testCaseId)` to `ProcessContractsAsync`. |
| `PreprocessService.cs` L130-180 | In `PreprocessAsync` (single case), pass `isTargetCase = (caseId == testCaseId)` to `ProcessContractsAsync`. |

**Verification**:
- [ ] Run Standard a case with In variables twice — Out variable ResolvedValue stays identical across both runs
- [ ] Run From Start the Out-defining case — Out variable ResolvedValue regenerates (timestamp changes)
- [ ] Batch Run — Out variable regenerates only for target cases, cascade-pulled cases read existing value

**Rollback**: Revert `isReadOnly` parameter addition in `ResolveOutVariableAsync`.

**RunFromStart Impact**: ✅ None — Run From Start always has `isTargetCase=true` for the run case.

---

### Phase P2: Compound Step Split + Keyboard Keyword (P1)

**Goal**: Ensure "input X, then click key enter" is split into fill + keyboard steps, and keyboard keywords are recognized.

**Changes**:
| File | Change |
|------|--------|
| `01-StandardizeTestSteps-System.txt` L80 | Add example: `"在搜索框输入 'HQ Job' 然后按回车键" → 拆分为 Step N: fill input, Step N+1: keyboard Enter` |
| `03-McpToolRouter-Agent-System.txt` L38 | Add `click key` / `key enter` / `press enter` / `按回车` to keyword list in rule 4 |
| `01-StandardizeTestSteps-System.txt` (new section after L126) | Add value preservation rule: "变量值中的引号、时间戳后缀等必须原样保留，禁止只取引号内部分" |

**Verification**:
- [ ] Case with "input X, then click key enter" produces two steps: fill + keyboard
- [ ] Router routes "click key enter" to `structured_intent_executor(action=keyboard, value=Enter)`
- [ ] Variable value `'HQ Job'-1783293641` is preserved verbatim in intent.value

**Rollback**: Revert prompt file changes.

**RunFromStart Impact**: ⚠️ Prompt change affects all standardization — verify with regression test on existing cases.

---

### Phase P3: Run Standard intent_hint Analysis (P2, Documentation Only)

**Goal**: Document that Run Standard does not regenerate intent_hint, and define when it matters.

**Changes**:
| File | Change |
|------|--------|
| This spec | Document analysis result |

**Analysis Result**:

| Scenario | IsLockQuery | Route | intent_hint consumed? | Action needed |
|----------|-------------|-------|----------------------|---------------|
| Run Standard, all steps locked | true | LockRoute | No (locked script bypasses Router) | None — intent_hint meaningless |
| Run Standard, partial locked | false | AIWithLockedRoute | Yes (non-locked steps) | Ensure TestStepComplete JSON contains intent_hint |
| Run Standard, no locked | false | AIRoute | Yes (all steps) | Ensure TestStepComplete JSON contains intent_hint |
| Run From Start | N/A | AIRoute | Yes | intent_hint generated by Phase1_StandardizeAsync |

**Conclusion**: For `IsLockQuery=true` cases, 补跑 intent_hint 生成无意义 (locked scripts bypass Router entirely). For `IsLockQuery=false` cases, the correct fix is ensuring TestStepComplete persistence includes intent_hint, NOT regenerating it during Run Standard (cost: LLM call). No code change in this phase.

**Verification**:
- [ ] Verify TestStepComplete saved by Run From Start contains intent_hint field
- [ ] Verify Run Standard's Phase1_ParseStandardizedStepsAsync correctly parses intent_hint from JSON

**Rollback**: N/A (documentation only).

**RunFromStart Impact**: ✅ None.

---

## 4. Execution Order & Dependencies

```
Phase P1 (Out Variable Read-Only) ──────→ Phase P2 (Compound Step Split)
         (independent, can deploy first)            (prompt change, independent)
                                                      │
                                                      ▼
                                          Phase P3 (Documentation)
```

P1 and P2 are independent and can be deployed in parallel. P3 is documentation-only, no dependency.

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Out variable never regenerates if first run fails | First run (Run From Start) always has `isTargetCase=true`, regenerates normally | Revert param | 🟢 |
| P1 | Batch Run breaks if target case set is wrong | `targetCaseIdSet` built from input `testCaseIds`, tested | Revert param | 🟢 |
| P2 | Prompt change affects all standardization | Run regression on existing cases before deploy | Revert prompt | 🟡 |
| P2 | LLM still doesn't split despite prompt rule | Keyword rule in Router provides second-line defense | Revert prompt | 🟡 |
| P3 | N/A | N/A | N/A | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] Unit test: `ResolveOutVariableAsync_ReadOnly_ExistingValue_ReturnsExisting`
- [ ] Unit test: `ResolveOutVariableAsync_TargetCase_RegeneratesValue`
- [ ] Integration: Run Standard case with In variables twice, Out ResolvedValue unchanged
- [ ] Integration: Run From Start Out-defining case, Out ResolvedValue regenerated

### Phase P2 Verification
- [ ] Standardization prompt includes "input + enter" split example
- [ ] McpToolRouter keyword list includes `click key` / `key enter`
- [ ] Value preservation rule documented in standardization prompt
- [ ] Regression: existing cases still standardize correctly

### Phase P3 Verification
- [ ] Analysis documented in spec
- [ ] TestStepComplete JSON from Run From Start contains intent_hint field

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `PreprocessService.cs` | P1 | Add `isReadOnly` / `isTargetCase` flag to Out variable resolution |
| `01-StandardizeTestSteps-System.txt` | P2 | Add compound step split example + value preservation rule |
| `03-McpToolRouter-Agent-System.txt` | P2 | Add keyboard keywords |

### Deleted
None.

### Created
| File | Phase |
|------|-------|
| This spec file | P3 |

---

*End of Document — Status: Draft*
