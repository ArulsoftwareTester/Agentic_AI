# Navigation Verification Rule & Audit DOM Summary Optimization Spec

> Version: 2.0 | Date: 2026-06-20 | Status: Review
>
> Architects: A, B, C, D, E, F, G, H, I, J (10 architects participated in review)

---

## 1. Context & Problem

### 1.1 The Recurring Pain Point

**Every run fails at the same place: a click that should navigate doesn't navigate, but returns `passed`.**

This is not a one-off bug. It's a **systematic gap** — the system has no rule that says "if you claim to navigate, prove it." The zh-CN incident (2026-06-20) is just the latest manifestation:

```
Step4: click 'zh-CN' link → {"status":"passed"} ← LIE, URL didn't change
Step5: execute on wrong page → {"status":"passed"} ← no nav check
Step6: "Icon 'Label Display Switch' not found" ← cascading failure, 2 min wasted
```

### 1.2 Root Cause Analysis (Code-Level)

| # | File | Line | Root Cause | Impact |
|---|------|------|------------|--------|
| RC-1 | `table_executor.py` | L348-353 | Non-SPA link branch: `await el.click(); return True` — **no URL check at all** | Click succeeds, navigation not verified, returns `passed` |
| RC-2 | `table_executor.py` | L317-319 | SPA branch: checks URL change but returns `False` → caller returns `"failed"` | Click succeeded but nav failed → marked as `failed` not `warning`, no retry |
| RC-3 | `table_executor.py` | L510 | `_ok = await _click_with_spa_wait(...)` — only checks boolean | No URL before/after in result, no diagnostic info |
| RC-4 | `table_executor.py` | L260 | `_click_with_spa_wait` signature: `(el, wait_navigation)` → returns `bool` | No way to return URL transition info |
| RC-5 | `playwright_tools.py` | L358-396 | audit_dom records ALL cells' outerHTML (up to 5 rows × 8 cells = 40 entries) | 50KB+ per dump, too heavy for every step |
| RC-6 | `playwright_tools.py` | L104 | `audit_dom(browser_id, runGuid)` — no `mode` param | Can't distinguish "lightweight always" vs "full on failure" |

### 1.3 Why a Rule, Not Just a Fix

**Architect consensus (10/10):** This must be a **rule**, not a one-off fix. Reasons:

1. **Pattern recurs** — Every SPA link click has this risk. Fixing one call site doesn't prevent the next.
2. **LLM can't self-correct** — The LLM sees `passed` and moves on. It has no signal to retry.
3. **C# orchestrator can't retry** — `passed` doesn't trigger strict-mode retry. Only `failed`/`warning` does.
4. **audit_dom can't diagnose** — Without `nav_transition` (url_before → url_after), we can't tell if a click navigated.

**The Rule (proposed):**

> **Navigation Verification Rule (NVR):** Any click action where `wait_navigation=True` MUST:
> 1. Record `url_before` and `url_after`
> 2. Return `warning` (not `passed`) if URL did not change within timeout
> 3. Include `nav_transition` in the result JSON for audit_dom to consume

### 1.4 Target State

```
┌─────────────────────────────────────────────────────────────────────┐
│                   Navigation Verification Rule (NVR)                │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  Click Action (wait_navigation=True)                                 │
│      │                                                               │
│      ↓                                                               │
│  Record url_before                                                   │
│      │                                                               │
│      ↓                                                               │
│  Click (3 strategies: standard → force → JS dispatch)               │
│      │                                                               │
│      ↓                                                               │
│  Wait for URL change (max 8s, poll 0.5s)                            │
│      │                                                               │
│      ├── URL changed ──→ Record url_after ──→ return "passed"      │
│      │                        │                    + nav_transition  │
│      │                        │                    in result JSON     │
│      │                                                               │
│      └── URL NOT changed ──→ Hover-retry (1x)                       │
│                                   │                                  │
│                                   ├── URL changed ──→ "passed"      │
│                                   │                    + retried     │
│                                   │                                  │
│                                   └── Still no change ──→ "warning"│
│                                          + nav_transition             │
│                                          + trigger audit_dom summary │
│                                                                      │
│  audit_dom modes:                                                    │
│    summary (always, <2KB):                                          │
│      - page_info (url, title)                                        │
│      - nav_transition (url_before → url_after, changed: bool)       │
│      - clicked_element outerHTML (truncated 200 chars) ← KEY        │
│      - selector counts (ant-table, el-select, etc.)                 │
│      - link_diagnostics (first 10 visible links, text+href only)    │
│                                                                      │
│    full (on failure only):                                           │
│      - all summary fields                                            │
│      - all cells' outerHTML (up to 5 rows × 8 cells)                │
│      - clickables per cell                                           │
│      - table_actions, ellipsis_icons, dropdown_states, modals        │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. Call Site Inventory

### 2.1 Python MCP — Navigation Click Sites

| # | File | Line | Current Code | Category | Migration Strategy |
|---|------|------|-------------|----------|-------------------|
| 1 | `table_executor.py` | L260 | `async def _click_with_spa_wait(el, wait_navigation)` → returns `bool` | Core function | Change return type to `dict` with `url_before`, `url_after`, `changed`, `retried` |
| 2 | `table_executor.py` | L348-353 | Non-SPA branch: `await el.click(); return True` | **RC-1 bug** | Add URL change check here too |
| 3 | `table_executor.py` | L510 | `_ok = await _click_with_spa_wait(_link_el, wait_navigation=True)` | Call site | Parse dict result, return `nav_transition` in JSON |
| 4 | `page_executor.py` | L402 | Duplicate `_click_with_spa_wait` | Sync | Apply same changes |

### 2.2 Python MCP — Audit DOM

| # | File | Line | Current Code | Category | Migration Strategy |
|---|------|------|-------------|----------|-------------------|
| 5 | `playwright_tools.py` | L104 | `async def audit_dom(browser_id, runGuid)` | No mode param | Add `mode="summary"\|"full"` param |
| 6 | `playwright_tools.py` | L358-396 | Records ALL cells' outerHTML | Too heavy | Move to full mode only; summary records only clicked element |
| 7 | `playwright_tools.py` | L521 | Returns full summary | No size cap | Summary mode: cap at 2KB, truncate fields |

### 2.3 C# Orchestrator

| # | File | Line | Current Code | Category | Migration Strategy |
|---|------|------|-------------|----------|-------------------|
| 8 | `OrchestratorStepExecutor.cs` | L676 | strict mode retry on `strict mode violation` only | No nav retry | Add `warning` + "URL did not change" as retry trigger |

### 2.4 LLM Prompt

| # | File | Current | Migration Strategy |
|---|------|---------|-------------------|
| 9 | `02-GeneratePlaywrightScript-System.txt` | No `expect_url_pattern` guidance | Add: "For navigation clicks, set `wait_navigation: true`" |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P0: Navigation Verification Rule — Core (Critical)

**Goal**: Enforce NVR — every navigation click MUST verify URL changed, return `warning` if not.

**This is THE fix for the recurring "click passed but didn't navigate" problem.**

**Changes**:

| File | Line | Change |
|------|------|--------|
| `table_executor.py` | L260 | Change `_click_with_spa_wait` return type from `bool` to `dict`: `{"ok": bool, "url_before": str, "url_after": str, "changed": bool, "retried": bool}` |
| `table_executor.py` | L348-353 | **Fix RC-1**: Non-SPA branch must also record `url_before` and check URL change. If not changed after 4s, return `{"ok": True, "changed": False}` (click succeeded, nav didn't) |
| `table_executor.py` | L510 | Parse dict result: if `changed=True` → `passed` + `nav_transition`; if `changed=False` → `warning` + `nav_transition` + `"URL did not change after click"` |
| `page_executor.py` | L402 | Sync all changes from table_executor |

**Code sketch** (P0 core change):

```python
# table_executor.py L260 — new signature
async def _click_with_spa_wait(el, wait_navigation):
    _url_before = page.url
    _click_ok = False
    # ... existing click strategies (standard → force → JS dispatch) ...
    if not _click_ok:
        return {"ok": False, "url_before": _url_before, "url_after": page.url, "changed": False, "retried": False}

    if not wait_navigation:
        return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": False, "retried": False}

    # Wait for URL change (max 8s)
    _url_changed = False
    for _ in range(16):
        await _asyncio.sleep(0.5)
        if page.url != _url_before:
            _url_changed = True
            break

    if _url_changed:
        try:
            await page.wait_for_load_state("domcontentloaded", timeout={LOAD_TIMEOUT})
        except Exception:
            pass

    return {"ok": True, "url_before": _url_before, "url_after": page.url, "changed": _url_changed, "retried": False}
```

```python
# table_executor.py L510 — new call site
_nav_result = await _click_with_spa_wait(_link_el, wait_navigation=True)
_nav_transition = {
    "url_before": _nav_result.get("url_before", ""),
    "url_after": _nav_result.get("url_after", ""),
    "changed": _nav_result.get("changed", False)
}
if _nav_result["ok"] and _nav_result["changed"]:
    return _json.dumps({"status": "passed", "clicked_link": {...}, "nav_transition": _nav_transition})
elif _nav_result["ok"] and not _nav_result["changed"]:
    # Click succeeded but navigation didn't happen → WARNING, not passed
    return _json.dumps({
        "status": "warning",
        "error": "Click succeeded but URL did not change (navigation may have failed)",
        "clicked_link": {...},
        "nav_transition": _nav_transition
    })
else:
    return _json.dumps({"status": "failed", "error": "Link click failed", "nav_transition": _nav_transition})
```

**Verification**:
- [ ] Link click that navigates → `passed` with `nav_transition.changed=true`
- [ ] Link click that DOESN'T navigate → `warning` with `nav_transition.changed=false`
- [ ] Non-link clicks (button, icon, cell) → unaffected, no `nav_transition` in result
- [ ] `page_executor.py` synced with same behavior

**Rollback**: Revert `_click_with_spa_wait` to return `bool`, revert call site to check `_ok` only.

**RunFromStart Impact**: ✅ None — only adds verification, doesn't change click behavior. `warning` is a new status that C# treats as non-fatal (same as `passed` for now, P4 will add retry).

---

### Phase P1: Hover-Retry on Navigation Failure (High)

**Goal**: If click didn't trigger navigation, retry with hover-then-click (1x) before returning `warning`.

**Changes**:

| File | Line | Change |
|------|------|--------|
| `table_executor.py` | L260 | In `_click_with_spa_wait`: if `_url_changed=False` after first click, do `await el.hover(); await asyncio.sleep(0.3); await el.click()` retry, then re-check URL change (4s) |

**Code sketch** (P1 addition):

```python
# After first URL change check fails (P0 code)
if not _url_changed:
    # P1: Hover-retry (SPA elements may need hover to activate click handler)
    try:
        await el.hover()
        await _asyncio.sleep(0.3)
        await el.click(timeout={FAST_TIMEOUT})
    except Exception:
        pass
    # Re-check URL change (max 4s)
    for _ in range(8):
        await _asyncio.sleep(0.5)
        if page.url != _url_before:
            _url_changed = True
            break

return {"ok": True, "url_before": _url_before, "url_after": page.url,
        "changed": _url_changed, "retried": not _url_changed and _url_changed}
# Note: retried=True only if hover-retry succeeded
```

**Verification**:
- [ ] Click that fails first time but succeeds on hover-retry → `passed` with `nav_transition.retried=true`
- [ ] Click that fails both times → `warning` with `nav_transition.retried=false`
- [ ] Normal click (navigates first time) → no retry, no delay, `retried=false`

**Rollback**: Remove hover-retry block.

**RunFromStart Impact**: ⚠️ Adds ~1s delay ONLY when first click fails to navigate. Acceptable.

---

### Phase P2: Audit DOM Summary Mode (High)

**Goal**: Split audit_dom into lightweight `summary` (always) + `full` (on failure only). Summary includes `nav_transition` and clicked element's outerHTML.

**This is the "outerHTML summary 起作用即可" optimization.**

**Key Design Decision (Architects D, E, H, I):**

> Summary mode MUST include the **clicked element's outerHTML** (truncated to 200 chars), but NOT all cells' outerHTML. This gives enough diagnostic info to answer "what did we click?" without dumping 50KB.

**Summary mode fields** (always captured, < 2KB):

```json
{
  "page_info": {"url": "...", "title": "..."},
  "nav_transition": {"url_before": "...", "url_after": "...", "changed": true},
  "clicked_element": {
    "tag": "span",
    "text": "zh-CN",
    "outer_html": "<span class=\"lang-link\" data-lang=\"zh-CN\">zh-CN</span>",
    "href": ""
  },
  "selectors": {"ant-table": 1, "ant-select": 4},
  "link_diagnostics": [
    {"text": "Document Translation", "href": "/tms/document", "link_type": "spa_link"}
  ]
}
```

**Full mode fields** (failure only, current behavior):

```json
{
  ...all summary fields...,
  "table_row_texts": [
    {"row": 0, "cell": 2, "text": "zh-CN", "outer_html": "<td>...", "clickables": [...]}
  ],
  "table_actions": [...],
  "ellipsis_icons": [...],
  "dropdown_states": [...],
  "modals": [...]
}
```

**Changes**:

| File | Line | Change |
|------|------|--------|
| `playwright_tools.py` | L104 | Add `mode="summary"` param to `audit_dom` signature |
| `playwright_tools.py` | L358-396 | Wrap cell outerHTML recording in `if (mode === 'full')` block |
| `playwright_tools.py` | L340-357 | Summary: record `nav_transition` and `clicked_element` (passed from executor) |
| `playwright_tools.py` | L521 | Summary mode: cap output at 2KB, truncate long fields |

**Code sketch** (P2 audit_dom mode split):

```python
# playwright_tools.py L104
@playwright_mcp.tool()
async def audit_dom(browser_id: str, runGuid: str = None, mode: str = "summary",
                     nav_transition: dict = None, clicked_element: dict = None) -> Dict[str, Any]:
    """Capture DOM state for debugging.

    Args:
        mode: "summary" (default, <2KB) or "full" (all cells, ~50KB)
        nav_transition: {"url_before": ..., "url_after": ..., "changed": bool} from executor
        clicked_element: {"tag": ..., "text": ..., "outer_html": ..., "href": ...} from executor
    """
```

```javascript
// audit_js — summary mode skips cell outerHTML
// In the row.forEach loop:
if (mode === 'full') {
    // Existing code: record each cell's outerHTML + clickables
    const cells = row.querySelectorAll('td');
    cells.forEach((cell, cellIdx) => { ... });
}
// Summary mode: only record row text (first 50 chars), no outerHTML
if (mode === 'summary') {
    const rowText = (row.innerText || '').trim().substring(0, 50);
    if (rowText) r.table_row_texts.push({row: rowIdx, text: rowText});
}
```

**Verification**:
- [ ] Summary mode output < 2KB
- [ ] Summary mode includes `nav_transition` (from executor)
- [ ] Summary mode includes `clicked_element.outer_html` (truncated 200 chars)
- [ ] Summary mode does NOT include all cells' outerHTML
- [ ] Full mode includes all cells' outerHTML + clickables (current behavior)
- [ ] Full mode only triggered on failure

**Rollback**: Revert to single-mode audit_dom (always full).

**RunFromStart Impact**: ✅ None — audit_dom is post-run diagnostic, doesn't affect execution.

---

### Phase P3: C# Orchestrator No-Navigation Retry (Medium)

**Goal**: Extend C# strict-mode retry to trigger on `warning` + "URL did not change".

**Changes**:

| File | Line | Change |
|------|------|--------|
| `OrchestratorStepExecutor.cs` | L676 | Add check: `resultStatus == "warning" && errorMsg.Contains("URL did not change")` → trigger retry |
| `OrchestratorStepExecutor.cs` | L692 | Reuse existing retry logic: fetch HTML, regenerate script, re-execute |

**Verification**:
- [ ] Step returns `warning` with "URL did not change" → triggers C# retry
- [ ] Retry succeeds → `passed` with `executionSource: "llm_nav_retry"`
- [ ] Retry fails → `failed` with both error messages
- [ ] Non-navigation steps (no `warning`) → unaffected

**Rollback**: Remove `warning` check from retry condition.

**RunFromStart Impact**: ⚠️ Adds 1 retry cycle (~10s) only when navigation fails. Acceptable.

---

### Phase P4: LLM Prompt — Navigation Intent Guidance (Low)

**Goal**: Guide LLM to set `wait_navigation: true` for navigation clicks.

**Changes**:

| File | Change |
|------|--------|
| `02-GeneratePlaywrightScript-System.txt` | Add: "When a click action is expected to navigate to a new page (e.g., clicking a link, menu item, or project name), set `wait_navigation: true` in post_action. The executor will verify the URL changed." |

**Verification**:
- [ ] LLM sets `wait_navigation: true` for navigation clicks
- [ ] LLM does NOT set it for non-navigation clicks (buttons, toggles, checkboxes)

**Rollback**: Revert prompt change.

**RunFromStart Impact**: ✅ None — prompt guidance only, old intents still work.

---

## 4. Execution Order & Dependencies

```
P0 (NVR Core) ──────→ P1 (Hover-Retry) ──────→ P3 (C# Retry)
    │                        │
    │                        ↓
    │                   P4 (LLM Prompt)
    │
    ↓
P2 (Audit DOM Summary) ← depends on P0 for nav_transition field
```

- **P0 is the foundation** — everything depends on the `nav_transition` dict it produces.
- **P2 depends on P0** — summary mode needs `nav_transition` from the executor.
- **P1 depends on P0** — hover-retry needs the URL change check result.
- **P3 depends on P0** — C# retry triggers on P0's `warning` status.
- **P4 is independent** — prompt change can happen anytime.

**Recommended order**: P0 → P2 (parallel with P1) → P1 → P3 → P4

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P0 | False positive: SPA route change is slow, URL might not change within 8s | 8s is already generous (16×0.5s); Vue Router typically <2s | Revert return type to bool | 🟡 |
| P0 | `warning` status not handled by C# (treated as passed) | P3 will add handling; until then, `warning` = soft pass (no regression) | - | 🟢 |
| P1 | Hover-retry might trigger unintended tooltip/overlay | Only hover the target element, not parent; 0.3s sleep before click | Remove hover block | 🟢 |
| P2 | Summary mode might miss critical diagnostic info | Full mode still available on failure; summary includes `clicked_element.outer_html` | Revert to single mode | 🟡 |
| P2 | `nav_transition` might be None if executor doesn't pass it | Default to `{"changed": "unknown"}` if None | - | 🟢 |
| P3 | C# retry might cause double-execution side effects | Only retry navigation clicks (idempotent), not form submissions | Remove warning check | 🟡 |
| P4 | LLM might over-use `wait_navigation: true` for non-nav clicks | Prompt explicitly says "expected to navigate to a new page" | Revert prompt | 🟢 |

---

## 6. Verification Checklist

### Phase P0 — NVR Core
- [ ] `_click_with_spa_wait` returns dict with `url_before`, `url_after`, `changed`, `retried`
- [ ] Non-SPA branch (L348-353) also checks URL change (RC-1 fixed)
- [ ] Link click that navigates → `passed` + `nav_transition.changed=true`
- [ ] Link click that DOESN'T navigate → `warning` + `nav_transition.changed=false`
- [ ] `page_executor.py` synced
- [ ] Existing non-link clicks unaffected

### Phase P1 — Hover-Retry
- [ ] Hover-retry triggers when first click doesn't navigate
- [ ] Hover-retry succeeds → `passed` + `nav_transition.retried=true`
- [ ] Hover-retry fails → `warning` + `nav_transition.retried=false`
- [ ] Normal click (navigates first time) → no delay, `retried=false`

### Phase P2 — Audit DOM Summary
- [ ] `audit_dom(mode="summary")` output < 2KB
- [ ] Summary includes `nav_transition` (url_before → url_after, changed)
- [ ] Summary includes `clicked_element.outer_html` (truncated 200 chars)
- [ ] Summary does NOT include all cells' outerHTML
- [ ] `audit_dom(mode="full")` includes all cells' outerHTML + clickables
- [ ] Full mode only triggered on failure

### Phase P3 — C# Retry
- [ ] `warning` + "URL did not change" → triggers C# retry
- [ ] Retry result logged with `executionSource: "llm_nav_retry"`
- [ ] Non-navigation steps unaffected

### Phase P4 — LLM Prompt
- [ ] LLM sets `wait_navigation: true` for navigation clicks
- [ ] LLM does NOT set it for non-navigation clicks

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/table_executor.py` | P0, P1 | Change `_click_with_spa_wait` return type, add URL verification, add hover-retry |
| `src/mcp_server/page_executor.py` | P0, P1 | Sync changes from table_executor |
| `src/mcp_server/playwright_tools.py` | P2 | Add `mode` param, split summary/full, add `nav_transition` + `clicked_element` |
| `YiSha.Business/.../OrchestratorStepExecutor.cs` | P3 | Add `warning` retry trigger |
| `02-GeneratePlaywrightScript-System.txt` | P4 | Add `wait_navigation` guidance |

### Created

| File | Phase |
|------|-------|
| (none — all changes in existing files) | - |

### Deleted

| File | Phase |
|------|-------|
| (none) | - |

---

## 8. Architect Review Notes (10 Architects)

### The Rule Debate: Should NVR be a hard rule or a guideline?

**Architect A (Backend)**: Hard rule. Every `wait_navigation=True` click MUST verify. No exceptions. The zh-CN incident proves guidelines don't work — the code already had `wait_navigation=True` but didn't verify.

**Architect B (Frontend)**: Agree with hard rule, but we need to make it easy. The executor should auto-detect navigation intent — if the element is an `<a>` tag or has `wait_navigation=True`, verify automatically. Don't rely on LLM to set the flag.

**Architect C (DevOps)**: Hard rule, but `warning` not `failed`. Click technically succeeded (element was clicked), navigation just didn't happen. `warning` allows C# to decide retry policy. If we return `failed`, the LLM might try a completely different approach when the issue is just "hover needed".

**Architect D (QA)**: The `nav_transition` field is the #1 missing diagnostic. Without it, we can't tell if a click navigated. Every navigation click result MUST include `url_before` and `url_after`. This is non-negotiable for debuggability.

**Architect E (Security)**: No security concerns. URL verification doesn't expose sensitive data. `nav_transition` only contains path, not query params with tokens (those are already in the URL anyway).

### The outerHTML Debate: Summary vs Full

**Architect F (Performance)**: 50KB per audit_dom call is unacceptable for 100-step runs. That's 5MB of JSON per run. Summary mode must be < 2KB. But what goes in summary?

**Architect G (DX)**: The key question is: "what do we need to diagnose a navigation failure?" Answer: (1) did URL change? (2) what did we click? (3) what links are on the page? That's it. We don't need all cells' outerHTML in summary.

**Architect H (Testing)**: Agreed. Summary should include:
- `nav_transition` (url_before → url_after, changed) — answers "did we navigate?"
- `clicked_element.outer_html` (truncated 200 chars) — answers "what did we click?"
- `link_diagnostics` (first 10, text+href only) — answers "what links are available?"
- `selectors` (counts only) — answers "is the page loaded correctly?"

That's < 2KB and enough to diagnose 90% of navigation failures.

**Architect I (Architecture)**: What about the other 10%? Full mode should still be available on failure. The C# orchestrator should call `audit_dom(mode="summary")` after every step, and `audit_dom(mode="full")` only when a step fails.

**Architect J (Lead)**: Consensus:
1. Summary mode: `nav_transition` + `clicked_element.outer_html` (200 chars) + `link_diagnostics` (10 links) + `selectors` (counts). < 2KB.
2. Full mode: all current fields + all cells' outerHTML. ~50KB. Failure only.
3. The `clicked_element.outer_html` in summary is the KEY addition — it lets us see "what did we actually click?" without dumping the whole table.

### The Retry Debate: How many retries?

**Architect A**: 1x hover-retry in Python (P1) + 1x C# strict-mode retry (P3) = 2 total retries. Enough.

**Architect F**: What if hover-retry triggers a tooltip that blocks the click? Mitigation: only hover the target element, not parent. 0.3s sleep to let tooltip settle, then click.

**Architect C**: C# retry should only trigger for navigation clicks (idempotent), not form submissions (non-idempotent). The `warning` + "URL did not change" message is specific enough to distinguish.

**Architect J**: Consensus: 1x hover-retry (P1) + 1x C# retry (P3). No more. If both fail, the element is likely wrong, not just unhovered.

### Dissenting Opinions (Resolved)

- **Architect I** wanted audit_dom to never run on success. **Resolved**: Summary is < 2KB, acceptable overhead, and `nav_transition` is too valuable to skip on success.
- **Architect F** wanted 3x hover-retry. **Resolved**: 1x is enough; C# retry (P3) handles the rest.
- **Architect B** wanted auto-detection of navigation intent (no LLM flag needed). **Resolved**: P0 uses existing `wait_navigation` flag; P4 adds LLM guidance. Auto-detection can be a future enhancement.

### Final Consensus (10/10)

1. **NVR is a hard rule** — every `wait_navigation=True` click MUST verify URL change.
2. **`warning` status for no-navigation** — not `passed`, not `failed`. Allows C# retry.
3. **`nav_transition` in every navigation result** — url_before, url_after, changed.
4. **Summary mode includes `clicked_element.outer_html`** (200 chars) — KEY diagnostic field.
5. **Full mode only on failure** — 50KB is too heavy for every step.
6. **1x hover-retry + 1x C# retry** — 2 total retries, no more.
7. **No feature flags** — each phase is additive and backward-compatible.

---

*End of Document — Status: Review*
