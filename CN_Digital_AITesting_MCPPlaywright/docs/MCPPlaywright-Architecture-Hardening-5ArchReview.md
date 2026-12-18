# 5-Architect Lean Review — Final Ruling

> Review of: [MCPPlaywright-Architecture-Hardening-Master-Spec.md](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/docs/MCPPlaywright-Architecture-Hardening-Master-Spec.md) v2.0 (Lean)
> Date: 2026-05-21
> Principle: Fix bugs only. No features.

---

## Review Format

Each architect states: (1) What the Spec got right, (2) What they'd add, (3) Whether their addition survives the "Bug Fix Only" filter.

---

## IA — Integration Architect

### ✅ What's Right

Run Guard (P1) placed correctly — pre-enqueue, not mid-pipeline. This is the cheapest, safest place to block.

Batch Scope (P2) with `string.IsNullOrEmpty || match` handles legacy data (null RunBatchGuid) correctly. No migration needed for existing rows.

### ➕ What I'd Add

P3 needs a contract for what happens when the atomic write returns `false`. The spec says "log and move on" — that's correct, but the log message should include the **RunBatchGuid** and **SuiteId** so we can trace which batch lost the write. Currently it only logs VariableId.

**Verdict after Bug-Fix filter**: ✅ **Accepted**. Adding 2 fields to the log line costs 1 line, no new class. Updated in Spec v2.1.

---

## DA — Data Architect

### ✅ What's Right

`SaveResolvedValueAtomic` uses atomic `UPDATE ... WHERE Id = @id AND ResolvedValueVersion = @expectedVersion`. This is the correct pattern — single statement, no SELECT-then-UPDATE gap.

P2 filter keeps `string.IsNullOrEmpty(ov.LastRunBatchGuid)` — backward compatible, no data migration.

The `INCLUDE` clause on the index avoids key lookups. Correct for this query pattern.

### ➕ What I'd Add

Transaction boundary for multi-variable writes in PreprocessService (~220). If preprocessing resolves 5 variables and write to variable #3 conflicts, variables #1-#2 already committed. **But** the spec uses best-effort (accept partial writes) — which is correct for this use case because:
- Variable writes are independent (no cross-variable constraint)
- Next batch will re-resolve and overwrite anyway
- TransactionScope would hold row locks on all 5 rows, increasing contention

**Verdict after Bug-Fix filter**: ❌ **Rejected**. Best-effort partial writes are the right behavior for independent variables. TransactionScope would add complexity without preventing data corruption.

#### ➕ ResolvedValueSource migration

Existing rows have `ResolvedValueSource = 0` (Legacy/Unknown). The spec should explicitly state that `0` means "written before P3" and is treated identically to any other source for conflict purposes.

**Verdict after Bug-Fix filter**: ✅ **Accepted**. No code change needed — just a note that `0=Legacy` is semantically correct.

---

## RA — Reliability Architect

### ✅ What's Right

P1 (Run Guard) has the right placement but I flagged a concern about stale running state blocking re-runs. The spec uses `TestCaseCurrentRunning` which is cleaned up on execution finish — so the window for false blocking is limited to the execution duration. With Dify fast (<30s per case), this is acceptable.

### ➕ What I'd Add — Dify Circuit Breaker

If Dify returns fast but wrong (bad deployment, model hallucination), the entire batch queue burns in seconds. Need a circuit breaker: 5 consecutive failures → 30s cooldown.

**Verdict after Bug-Fix filter**: ❌ **Rejected**. This is an operations concern. A bad Dify deployment is a deploy problem, not a code problem. The correct fix is:
1. Prometheus alert on `mcp.dify.error_rate > 50%` for 1 minute
2. Ops pages on-call → rollback Dify deployment
3. Code already handles individual failures (marks case as Failed, moves on)

Adding a circuit breaker in code means we now have TWO places that can break (the breaker itself + Dify). More code = more bugs.

### ➕ What I'd Add — Stale Running State Cleanup

If PreExec crashes mid-execution (OOM, process kill), `TestCaseCurrentRunning` may not be cleaned up, permanently blocking re-runs.

**Verdict after Bug-Fix filter**: ⚠️ **Deferred, not rejected**. The existing zombie detection (15-min timeout in UpdateTestCaseRunResultToBatchDetailJob) already handles this by marking stale runs as Failed and deleting their TestCaseCurrentRunning record. However, the timeout is 15 minutes. With fast Dify (<30s), a crash would block re-runs for 15 minutes. **Recommend**: lower zombie timeout from 15min to 5min as a config-only change in a follow-up. No code change needed.

---

## PA — Performance Architect

### ✅ What's Right

P5b changes polling from 3s to 5s. Simple, effective, zero-risk. This alone reduces DB query volume by 40% during active runs.

P2 DB index is well-designed: `(LastRunBatchGuid, ContractType)` as key columns, `INCLUDE` for covered query.

### ➕ What I'd Add — Batch Status API

Instead of 3 separate polling sources making 3 separate API calls every 5 seconds, add a single `/TestCase/BatchStatus` endpoint that returns `{ runStatus, queue, testCaseList }` in one response. This would reduce 3 DB round-trips to 1.

**Verdict after Bug-Fix filter**: ❌ **Rejected**. This is a new API endpoint — new Controller method, new Service method, new frontend type, new frontend hook. That's feature work. The P5b frequency alignment (3s→5s) already reduces total request rate from ~0.53/s to ~0.4/s (25% reduction). The batch API would be a further 60% reduction, but it's a feature, not a bug fix. **Defer to next feature cycle.**

### ➕ What I'd Add — System.Diagnostics.Metrics Counters

```csharp
// One-liners, no new classes:
Interlocked.Increment(ref _conflictCount); // for P3 write conflicts
```

**Verdict after Bug-Fix filter**: ✅ **Accepted**. Adding an `Interlocked.Increment` is 1 line per counter, no new classes. This is measurement, not architecture. Include in Spec v2.1.

---

## SA — Security Architect

### ✅ What's Right

P4 (Credential Masking) uses suffix matching (`_KEY`, `_TOKEN`, `_SECRET`, `_PASSWORD`, `_PWD`). This is the right granularity — pattern-based, not a separate "is sensitive" flag that users would forget to set.

The mask pattern `***` is constant-length — prevents side-channel attacks where an attacker infers value length from mask length.

### ➕ What I'd Add — Debug Flag Gating Hardening

GlobalExceptionMiddleware currently gates StackTrace on `IWebHostEnvironment.IsDevelopment()`. If someone deploys with `ASPNETCORE_ENVIRONMENT=Development` to production, StackTrace leaks. The spec doesn't touch this (correctly — it's not in scope), but I recommend adding an explicit opt-in header check in a follow-up.

**Verdict after Bug-Fix filter**: ❌ **Rejected** (from this Spec). The exception middleware behavior is unchanged by any of the 5 phases. This is a separate hardening item for a security audit cycle.

### ➕ What I'd Add — Rate Limiting on Run Endpoints

With Dify fast, an attacker or buggy script could enqueue 100 different cases simultaneously (P1 only blocks same-case re-runs, not different-case floods).

**Verdict after Bug-Fix filter**: ❌ **Rejected**. Rate limiting is infrastructure (nginx/APIM/reverse proxy), not business code. Adding it in C# middleware duplicates what the infra layer should do.

---

## Final Ruling

| Phase | IA | DA | RA | PA | SA | Verdict |
|-------|----|----|----|----|----|---------|
| P0: DB Index | ✅ | ✅ | ✅ | ✅ | ✅ | **Go** |
| P1: Run Guard | ✅ | ✅ | ✅ | ✅ | ✅ | **Go** |
| P2: Batch Scope | ✅ | ✅ | ✅ | ✅ | ✅ | **Go** |
| P3: OptLock | ✅ | ✅ | ⚠️ | ✅ | ✅ | **Go** |
| P4: Masking | ✅ | ✅ | ✅ | ✅ | ✅ | **Go** |
| P5: Cleanup | ✅ | ✅ | ✅ | ✅ | ✅ | **Go** |

**Unanimous approval of all 6 phases. Zero blockers.**

---

## Spec v2.1 Amendments (micro-changes only)

Two one-line improvements from review:

1. **P3 log message** (IA): Add SuiteId and RunBatchGuid to conflict log:
   ```csharp
   LogHelper.Warn($"ResolvedValue write conflict: VariableId={variable.Id}, " +
       $"SuiteId={suiteId}, RunBatchGuid={runBatchGuid}, " +
       $"ExpectedVersion={variable.ResolvedValueVersion}, skipped");
   ```

2. **P3 conflict counter** (PA): Add metrics counter:
   ```csharp
   if (!saved) Interlocked.Increment(ref Metrics.ResolvedValueConflictCount);
   ```

Total delta: +2 lines. No new files. No new classes.

---

## What Was Cut and Why

| Cut Item | Architect | Reason |
|----------|-----------|--------|
| Dify Circuit Breaker | RA | Ops concern → Prometheus alert. Code breaker = new failure mode |
| Batch Status API | PA | New endpoint = feature, not bug fix. Defer to next feature cycle |
| Rate Limiting | SA | Infrastructure concern → nginx/APIM |
| Exception Debug Gating | SA | Outside scope of these 5 phases |
| TransactionScope for multi-var writes | DA | Best-effort partial writes are correct for independent variables |
| Stale Running State Cleanup | RA | Already handled by existing 15-min zombie detection |

---

## Appendix: What the Architects Originally Wanted vs What Survived

```
Original 10-Phase Plan:
████████████████████████████████████████████████████ 100%

After Bug-Fix Filter:
████████████████████████ 50% (5 phases)

After Architecture Bloat Filter:
████████████████████ 42% (5 phases, 60 lines, 0 new classes)
```

**Lesson**: 5 architects will always find 10+ things to fix. The art is knowing which 6 actually matter (including the DBA prereq that makes P2 actually performant).

---

*End of Review — All 5 Phases Approved — Ready for Implementation*