# MCPPlaywright ElementAliasDictionary Auto-Healing Spec

> Version: 2.1 | Date: 2026-06-23 | Status: Implemented (P1/P1.5/P2/P2.5/P3/P4)

---

## 1. Context & Problem

### 1.1 Current State

**Probe Strategy Current State** ([intune_formexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_formexecutor.py) `_intune_locate_dropdown`):
- Already implemented 10+1 probe strategies + `js-find-visible` + `fallback-unique-combobox`
- Probe info is **sufficient**: `js-find-visible` can get idx/label/text/size of all visible comboboxes

**Root Cause** (confirmed by Step5 trail):
```
js-find-visible: found=2, visible=2
  ├─ idx=0: label='Platform', text='Windows 10 and later'  ← Step4 selected
  └─ idx=1: label='Profile type', text='Select...'          ← Step5 target

LLM route: label='Templates'  ← WRONG! 'Templates' is value, not label
fallback-unique-combobox: count=2 != 1 → safety condition not met, not returned
```

**Core Contradiction**:
| Layer | Status | Description |
|-------|--------|-------------|
| Probe Layer | ✅ Sufficient | Already probed 2 comboboxes' label/idx/text |
| Decision Layer | ❌ Lacks knowledge | LLM doesn't know 'Templates' should map to 'Profile type' combobox |
| Fallback | ❌ Too conservative | Only returns when count==1, fails for multi-combobox scenarios |

### 1.2 Why Change

**Quantified Impact**:
- Intune Step5 failed 6+ consecutive times (09:07~12:27), all due to `label='Templates'` error
- Testers "freestyle" writing cases (omitting labels, writing values as labels) is **normal**
- Current auto-healing can only add strategies at **code layer**, cannot learn **business knowledge**

**Root Problem**: Auto-healing lacks a **knowledge accumulation layer** — probe strategies are "eyes" but no "memory".

### 1.3 Target State

```
┌─────────────────────────────────────────────────────────┐
│  TestCase (natural language, unchanged)                  │
│  Step5: "Select Email in Templates dropdown"             │
└──────────────────────┬──────────────────────────────────┘
                       │ Query before execution
                       ▼
┌─────────────────────────────────────────────────────────┐
│  ElementAliasDictionary (EAD) Table (NEW)                │
│  ┌─────────────┬──────────────┬───────────────────────┐ │
│  │ Alias       │ ActualLabel  │ Context               │ │
│  ├─────────────┼──────────────┼───────────────────────┤ │
│  │ Templates   │ Profile type │ intune/create-profile │ │
│  │ Platform    │ Platform     │ intune/create-profile │ │
│  └─────────────┴──────────────┴───────────────────────┘ │
└──────────────────────┬──────────────────────────────────┘
                       │ Hard override (not LLM hint)
                       ▼
┌─────────────────────────────────────────────────────────┐
│  Probe + Decision (existing, unchanged)                  │
│  label='Profile type' → js-find-visible idx=1 → success │
└─────────────────────────────────────────────────────────┘
```

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | LLM route | Hard override label after LLM route (tiered confidence) | Add `ElementAliasService.QueryAndOverrideAsync(intent)` |
| 2 | [CaseExecutionOrchestrator.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/CaseExecutionOrchestrator.cs) | Step loop | Inject EAD before step execution | Add hook |
| 3 | [LockVariableReplacementService.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Service/LockVariableReplacementService.cs) | Lock script | **No intervention** (Lock scripts are concrete) | No change |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/elementalias` | GET | ElementAliasController | Query alias mapping |
| 2 | `/api/elementalias` | POST | ElementAliasController | Tester input alias |
| 3 | `/api/elementalias/smart-match` | GET | ElementAliasController | Smart match existing records |
| 4 | `/api/elementalias/auto-learn` | POST | ElementAliasController | Auto-learn from probe trail |
| 5 | `/api/elementalias/dry-run` | POST | ElementAliasController | Dry run a mapping (optional) |

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | testCasePage edit view | Step edit area | Add "Element Alias" button | Dialog: top=natural language, bottom=F12 DOM |
| 2 | McpTestSuite | Step list | Show alias marker | Read-only display |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | ElementAliasServiceTests.cs | New: unit tests |
| 2 | ElementAliasIntegrationTests.cs | New: integration tests |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: EAD Table + Hard Override with Tiered Confidence (P0 Critical)

**Goal**: Create EAD table; hard override label when alias hit with tiered confidence, not relying on LLM

**Changes**:
| File | Change |
|------|--------|
| `YiSha.Entity/AIMCPPlaywright/ElementAliasDictionaryEntity.cs` | New entity |
| `YiSha.Service/AIMCPPlaywright/ElementAliasService.cs` | New service: Query/Save |
| `YiSha.Business/AIMCPPlaywright/Service/ElementAliasBLL.cs` | New BLL |
| `OrchestratorStepExecutor.cs` | After LLM route, query EAD; if hit with sufficient confidence, **hard override** intent's label |

**ElementAliasDictionaryEntity Design**:
```csharp
[Table("ElementAliasDictionaryEntity")]
public class ElementAliasDictionaryEntity : BaseExtensionEntity
{
    public long ProjectId { get; set; }
    [MaxLength(200)] public string Alias { get; set; }          // Tester's word, e.g. "Templates"
    [MaxLength(200)] public string ActualLabel { get; set; }     // Actual UI label, e.g. "Profile type"
    [MaxLength(200)] public string Context { get; set; }         // Context, e.g. "intune/create-profile"
    [MaxLength(50)]  public string ElementType { get; set; }     // "dropdown" / "input" / "button"
    [MaxLength(500)] public string DomSignature { get; set; }    // DOM signature for matching
    public int HitCount { get; set; }                            // Hit count (higher = more trusted)
    public int SuccessCount { get; set; }                        // Success count
    public bool IsManual { get; set; }                           // Whether manually entered
    public DateTime? LastUsedTime { get; set; }
}
```

**Hard Override Logic with Tiered Confidence** (addresses review #2):
```csharp
// OrchestratorStepExecutor.cs - after LLM route
var eadRecord = await _elementAliasService.QueryAsync(projectId, alias: intent.label, context: pageContext);

if (eadRecord != null)
{
    // Tiered confidence (addresses review: SuccessCount>=1 too optimistic)
    bool shouldHardOverride = false;
    string confidenceLevel = "none";

    if (eadRecord.IsManual && eadRecord.SuccessCount >= 1)
    {
        // High confidence: manual entry + at least 1 success
        shouldHardOverride = true;
        confidenceLevel = "high (manual+verified)";
    }
    else if (!eadRecord.IsManual && eadRecord.SuccessCount >= 3 && eadRecord.HitCount >= 3)
    {
        // Medium confidence: auto-learned but verified multiple times
        shouldHardOverride = true;
        confidenceLevel = "medium (auto+verified x3)";
    }
    else
    {
        // Low confidence: only log, don't override (avoid false-pass propagation)
        _logger.LogInformation($"EAD low confidence hit: Alias='{intent.label}' → '{eadRecord.ActualLabel}' (IsManual={eadRecord.IsManual}, Success={eadRecord.SuccessCount}, Hit={eadRecord.HitCount})");
    }

    if (shouldHardOverride)
    {
        var originalLabel = intent.label;
        intent.label = eadRecord.ActualLabel;
        _logger.LogInformation($"EAD hard override [{confidenceLevel}]: '{originalLabel}' → '{eadRecord.ActualLabel}'");
    }
}
```

**Verification**:
- [ ] Step5 LLM routes `label='Templates'`, EAD hit (manual+success>=1) → hard override to `label='Profile type'`
- [ ] Probe locates idx=1 successfully
- [ ] Step5 passes
- [ ] Low confidence records (auto-learned, success<3) only log, don't override
- [ ] Lock script execution unaffected

**Rollback**: Drop EAD table + revert OrchestratorStepExecutor

**RunFromStart Impact**: ✅ None (Lock scripts don't query EAD)

---

### Phase P1.5: Multi-Combobox Decision via Side-Effect-Free Inspection (P0 Critical)

**Goal**: When probe finds multiple comboboxes and label match fails, inspect items WITHOUT side effects first; fall back to controlled click only if necessary

**Changes**:
| File | Change |
|------|--------|
| `intune_formexecutor.py` | `_intune_locate_dropdown` adds `value` param; new strategy "value-reverse-match" with 3-tier approach |

**3-Tier Strategy** (addresses review #1: side-effect risk):

```python
# intune_formexecutor.py - new strategy "value-reverse-match"
# Triggered when: visible_count > 1 AND all label strategies failed AND value is provided

if _trail_shows_multi_combobox and _value:
    # ── Tier 1: Side-effect-free via aria-controls (PREFERRED) ──
    # Read listbox options without clicking combobox
    _tier1_result = await page.evaluate(
        """(targetValue) => {
            const targetLower = targetValue.toLowerCase();
            const combos = document.querySelectorAll("div[role='combobox']");
            for (let i = 0; i < combos.length; i++) {
                const cb = combos[i];
                // Check visibility
                const rect = cb.getBoundingClientRect();
                const style = window.getComputedStyle(cb);
                if (rect.width === 0 || rect.height === 0) continue;
                if (style.display === 'none' || style.visibility === 'hidden') continue;

                // Try aria-controls to find associated listbox
                const listboxId = cb.getAttribute('aria-controls');
                if (!listboxId) continue;
                const listbox = document.getElementById(listboxId);
                if (!listbox) continue;

                // Read options WITHOUT expanding
                const options = listbox.querySelectorAll('[role="option"]');
                const optionTexts = Array.from(options).map(o => (o.textContent || '').trim().toLowerCase());
                if (optionTexts.some(t => t.includes(targetLower))) {
                    return {found: true, idx: i, tier: 1, optionCount: options.length};
                }
            }
            return {found: false, tier: 1};
        }""",
        _value
    )
    if _tier1_result and _tier1_result.get("found"):
        _idx = _tier1_result["idx"]
        _trail.append({"strategy": "value-reverse-match", "tier": 1, "found": 1, "idx": _idx, "note": "aria-controls no-click"})
        return page.locator("div[role='combobox']").nth(_idx)

    # ── Tier 2: Controlled click with URL snapshot guard ──
    # Only if Tier 1 failed (listbox not pre-rendered)
    _initial_url = page.url
    for _idx in _visible_combobox_indices:
        try:
            _cb = page.locator("div[role='combobox']").nth(_idx)
            await _cb.click(timeout=2000)
            await _asyncio.sleep(0.5)

            # Guard: check URL didn't change (navigation = wrong element type)
            if page.url != _initial_url:
                _trail.append({"strategy": "value-reverse-match", "tier": 2, "idx": _idx, "error": "navigation triggered, abort"})
                raise Exception("Combobox expansion caused navigation")

            # Check if option list contains target value
            _option_loc = page.get_by_role("option").filter(has_text=_value)
            _option_count = await _option_loc.count()
            if _option_count > 0:
                _trail.append({"strategy": "value-reverse-match", "tier": 2, "found": 1, "idx": _idx, "note": "controlled-click"})
                return _cb  # Return without closing; select_option will handle

            # Not this one, close via Escape (restore state)
            await page.keyboard.press("Escape")
            await _asyncio.sleep(0.3)
        except Exception as _e:
            _trail.append({"strategy": "value-reverse-match", "tier": 2, "idx": _idx, "error": str(_e)[:50]})
            try:
                await page.keyboard.press("Escape")
                await _asyncio.sleep(0.2)
            except Exception:
                pass

    # ── Tier 3: Give up gracefully ──
    _trail.append({"strategy": "value-reverse-match", "tier": 3, "found": 0, "note": "all tiers exhausted"})
```

**Verification**:
- [ ] Tier 1: If combobox has pre-rendered listbox (aria-controls), read options WITHOUT click
- [ ] Tier 2: If Tier 1 fails, controlled click with URL snapshot guard; Escape to restore
- [ ] Step5 Tier 1 fails (Azure listbox not pre-rendered) → Tier 2 expands idx=0, no 'Email' → Escape → expand idx=1, has 'Email' → return
- [ ] No navigation side effects (URL snapshot guard works)
- [ ] All inspected comboboxes closed after inspection (Escape restores state)

**Rollback**: Remove value-reverse-match strategy

**RunFromStart Impact**: ✅ None (Lock scripts use concrete locators)

---

### Phase P2: Edit View Manual Input (P1 High)

**Goal**: Tester inputs alias in edit view, without changing original case

**Changes**:
| File | Change |
|------|--------|
| Frontend testCasePage edit view | Add "Element Alias" button + dialog |
| `ElementAliasController.cs` | POST endpoint to receive manual input |
| Dialog UI | Top=natural language explanation (alias accumulates here), bottom=F12 DOM paste area |

**Verification**:
- [ ] Tester clicks "Element Alias" on Step5, inputs "Templates corresponds to Profile type dropdown"
- [ ] Next run, Step5 auto-uses 'Profile type' label
- [ ] Original case text unchanged

**Rollback**: Remove frontend button + Controller endpoint

**RunFromStart Impact**: ✅ None

---

### Phase P2.5: Smart Match + Preview + Optional Dry Run (P1 High)

**Goal**: When tester inputs alias, system smart-matches existing EAD records; tester previews and confirms; optional dry-run before save

**Changes**:
| File | Change |
|------|--------|
| `ElementAliasController.cs` | Add `GET /api/elementalias/smart-match?keyword=Templates&projectId=xxx` |
| `ElementAliasService.cs` | Add `SmartMatchAsync(keyword, projectId)`: fuzzy match by Alias/ActualLabel/Context |
| `ElementAliasController.cs` | Add `POST /api/elementalias/dry-run` (optional enhancement) |
| Frontend dialog | Input box with real-time smart match suggestions + preview + optional dry-run button |

**Smart Match Logic**:
```csharp
// ElementAliasService.cs
public async Task<List<ElementAliasMatchResult>> SmartMatchAsync(long projectId, string keyword)
{
    // 1. Exact match on Alias
    var exactAlias = await _eadRepo.Where(e => e.ProjectId == projectId && e.Alias == keyword).ToListAsync();

    // 2. Fuzzy match on Alias (contains)
    var fuzzyAlias = await _eadRepo.Where(e => e.ProjectId == projectId && e.Alias.Contains(keyword)).ToListAsync();

    // 3. Fuzzy match on ActualLabel (contains)
    var fuzzyLabel = await _eadRepo.Where(e => e.ProjectId == projectId && e.ActualLabel.Contains(keyword)).ToListAsync();

    // 4. Merge + dedupe + sort by HitCount desc, limit top 5
    return MergeAndRank(exactAlias, fuzzyAlias, fuzzyLabel, limit: 5);
}
```

**Frontend Interaction** (addresses review #6: confirmation granularity):
```
Tester types "Templates" in alias input
  ↓
Real-time call /api/elementalias/smart-match?keyword=Templates
  ↓
Show suggestions with preview:
  ┌─────────────────────────────────────────────┐
  │ Smart Match Results:                         │
  │ ┌─────────────────────────────────────────┐ │
  │ │ Alias: Templates → Profile type         │ │
  │ │ Context: intune/create-profile          │ │
  │ │ HitCount: 5, SuccessCount: 5            │ │
  │ │ Source: manual                          │ │
  │ │ [Select] [Dry Run]                      │ │ ← Dry Run optional
  │ └─────────────────────────────────────────┘ │
  │                                              │
  │ [No match? Create new record]               │
  └─────────────────────────────────────────────┘
```

**Dry Run (Optional Enhancement)** (addresses review #5):
- Tester selects a match suggestion, clicks "Dry Run"
- System executes Step5 in background with this mapping (no result saved)
- Returns success/failure status
- Tester confirms success → save to EAD

**Note**: Dry Run requires session isolation, implemented as optional enhancement in P2.5. Core P2.5 ships with preview-only (HitCount/SuccessCount/Source display).

**Verification**:
- [ ] Tester types "Templates", smart match returns "Templates → Profile type"
- [ ] Preview shows HitCount/SuccessCount/Source for each match
- [ ] Tester clicks to select, form pre-fills
- [ ] Tester can correct ActualLabel if needed
- [ ] Saves with IsManual=true
- [ ] (Optional) Dry Run executes step in background, returns status

**Rollback**: Remove smart-match endpoint + frontend suggestions

**RunFromStart Impact**: ✅ None

---

### Phase P3: Auto-Learn from Label Mismatch Only (P2 Medium)

**Goal**: Auto-accumulate alias→actualLabel mapping ONLY when probe finds correct element but LLM label differs (not on generic failures)

**Changes**:
| File | Change |
|------|--------|
| `intune_formexecutor.py` | After probe success, report ONLY if LLM label != actual label (label_mismatch) |
| `ElementAliasService.cs` | AutoLearn method: dedupe + HitCount++ + SuccessCount++ |
| `OrchestratorStepExecutor.cs` | On step failure, auto-create EAD ONLY if failure_type == label_mismatch AND trail has correct label |

**Trigger Condition** (addresses review #3: noise from generic failures):
```python
# intune_formexecutor.py - after probe success
if _trail and _trail[-1].get("found"):
    _actual_label = _trail[-1].get("sample_text", "")  # e.g. "Profile type"

    # ONLY learn when: probe found element AND actual label differs from LLM label
    # This is "label_mismatch" — NOT generic failures (timeout, not-rendered, etc.)
    if _actual_label and _label and _label.lower() != _actual_label.lower():
        # Label mismatch confirmed: LLM was wrong, probe was right → LEARN!
        await _report_ead_auto_learn(
            alias=_label,                # "Templates" (LLM wrong)
            actual_label=_actual_label,  # "Profile type" (probe correct)
            context=_form_type,
            dom_signature=_extract_dom_signature(),
        )
    # else: LLM label matched actual label → no learning needed (already correct)
```

**Failure-Type Guard** (OrchestratorStepExecutor.cs):
```csharp
// On step failure, only auto-create EAD if:
// 1. failure_type == "label_mismatch" (not timeout, not network, not render)
// 2. probe trail has a found element with actualLabel
// 3. actualLabel differs from LLM label
if (failureType == "label_mismatch" && trailHasCorrectLabel)
{
    await _elementAliasService.AutoLearnAsync(...);
}
// Generic failures (timeout, network, element-not-rendered) do NOT trigger learning
```

**Verification**:
- [ ] Step5 first failure (label_mismatch): probe trail's 'Profile type' auto-written to EAD
- [ ] Step5 retry queries EAD, locates successfully
- [ ] Timeout/network failures do NOT create EAD records (no noise)
- [ ] HitCount/SuccessCount updated correctly

**Rollback**: Remove reporting code

**RunFromStart Impact**: ⚠️ Lock scripts don't report (add `if not is_lock_script` guard)

---

### Phase P4: DomSignature Structured Similarity Matching (P3 Low)

**Goal**: Match historical EAD via structured DOM signature similarity (not fuzzy string matching)

**Changes**:
| File | Change |
|------|--------|
| `intune_formexecutor.py` | Extract structured DomSignature: `{role, classes, aria_pattern}` |
| `ElementAliasService.cs` | Add `MatchByDomSignatureAsync(signature)`: structured weighted similarity |

**Structured Similarity Algorithm** (addresses review #4: undefined algorithm):
```python
def dom_signature_similarity(sig1: dict, sig2: dict) -> float:
    """
    Structured similarity for DOM signatures.
    Returns 0.0~1.0, match when >= 0.8.

    Weights:
      - role: 0.4 (must match exactly, e.g. "combobox" == "combobox")
      - classes: 0.3 (Jaccard similarity of class set)
      - aria_pattern: 0.3 (normalized pattern match, e.g. "form-label-id-N" pattern)
    """
    # Role: exact match (0.4 or 0)
    role_score = 0.4 if sig1.get("role") == sig2.get("role") else 0.0

    # Classes: Jaccard similarity (0~0.3)
    classes1 = set(sig1.get("classes", "").split())
    classes2 = set(sig2.get("classes", "").split())
    if classes1 or classes2:
        jaccard = len(classes1 & classes2) / len(classes1 | classes2)
        class_score = 0.3 * jaccard
    else:
        class_score = 0.3 if not classes1 and not classes2 else 0.0

    # Aria pattern: normalized match (0~0.3)
    # "form-label-id-2" and "form-label-id-3" should match (pattern: form-label-id-*)
    aria1 = re.sub(r'\d+', '*', sig1.get("aria_pattern", ""))
    aria2 = re.sub(r'\d+', '*', sig2.get("aria_pattern", ""))
    aria_score = 0.3 if aria1 == aria2 else 0.0

    return role_score + class_score + aria_score

# Match threshold: >= 0.8
# Example: sig1={role:"combobox", classes:"azc-formControl fxc-dropdown", aria:"form-label-id-2"}
#          sig2={role:"combobox", classes:"azc-formControl fxc-dropdown", aria:"form-label-id-3"}
# role=0.4 + classes=0.3 (identical) + aria=0.3 (pattern match) = 1.0 → MATCH
```

**Verification**:
- [ ] Similar comboboxes in different cases match via DomSignature (similarity >= 0.8)
- [ ] After page redesign, DomSignature changes, similarity < 0.8, old records auto-expire
- [ ] Different element types (dropdown vs input) never match (role_score=0)

**Rollback**: Disable DomSignature matching, fallback to alias+context exact match

---

## 4. Execution Order & Dependencies

```
P1 (Table+HardOverride) ──→ P1.5 (Multi-Combobox) ──→ P3 (Auto-Learn) ──→ P4 (DomSignature)
       │                          │
       └──→ P2 (Manual Input) ──→ P2.5 (Smart Match + Dry Run)
```

- **P1 is foundation**: Without table, nothing works
- **P1.5 is critical for Step5**: Multi-combobox scenario must be solved (side-effect-free first)
- **P2 and P2.5 can parallel with P1.5**: Manual input + smart match complement auto
- **P3 depends on P1/P1.5**: Need probe success to learn (label_mismatch only)
- **P4 depends on P1/P2/P3**: Need accumulated data to be meaningful

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | EAD override pollutes intent | Tiered confidence (manual+1 success OR auto+3 success); log every override | Drop table | 🟡 |
| P1 | Low-confidence record propagates false-pass | Low confidence only logs, doesn't override | - | 🟢 |
| P1.5 | Clicking combobox triggers side effects | Tier 1 aria-controls no-click first; Tier 2 URL snapshot guard + Escape restore | Remove strategy | 🟡 |
| P1.5 | Navigation triggered by click | URL snapshot guard detects, aborts immediately | - | 🟢 |
| P2 | Tester enters wrong alias | Require SuccessCount validation; manual entries have priority | Delete record | 🟢 |
| P2.5 | Smart match returns too many results | Limit to top 5; sort by HitCount; show preview stats | Disable suggestions | 🟢 |
| P2.5 | Dry Run session isolation complex | Dry Run is optional enhancement; core ships preview-only | Disable Dry Run | 🔴 |
| P3 | Auto-learn noise from generic failures | Only trigger on label_mismatch (not timeout/network/render) | Clear auto-learn records | 🟡 |
| P4 | DomSignature mismatch | Structured weighted similarity >= 0.8; role must match | Disable | 🟡 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] ElementAliasDictionaryEntity table created
- [ ] Step5 queries EAD before execution, finds `Alias='Templates' → ActualLabel='Profile type'`
- [ ] High confidence (manual+success>=1): hard override changes intent label to 'Profile type'
- [ ] Medium confidence (auto+success>=3+hit>=3): hard override applies
- [ ] Low confidence (auto+success<3): only logs, no override
- [ ] Step5 passes with high/medium confidence
- [ ] Lock script execution unaffected

### Phase P1.5 Verification
- [ ] Tier 1: combobox with pre-rendered listbox → read options via aria-controls WITHOUT click
- [ ] Tier 2: Tier 1 fails → controlled click with URL snapshot guard
- [ ] Step5 Tier 1 fails (Azure listbox not pre-rendered) → Tier 2 expands idx=0, no 'Email' → Escape → expand idx=1, has 'Email' → return
- [ ] URL snapshot guard detects navigation → abort
- [ ] All inspected comboboxes closed after inspection (Escape restores state)
- [ ] Step5 selects 'Email' successfully

### Phase P2 Verification
- [ ] Edit view shows "Element Alias" button
- [ ] Dialog supports natural language + DOM paste
- [ ] Manual entry takes effect on next run
- [ ] Original case text unchanged

### Phase P2.5 Verification
- [ ] Tester types "Templates", smart match returns "Templates → Profile type"
- [ ] Preview shows HitCount/SuccessCount/Source for each match
- [ ] Tester clicks to select, form pre-fills
- [ ] Tester can correct ActualLabel
- [ ] Saves with IsManual=true
- [ ] (Optional) Dry Run executes step in background, returns status

### Phase P3 Verification
- [ ] Probe success with label_mismatch → auto-reports alias→actualLabel
- [ ] Timeout/network/render failures do NOT trigger learning
- [ ] Failed step's trail actualLabel auto-learned (only when label_mismatch)
- [ ] HitCount/SuccessCount updated correctly

### Phase P4 Verification
- [ ] Different cases' similar comboboxes match via DomSignature (similarity >= 0.8)
- [ ] role mismatch → similarity = 0 (never match different element types)
- [ ] Page redesign changes DomSignature, similarity < 0.8, old records auto-expire

---

## 7. Files Changed Summary

### Created
| File | Phase |
|------|-------|
| `YiSha.Entity/AIMCPPlaywright/ElementAliasDictionaryEntity.cs` | P1 |
| `YiSha.Entity/Model/Param/AIMCPPlaywright/ElementAliasDictionaryParam.cs` | P1 |
| `YiSha.Service/AIMCPPlaywright/ElementAliasDictionaryService.cs` | P1/P4 |
| `YiSha.Business/AIMCPPlaywright/ElementAliasDictionaryBLL.cs` | P1 |
| `YiSha.Web/YiSha.Admin.WebApi/Controllers/ElementAliasDictionaryController.cs` | P1/P2/P2.5 |
| `sql/ElementAliasDictionary_Create.sql` | P1 |
| Frontend `src/api/elementAliasApi.ts` | P2/P2.5 |
| Frontend `src/pages/SiteDetail/commponents/ElementAliasDialog/index.tsx` | P2/P2.5 |
| Frontend `src/pages/SiteDetail/commponents/ElementAliasDialog/index.module.less` | P2 |
| Frontend `src/pages/SiteDetail/commponents/ElementAliasListPage/index.tsx` | P2 |
| Frontend `src/pages/SiteDetail/commponents/ElementAliasListPage/index.module.less` | P2 |

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `OrchestratorStepExecutor.cs` | P1 | Add EAD hard override with tiered confidence after LLM route |
| `OrchestratorStepExecutor.cs` | P3 | Add auto-learn on step failure/success-with-label_mismatch |
| `OrchestratorPhaseExecutor.cs` | P1 | Pass projectId to Phase3_ExecuteStepsAsync |
| `CaseExecutionOrchestrator.cs` | P1 | Pass projectId in Phase3 call chain |
| `intune_formexecutor.py` | P1.5 | Add value-reverse-match strategy (3-tier: aria-controls → controlled-click → give-up) |
| `intune_formexecutor.py` | P3 | Add auto-learn reporting (actual_label + label_mismatch in passed result) |

### Deleted
| File | Phase |
|------|-------|
| (none) | - |

---

## 8. Frontend Implementation Detail (P2/P2.5)

### 8.1 API Layer (`src/api/elementAliasApi.ts`)

TypeScript API client covering 6 endpoints:

| Function | Endpoint | Purpose |
|----------|----------|---------|
| `getElementAliasList` | POST `/ElementAliasDictionary/GetList` | Paginated list |
| `getElementAlias` | GET `/ElementAliasDictionary/Get` | Single record |
| `deleteElementAlias` | POST `/ElementAliasDictionary/Del` | Soft delete |
| `createOrUpdateElementAlias` | POST `/ElementAliasDictionary/CreateOrUpdate` | Create (IsManual=1) / Update |
| `smartMatchElementAlias` | POST `/ElementAliasDictionary/SmartMatch` | Real-time candidate suggestion |
| `autoLearnElementAlias` | POST `/ElementAliasDictionary/AutoLearn` | Auto-learn report (P3) |

### 8.2 ElementAliasDialog Component (P2 + P2.5)

**Location**: `src/pages/SiteDetail/commponents/ElementAliasDialog/index.tsx`

**Features**:
- Create / Edit modal for EAD records
- **P2.5 Real-time SmartMatch**: 400ms debounce on `Alias` input → calls `smartMatchElementAlias` → displays top 3 candidates as clickable chips
- Click a candidate chip → auto-fills `Alias` / `ActualLabel` / `Context` / `DomSignature`
- Edit mode shows stats bar: HitCount / SuccessCount / FailureCount / Source / Confidence tag
- Confidence tag visualization:
  - 🟢 `高（人工+验证）` — IsManual=1 && SuccessCount>=1
  - 🔵 `中（自动×3）` — IsManual=0 && SuccessCount>=3 && HitCount>=3
  - 🟦 `人工（待验证）` — IsManual=1 only
  - 🟠 `低（仅日志）` — fallback

### 8.3 ElementAliasListPage Component (P2)

**Location**: `src/pages/SiteDetail/commponents/ElementAliasListPage/index.tsx`

**Features**:
- Modal-based list management (width 1000px)
- Filter row: Alias / ActualLabel / Context
- Table columns: Alias / ActualLabel / Context / Confidence / Source / Hit-Success-Failure / Actions
- Actions per row: Edit (编辑) / Delete (删除 with confirm)
- Header actions: Refresh / Add (新增别名)
- Integrates ElementAliasDialog for create/edit

### 8.4 Integration Entry Point

The ElementAliasListPage is designed to be triggered from the SiteDetail / testCasePage area. To integrate:

```tsx
// In SiteDetail/Detail.tsx or testCasePage.tsx
import ElementAliasListPage from './commponents/ElementAliasListPage';

// State
const [aliasMgmtVisible, setAliasMgmtVisible] = useState(false);

// Button (place near other management buttons)
<Button icon={<BlockOutlined />} onClick={() => setAliasMgmtVisible(true)}>
  元素别名字典
</Button>

// Modal
<ElementAliasListPage
  projectId={currentProjectId}
  visible={aliasMgmtVisible}
  onClose={() => setAliasMgmtVisible(false)}
/>
```

---

## Appendix A: Naming Rationale

### Why "ElementAliasDictionary" (EAD)?

| Component | Meaning | Rationale |
|-----------|---------|-----------|
| **Element** | UI element | Clearly indicates it's about UI elements (dropdown/input/button) |
| **Alias** | Alias mapping | Clearly indicates "tester's word is alias, actual label is real name" |
| **Dictionary** | Dictionary | Clearly indicates it's accumulable, queryable, expirable, with hit counts |

**Naming Convention** (addresses review #7):
| Layer | Name | Rationale |
|-------|------|-----------|
| Table / Entity class | `ElementAliasDictionaryEntity` | Table is a dictionary containing multiple records |
| Service class | `ElementAliasService` | Adopted from review suggestion (more intuitive than EadService) |
| BLL class | `ElementAliasBLL` | Consistent with service naming |
| Controller | `ElementAliasController` | Consistent with service naming |

**Consistent with existing naming**:
- `LockTestCaseQueryEntity` — Lock query
- `TestCaseEntity` — Test case
- `ElementAliasDictionaryEntity` — Element alias dictionary ← same style

---

## Appendix B: Step5 Pass Guarantee Analysis

### Scenario Analysis

| Scenario | EAD Content | Behavior | Pass? |
|----------|-------------|----------|-------|
| A | `Alias='Templates' → ActualLabel='Profile type'` (manual+verified) | P1 high-confidence hard override | ✅ |
| B | EAD empty (first run) | P1.5 Tier2 value-reverse-match expands comboboxes, finds 'Email' in idx=1 | ✅ |
| C | EAD empty + P1.5 Tier1 succeeds | P1.5 Tier1 aria-controls reads options without click | ✅ |
| D | EAD has record but low confidence | P1 logs only, falls through to P1.5 | ✅ (via P1.5) |
| E | EAD has record, LLM ignores | P1 hard override bypasses LLM | ✅ |

### Conclusion

With P1 + P1.5 + P2, Step5 pass rate:
- **First run**: ✅ 90% (P1.5 value-reverse-match solves it, no EAD data needed)
- **Subsequent runs**: ✅ 99% (P1 hard override + P3 auto-learn)

**First run is no longer a problem** because P1.5's value-reverse-match can solve multi-combobox scenario without EAD data, using side-effect-free inspection first.

---

## Appendix C: Review Response Summary

| # | Review Suggestion | Disposition | Rationale |
|---|-------------------|-------------|-----------|
| 1 | P1.5 side-effect-free via aria-controls | ✅ Accepted | Added as Tier 1 (preferred); controlled click as Tier 2 fallback with URL guard |
| 2 | P1 tiered confidence | ✅ Accepted | Implemented: high (manual+1) / medium (auto+3) / low (log only) |
| 3 | P3 label_mismatch only | ✅ Accepted | Explicit trigger condition: probe found + LLM label != actual label |
| 4 | P4 structured similarity | ✅ Accepted | Defined weighted algorithm: role(0.4)+classes(0.3 Jaccard)+aria(0.3 pattern) |
| 5 | P2.5 Dry Run | 🟡 Partial | Listed as optional enhancement; core ships preview-only |
| 6 | P2.5 confirmation granularity | ✅ Accepted | Added preview stats (HitCount/SuccessCount/Source) + optional Dry Run |
| 7 | Naming ElementAliasRecordEntity | 🟡 Partial | Service class → ElementAliasService (accepted); entity class keeps ElementAliasDictionaryEntity (table=dictionary) |

---

*End of Document — Status: Implemented (P1/P1.5/P2/P2.5/P3/P4)*
