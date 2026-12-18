# OpenSpec — Semantic Split & Executor Template Injection (Last Mile)

> **Version**: 1.0 | **Date**: 2026-06-30 | **Status**: Draft for Review
> **Owner**: MCP Server + Backend
> **Depends on**: `MCPPlaywright-AuditDomDBMerge-Spec.md` (P1-P4 DB → flow.yaml pipeline)
> **Solves**: (1) AuditDomRecordEntity stores semantic defs split by page/table/form; (2) Connects flow.yaml → executor `.py.tpl` templates (the "卡壳" gap)

---

## 1. Context & Problem

### 1.1 The Question That Came Up

> "我最后合并到了 flow.yaml，那么 flow.yaml 怎么到了 page/table/form 这3个 executor 的 template 文件里呢？"

The existing spec (`AuditDomDBMerge-Spec.md`) covers **DB → flow.yaml** but stops there. The runtime path **flow.yaml → executor template → Playwright execution** is the missing "last mile" that this spec closes.

### 1.2 Current State — Two Worlds, Disconnected

```
WORLD A: Capture & Publish (covered by AuditDomDBMerge-Spec.md)
  probe / failure ──► DB (AuditDomRecordEntity.SnapshotJson = RAW DOM audit)
                     └─► Merge Engine ──► flow.yaml (semantic_snapshot block)
                         ^ DONE — flow.yaml is the published product

WORLD B: Runtime Execution (the gap)
  structured_intent_executor(intent)
  └─► dispatch by context (page/table/form) + project
      ├─► projects/intune/*_executor.py   ✅ injects __SEMANTIC_SNAPSHOT_JSON__
      ├─► projects/flow/*_executor.py     ⚠️  need to verify
      └─► executors/*_executor.py (generic fallback)  ❌ NO snapshot injection
          └─► template has only __INTENT_JSON__ placeholder
              └─► _locate_form() / _locate_table() always walks 6-layer cascade (9s)
                  ^ flow.yaml's semantic_snapshot is NEVER read by generic executors
```

**Concrete gap** (verified by grep):
- `src/mcp_server/projects/intune/templates/form_template.py.tpl:5` — HAS `_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')`
- `src/mcp_server/executors/templates/form_template.py.tpl` — has NO `__SEMANTIC_SNAPSHOT_JSON__` (only `__INTENT_JSON__`)
- Same for `page_template.py.tpl` and `table_template.py.tpl` (generic)

**Impact**: For projects using the generic executors (the `else` branch in `nl_tools_registry.py` dispatch), `flow.yaml`'s `semantic_snapshot` is dead weight — never reaches the template, fast-path never triggers, every locator call walks the full fallback cascade.

### 1.3 Second Issue — AuditDomRecordEntity Stores Raw DOM, Not Semantic

Current spec stores `SnapshotJson` = raw `audit_dom` output (flat selector dump, 20-50KB). User wants:
- Store **semantic definitions** (already categorized), not raw DOM
- Split into **page / table / form** categories (queryable, mergeable independently)

### 1.4 Target State — Connected Pipeline

```
┌─ Capture (MCP) ──────────────────────────────────────────────────┐
│  page.evaluate(DOM_PROBE_JS) → raw DOM audit                       │
│       │                                                            │
│       └─► ★ NEW: _extract_semantic(raw) → split into 3 categories  │
│           { page: {...}, table: {...}, form: {...} }               │
│               │                                                    │
│               └─► POST /api/auditdom/record (3 rows, one per cat) │
│                   DB: AuditDomRecordEntity                         │
│                       Category = "page" | "table" | "form"        │
│                       SnapshotJson = ONLY that category's semantic │
└────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─ Merge Engine (Backend) ──────────────────────────────────────────┐
│  SELECT unmerged GROUP BY Category                                 │
│  per (PageKey, Category) pick latest → smart merge                │
│  flow.yaml.semantic_snapshot.{page, table, form} updated           │
└──────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─ Runtime (MCP, every step) ──────────────────────────────────────┐
│  structured_intent_executor(intent)                                │
│  └─► parsed["project"] = effective_project (URL auto-detect)      │
│      └─► build_<project>_<context>_executor_sample_code(intent)    │
│          ├─ load .py.tpl                                          │
│          ├─ replace __INTENT_JSON__                               │
│          └─ ★ get_semantic_snapshot(project) → flow.yaml          │
│              └─ replace __SEMANTIC_SNAPSHOT_JSON__                │
│                  └─► template top:                                │
│                      _semantic_snapshot = _json.loads('...')      │
│                      └─► _locate_form() / _locate_table():        │
│                          FAST-PATH: _snap["form"]["container"]    │
│                          → 1 query (1.5s) → hit = done            │
│                          → miss = 6-layer cascade (9s)            │
└──────────────────────────────────────────────────────────────────┘
```

---

## 2. Design Decisions

### 2.1 AuditDomRecordEntity — Split by Category (One Row per Page×Category)

**Decision**: Add `Category` column. One DOM capture produces **up to 3 rows** (page / table / form). Each row's `SnapshotJson` contains ONLY that category's semantic definition.

**Why not one row with `{page, table, form}` blob**:
- Queryable per category (`SELECT ... WHERE Category = 'form'`)
- Merge Engine can process categories independently (form changes don't touch table rows)
- Smaller rows (~7-15KB each vs 20-50KB blob) — faster DB I/O
- Aligns with "拆分到 page/table/form" — each category is a first-class record

**Schema** (extends existing spec's entity):
```csharp
[Table("AuditDomRecordEntity")]
public class AuditDomRecordEntity : BaseEntity
{
    [Key] public long Id { get; set; }

    [MaxLength(64)]  public string Project { get; set; }      // "flow"
    [MaxLength(128)] public string PageKey { get; set; }     // "task_edit"
    [MaxLength(16)]  public string Category { get; set; }     // ★ NEW: "page" | "table" | "form"
    [MaxLength(2048)] public string PageUrl { get; set; }
    [MaxLength(64)]  public string UrlHash { get; set; }      // SHA256(PageUrl)
    [MaxLength(64)]  public string RunGuid { get; set; }
    [MaxLength(32)]  public string Trigger { get; set; }      // "execute_failed" | "probe_explicit"
    public int StepIndex { get; set; }

    [Column(TypeName = "nvarchar(MAX)")]
    public string SnapshotJson { get; set; }   // ★ ONLY this category's semantic (7-15KB)

    public DateTime CapturedAt { get; set; }
    public bool MergedToYaml { get; set; }
    [MaxLength(64)] public string MergeBatchId { get; set; }
}
```

**Dedup index** (updated):
```sql
CREATE UNIQUE INDEX UQ_AuditDom_Dedup
  ON AuditDomRecordEntity(Project, UrlHash, Category, RunGuid);
  -- ★ same URL + same category + same run = skip (was: Project, UrlHash, RunGuid)
```

### 2.2 Semantic Extraction — `_extract_semantic(raw_dom)`

**Location**: `src/mcp_server/semantic_extractor.py` (NEW, shared by capture hook + probe script)

**Input**: raw `audit_dom` JSON (flat selector dump from `_build_inline_audit_js`)
**Output**: `{ "page": {...}, "table": {...}, "form": {...} }` — 3 categorized dicts

**Extraction rules** (field → category mapping):
```python
def _extract_semantic(raw: dict) -> dict:
    """
    Split raw audit_dom into page/table/form semantic categories.
    Fields not belonging to any category are dropped (noise).
    """
    return {
        "page": _extract_page_semantic(raw),    # framework, menu, nav, sidebar
        "table": _extract_table_semantic(raw),  # table container/row/cell/header
        "form": _extract_form_semantic(raw),    # form container/item_label/dropdown
    }

PAGE_FIELDS = {        # → flow.yaml.semantic_snapshot.page
    "framework", "menu_container", "menu_submenu", "menu_item",
    "nav_container", "sidebar_container", "tab_container", "tab_item",
    "modal_container", "drawer_container", "pagination_container",
}
TABLE_FIELDS = {       # → flow.yaml.semantic_snapshot.table
    "container", "row", "cell", "header", "ellipsis_menu",
    "action_button", "row_checkbox",
}
FORM_FIELDS = {        # → flow.yaml.semantic_snapshot.form
    "container", "modal_form", "drawer_form", "item_label", "item_control",
    "input", "textarea", "select", "select_option",
    "radio", "checkbox", "toggle", "upload_button",
    "submit_button", "cancel_button",
}
```

**Output example** (one row, Category="form"):
```json
{
  "container": ".ant-form",
  "modal_form": ".ant-modal-content form",
  "item_label": ".ant-form-item-label",
  "item_control": ".ant-form-item-control",
  "select": ".ant-select",
  "select_option": ".ant-select-dropdown .ant-select-item",
  "upload_button": ".upload-trigger[data-action='submit']"
}
```

### 2.3 Capture Flow — 3 Inserts per Page

```python
# playwright_manager.py — failure hook
async def _capture_and_report(self, page, ctx):
    raw = await page.evaluate(_build_inline_audit_js())       # existing
    semantic = _extract_semantic(raw)                          # ★ NEW split
    for category in ("page", "table", "form"):
        snapshot = semantic[category]
        if not snapshot:           # page had no table? skip empty category
            continue
        await self._http_post(
            f"{AUDIT_BACKEND}/api/auditdom/record",
            json={
                "project": ctx.project,
                "pageKey": ctx.page_key,
                "category": category,                         # ★ NEW
                "pageUrl": page.url,
                "runGuid": ctx.run_guid,
                "trigger": ctx.trigger,
                "stepIndex": ctx.step_index,
                "snapshotJson": json.dumps(snapshot),
            },
            timeout=5,
        )
```

### 2.4 Merge Engine — Category-Aware Merge

```python
# publish_flow_yaml.py
async def main(project):
    rows = await api.get(f"/api/auditdom/unmerged/{project}")
    # rows now have Category field

    # Group by (PageKey, Category), pick latest
    latest = {}
    for r in rows:
        key = (r["pageKey"], r["category"])
        if key not in latest or r["capturedAt"] > latest[key]["capturedAt"]:
            latest[key] = r

    flow = yaml.safe_load(read(f"config/scan_profiles/{project}.yaml"))
    flow.setdefault("semantic_snapshot", {})

    for (page_key, category), row in latest.items():
        snapshot = json.loads(row["snapshotJson"])
        target = flow["semantic_snapshot"].setdefault(category, {})
        for path, new_val in snapshot.items():
            dotted = f"{category}.{path}"
            if dotted in PROBE_DISCOVERABLE:     # e.g. "form.container"
                old_val = target.get(path)
                if old_val != new_val:
                    target[path] = new_val        # DB wins (structural)
            # else: keep manual (operation_knowledge not touched here)
    # ... bump _merge_meta, atomic write, mark merged
```

### 2.5 ★ The Last Mile — flow.yaml → Executor Template

This is the core "打通" (connect) logic. **Three components must align**:

| Component | File | Role |
|-----------|------|------|
| Loader | `src/mcp_server/config_loader.py` → `get_semantic_snapshot(project)` | Reads `flow.yaml`, returns dict |
| Injector | `build_*_executor_sample_code(intent_json)` in each executor | Calls loader, replaces `__SEMANTIC_SNAPSHOT_JSON__` placeholder |
| Consumer | `.py.tpl` template top line + helper functions | `_semantic_snapshot = _json.loads('...')`, then `_snap = _semantic_snapshot.get("form", {})` for fast-path |

**Reference implementation (already working)** — `src/mcp_server/projects/intune/form_executor.py:67`:
```python
def build_intune_form_executor_sample_code(intent_json: str) -> str:
    safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_json)
    # ★ inject semantic_snapshot
    try:
        _intent = json.loads(intent_json)
        _project = _intent.get("project", "intune")
        from ...config_loader import get_semantic_snapshot
        _snapshot = get_semantic_snapshot(_project)
        _snapshot_json = json.dumps(_snapshot, ensure_ascii=False)
    except Exception:
        _snapshot_json = "{}"
    _safe_snapshot = _snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", _safe_snapshot)
    return code
```

**Template top** — `src/mcp_server/projects/intune/templates/form_template.py.tpl:5`:
```python
import json as _json
_intent = _json.loads('__INTENT_JSON__')
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')   # ★ injected by builder
# ... later in _locate_form():
_snap_form = _semantic_snapshot.get("form", {})
_container = _snap_form.get("container")      # FAST-PATH: 1 query
if _container:
    _el = page.locator(_container).first
    if await _el.is_visible(timeout=1500):
        return ("snapshot-form", _el)        # HIT — bypass cascade
# ... miss → 6-layer cascade fallback
```

**Fast-path logic** (in helper functions):
```
┌─ FAST-PATH (1.5s) ──────────────────┐    miss    ┌─ FALLBACK CASCADE (9s) ──┐
│  _snap = _semantic_snapshot[ctx]    │  ────────►  │  label[for] → aria        │
│  locator(_snap["container"])        │             │  → ant-form-item-label   │
│  → 1 query, 1.5s                    │             │  → placeholder           │
│  → hit = done                       │             │  → get_by_label          │
└─────────────────────────────────────┘             │  → get_by_text           │
                                                    │  → body scan             │
                                                    └──────────────────────────┘
```

### 2.6 New Project Bootstrap — Full Loop

`NewProjectOnline.tsx` onboarding creates the project. The full loop:

```
1. User creates project "wcx" in UI
   └─► backend ProjectService.CreateAsync()
       └─► ★ NEW: scaffold config/scan_profiles/wcx.yaml (v1.0.0, empty semantic_snapshot)
           └─► scaffold config/locator_profiles/wcx.yaml (empty)

2. User runs first probe (or first test case fails)
   └─► MCP capture hook → _extract_semantic() → 3 DB rows (page/table/form)
       └─► AuditDomRecordEntity (MergedToYaml=0)

3. User runs Merge Job (CLI: publish_flow_yaml.py --project wcx)
   └─► reads DB unmerged → smart merge → wcx.yaml v1.0.1
       └─► _merge_meta bumped, DB rows marked MergedToYaml=1

4. User runs test case
   └─► structured_intent_executor → dispatch → build_wcx_form_executor_sample_code
       └─► get_semantic_snapshot("wcx") → reads wcx.yaml.semantic_snapshot
           └─► inject __SEMANTIC_SNAPSHOT_JSON__ → template fast-path
               └─► _locate_form() uses snapshot → 1 query → HIT
```

**Bootstrap template** (written on project creation):
```yaml
# config/scan_profiles/wcx.yaml
_merge_meta:
  version: "1.0.0"
  merged_at: null
  merge_source: "bootstrap"
  merge_note: "Project created — run probe or first test to populate"
  previous_version: null

semantic_snapshot:
  page: {}        # populated by Merge Job from DB (Category="page")
  table: {}       # populated by Merge Job from DB (Category="table")
  form: {}        # populated by Merge Job from DB (Category="form")

operation_knowledge:    # manual, never auto-merged
  sidebar_items: []
  wizard_form_patterns: []
  data_itemids: {}
```

---

## 3. Call Site Inventory

### 3.1 Generic Executors — NEED `__SEMANTIC_SNAPSHOT_JSON__` Injection

| # | File | Current | Action |
|---|------|---------|--------|
| 1 | `src/mcp_server/executors/form_executor.py` | `build_form_executor_sample_code()` only replaces `__INTENT_JSON__` | ★ ADD snapshot injection (mirror intune pattern) |
| 2 | `src/mcp_server/executors/page_executor.py` | same | ★ ADD snapshot injection |
| 3 | `src/mcp_server/executors/table_executor.py` | same | ★ ADD snapshot injection |
| 4 | `src/mcp_server/executors/templates/form_template.py.tpl` | no `_semantic_snapshot` line | ★ ADD line 2: `_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')` + fast-path in `_locate_form()` |
| 5 | `src/mcp_server/executors/templates/page_template.py.tpl` | no snapshot | ★ ADD snapshot + fast-path in `_locate_page_button()` |
| 6 | `src/mcp_server/executors/templates/table_template.py.tpl` | no snapshot | ★ ADD snapshot + fast-path in `_locate_table()` |

### 3.2 Project-Specific Executors — Verify / Fix

| # | File | Status | Action |
|---|------|--------|--------|
| 7 | `src/mcp_server/projects/intune/form_executor.py` | ✅ has injection | No change (reference) |
| 8 | `src/mcp_server/projects/intune/table_executor.py` | ✅ has injection | No change |
| 9 | `src/mcp_server/projects/intune/page_executor.py` | ⚠️ verify | Check + add if missing |
| 10 | `src/mcp_server/projects/flow/*_executor.py` | ⚠️ verify | Check + add if missing |
| 11 | `src/mcp_server/projects/oneforma/*_executor.py` | ⚠️ verify | Check + add if missing |

### 3.3 Dispatch Point — Already Wires `project` (No Change)

| # | File | Line | Status |
|---|------|------|--------|
| 12 | `src/mcp_server/nl_tools_registry.py` | 427 | ✅ `parsed["project"] = effective_project` already set |

### 3.4 Capture & Extract — NEW Files

| # | File | Role |
|---|------|------|
| 13 | `src/mcp_server/semantic_extractor.py` | **NEW** — `_extract_semantic(raw_dom) → {page, table, form}` |
| 14 | `src/playwright_server/playwright_manager.py` | MODIFY — call extractor in `_capture_and_report()` |
| 15 | `scripts/probes/probe_flow_full.py` | MODIFY — call extractor before POST to backend |

### 3.5 Backend — Entity + Service Update

| # | File | Change |
|----|------|--------|
| 16 | `YiSha.Entity/.../AuditDomRecordEntity.cs` | ADD `Category` property |
| 17 | `YiSha.Business/.../AuditDomRecordService.cs` | Dedup key includes `Category` |
| 18 | `YiSha.Business/.../FlowYamlMergeEngine.cs` | Group by `(PageKey, Category)` |
| 19 | EF migration | `AddCategoryToAuditDomRecord` |

### 3.6 Frontend

| # | File | Role |
|----|------|------|
| 20 | `src/pages/NewProjectOnline/NewProjectOnline.tsx` | Already documents DB-driven flow — add "Last Mile" section showing flow.yaml → template injection |

---

## 4. Phased Migration Plan

> Each phase is independently deployable and rollback-safe. Runtime (test execution) MUST NOT fail.

### Phase P1: Semantic Extractor + DB Category Column (P1, 🟢 Simple)

**Goal**: Capture stores categorized semantic (not raw DOM). Runtime unaffected (still reads flow.yaml).

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/semantic_extractor.py` | **NEW** — `_extract_semantic(raw) → {page, table, form}` with field whitelists |
| `YiSha.Entity/.../AuditDomRecordEntity.cs` | ADD `[MaxLength(16)] string Category` |
| EF migration | `dotnet ef migrations add AddCategoryToAuditDomRecord` |
| `AuditDomRecordService.cs` | Dedup: `(Project, UrlHash, Category, RunGuid)` |

**Verification**:
- [ ] `_extract_semantic(sample_raw)` returns 3 non-empty dicts for a Flow page
- [ ] `SELECT TOP 1 * FROM AuditDomRecordEntity` shows `Category` column
- [ ] Unique index includes `Category`
- [ ] Existing runtime (BatchRun) unaffected

**Rollback**: `dotnet ef migrations remove` + delete `semantic_extractor.py`.

**RunFromStart Impact**: ✅ None — capture is fire-and-forget, failure doesn't block test.

---

### Phase P2: Capture Hook Wires Extractor (P1, 🟢 Simple)

**Goal**: MCP capture hook calls extractor → inserts 3 categorized rows.

**Changes**:
| File | Change |
|------|--------|
| `src/playwright_server/playwright_manager.py` | `_capture_and_report()` calls `_extract_semantic()` then loops 3 inserts |
| `scripts/probes/probe_flow_full.py` | Same — explicit probe also categorizes |

**Verification**:
- [ ] Trigger failing step → `SELECT Category, COUNT(*) FROM AuditDomRecordEntity GROUP BY Category` shows 3 categories
- [ ] Same URL + same category + same RunGuid → deduped (1 row, not 3)
- [ ] Different category, same URL → 3 rows (one per category)
- [ ] Empty category (page has no table) → 0 rows for that category

**Rollback**: Revert `_capture_and_report()` to raw insert (one row, no category).

**RunFromStart Impact**: ✅ None — capture is non-blocking.

---

### Phase P3: Generic Executors — Inject `__SEMANTIC_SNAPSHOT_JSON__` (P1, 🟡 Medium)

**Goal**: Generic executors read `flow.yaml.semantic_snapshot` and use it for fast-path (mirrors Intune).

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/executors/form_executor.py` | `build_form_executor_sample_code()` — add snapshot injection block (copy intune pattern) |
| `src/mcp_server/executors/page_executor.py` | same |
| `src/mcp_server/executors/table_executor.py` | same |
| `src/mcp_server/executors/templates/form_template.py.tpl` | ADD line 2: `_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')` + fast-path in `_locate_form()` |
| `src/mcp_server/executors/templates/page_template.py.tpl` | ADD snapshot + fast-path in `_locate_page_button()` |
| `src/mcp_server/executors/templates/table_template.py.tpl` | ADD snapshot + fast-path in `_locate_table()` |

**Template change pattern** (form_template.py.tpl):
```python
# BEFORE (line 1-2):
import json as _json
import asyncio as _asyncio
_intent = _json.loads('__INTENT_JSON__')

# AFTER (insert line 3):
import json as _json
import asyncio as _asyncio
_intent = _json.loads('__INTENT_JSON__')
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')   # ★ NEW
```

**Builder change pattern** (form_executor.py):
```python
# BEFORE:
def build_form_executor_sample_code(intent_json: str) -> str:
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_intent)

# AFTER:
def build_form_executor_sample_code(intent_json: str) -> str:
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    code = _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_intent)
    # ★ inject semantic_snapshot (mirrors intune/form_executor.py:67-77)
    try:
        _intent = _json.loads(intent_json)
        _project = _intent.get("project", "default")
        from .config_loader import get_semantic_snapshot
        _snapshot = get_semantic_snapshot(_project)
        _snapshot_json = _json.dumps(_snapshot, ensure_ascii=False)
    except Exception:
        _snapshot_json = "{}"
    _safe_snapshot = _snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
    return code.replace("__SEMANTIC_SNAPSHOT_JSON__", _safe_snapshot)
```

**Fast-path in helper** (`_locate_form()`):
```python
# BEFORE: always walks modal → ant-form → el-form → page cascade
async def _locate_form():
    # Priority 1: modal form ...
    # Priority 2: ant-form ...
    # Priority 3: el-form ...

# AFTER: fast-path first, then cascade
async def _locate_form():
    # ★ FAST-PATH: use semantic_snapshot if available
    _snap_form = _semantic_snapshot.get("form", {})
    if _snap_form.get("container"):
        try:
            _el = page.locator(_snap_form["container"]).first
            if await _el.is_visible(timeout=1500):
                return ("snapshot-form", _el)
        except Exception:
            pass
    # FALLBACK: existing cascade (modal → ant-form → el-form → page)
    ...
```

**Verification**:
- [ ] Generic form executor with empty flow.yaml → `_semantic_snapshot = {}` → fast-path skipped → cascade runs (backward compat)
- [ ] Generic form executor with `flow.yaml.semantic_snapshot.form.container = ".ant-form"` → fast-path hits → 1.5s instead of 9s
- [ ] `decode_test.py` on generated sample_code shows `_semantic_snapshot = _json.loads('{...}')` line
- [ ] RunFromStart on Flow case passes (no regression)

**Rollback**: Revert builder functions (remove snapshot injection block). Templates tolerate missing placeholder (the `_json.loads('__SEMANTIC_SNAPSHOT_JSON__')` becomes literal string → caught by try/except → empty dict).

**RunFromStart Impact**: ⚠️ Low risk — if snapshot injection fails, try/except falls back to `{}`, fast-path skipped, cascade runs as before.

---

### Phase P4: Merge Engine Category-Aware (P2, 🟢 Simple)

**Goal**: Merge Engine groups by `(PageKey, Category)`, writes to `flow.yaml.semantic_snapshot.{page, table, form}`.

**Changes**:
| File | Change |
|------|--------|
| `YiSha.Business/.../FlowYamlMergeEngine.cs` | Group by `(PageKey, Category)` instead of just `PageKey` |
| `scripts/publish_flow_yaml.py` | Same grouping logic |

**Verification**:
- [ ] `publish_flow_yaml.py --project flow` produces `flow.yaml` with `semantic_snapshot.page`, `.table`, `.form` populated
- [ ] `git diff flow.yaml` shows only structural selector changes
- [ ] `operation_knowledge` unchanged
- [ ] DB rows marked `MergedToYaml=1`

**Rollback**: `git checkout -- flow.yaml`. Re-run merge.

**RunFromStart Impact**: ✅ None — merge is offline, runtime reads existing flow.yaml.

---

### Phase P5: New Project Bootstrap (P2, 🟢 Simple)

**Goal**: Creating a project scaffolds `flow.yaml` with empty `semantic_snapshot.{page, table, form}`.

**Changes**:
| File | Change |
|------|--------|
| `YiSha.Business/.../ProjectService.cs` | On `CreateAsync()`, write template `flow.yaml` |
| `src/pages/NewProjectOnline/NewProjectOnline.tsx` | Update "Last Mile" section to show template injection |

**Verification**:
- [ ] Create project "test1" → `config/scan_profiles/test1.yaml` exists with v1.0.0 + empty `semantic_snapshot.{page, table, form}`
- [ ] First probe → DB rows appear (3 categories)
- [ ] First merge → `test1.yaml` v1.0.1 with populated semantic_snapshot
- [ ] First test run → generic executor fast-path hits

**Rollback**: Delete scaffolded yaml file.

**RunFromStart Impact**: ✅ None — new project has no test cases yet.

---

## 5. Execution Order & Dependencies

```
P1 (extractor + DB column) ─────► P2 (capture wires extractor)
       │                                │
       │                                ▼
       │                         P4 (merge category-aware) ──► flow.yaml populated
       │                                                        │
       │                                                        ▼
       └───────────────────────────────────────────► P3 (generic executors inject snapshot)
                                                        │
                                                        ▼
                                                   P5 (bootstrap) — anytime after P1
```

- **P1 → P2**: capture needs extractor
- **P2 → P4**: merge needs categorized DB rows
- **P4 → P3**: executors need populated flow.yaml to test fast-path (but P3 can deploy before P4 — fast-path just skips on empty snapshot)
- **P3 is the critical "last mile"** — without it, flow.yaml never reaches templates
- **P5 independent** — can deploy anytime

---

## 6. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Extractor mis-categorizes field (e.g. table field into form) | Field whitelist + unit tests on sample DOM | Delete extractor | 🟢 |
| P1 | DB migration fails on existing rows | Category defaults to "page" via migration `ALTER TABLE ADD DEFAULT 'page'` | Revert migration | 🟡 |
| P2 | 3 inserts per failure slows capture | Parallel POST or single POST with 3 categories in one call | Revert to single raw insert | 🟢 |
| P3 | Template syntax breaks (placeholder not replaced) | `decode_test.py` validation + try/except in template | Revert builder functions | 🟡 |
| P3 | Fast-path hits wrong element (stale snapshot) | Fast-path visibility check + fallback cascade on miss | Set snapshot to `{}` (disable fast-path) | 🟡 |
| P4 | Merge produces invalid YAML | `yaml.safe_load` validation before atomic write | `git checkout -- flow.yaml` | 🟢 |
| P5 | Project creation writes yaml to wrong path | Absolute path from config base | Delete file | 🟢 |

---

## 7. Verification Checklist

### P1 — Extractor + DB
- [ ] `semantic_extractor.py` unit test: raw DOM → 3 dicts with expected fields
- [ ] `dotnet ef migrations add AddCategoryToAuditDomRecord` succeeds
- [ ] `dotnet ef database update` succeeds
- [ ] `SELECT name FROM sys.indexes WHERE object_id = OBJECT_ID('AuditDomRecordEntity')` shows dedup index with `Category`
- [ ] Existing BatchRun unaffected

### P2 — Capture Hook
- [ ] Trigger failing step → 3 DB rows (one per category, non-empty)
- [ ] Page with no table → 2 rows (page + form, no table)
- [ ] Same URL + category + RunGuid → 1 row (dedup)
- [ ] Capture failure (backend down) → test continues

### P3 — Generic Executors (★ Critical)
- [ ] `form_executor.build_form_executor_sample_code(intent)` output contains `_semantic_snapshot = _json.loads('{...}')`
- [ ] With empty flow.yaml → `_semantic_snapshot = {}` → fast-path skipped → cascade runs
- [ ] With `flow.yaml.semantic_snapshot.form.container = ".ant-form"` → fast-path returns in <2s
- [ ] RunFromStart on Flow case passes (no regression vs before P3)
- [ ] `decode_test.py` on all 3 generic executors shows snapshot line

### P4 — Merge Engine
- [ ] `publish_flow_yaml.py --project flow` → `flow.yaml.semantic_snapshot.{page, table, form}` populated
- [ ] `git diff` shows only structural selectors
- [ ] `operation_knowledge` unchanged
- [ ] DB rows marked `MergedToYaml=1`

### P5 — Bootstrap
- [ ] New project → `flow.yaml` v1.0.0 with empty `semantic_snapshot.{page, table, form}`
- [ ] Full loop: create → probe → merge → test (fast-path hits)

---

## 8. Files Changed Summary

### Created
| File | Phase |
|------|-------|
| `src/mcp_server/semantic_extractor.py` | P1 |
| `YiSha.Data/.../Migrations/*_AddCategoryToAuditDomRecord.cs` | P1 (auto-gen) |

### Modified
| File | Phase | Change |
|------|-------|--------|
| `YiSha.Entity/.../AuditDomRecordEntity.cs` | P1 | ADD `Category` property |
| `YiSha.Business/.../AuditDomRecordService.cs` | P1 | Dedup includes Category |
| `src/playwright_server/playwright_manager.py` | P2 | `_capture_and_report()` calls extractor |
| `scripts/probes/probe_flow_full.py` | P2 | Same |
| `src/mcp_server/executors/form_executor.py` | P3 | ADD snapshot injection |
| `src/mcp_server/executors/page_executor.py` | P3 | ADD snapshot injection |
| `src/mcp_server/executors/table_executor.py` | P3 | ADD snapshot injection |
| `src/mcp_server/executors/templates/form_template.py.tpl` | P3 | ADD `_semantic_snapshot` line + fast-path |
| `src/mcp_server/executors/templates/page_template.py.tpl` | P3 | ADD `_semantic_snapshot` line + fast-path |
| `src/mcp_server/executors/templates/table_template.py.tpl` | P3 | ADD `_semantic_snapshot` line + fast-path |
| `YiSha.Business/.../FlowYamlMergeEngine.cs` | P4 | Group by `(PageKey, Category)` |
| `scripts/publish_flow_yaml.py` | P4 | Same |
| `YiSha.Business/.../ProjectService.cs` | P5 | Scaffold `flow.yaml` on create |
| `src/pages/NewProjectOnline/NewProjectOnline.tsx` | P5 | Add "Last Mile" section |

### Not Changed (Runtime Untouched)
- `CaseExecutionOrchestrator.cs`
- `structured_intent_executor` dispatch in `nl_tools_registry.py` (already wires `project`)
- `config_loader.py` `get_semantic_snapshot()` (already reads flow.yaml)

---

## 9. The Connected Logic (One-Page Summary for Review)

```
┌─────────────────────────────────────────────────────────────────────┐
│  FULL DATA FLOW: Failed Step → Fast-Path Hit                       │
│                                                                     │
│  1. Test step fails                                                 │
│     └─► playwright_manager._capture_and_report(page, ctx)           │
│         └─► page.evaluate(DOM_PROBE_JS) → raw DOM audit             │
│             └─► ★ semantic_extractor._extract_semantic(raw)        │
│                 ├─► { page: {framework, menu, sidebar} }           │
│                 ├─► { table: {container, row, cell} }              │
│                 └─► { form: {container, item_label, select} }       │
│                     │                                               │
│                     └─► POST /api/auditdom/record ×3                │
│                         DB: AuditDomRecordEntity                    │
│                           (Project, PageKey, Category, Snapshot)   │
│                                                                     │
│  2. Merge Job (publish_flow_yaml.py --project flow)                 │
│     └─► SELECT unmerged GROUP BY (PageKey, Category)               │
│         └─► per category, pick latest → smart merge                 │
│             flow.yaml.semantic_snapshot.{page, table, form} = ...   │
│             _merge_meta.version: 1.0.1 → 1.0.2                     │
│             DB rows: MergedToYaml=1                                 │
│                                                                     │
│  3. Next test run (runtime)                                         │
│     └─► structured_intent_executor(intent)                          │
│         └─► parsed["project"] = "flow" (URL auto-detect)            │
│             └─► build_flow_form_executor_sample_code(intent)        │
│                 ├─ load form_template.py.tpl                        │
│                 ├─ replace __INTENT_JSON__                          │
│                 └─ ★ get_semantic_snapshot("flow")                  │
│                     └─ reads flow.yaml.semantic_snapshot            │
│                         └─ replace __SEMANTIC_SNAPSHOT_JSON__       │
│                             └─► template:                           │
│                                 _semantic_snapshot = {form: {...}}  │
│                                 └─► _locate_form():                │
│                                     FAST-PATH: locator(".ant-form") │
│                                     → 1 query (1.5s) → HIT          │
│                                     → return (done, no cascade)     │
└─────────────────────────────────────────────────────────────────────┘
```

---

*End of Document — Status: Draft for Review*
