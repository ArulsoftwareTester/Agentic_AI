# MCPPlaywright — Action Capability Gap Detector Spec

> Version: 1.0 | Date: 2026-07-02 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

The `ActionCodegen` router ([action_codegen.py:108-130](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/action_codegen.py#L108-L130)) resolves `(context, action)` to a builder:

```python
builder = get_action_builder(context, sub_action)     # try sub-action
if builder is None:
    builder = get_action_builder(context, action)     # try base action
if builder is None:
    return fallback_builder(intent_json)               # ← FALLBACK: full template
```

**The fallback is silent** — when no builder is registered (action not in `ACTION_BLOCKS`),
the full template is loaded. If the template's `else:` branch returns
`"Unsupported action for X context: <action>"`, the failure is recorded as a generic
test failure with **no classification** as a capability gap.

### 1.2 Why Change

**Current cost of undetected capability gaps:**

| Symptom | Real Cause | Time to Diagnose |
|---------|-----------|-------------------|
| `Unsupported action for table context: toggle` | `toggle` not in `ACTION_BLOCKS` (template has code but not registered) | 3+ reruns, manual log digging |
| `failed: No checkbox found in row` (after P1-Fix-5) | Code exists but not registered → fallback → else branch | 1 rerun (still wrong path) |
| Batch run with 50 cases, 8 fail on `toggle` | Same root cause, 8x wasted time | 8x diagnosis |

**Target**: Detect capability gaps at **generation time** (before execution) and batch-report
them so the team can fix many at once with low risk.

### 1.3 Target State

```
LLM generates intent {action: "toggle", context: "table"}
                │
                ▼
ActionCodegen.build_sample_code()
                │
        ┌───────┴───────┐
        │ builder found? │
        └───────┬───────┘
           NO   │   YES → normal path
                ▼
        ┌───────────────────┐
        │ GAP DETECTED      │
        │ 1. log CAPABILITY_GAP │
        │ 2. POST /api/capabilitygap/record │
        │ 3. return fallback (still runs) │
        └───────────────────┘
                │
                ▼
        Batch run finishes
                │
                ▼
        GET /api/capabilitygap/list → "table:toggle x8, form:upload x3"
                │
                ▼
        Developer fixes all gaps at once
```

**Design principle**: Detect + report only. **No auto-injection, no auto-evolution.**
RunFromStart behavior is unchanged (still fails on unsupported actions), but failures are
now classified and queryable.

---

## 2. Call Site Inventory

### 2.1 Backend Consumers (Python MCP)

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|--------------------|
| 1 | `action_codegen.py` | 108-130 | `build_sample_code()` — router | Add gap detection in P1 |
| 2 | `action_codegen.py` | 133-145 | `_action_stats` — stats dict | Add `_capability_gaps` parallel dict in P1 |
| 3 | `nl_tools_registry.py` | 428-545 | Calls `action_codegen_build` | No change (transparent) |
| 4 | `playwright_tools.py` | — | Executes sample_code | No change |

### 2.2 API Endpoints (C# Backend)

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/capabilitygap/record` | POST | `CapabilityGapController` (new) | P2 — receive gap report |
| 2 | `/api/capabilitygap/list` | GET | `CapabilityGapController` | P2 — query aggregated gaps |
| 3 | `/api/capabilitygap/summary` | GET | `CapabilityGapController` | P2 — batch summary |

### 2.3 Frontend Consumers

None in P1-P2. Optional P3: dashboard to view gaps.

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `tests/test_capability_gap_detector.py` | **Create** — P1 unit tests |
| 2 | `tests/test_capability_gap_api.py` | **Create** — P2 integration tests |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase (detection is non-blocking).

### Phase P1: MCP-Side Detection + In-Memory Aggregation (High)

**Goal**: `build_sample_code()` detects gaps, logs `CAPABILITY_GAP`, aggregates in-memory.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/action_codegen.py` | Add `_capability_gaps` dict + `detect_and_record_gap()` |
| `src/mcp_server/action_codegen.py` | `build_sample_code()` calls detection before fallback |
| `src/mcp_server/action_codegen.py` | Add `get_capability_gaps()` for local query |

**Logic**:
```python
_capability_gaps: Dict[str, Dict[str, int]] = {}  # {context: {action: count}}

def detect_and_record_gap(context: str, action: str, intent: dict) -> None:
    """Record a capability gap. Non-blocking, idempotent per (context, action)."""
    _capability_gaps.setdefault(context, {})
    _capability_gaps[context][action] = _capability_gaps[context].get(action, 0) + 1
    logger.warning(
        f"CAPABILITY_GAP: context={context}, action={action}, "
        f"target_type={intent.get('target',{}).get('type','?')}, "
        f"count={_capability_gaps[context][action]} "
        f"(no builder registered, falling back to full template)"
    )

# In build_sample_code(), before `return fallback_builder(intent_json)`:
if builder is None and base_builder is None:
    detect_and_record_gap(context, action, intent)
```

**Verification**:
- [ ] Calling `build_sample_code("flow_table", toggle_intent, fallback)` logs `CAPABILITY_GAP`
- [ ] `get_capability_gaps()` returns `{"flow_table": {"toggle": 1}}` after detection
- [ ] RunFromStart on toggle case: still fails (fallback path), but log shows `CAPABILITY_GAP`
- [ ] No regression on supported actions (click/fill/verify) — no gap logged
- [ ] Detection is non-blocking: if gap recording throws, fallback still runs

**Rollback**: Remove `detect_and_record_gap()` call — fallback path unchanged.

**RunFromStart Impact**: ✅ None (still fails on unsupported action, just logs differently)

---

### Phase P2: C# Backend API + Persistence (Medium)

**Goal**: MCP reports gaps to backend; backend persists and provides query API.

**Changes**:
| File | Change |
|------|--------|
| `YiSha.Entity/.../CapabilityGapEntity.cs` | **Create** — new entity |
| `YiSha.Service/.../CapabilityGapService.cs` | **Create** — BLL |
| `YiSha.Business/.../CapabilityGapBLL.cs` | **Create** — business logic |
| `YiSha.Admin.WebApi/Controllers/CapabilityGapController.cs` | **Create** — API |
| `src/mcp_server/action_codegen.py` | Add async HTTP report to backend |
| EF Migration | **Create** — `AddCapabilityGapEntity` |

**Entity Schema**:
```csharp
[Table("CapabilityGapEntity")]
public class CapabilityGapEntity : BaseExtensionEntity
{
    [MaxLength(64)]  public string Project { get; set; }      // "flow" / "oneforma" / "intune"
    [MaxLength(64)]  public string Context { get; set; }      // "table" / "form" / "page"
    [MaxLength(64)]  public string Action { get; set; }       // "toggle" / "upload" / ...
    [MaxLength(64)]  public string TargetType { get; set; }   // "checkbox" / "file" / ...
    [MaxLength(64)]  public string RunGuid { get; set; }      // batch run ID
    [MaxLength(256)] public string IntentSnippet { get; set; } // first 256 chars of intent JSON
    public int OccurrenceCount { get; set; }                  // aggregated count
    public DateTime? FirstSeen { get; set; }
    public DateTime? LastSeen { get; set; }
    [MaxLength(16)]  public string Status { get; set; }       // "open" / "resolved"
}
```

**API Endpoints**:
```
POST /api/capabilitygap/record     — MCP reports a gap (upsert by Project+Context+Action)
GET  /api/capabilitygap/list       — Query all open gaps (filterable by Project/Context)
GET  /api/capabilitygap/summary    — Aggregated: {project, context, action, count, last_seen}
POST /api/capabilitygap/resolve    — Mark a gap as resolved (after developer fixes)
```

**MCP-side reporting** (non-blocking, fire-and-forget):
```python
async def _report_gap_to_backend(context: str, action: str, intent: dict, run_guid: str):
    """Fire-and-forget HTTP report. Failures are logged but never block execution."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            await client.post(f"{BACKEND_URL}/api/capabilitygap/record", json={
                "Project": _detect_project(context),
                "Context": context,
                "Action": action,
                "TargetType": intent.get("target", {}).get("type", ""),
                "RunGuid": run_guid,
                "IntentSnippet": json.dumps(intent)[:256],
            })
    except Exception as e:
        logger.debug(f"Gap report failed (non-blocking): {e}")
```

**Verification**:
- [ ] `POST /api/capabilitygap/record` inserts a row
- [ ] Duplicate `(Project, Context, Action)` upserts (increments count, updates LastSeen)
- [ ] `GET /api/capabilitygap/summary` returns aggregated list
- [ ] MCP failure to reach backend does NOT block RunFromStart
- [ ] EF migration applies cleanly

**Rollback**: Revert migration + delete controller. MCP detection (P1) still works locally.

**RunFromStart Impact**: ✅ None (reporting is fire-and-forget)

---

### Phase P3: Batch Run Summary + Frontend Dashboard (Low)

**Goal**: After a batch run, show "N capability gaps detected" in the run summary.

**Changes**:
| File | Change |
|------|--------|
| `OrchestratorStepExecutor.cs` | Query gap API after batch completes |
| `BatchRunEntity.cs` | Add `CapabilityGapCount` field |
| Frontend `SiteDetail/commponents/testCasePage/` | Show gap count in batch result |

**Verification**:
- [ ] Batch run summary shows "3 capability gaps: table:toggle x2, form:upload x1"
- [ ] Clicking gap count navigates to gap detail page
- [ ] Resolved gaps don't appear in new batch summaries

**Rollback**: Revert frontend display. Backend gap API remains.

**RunFromStart Impact**: ✅ None (display-only)

---

## 4. Execution Order & Dependencies

```
Phase P1 ──────→ Phase P2 ──────→ Phase P3
(MCP detect)     (backend API)    (batch summary)
```

- **P1 is standalone** — works without backend (in-memory aggregation + logs)
- **P2 depends on P1** — backend receives reports from MCP detection
- **P3 depends on P2** — frontend reads from backend API

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Gap detection throws and blocks execution | Wrap in try/except, never raise | Remove call | 🟢 |
| P1 | False positive (action registered but under different key) | Check both sub_action and base_action before declaring gap | N/A | 🟢 |
| P2 | Backend down → gaps not persisted | P1 in-memory still works; fire-and-forget | Revert API | 🟡 |
| P2 | DB migration fails | Test on dev DB first | Revert migration | 🟡 |
| P3 | Frontend display confuses users | Clear labeling "capability gap (not a test bug)" | Revert UI | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] `detect_and_record_gap()` function defined
- [ ] `build_sample_code()` calls detection before fallback
- [ ] `get_capability_gaps()` returns aggregated dict
- [ ] Toggle case logs `CAPABILITY_GAP: context=flow_table, action=toggle`
- [ ] Click case does NOT log gap (no false positive)
- [ ] Detection exception does NOT propagate (non-blocking)
- [ ] `test_capability_gap_detector.py` passes (8+ test cases)

### Phase P2 Verification
- [ ] `CapabilityGapEntity` created with correct schema
- [ ] EF migration `AddCapabilityGapEntity` applies cleanly
- [ ] `POST /api/capabilitygap/record` inserts row
- [ ] Upsert logic: same (Project, Context, Action) increments count
- [ ] `GET /api/capabilitygap/summary` returns JSON array
- [ ] MCP HTTP report is fire-and-forget (backend down → no block)
- [ ] `test_capability_gap_api.py` passes

### Phase P3 Verification
- [ ] Batch run summary includes gap count
- [ ] Frontend shows "N capability gaps detected"
- [ ] Resolved gaps excluded from new summaries
- [ ] UI labels clearly distinguish gap from test failure

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/action_codegen.py` | P1, P2 | Add detection + reporting |
| `OrchestratorStepExecutor.cs` | P3 | Query gap API |
| `BatchRunEntity.cs` | P3 | Add gap count field |
| Frontend testCasePage | P3 | Show gap count |

### Created
| File | Phase |
|------|-------|
| `YiSha.Entity/.../CapabilityGapEntity.cs` | P2 |
| `YiSha.Service/.../CapabilityGapService.cs` | P2 |
| `YiSha.Business/.../CapabilityGapBLL.cs` | P2 |
| `YiSha.Admin.WebApi/Controllers/CapabilityGapController.cs` | P2 |
| EF Migration `AddCapabilityGapEntity` | P2 |
| `tests/test_capability_gap_detector.py` | P1 |
| `tests/test_capability_gap_api.py` | P2 |

### Deleted
None.

---

## 8. Design Decisions

### 8.1 Why detect-only (no auto-injection)?

| Approach | Risk | Benefit |
|----------|------|---------|
| Detect + report (this spec) | 🟢 Low | Safe, actionable, batch-fixable |
| Detect + auto-inject | 🔴 High | "Self-healing" but may break other actions |

Auto-injection requires:
- Semantic adapter (form toggle ≠ table toggle)
- Post-injection regression test
- Rollback mechanism if injection breaks other actions

These are out of scope. Batch detection lets developers fix many gaps at once with
proper testing, which is safer than auto-injection.

### 8.2 Why in-memory + backend (two-layer)?

- **P1 in-memory**: Works even if backend is down. Logs are immediately visible.
- **P2 backend persistence**: Enables cross-run aggregation and frontend dashboard.
- **Fire-and-forget**: MCP never blocks on backend; P1 always works.

### 8.3 Why `CAPABILITY_GAP` log prefix?

Greppable in logs: `grep CAPABILITY_GAP mcp-*.log` instantly shows all gaps in a run.
Compatible with existing log monitoring patterns.

### 8.4 Why upsert (not insert) on backend?

Same `(Project, Context, Action)` gap across multiple runs should aggregate, not create
duplicate rows. `OccurrenceCount` tracks frequency; `LastSeen` tracks recency. Developer
marks `Status=resolved` after fixing.

### 8.5 Relationship to TrimSafety spec

| Spec | Question answered | Layer |
|------|-------------------|-------|
| TemplateTrimSafety | "Is the generated code syntactically valid?" | Generation |
| CapabilityGapDetector | "Is the requested action implemented at all?" | Routing |

Both are non-overlapping. TrimSafety validates code that exists; GapDetector flags code
that doesn't exist. Together they cover the full failure spectrum:

```
LLM intent → [GapDetector: is action registered?] → [TrimSafety: is code valid?] → Execute
```

---

*End of Document — Status: Draft*
