# OpenSpec — AuditDom DB-Driven Merge Workflow

> **Status**: Draft for Review
> **Owner**: Backend + MCP Server
> **Last Updated**: 2026-06-30
> **Goal**: Replace `.gen.yaml` intermediate file with DB-backed append-only archive + Merge Engine → versioned `flow.yaml` publish.

---

## 1. Context & Problem

### Current State (Before)

```
probe_flow_full.py  ──►  flow.gen.yaml  ──►  (manual) Trae/Cursor merge  ──►  flow.yaml
                          ^ intermediate file      ^ human error prone         ^ runtime reads
```

**Pain points**:
1. `.gen.yaml` is a whole-file replace — no history, no per-page granularity.
2. Manual merge relies on AI tool reading two files — slow, lossy, not repeatable.
3. Probe output is 50-200KB YAML — hard to diff, hard to store in DB as a single blob.
4. No versioning on `flow.yaml` — can't tell which probe run produced current selectors.
5. Failed test runs discard the DOM snapshot they already captured — wasted opportunity.

### Target State (After)

```
┌─ Probe (every run) ──────────────────────────────────────────┐
│  probe_flow_full.py  ──►  DB INSERT (AuditDomRecordEntity)   │
│                           append-only, 20-50KB per row        │
│                           URL dedup (same URL in same run = skip) │
└───────────────────────────────────────────────────────────────┘
                              │ 攒够一批 (manual/scheduled)
                              ▼
┌─ Merge Engine ─────────────────────────────────────────────────┐
│  publish_flow_yaml.py --project flow                           │
│  1. SELECT unmerged (MergedToYaml=0)                           │
│  2. Per PageKey: pick latest / best                            │
│  3. Smart merge: structural ← DB, business ← manual (keep)    │
│  4. Bump _merge_meta (version / date / source / note)         │
│  5. UPDATE MergedToYaml=1, MergeBatchId='...'                 │
│  6. Git diff → human review → commit                           │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    flow.yaml (single source of truth)
                    Runtime reads ONE file — no deep-merge.
```

**Why DB instead of `.gen.yaml`**:
- DB row = per-page snapshot = small (20-50KB), append-only, never overwritten.
- Full history: every probe run leaves a trace, replayable.
- Merge Engine is deterministic, repeatable, scriptable (CI-friendly).
- `flow.yaml` is Git-controlled — human reviews diff, merge errors are recoverable ("大不了重新取一下").

---

## 2. Key Design Decisions

### 2.1 Failure-Triggered DOM Capture (核心契机利用)

**Idea**: Every test step that fails already has the browser open on the target page. Instead of discarding that DOM, auto-capture `audit_dom` and store to DB — **free probe data, no extra navigation**.

**Hook location**: `src/playwright_server/playwright_manager.py` → `execute_script()`

```python
# playwright_manager.py — execute_script() failure path
async def execute_script(self, session_id, script, ...):
    result = await self._run_user_script(page, script)
    if result.get("status") == "failed":
        # ★ Failure-triggered capture (NEW)
        try:
            snapshot = await self._capture_audit_dom(page)  # reuse _build_inline_audit_js
            await self._report_audit_to_backend(
                project=ctx.project,
                page_url=page.url,
                run_guid=ctx.run_guid,
                step_index=ctx.step_index,
                snapshot_json=json.dumps(snapshot),
                trigger="execute_failed",
            )
        except Exception as capture_err:
            logger.warning(f"audit capture on failure skipped: {capture_err}")
    return result
```

**Also capture on success of probe steps** (when step action contains `probe` / `audit` keywords) — explicit probe mode.

### 2.2 URL Dedup (相同 URL 不重复存)

**Rule**: Within the same `RunGuid`, if `(Project, PageUrl)` already has a row, skip INSERT.

```sql
-- Before insert, check existence
SELECT TOP 1 1 FROM AuditDomRecordEntity
 WHERE Project = @project
   AND PageUrl = @pageUrl
   AND RunGuid  = @runGuid;

-- Only INSERT if not found
```

**Cross-run same URL**: ALLOWED (different `RunGuid` = different time snapshot, kept as history).

**Manual probe (no RunGuid)**: use `RunGuid = 'manual-' + timestamp`, always inserts (user explicitly wants fresh capture).

### 2.3 Merge Engine Design

```
┌─ Merge Engine (publish_flow_yaml.py) ────────────────────────────┐
│                                                                   │
│  Step 1: SELECT unmerged records                                  │
│    SELECT * FROM AuditDomRecordEntity                             │
│     WHERE Project = @project AND MergedToYaml = 0                 │
│     ORDER BY PageKey, CapturedAt DESC                             │
│                                                                   │
│  Step 2: Per PageKey, pick latest (or merge across captures)      │
│    groupby(PageKey) → take newest CapturedAt                      │
│    (future: could pick "best" by field-coverage score)            │
│                                                                   │
│  Step 3: Smart merge into flow.yaml                               │
│    ┌─ field category ─────┬─ source ────────────┬─ rule ───────┐ │
│    │ semantic_snapshot.*  │ DB (probe auto)      │ DB wins      │ │
│    │   (framework, form,  │                      │ (overwrite)  │ │
│    │    table, icon,      │                      │              │ │
│    │    button, dropdown, │                      │              │ │
│    │    menu containers)  │                      │              │ │
│    ├──────────────────────┼──────────────────────┼──────────────┤ │
│    │ operation_knowledge  │ manual (BA/PO)       │ KEEP manual  │ │
│    │   (sidebar_items,    │                      │ (never touch)│ │
│    │    wizard patterns,  │                      │              │ │
│    │    data-itemids)     │                      │              │ │
│    ├──────────────────────┼──────────────────────┼──────────────┤ │
│    │ semantic_snapshot.*  │ manual override      │ manual wins  │ │
│    │   (probe field but   │ (e.g. form.upload_   │ (if exists   │ │
│    │    manually refined) │  button — commit     │  in flow.yaml│ │
│    │                      │  ab13ab4)            │  keep it)    │ │
│    └──────────────────────┴──────────────────────┴──────────────┘ │
│                                                                   │
│    How to distinguish "manual override" from "auto":              │
│    → Maintain PROBE_DISCOVERABLE_FIELDS whitelist                 │
│    → Fields in whitelist: DB overwrites                            │
│    → Fields NOT in whitelist but present in flow.yaml:            │
│         if DB also has it → DB wins (probe re-discovered)         │
│         if DB lacks it     → keep manual (user added custom)      │
│                                                                   │
│  Step 4: Update _merge_meta header                                │
│    version: bump patch (1.2.0 → 1.2.1)                            │
│    merged_at: NOW()                                               │
│    merge_source: "DB #123–#145"                                  │
│    merge_note: auto-generate from changed PageKeys                │
│    previous_version: <old version>                                │
│                                                                   │
│  Step 5: Write flow.yaml (atomic: tmp → rename)                   │
│  Step 6: UPDATE DB rows MergedToYaml=1, MergeBatchId=@batchId    │
│  Step 7: Print git diff for human review                         │
└───────────────────────────────────────────────────────────────────┘
```

**PROBE_DISCOVERABLE_FIELDS whitelist** (probe auto-fills these):
```python
PROBE_DISCOVERABLE = {
    "framework",
    "form.container", "form.modal_form", "form.drawer_form",
    "form.item_label", "form.item_control",
    "table.container", "table.row", "table.cell", "table.header",
    "icon.impl",
    "button.container", "button.primary", "button.danger",
    "dropdown.container", "dropdown.option",
    "menu.container", "menu.submenu", "menu.item",
    "tab.container", "tab.tab_item",
    "pagination.container",
}
```

**Fields NOT in whitelist** (manual, Merge Engine never touches):
- `operation_knowledge.sidebar_items`
- `operation_knowledge.blade_submenu_items`
- `operation_knowledge.wizard_form_patterns`
- `operation_knowledge.data_itemids`
- `semantic_snapshot.form.upload_button` (custom, not probe-discoverable)

### 2.4 `_merge_meta` Versioning

```yaml
# flow.yaml header — top of file
_merge_meta:
  version: "1.3.0"                          # semver, +1 patch per merge
  merged_at: "2026-06-30T16:35:00"
  merge_source: "DB records #123–#145"     # which DB rows were merged
  merge_note: "task_edit: added dropdown selectors; document_list: updated button.primary class"
  previous_version: "1.2.0"
  merge_batch_id: "mb_20260630_163500"      # links back to DB MergeBatchId
```

**Version bump rule**:
- Patch (1.2.0 → 1.2.1): structural field update from DB
- Minor (1.2.0 → 1.3.0): new PageKey added (new page probed)
- Major (1.x → 2.0): manual reset / framework change

### 2.5 New Project Bootstrap

**Trigger**: User creates new project in NewProjectOnline UI → backend creates `ProjectEntity` row.

**Auto-setup**:
1. Create empty `config/scan_profiles/<project>.yaml` with `_merge_meta.version: "1.0.0"`.
2. No DB rows yet (probe will populate on first run).
3. Frontend onboarding page guides user to run probe once.
4. First probe run → DB rows (MergedToYaml=0) → first Merge Job → `flow.yaml` v1.0.0 published.

```yaml
# config/scan_profiles/wcx.yaml — initial template (v1.0.0)
_merge_meta:
  version: "1.0.0"
  merged_at: null
  merge_source: "initial bootstrap"
  merge_note: "Project created — awaiting first probe run"
  previous_version: null

semantic_snapshot: {}     # populated by Merge Job from DB

operation_knowledge:      # BA/PO fills manually
  sidebar_items: []
  wizard_form_patterns: []
```

---

## 3. Call Site Inventory

### 3.1 Backend (C#) — Consumers & API

| Layer | File | Role |
|-------|------|------|
| Entity | `YiSha.Entity/YiSha.Entity/AIMCPPlaywright/AuditDomRecordEntity.cs` | **NEW** — DB row model |
| Entity mapping | `YiSha.Data/YiSha.Data.EF/DbContext/SqlServerDbContext.cs` | Register DbSet + table mapping |
| Migration | `YiSha.Data/YiSha.Data.EF/Migrations/<timestamp>_AddAuditDomRecord.cs` | **NEW** — EF migration |
| Service | `YiSha.Business/YiSha.Business/AIMCPPlaywright/Service/AuditDomRecordService.cs` | **NEW** — CRUD + dedup + merge API |
| Controller | `YiSha.Web/YiSha.Admin.WebApi/Controllers/AuditDomController.cs` | **NEW** — REST endpoints |
| Merge Engine | `YiSha.Business/YiSha.Business/AIMCPPlaywright/Service/FlowYamlMergeEngine.cs` | **NEW** — smart merge logic |
| Merge CLI | `CN_Digital_AITesting_MCPPlaywrightCMP/scripts/publish_flow_yaml.py` | **NEW** — CLI trigger |

**REST API endpoints**:
```
POST   /api/auditdom/record          # MCP server reports capture (with dedup)
GET    /api/auditdom/unmerged         # Merge Engine reads pending rows
GET    /api/auditdom/unmerged/{proj}  # per-project
POST   /api/auditdom/merge            # trigger Merge Engine → publish flow.yaml
GET    /api/auditdom/history/{proj}  # list all captures (for UI display)
DELETE /api/auditdom/{id}             # purge bad capture (manual cleanup)
```

### 3.2 MCP Server (Python) — Capture Hook

| File | Role |
|------|------|
| `src/playwright_server/playwright_manager.py` | `execute_script()` failure hook → capture → POST to backend |
| `src/mcp_server/playwright_tools.py` | Reuse `_build_inline_audit_js` (existing) |
| `scripts/probes/probe_flow_full.py` | Explicit probe mode → also POST to backend (not just write file) |

### 3.3 Frontend — Display & Trigger

| File | Role |
|------|------|
| `src/pages/NewProjectOnline/NewProjectOnline.tsx` | Onboarding doc — already updated to DB-driven flow |
| `src/pages/SiteDetail/commponents/testCasePage/` | **FUTURE** — show audit history per project |

### 3.4 Runtime (no change)

`CaseExecutionOrchestrator` / `structured_intent_executor` — **reads `flow.yaml` only**. No code change needed. Merge Engine output is a regular file.

---

## 4. Phased Migration Plan

### Phase 1 — DB Schema (P1)

**Goal**: Create `AuditDomRecordEntity` table, zero runtime impact.

| Step | Action | File |
|------|--------|------|
| 1.1 | Create entity | `YiSha.Entity/.../AIMCPPlaywright/AuditDomRecordEntity.cs` |
| 1.2 | Register DbSet | `YiSha.Data/.../DbContext/SqlServerDbContext.cs` |
| 1.3 | EF migration | `dotnet ef migrations add AddAuditDomRecord` |
| 1.4 | Apply migration | `dotnet ef database update` |
| 1.5 | Verify | `SELECT TOP 1 * FROM AuditDomRecordEntity` (empty table OK) |

**Entity schema**:
```csharp
[Table("AuditDomRecordEntity")]
public class AuditDomRecordEntity : BaseEntity
{
    [Key]
    public long Id { get; set; }

    [MaxLength(64)]
    public string Project { get; set; }          // "flow", "wcx", "intune"

    [MaxLength(128)]
    public string PageKey { get; set; }           // "document_list", "task_edit"

    [MaxLength(2048)]
    public string PageUrl { get; set; }           // full URL for dedup

    [MaxLength(64)]
    public string UrlHash { get; set; }           // SHA256(PageUrl) for fast dedup

    [MaxLength(64)]
    public string RunGuid { get; set; }           // batch run ID (dedup scope)

    [MaxLength(32)]
    public string Trigger { get; set; }           // "execute_failed" | "probe_explicit" | "manual"

    public int StepIndex { get; set; }            // which step failed

    [Column(TypeName = "nvarchar(MAX)")]
    public string SnapshotJson { get; set; }       // 20-50KB audit_dom JSON

    public DateTime CapturedAt { get; set; }      // when captured

    public bool MergedToYaml { get; set; }         // false = pending, true = merged

    [MaxLength(64)]
    public string MergeBatchId { get; set; }      // links to flow.yaml _merge_meta
}
```

**Index**:
```sql
CREATE INDEX IX_AuditDom_Unmerged
  ON AuditDomRecordEntity(Project, MergedToYaml, PageKey)
  INCLUDE (CapturedAt, RunGuid);

CREATE UNIQUE INDEX UQ_AuditDom_Dedup
  ON AuditDomRecordEntity(Project, UrlHash, RunGuid);
  -- ★ enforces "same URL in same run = skip"
```

**Rollback**: `dotnet ef migrations remove` (no runtime dependency yet).

---

### Phase 2 — Capture Hook (P2)

**Goal**: MCP server auto-captures DOM on failure, POST to backend, dedup prevents duplicates.

| Step | Action | File |
|------|--------|------|
| 2.1 | Backend: `POST /api/auditdom/record` with dedup | `AuditDomController.cs` + `AuditDomRecordService.cs` |
| 2.2 | MCP: add `_capture_audit_dom()` helper | `playwright_manager.py` |
| 2.3 | MCP: hook into `execute_script()` failure path | `playwright_manager.py` |
| 2.4 | MCP: hook into `probe_flow_full.py` explicit mode | `probe_flow_full.py` |
| 2.5 | Config: backend URL in MCP env | `.env` (`AUDIT_DOM_BACKEND=http://localhost:5001`) |
| 2.6 | Verify: trigger a failing step → check DB row inserted | manual test |

**MCP capture flow**:
```python
# playwright_manager.py
async def _capture_and_report(self, page, ctx):
    """Failure-triggered DOM capture → DB."""
    try:
        audit_js = _build_inline_audit_js()  # existing function
        snapshot = await page.evaluate(audit_js)
        await self._http_post(
            f"{AUDIT_BACKEND}/api/auditdom/record",
            json={
                "project": ctx.project,
                "pageKey": ctx.page_key or self._infer_page_key(page.url),
                "pageUrl": page.url,
                "runGuid": ctx.run_guid or f"manual-{int(time.time())}",
                "trigger": ctx.trigger or "execute_failed",
                "stepIndex": ctx.step_index,
                "snapshotJson": json.dumps(snapshot),
            },
            timeout=5,  # fire-and-forget, don't block test
        )
    except Exception as e:
        logger.warning(f"audit capture failed (non-fatal): {e}")
```

**Dedup in backend**:
```csharp
// AuditDomRecordService.cs
public async Task<bool> TryInsertAsync(AuditDomRecordDto dto)
{
    var urlHash = Sha256(dto.PageUrl);
    var exists = await _db.AuditDomRecordEntity
        .AnyAsync(r => r.Project == dto.Project
                    && r.UrlHash == urlHash
                    && r.RunGuid == dto.RunGuid);
    if (exists) return false;  // ★ dedup — same URL in same run, skip

    _db.AuditDomRecordEntity.Add(new AuditDomRecordEntity { ... });
    await _db.SaveChangesAsync();
    return true;
}
```

**Rollback**: Remove hook from `execute_script()` — capture becomes no-op, runtime unaffected.

---

### Phase 3 — Merge Engine (P3)

**Goal**: `publish_flow_yaml.py` reads DB unmerged rows → smart merge → write versioned `flow.yaml`.

| Step | Action | File |
|------|--------|------|
| 3.1 | Backend: `POST /api/auditdom/merge` endpoint | `AuditDomController.cs` |
| 3.2 | Backend: `FlowYamlMergeEngine.cs` core logic | `FlowYamlMergeEngine.cs` |
| 3.3 | Backend: PROBE_DISCOVERABLE whitelist | inside merge engine |
| 3.4 | CLI: `publish_flow_yaml.py --project flow` | `scripts/publish_flow_yaml.py` |
| 3.5 | Atomic write (tmp → rename) + git diff print | inside CLI |
| 3.6 | Mark rows `MergedToYaml=1` | inside merge engine |
| 3.7 | Verify: run merge → `git diff flow.yaml` → check `_merge_meta` | manual |

**Merge Engine pseudocode**:
```python
# publish_flow_yaml.py
async def main(project):
    # 1. Read pending rows
    rows = await api.get(f"/api/auditdom/unmerged/{project}")
    if not rows:
        print("Nothing to merge."); return

    # 2. Group by PageKey, pick latest
    latest = {}
    for r in rows:
        key = r["pageKey"]
        if key not in latest or r["capturedAt"] > latest[key]["capturedAt"]:
            latest[key] = r

    # 3. Load current flow.yaml
    flow = yaml.safe_load(read(f"config/scan_profiles/{project}.yaml"))

    # 4. Smart merge
    merged_fields, changed_pages = [], []
    for page_key, row in latest.items():
        snapshot = json.loads(row["snapshotJson"])
        for path, new_val in flatten(snapshot):
            if path in PROBE_DISCOVERABLE:
                old_val = get_nested(flow, f"semantic_snapshot.{path}")
                if old_val != new_val:
                    set_nested(flow, f"semantic_snapshot.{path}", new_val)
                    merged_fields.append(f"{page_key}.{path}")
        changed_pages.append(page_key)

    # 5. Bump _merge_meta
    old_ver = flow.get("_merge_meta", {}).get("version", "1.0.0")
    new_ver = bump_version(old_ver, changed_pages)
    batch_id = f"mb_{datetime.now():%Y%m%d_%H%M%S}"
    row_range = f"#{rows[0]['id']}–#{rows[-1]['id']}"
    flow["_merge_meta"] = {
        "version": new_ver,
        "merged_at": datetime.now().isoformat(timespec="seconds"),
        "merge_source": f"DB records {row_range}",
        "merge_note": "; ".join(f"{p}: updated" for p in changed_pages),
        "previous_version": old_ver,
        "merge_batch_id": batch_id,
    }

    # 6. Atomic write
    tmp = f"config/scan_profiles/{project}.yaml.tmp"
    write(tmp, yaml_dump(flow))
    os.replace(tmp, f"config/scan_profiles/{project}.yaml")

    # 7. Mark merged
    await api.post("/api/auditdom/merge", json={
        "ids": [r["id"] for r in rows],
        "mergeBatchId": batch_id,
    })

    # 8. Print diff for review
    print(subprocess.check_output(["git", "diff", "--stat",
          f"config/scan_profiles/{project}.yaml"]).decode())
```

**Rollback**: Revert `flow.yaml` via `git checkout -- flow.yaml`. Re-run merge with `--force` to reprocess.

---

### Phase 4 — New Project Bootstrap (P4)

**Goal**: Creating a project auto-scaffolds `flow.yaml` template.

| Step | Action | File |
|------|--------|------|
| 4.1 | On `ProjectEntity` insert, create `<project>.yaml` template | `ProjectService.cs` |
| 4.2 | Template includes `_merge_meta v1.0.0` + empty sections | inline template |
| 4.3 | Frontend onboarding guides first probe run | `NewProjectOnline.tsx` (done) |

**Template** (written on project creation):
```yaml
_merge_meta:
  version: "1.0.0"
  merged_at: null
  merge_source: "bootstrap"
  merge_note: "Project created — run probe to populate"
  previous_version: null

semantic_snapshot: {}

operation_knowledge:
  sidebar_items: []
  wizard_form_patterns: []
```

---

## 5. Execution Order & Dependencies

```
P1 (DB schema) ────────► P2 (capture hook) ──────► P3 (merge engine)
      │                         │                        │
      │ no runtime impact       │ writes to DB only      │ reads DB, writes yaml
      │                         │ runtime keeps running  │ runtime keeps running
      ▼                         ▼                        ▼
  verify table exists    verify DB rows on fail    verify git diff flow.yaml
                                                          │
                                                          ▼
                                                    P4 (bootstrap) — can be done anytime after P1
```

**Safe to deploy in any order**: Each phase is additive, runtime always reads `flow.yaml` (unchanged).

---

## 6. Risk Matrix

| Risk | Impact | Mitigation |
|------|--------|------------|
| Audit capture blocks test execution | Test slowdown | 5s timeout, fire-and-forget, catch all exceptions |
| DB bloat (too many captures) | Storage | Dedup by (Project, UrlHash, RunGuid); retention policy (keep last N per PageKey) |
| Merge Engine overwrites manual selectors | Lost manual knowledge | PROBE_DISCOVERABLE whitelist + manual-wins rule |
| `flow.yaml` merge produces invalid YAML | Runtime crash | Atomic write (tmp→rename) + `yaml.safe_load` validate before commit |
| Backend down when MCP tries to POST | Capture lost | Log to local file fallback, retry queue (future) |
| `flow.yaml` Git conflict on parallel merge | Broken file | File lock (`portalock`) — only one merge at a time |

---

## 7. Verification Checklist

### P1 — DB Schema
- [ ] `dotnet ef migrations add AddAuditDomRecord` succeeds
- [ ] `dotnet ef database update` succeeds
- [ ] `SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('AuditDomRecordEntity')` shows all fields
- [ ] Unique index `UQ_AuditDom_Dedup` exists
- [ ] Existing runtime (BatchRun) unaffected

### P2 — Capture Hook
- [ ] MCP server starts with `AUDIT_DOM_BACKEND` env set
- [ ] Trigger a failing step → `SELECT * FROM AuditDomRecordEntity` shows new row
- [ ] Trigger same failing step again (same RunGuid) → NO new row (dedup works)
- [ ] Different RunGuid same URL → new row (history preserved)
- [ ] Capture failure (backend down) → test continues, only warning logged

### P3 — Merge Engine
- [ ] `publish_flow_yaml.py --project flow` runs without error
- [ ] `flow.yaml` has `_merge_meta` with bumped version
- [ ] `git diff flow.yaml` shows only structural field changes
- [ ] `operation_knowledge` section unchanged
- [ ] DB rows marked `MergedToYaml=1`, `MergeBatchId` set
- [ ] Re-run merge with no new rows → "Nothing to merge"
- [ ] Runtime reads merged `flow.yaml` without error

### P4 — Bootstrap
- [ ] Create new project → `<project>.yaml` exists with v1.0.0
- [ ] First probe run → DB rows appear (MergedToYaml=0)
- [ ] First merge → `flow.yaml` v1.0.1 published

---

## 8. Files Changed Summary

| File | Status | Phase |
|------|--------|-------|
| `YiSha.Entity/.../AIMCPPlaywright/AuditDomRecordEntity.cs` | **NEW** | P1 |
| `YiSha.Data/.../DbContext/SqlServerDbContext.cs` | MODIFY (add DbSet) | P1 |
| `YiSha.Data/.../Migrations/*_AddAuditDomRecord.cs` | **NEW** (auto-gen) | P1 |
| `YiSha.Business/.../Service/AuditDomRecordService.cs` | **NEW** | P2 |
| `YiSha.Business/.../Service/FlowYamlMergeEngine.cs` | **NEW** | P3 |
| `YiSha.Web/.../Controllers/AuditDomController.cs` | **NEW** | P2/P3 |
| `CN_Digital_AITesting_MCPPlaywrightCMP/src/playwright_server/playwright_manager.py` | MODIFY (add hook) | P2 |
| `CN_Digital_AITesting_MCPPlaywrightCMP/scripts/publish_flow_yaml.py` | **NEW** | P3 |
| `CN_Digital_AITesting_MCPPlaywrightCMP/.env` | MODIFY (add `AUDIT_DOM_BACKEND`) | P2 |
| `config/scan_profiles/<project>.yaml` | MODIFY (on merge / bootstrap) | P3/P4 |

**Files NOT changed** (runtime untouched):
- `CaseExecutionOrchestrator.cs`
- `structured_intent_executor.py`
- `flow.yaml` reader logic (still reads one file)

---

## 9. Open Questions for Review

1. **Merge trigger**: Manual CLI (`publish_flow_yaml.py`) only, or also schedule a cron job? → Recommend: manual first, cron later.
2. **Retention policy**: Keep all DB rows forever, or purge after N merges? → Recommend: keep forever (archive is cheap, 20-50KB/row).
3. **Multiple projects merge**: One `publish_flow_yaml.py` call per project, or batch all? → Recommend: per-project (isolated, safer).
4. **Merge note auto-generation**: Sufficient as `"<pageKey>: updated"`, or richer diff? → Recommend: start simple, enhance later.
5. **Manual override detection**: Is the PROBE_DISCOVERABLE whitelist approach acceptable, or need per-field `_manual: true` markers? → Recommend: whitelist (simpler, no schema pollution).
