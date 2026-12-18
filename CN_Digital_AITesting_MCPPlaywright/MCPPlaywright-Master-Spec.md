# MCPPlaywright Master Migration Spec

> Version: 1.0 | Date: 2026-05-19 | Status: Review

---

## 1. Context & Problem

### 1.1 Current State

The MCPPlaywright variable system has a fundamental architecture flaw: **two sources of truth** for variable values.

- **Source A**: `TestCaseVariableEntity.ResolvedValue` (DB, written by PreprocessService)
- **Source B**: `VariablePoolService` (in-memory ConcurrentDictionary, written by PreExec/Exec/PostExec)

This dual-source model causes **33 architecture violations** (6 Critical, 16 Medium, 10 Low + 1 Improvement).

### 1.2 Why Change

| Dimension | Before | After |
|-----------|--------|-------|
| Variable value storage | 2 places (DB + memory dict) | 1 place (DB) |
| Variable value writers | 4+ classes | 1 class (PreprocessService) |
| Cross-phase data transfer | VariablePoolService (static) | ResolvedValueMap (request-scoped) |
| Code volume | ~800 lines (VariablePoolService) | 0 lines |
| Concurrency issues | Static dict needs locks | Stateless |
| Server restart | In-memory variables lost | No impact |

### 1.3 Target State

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Variable Value: Single Source of Truth                                     │
│                                                                             │
│  Storage:  TestCaseVariableEntity.ResolvedValue (DB)                        │
│  Writer:   PreprocessService (PreExec only)                                 │
│  Identity: LastRunGuid                                                      │
│  Transfer: ResolvedValueMap (request-scoped, in-memory, per-run)            │
│                                                                             │
│  Exec:     reads ResolvedValue from DB (written by PreExec)                 │
│  PostExec: reads ResolvedValue (read-only), never writes                    │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Spec Document Map

| Document | Scope | Violations Resolved | Status |
|----------|-------|--------------------|--------|
| [MCPPlaywright-VariablePool-Removal-Spec.md](./MCPPlaywright-VariablePool-Removal-Spec.md) | Remove VariablePoolService entirely | 18 of 33 | Not Started |
| [MCPPlaywright-ThreePhase-Governance-Spec.md](./MCPPlaywright-ThreePhase-Governance-Spec.md) | Enforce three-phase boundaries | 15 of 33 | Not Started |
| [Architecture-Compliance-Review.md](./Architecture-Compliance-Review.md) | Audit reference (input, not output) | — | Complete |

---

## 3. Phase Overview

### Execution Order

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  Wave 1: Remove VariablePool (Spec: VariablePool-Removal)                   │
│                                                                             │
│  P1-A1: No-Op Writes ──── safety switch, zero risk                         │
│  P1-A2: Migrate Reads ─── 26 call sites, DB ResolvedValue                  │
│  P1-A3: Delete Service ─── remove 759 lines + interface                     │
│  P1-A4: Remove APIs ───── 7 endpoints deleted, 2 rewritten                 │
│  P1-A5: Frontend ──────── 6 API functions + mutation UI removed             │
│  P1-A6: Rewrite Tests ─── VariablePool → ResolvedValue assertions           │
│                                                                             │
├─────────────────────────────────────────────────────────────────────────────┤
│  Wave 2: Three-Phase Governance (Spec: ThreePhase-Governance)               │
│                                                                             │
│  P2-B1: PostExec Writes ── remove all ResolvedValue writes in PostExec      │
│  P2-B2: Template Isolation─ remove UpdateTestCaseEntitySteps                │
│  P2-B3: Exec Simplification─ SimplifiedExecutionProcessor                   │
│  P2-B4: Cache & Compliance─ cache invalidation + annotations                │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Phase Dependency Graph

```
P1-A1 ──→ P1-A2 ──→ P1-A3 ──→ P1-A4 ──→ P1-A5 ──→ P1-A6
                                                        │
                                                        ▼
                                          P2-B1 ──→ P2-B2 ──→ P2-B3 ──→ P2-B4
```

- Wave 1 must complete before Wave 2 starts
- Within Wave 1: phases are sequential (each depends on previous)
- Within Wave 2: B1 and B2 can partially parallel, B3 depends on B1, B4 is independent

---

## 4. Violation Resolution Map

| Violation | Severity | Wave | Phase | Spec Document |
|-----------|----------|------|-------|---------------|
| V-01 | 🔴 Critical | 2 | P2-B1 | ThreePhase-Governance |
| V-02 | 🔴 Critical | 2 | P2-B1 | ThreePhase-Governance |
| V-03 | 🔴 Critical | 1 | P1-A3 | VariablePool-Removal |
| V-04 | 🔴 Critical | 2 | P2-B1 | ThreePhase-Governance |
| V-05 | 🔴 Critical | 2 | P2-B1 | ThreePhase-Governance |
| V-06 | 🔴 Critical | 1 | P1-A2 | VariablePool-Removal |
| V-07 | 🟡 Medium | 1 | P1-A2 | VariablePool-Removal |
| V-08 | 🟡 Medium | 2 | P2-B3 | ThreePhase-Governance |
| V-09 | 🟡 Medium | 1 | P1-A3 | VariablePool-Removal |
| V-10 | 🟡 Medium | 1 | P1-A3 | VariablePool-Removal |
| V-11 | 🟡 Medium | 1 | P1-A2 | VariablePool-Removal |
| V-12→S-01 | 💡 Improvement | 2 | P2-B4 | ThreePhase-Governance |
| V-13 | 🟡 Medium | 2 | P2-B1 | ThreePhase-Governance |
| V-14 | 🟡 Medium | 2 | P2-B2 | ThreePhase-Governance |
| V-15 | 🟡 Medium | 2 | P2-B2 | ThreePhase-Governance |
| V-16 | 🟡 Medium | 1 | P1-A2 | VariablePool-Removal |
| V-17 | 🟡 Medium | 2 | P2-B1 | ThreePhase-Governance |
| V-18 | 🟢 Low | 1 | P1-A3 | VariablePool-Removal |
| V-19 | 🟢 Low | 1 | P1-A3 | VariablePool-Removal |
| V-20 | 🟢 Low | 1 | P1-A3 | VariablePool-Removal |
| V-21 | 🟢 Low | 1 | P1-A3 | VariablePool-Removal |
| V-22 | 🟢 Low | 1 | P1-A3 | VariablePool-Removal |
| V-23 | 🟢 Low | 1 | P1-A2 | VariablePool-Removal |
| V-24 | 🟢 Low | 2 | P2-B3 | ThreePhase-Governance |
| V-25 | 💡 Improvement | 2 | P2-B4 | ThreePhase-Governance |
| V-FE-01 | 🟡 Medium | 1 | P1-A5 | VariablePool-Removal |
| V-FE-02 | 🟡 Medium | 1 | P1-A5 | VariablePool-Removal |
| V-FE-03 | 🟡 Medium | 1 | P1-A5 | VariablePool-Removal |
| V-FE-04 | 🟢 Low | 1 | P1-A5 | VariablePool-Removal |
| V-FE-05 | 🟢 Low | 1 | P1-A4 | VariablePool-Removal |
| V-FE-06 | 🟢 Low | 1 | P1-A5 | VariablePool-Removal |
| V-API-01 | 🟡 Medium | 1 | P1-A4 | VariablePool-Removal |
| V-API-02 | 🟡 Medium | 1 | P1-A4 | VariablePool-Removal |

**Summary**: Wave 1 resolves 18 violations. Wave 2 resolves 14 violations. Total: 32 violations → 0 + 2 improvements (S-01, V-25).

---

## 5. Overall Risk Assessment

> **Core Principle**: RunFromStart MUST NOT fail at any phase.

| Wave | Max Risk | Worst Case | Recovery |
|------|----------|------------|----------|
| Wave 1 | 🟡 Medium | Read call site returns wrong value | Revert per-file commit |
| Wave 2 | 🟡 Medium | SimplifiedExecutionProcessor misses edge case | Switch factory method back |

**No phase has 🔴 High risk.** The VariablePool removal is safe because:
1. TwoPhase mode already skips all VariablePool code paths
2. PreExec writes ResolvedValue to DB before Exec reads it
3. All rollback plans are single-commit reverts

---

## 6. Overall Verification Checklist

### Wave 1 Gate (must pass before starting Wave 2)

- [ ] VariablePoolService write methods are no-op
- [ ] All 26 read call sites migrated to DB
- [ ] VariablePoolService.cs and IVariablePoolService.cs deleted
- [ ] No compilation errors
- [ ] RunFromStart works end-to-end
- [ ] BatchRun works end-to-end
- [ ] GlobalVariableModal is read-only
- [ ] No VariablePool references in frontend

### Wave 2 Gate (must pass to mark project complete)

- [ ] PostExec does not write ResolvedValue
- [ ] PostExec does not write LastRunGuid
- [ ] UpdateTestCaseEntitySteps parameter removed
- [ ] SimplifiedExecutionProcessor created and integrated
- [ ] DependencyResolverService cache invalidated on contract save
- [ ] GenPhase_TestScript has compliance annotation
- [ ] RunFromStart works end-to-end
- [ ] BatchRun works end-to-end

---

## 7. Reference Documents

| Document | Purpose |
|----------|---------|
| `两阶段变量架构-Spec.md` | Architecture design spec (V3.0 three-phase model, iron rules, phase boundaries) |
| `Architecture-Compliance-Review.md` | Audit report (32 violations + 2 improvements, mapping to tasks and checklists) |
| `MCPPlaywright-VariablePool-Removal-Spec.md` | Wave 1 execution spec |
| `MCPPlaywright-ThreePhase-Governance-Spec.md` | Wave 2 execution spec |

---

*End of Document — Status: Review*
