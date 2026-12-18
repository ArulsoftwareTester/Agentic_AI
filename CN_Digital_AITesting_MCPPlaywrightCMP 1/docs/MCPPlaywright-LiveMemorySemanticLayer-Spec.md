# MCPPlaywright — Live Memory Semantic Layer (LMSL)

> Version: 1.0 | Date: 2026-06-30 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State — "3 Components Must Align" Feels Split

Today's flow (introduced in `MCPPlaywright-SemanticSplit-ExecutorInjection-Spec.md`):

```
probe → DB(AuditDomRecordEntity) → Merge Job → flow.yaml → config_loader →
  build_*_executor_sample_code() → replace __SEMANTIC_SNAPSHOT_JSON__ →
  .py.tpl template → page.evaluate()
```

Key files:
- `src/mcp_server/config_loader.py:88` — `get_semantic_snapshot(project)` reads `flow.yaml` + `flow.gen.yaml` only
- `src/mcp_server/projects/intune/form_executor.py:67` — injector calls `get_semantic_snapshot`
- `src/mcp_server/projects/intune/templates/form_template.py.tpl:2` — `_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')`
- `config/scan_profiles/flow.yaml` — published product (single source of truth)

### 1.2 Why Change — The "卡裂" Pain

| Pain Point | Quantified Impact |
|------------|------------------|
| Merge Job is a manual gate | probe captures exist in DB but invisible to runtime until publish (lag: hours to days) |
| 3 components must align or fast-path silently never triggers | any one missing → 9s cascade fallback instead of 1.5s snapshot hit |
| flow.yaml as single source of truth = write-amplification | 1 page change → probe → DB → Merge Job → git commit → review → deploy |
| Generic executors (`src/mcp_server/executors/`) still not wired | intune has it, flow/oneforma/wcx do not |
| Hard to reason about "is this selector live or stale?" | runtime reads yaml; DB may have newer rows (MergedToYaml=0) |

### 1.3 Target State — Live Memory Semantic Layer (LMSL)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                     MCP Server (Python 进程)                            │
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────────┐  │
│  │  SemanticMemory  (process-level singleton, LRU + TTL)            │  │
│  │  ─────────────────────────────────────────────────────────────  │  │
│  │  _cache: Dict[(project, page_key, category), Entry]              │  │
│  │  Entry = {                                                        │  │
│  │    data: dict,             # merged semantic fields               │  │
│  │    captured_at: datetime, # latest row's CapturedAt                │  │
│  │    source: str,            # "db" | "yaml" | "empty"               │  │
│  │    loaded_at: datetime    # for TTL check                         │  │
│  │  }                                                               │  │
│  │  TTL = 60s   (DB is source of truth; 60s staleness window)       │  │
│  │  LRU = 200  (cap memory; ~20MB max for 200 × 100KB)              │  │
│  │                                                                  │  │
│  │  Public API:                                                     │  │
│  │    get(project, page_key=None, category=None) → dict             │  │
│  │    invalidate(project, page_key=None) → None                     │  │
│  │    warmup(project) → preload all rows for project                │  │
│  │    stats() → {hits, misses, db_reads, yaml_fallbacks}            │  │
│  └─────────────────────────────────────────────────────────────────┘  │
│                                ↑                                       │
│                                │ read                                  │
│                                │                                       │
│  ┌─────────────────────────────┴───────────────────────────────────┐  │
│  │  Source Chain (priority order, failover down):                    │  │
│  │                                                                  │  │
│  │  1. Memory LRU Cache       hit if CapturedAt unchanged + <TTL    │  │
│  │     ↓ miss                                                       │  │
│  │  2. AuditDomRecordEntity (DB)  SELECT TOP 1 per (PageKey, Cat)   │  │
│  │     ↓ no rows                                                    │  │
│  │  3. flow.yaml (legacy fallback)  for projects not yet probed     │  │
│  │     ↓ no yaml                                                    │  │
│  │  4. {} (empty)                  template runs full cascade         │  │
│  └─────────────────────────────────────────────────────────────────┘  │
│                                ↑                                       │
│                                │ call                                   │
│                                │                                        │
│  ┌─────────────────────────────┴───────────────────────────────────┐  │
│  │  config_loader.get_semantic_snapshot(project, page_key)          │  │
│  │    ↓ refactored: delegates to SemanticMemory.get(...)             │  │
│  │                                                                  │  │
│  │  form_executor.build_*_sample_code(intent)                       │  │
│  │    ↓ calls get_semantic_snapshot → SemanticMemory                │  │
│  │    ↓ injects into template placeholder                            │  │
│  └─────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
                                ↑
                                │ SQL SELECT TOP 1
                                │ WHERE Project=@p AND PageKey=@pk
                                │   AND Category=@c
                                │ ORDER BY CapturedAt DESC
                                │
┌─────────────────────────────────────────────────────────────────────────┐
│  AuditDomRecordEntity (SQL Server) — source of truth                  │
│  ─────────────────────────────────────────────────────                 │
│  Id | Project | PageKey | Category | CapturedAt | SnapshotJson         │
│  ─────────────────────────────────────────────────────                 │
│  ★ probe writes → immediately visible (no Merge Job needed)           │
│  ★ Merge Job demoted to optional "export to flow.yaml" tool            │
│  ★ flow.yaml demoted to legacy fallback + offline export               │
└─────────────────────────────────────────────────────────────────────────┘
```

### 1.4 Why This Is NOT Over-Engineering

- **No event bus** — TTL is enough (60s staleness acceptable for test runs)
- **No mmap** — SQL Server does not support it; dict copy is fine
- **No SQLite replica** — adds sync complexity, not worth it
- **No pub/sub** — MCP Server is single process per port, LRU suffices
- **No new infra** — reuses existing AuditDomRecordEntity table & config_loader API
- **flow.yaml NOT deleted** — kept as legacy fallback + offline export (compatibility preserved)

---

## 2. Call Site Inventory

### 2.1 Backend Consumers (Python MCP Server)

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|---------------|---------------------|
| 1 | `src/mcp_server/config_loader.py` | 88 | `get_semantic_snapshot(project, page)` reads yaml only | Refactor: delegate to `SemanticMemory.get()` |
| 2 | `src/mcp_server/projects/intune/form_executor.py` | 67 | Injector calls `get_semantic_snapshot` | No change (transparent via config_loader) |
| 3 | `src/mcp_server/projects/intune/table_executor.py` | (similar) | Injector for table executor | No change |
| 4 | `src/mcp_server/executors/form_executor.py` | (missing) | Generic executor, no injection | Add injector block (P3) |
| 5 | `src/mcp_server/executors/table_executor.py` | (missing) | Generic executor, no injection | Add injector block (P3) |
| 6 | `src/mcp_server/executors/page_executor.py` | (missing) | Generic executor, no injection | Add injector block (P3) |

### 2.2 DB Layer (C# Backend — read path for SemanticMemory)

| # | Concern | Action |
|---|---------|--------|
| 1 | `AuditDomRecordEntity` table schema | Add `Category NVARCHAR(20) NOT NULL` + index `(Project, PageKey, Category, CapturedAt DESC)` |
| 2 | Read API for MCP | Expose `GET /api/auditdom/latest?project=&page_key=&category=` or MCP direct ADO.NET query |
| 3 | Probe write path | Already writes rows; add Category split during capture (P1) |

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | `NewProjectOnline.tsx` | 800-1170 | DB-Driven Merge Workflow card | Add LMSL card showing live-read flow (P5) |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `tests/test_semantic_snapshot_fast_path.py` | Extend with LMSL tests (cache hit/miss, TTL expiry, DB fallback) |
| 2 | `tests/test_semantic_memory.py` | NEW — unit tests for SemanticMemory LRU/TTL |

---

## 3. Phased Migration Plan

> Each phase is independently deployable and rollback-safe.

### Phase P1: SemanticMemory Module + DB Schema (P1 — High)

**Goal**: Build the in-memory cache module and DB Category column without touching runtime.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/semantic_memory.py` | NEW — LRU cache, TTL, DB reader, yaml fallback, stats endpoint |
| `AuditDomRecordEntity` (C# entity) | Add `Category` property + EF migration |
| `YiSha.Business/.../AuditDomRepository.cs` | Add `GetLatestByPageKey(project, pageKey, category)` method |

**Verification**:
- [ ] `python -c "from src.mcp_server.semantic_memory import SemanticMemory; SemanticMemory.get('flow', 'task_edit', 'form')"` returns dict
- [ ] DB migration applies cleanly, existing rows get `Category='page'` default
- [ ] Unit test: cache miss → DB read → cache hit (2nd call no DB)
- [ ] Unit test: TTL expiry → re-read DB
- [ ] Unit test: DB empty → yaml fallback → {} fallback

**Rollback**: Delete `semantic_memory.py`, revert DB migration (drop Category column).

**RunFromStart Impact**: ✅ None — module exists but not wired to runtime yet.

---

### Phase P2: Probe Capture Split by Category (P1 — High)

**Goal**: Probe writes 3 rows per page (page/table/form) instead of 1 monolithic row.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/semantic_extractor.py` | NEW — splits SnapshotJson into 3 categories via field whitelist |
| `scripts/probes/probe_lib.py` | Replace single `db_append` with 3 calls (one per category, deduped by RunGuid) |
| `scripts/probes/probe_flow_full.py` | No change (transparent) |

**Verification**:
- [ ] Probe run on flow produces 3 rows per page in DB (PageKey × Category)
- [ ] No duplicate rows for same (Project, PageKey, Category, RunGuid)
- [ ] Existing single-row captures still readable (backward compat)

**Rollback**: Revert probe_lib.py to single-row append; old rows remain valid.

**RunFromStart Impact**: ✅ None — DB schema accepts both old and new rows.

---

### Phase P3: config_loader Delegates to SemanticMemory (P0 — Critical)

**Goal**: Runtime reads via SemanticMemory (DB-first), with yaml as fallback.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/config_loader.py:88` | `get_semantic_snapshot()` calls `SemanticMemory.get(project, page_key, category)`; yaml becomes L3 fallback |
| `src/mcp_server/projects/intune/form_executor.py` | Pass `page_key` (extracted from intent URL hash) to `get_semantic_snapshot` |
| `src/mcp_server/executors/form_executor.py` | Add injector block (same pattern as intune) — fixes the "卡壳" gap for generic executors |
| `src/mcp_server/executors/table_executor.py` | Add injector block |
| `src/mcp_server/executors/page_executor.py` | Add injector block |

**Verification**:
- [ ] Run a flow case → fast-path HIT (1.5s) on `flow.yaml` content (DB empty → yaml fallback path works)
- [ ] Insert a row into AuditDomRecordEntity for `flow/task_edit/form` with new container `.ant-form-v2` → re-run case → fast-path uses DB value (1.5s, not 9s)
- [ ] Delete all DB rows for flow → re-run case → fast-path uses yaml fallback (still works)
- [ ] Stats endpoint `GET /api/semantic_cache/stats` reports hit/miss counts

**Rollback**: Revert `config_loader.py` to direct yaml read (single-line change).

**RunFromStart Impact**: ⚠️ First run after deploy may have cold cache (1 extra DB query per PageKey, ~5ms). Acceptable.

---

### Phase P4: Merge Job Demoted to Optional Export Tool (P2 — Medium)

**Goal**: Merge Job no longer required for runtime to work. Becomes optional "publish snapshot to flow.yaml for offline review/rollback".

**Changes**:
| File | Change |
|------|--------|
| `scripts/publish_flow_yaml.py` | Add `--source db` (default, new) vs `--source yaml` (legacy) flag; docstring update |
| `docs/MCPPlaywright-AuditDomDBMerge-Spec.md` | Update: Merge Job is now optional export, not publish gate |
| `NewProjectOnline.tsx` | Update DB-Driven Merge Workflow card to show "Optional" badge |

**Verification**:
- [ ] Without running Merge Job, a freshly probed project's selectors are visible to runtime within 60s (TTL)
- [ ] `SemanticMemory.invalidate(project, page_key)` forces immediate refresh (for testing)
- [ ] Merge Job still produces a valid flow.yaml for Git review (offline export path intact)

**Rollback**: N/A — Merge Job remains functional, just optional.

**RunFromStart Impact**: ✅ None — runtime no longer depends on Merge Job.

---

### Phase P5: Frontend Documentation + Stats Endpoint (P3 — Low)

**Goal**: Surface LMSL architecture and cache stats to users.

**Changes**:
| File | Change |
|------|--------|
| `NewProjectOnline.tsx` | Add "Live Memory Semantic Layer" card with flow diagram |
| `NewProjectOnline.tsx` | Update Merge Workflow card to mark Merge Job as "Optional Export" |
| `src/mcp_server/playwright_tools.py` | Expose `semantic_cache_stats` MCP tool → returns `{hits, misses, db_reads, yaml_fallbacks, entries}` |

**Verification**:
- [ ] Frontend card renders correctly with LMSL diagram
- [ ] `semantic_cache_stats` MCP tool returns valid JSON
- [ ] Documentation clearly explains: "Probe writes DB → runtime reads DB within 60s → no merge needed"

**Rollback**: Revert tsx changes.

**RunFromStart Impact**: ✅ None — documentation only.

---

## 4. Execution Order & Dependencies

```
P1 (SemanticMemory + DB schema) ──────┐
                                       │
                                       ▼
P2 (Probe split by category) ─────────► P3 (config_loader delegates) ──► P4 (Merge Job demoted) ──► P5 (Docs)
                                       │
                                       │ (P3 is the critical cutover)
                                       ▼
                                  Runtime reads DB live
                                  ★ "卡裂" gap closed
```

- **P1 and P2 can run in parallel** (different files, no conflict)
- **P3 is the critical cutover** — this is where runtime switches from yaml-only to DB-first
- **P4 and P5 are pure cleanup** — can defer if P3 stabilizes

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | DB migration on production table | Test on dev DB first; default Category='page' for existing rows | DROP COLUMN Category | 🟡 |
| P1 | SemanticMemory memory leak (LRU not bounded) | Hard cap LRU=200; unit test verifies eviction | Delete module | 🟢 |
| P2 | Probe splits wrong fields into wrong category | Field whitelist reviewed by PO; unit tests for each category | Revert probe_lib.py | 🟢 |
| P3 | DB connection failure → runtime crash | yaml fallback (L3) + empty fallback (L4) ensure template still runs | Revert config_loader.py (1 line) | 🟡 |
| P3 | Cold cache adds latency on first call | Pre-warm cache on MCP startup (`warmup(project)` called in main.py) | N/A | 🟢 |
| P3 | Stale data within TTL window (60s) | `invalidate()` API for manual refresh; Merge Job triggers invalidate | Reduce TTL to 30s | 🟢 |
| P4 | PO confused about whether to run Merge Job | Documentation clearly states "optional"; flow.yaml still works | N/A | 🟢 |
| P5 | Docs out of sync with code | P5 is last phase, code is stable by then | Revert tsx | 🟢 |

---

## 6. Verification Checklist

### P1 — SemanticMemory + DB Schema
- [ ] `SemanticMemory.get('flow', 'task_edit', 'form')` returns dict
- [ ] Cache hit does not hit DB (verified by query count)
- [ ] TTL expiry triggers DB re-read
- [ ] DB empty → yaml fallback returns non-empty dict
- [ ] yaml empty → returns `{}` (template runs full cascade)
- [ ] LRU evicts oldest entry when full (200+1 test)
- [ ] `stats()` returns `{hits, misses, db_reads, yaml_fallbacks}`

### P2 — Probe Split
- [ ] Probe run produces 3 rows per page (page/table/form)
- [ ] Same (Project, PageKey, Category, RunGuid) does not duplicate
- [ ] Existing single-row captures remain readable (backward compat)

### P3 — config_loader Delegates
- [ ] Flow case runs with fast-path HIT using DB value
- [ ] DB row insertion → next case (after TTL) uses new selector
- [ ] `SemanticMemory.invalidate()` forces immediate refresh
- [ ] Generic executors (form/table/page) have injector block
- [ ] Cold cache pre-warmed at MCP startup

### P4 — Merge Job Demoted
- [ ] Without Merge Job, freshly probed selectors visible to runtime within 60s
- [ ] Merge Job still produces valid flow.yaml for Git review
- [ ] Documentation marks Merge Job as "Optional Export"

### P5 — Frontend + Stats
- [ ] LMSL card renders with flow diagram
- [ ] `semantic_cache_stats` MCP tool returns valid JSON
- [ ] Stats show non-zero hit count after case runs

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/config_loader.py` | P3 | Delegate `get_semantic_snapshot` to SemanticMemory |
| `src/mcp_server/projects/intune/form_executor.py` | P3 | Pass `page_key` to `get_semantic_snapshot` |
| `src/mcp_server/projects/intune/table_executor.py` | P3 | Pass `page_key` to `get_semantic_snapshot` |
| `src/mcp_server/executors/form_executor.py` | P3 | Add injector block (close "卡壳" gap) |
| `src/mcp_server/executors/table_executor.py` | P3 | Add injector block |
| `src/mcp_server/executors/page_executor.py` | P3 | Add injector block |
| `scripts/probes/probe_lib.py` | P2 | Replace single append with 3 category appends |
| `scripts/publish_flow_yaml.py` | P4 | Add `--source` flag; update docstring |
| `cn_digital_aitesting_mcpplaywright/.../AuditDomRecordEntity.cs` | P1 | Add `Category` property |
| `NewProjectOnline.tsx` | P5 | Add LMSL card; update Merge Job card |

### Created
| File | Phase |
|------|-------|
| `src/mcp_server/semantic_memory.py` | P1 |
| `src/mcp_server/semantic_extractor.py` | P2 |
| `tests/test_semantic_memory.py` | P1 |
| `tests/test_semantic_extractor.py` | P2 |

### Deleted
| File | Phase |
|------|-------|
| (none) | — |

---

## 8. Read-Time Merge Logic (the "去重 / merge" inside SemanticMemory)

> Without Merge Job, SemanticMemory must merge DB rows + flow.yaml fallback at READ time.
> This replaces the old write-time merge done by `publish_flow_yaml.py`.

### 8.1 Why Read-Time Merge

| Merge Time | Old (Merge Job) | New (SemanticMemory) |
|------------|----------------|----------------------|
| When | Manual trigger (hours/days lag) | On every cache miss (auto, 60s TTL) |
| Where | `publish_flow_yaml.py` writes flow.yaml | `SemanticMemory._read_from_sources()` in memory |
| Output | flow.yaml file (Git-reviewable) | In-memory dict (ephemeral) |
| Triggered by | Human | Cache miss (automatic) |

### 8.2 3-Layer Read-Time Merge

```
┌─ Layer A: SQL DEDUP (one row per PageKey+Category) ─────────────────────┐
│                                                                          │
│  SELECT * FROM (                                                          │
│    SELECT *, ROW_NUMBER() OVER (                                          │
│      PARTITION BY Project, PageKey, Category                              │
│      ORDER BY CapturedAt DESC                                             │
│    ) AS _rn                                                               │
│    FROM AuditDomRecordEntity                                             │
│    WHERE Project = @p AND PageKey = @pk AND Category = @c                 │
│  ) WHERE _rn = 1                                                          │
│                                                                          │
│  Result: exactly ONE row per (Project, PageKey, Category) — the newest.  │
│  Older rows remain in DB as history (append-only archive).                │
└──────────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
┌─ Layer B: FIELD-LEVEL MERGE (DB wins, yaml fills gaps) ──────────────────┐
│                                                                          │
│  Inputs:                                                                 │
│    db_data    = json.loads(db_row.SnapshotJson)    # from Layer A        │
│    yaml_data  = yaml.safe_load(flow.yaml).get("semantic_snapshot", {})  │
│                                                                          │
│  Merge rule per field:                                                   │
│    if db_data.get(field) is not None:  → use db_data[field]   (DB wins)│
│    elif yaml_data.get(field):          → use yaml_data[field] (fallback)│
│    else:                               → omit (template uses cascade)  │
│                                                                          │
│  Field whitelist (probe-discoverable, DB can update):                    │
│    framework, form.container, form.item_label, form.blade_form,         │
│    form.modal_form, table.container, table.row, icon.impl, ...           │
│                                                                          │
│  Manual override fields (probe NEVER writes, yaml wins):                 │
│    form.upload_button, operation_knowledge.*, sidebar_items, ...         │
│    → these are NOT in DB rows (probe whitelist excludes them)            │
│    → yaml always provides them (Layer B fallback naturally handles this) │
└──────────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
┌─ Layer C: CACHE VERSIONING (max CapturedAt as cache key) ───────────────┐
│                                                                          │
│  cache_key = (project, page_key, category, max_captured_at)              │
│                                                                          │
│  On cache hit:                                                           │
│    if entry.captured_at == current_max_captured_at AND age < TTL:        │
│      → return cached dict (no DB read)                                    │
│    else:                                                                  │
│      → cache miss, re-run Layer A+B, update cache                         │
│                                                                          │
│  max_captured_at obtained via:                                           │
│    SELECT MAX(CapturedAt) FROM AuditDomRecordEntity                     │
│    WHERE Project=@p AND PageKey=@pk AND Category=@c                       │
│                                                                          │
│  ★ This is a cheap COUNT-like query (index on CapturedAt), ~2ms.         │
│  ★ Only when max changes do we run the full Layer A SELECT.              │
└──────────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
              merged dict → injected into template placeholder
```

### 8.3 Idempotency & Repeat Safety

| Scenario | Behavior |
|----------|----------|
| Same DB state, 2 reads | Layer C cache hit, both return identical dict (idempotent) |
| Probe inserts new row (newer CapturedAt) | Next cache miss → re-run Layer A → newer row wins |
| Probe inserts duplicate (same RunGuid) | DB unique index `(Project, PageKey, Category, RunGuid)` blocks insert |
| flow.yaml manually edited | Layer B fallback picks up new manual fields on next cache miss |
| flow.yaml deleted | Layer B returns only DB fields (manual override fields lost) |
| DB connection fails | Layer B uses yaml_data only (graceful degradation) |
| TTL expiry (60s) | Cache miss → re-run Layer A+B+C (re-validates max CapturedAt) |

### 8.4 Performance Characteristics

| Operation | Cost | Frequency per case (30 steps) |
|------------|------|-------------------------------|
| Layer C max(CapturedAt) query | ~2ms (indexed) | 1 per unique (PageKey, Category) |
| Layer A full SELECT (on cache miss) | ~5ms | 1 per unique key, then cached |
| Layer B field merge (in memory) | <1ms | Same as Layer A |
| Cache hit (no DB) | <0.1ms | 29/30 steps (assuming same page) |

**Total cost per case**: ~10ms (cold) → ~2ms (warm). Acceptable for test runs that take 30-120s each.

### 8.5 Comparison with Merge Job Write-Time Merge

| Dimension | Merge Job (old) | SemanticMemory Read-Time Merge (new) |
|-----------|-----------------|--------------------------------------|
| Latency | Hours to days (manual) | 60s (TTL) |
| Idempotent | Yes (same DB → same yaml) | Yes (same DB → same dict) |
| Atomic | Yes (file + DB txn) | Yes (in-memory dict swap) |
| Replayable | Yes (git checkout yaml) | Yes (DB history preserved) |
| Git-reviewable | Yes (yaml diff) | No (in-memory only — use Merge Job export if needed) |
| Failure recovery | Re-run Merge Job | Cache TTL auto-refreshes |
| Memory cost | 0 (file on disk) | ~100KB per cache entry × 200 LRU = 20MB |

### 8.6 When Merge Job Still Runs (Optional)

Merge Job (`publish_flow_yaml.py`) becomes optional but still useful for:
1. **Git review** — produce a reviewable `flow.yaml` diff before deploying to prod
2. **Offline export** — bundle snapshot for air-gapped environments
3. **Audit trail** — `_merge_meta` records each publish (version, date, source rows)
4. **Manual rollback** — `git checkout -- flow.yaml` restores a known-good snapshot

Merge Job does NOT affect runtime — SemanticMemory reads DB directly. Running Merge Job is purely a "publish for review" action.

---

*End of Document — Status: Draft*
