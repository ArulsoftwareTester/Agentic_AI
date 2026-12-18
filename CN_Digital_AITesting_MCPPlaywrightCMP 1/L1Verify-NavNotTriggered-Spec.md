# L1 Verify NAV_NOT_TRIGGERED False Positive Elimination

> Version: 1.0 | Date: 2026-07-06 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

L1 verify is implemented in `playwright_manager.py` L576-764. The NAV_NOT_TRIGGERED
root cause is determined at L698-706:

```python
elif (
    _l1_wait_navigation
    and not _l1_url_changed
    and not _l1_page_count_changed
    and not _via_navigate_menu       # via=navigate_menu exempt
    and not _l1_title_changed        # title change exempt
    and not _script_clicked_ok       # clicked field exempt
):
    _l1_root_cause = "NAV_NOT_TRIGGERED"
```

Existing exemptions (4):
1. `via=navigate_menu` — FAST-PATH already-on-target-page (page_template.py.tpl L1886)
2. `_l1_title_changed` — SPA view switch with title change
3. `_script_clicked_ok` — script returned `clicked` field non-empty
4. (NO_SIDE_EFFECT block) `_script_clicked_ok` — idempotent click suppression

### 1.2 Why Change

**Quantified impact** (evidence from runGuid=e7e6fb46, 2026-07-06 19:34):

| Signal | Value | Source |
|--------|-------|--------|
| script status | `passed` | MCP log L17173 |
| script navigated | `{"menu_path": "PROJECT > Dashboard"}` | MCP log L17173 |
| url_before | `dashboardPage` | backend log L27887 |
| url_after | `dashboardPage` | backend log L27887 |
| url_changed | `False` | MCP log L17180 |
| title_changed | `False` | page title "Dashboard - OneForma" unchanged |
| clicked field | absent | script returned `navigated`, not `clicked` |
| via field | absent | script used normal path, not FAST-PATH |
| L1 verdict | `NAV_NOT_TRIGGERED` | **false positive** |
| case result | 0 passed, 1 failed, 36 skipped | **entire case aborted** |

**Root cause**: Script explicitly returned `navigated: {"menu_path": ...}` indicating
the navigation action executed successfully. But L1 verify ignores this field entirely.
All 4 existing exemptions failed to match because:
- Script used normal navigation path (no `via=navigate_menu`)
- Page title unchanged (already on Dashboard)
- Script returned `navigated` field, not `clicked` field

**Recurring pattern**: User reports "好多次遇到这个问题了" — this is not an isolated
edge case. Any navigation step where:
- Target page == current page (already there), OR
- SPA navigation with no URL/title change but script reports success via `navigated`

...will hit this false positive and abort the entire case.

### 1.3 Target State

NAV_NOT_TRIGGERED judgment honors **all script-reported success signals**:

```
NAV_NOT_TRIGGERED triggered only when ALL of:
  - wait_navigation=True
  - url_changed=False
  - page_count_changed=False
  - via != navigate_menu
  - title_changed=False
  - clicked field empty
  - navigated field empty        ← NEW
  - dom_changed=False            ← NEW
```

If script reports `navigated` non-empty OR DOM significantly changed, the step is
considered to have executed (not NAV_NOT_TRIGGERED), letting backend HealRouter decide.

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | OrchestratorStepExecutor.cs | 2953-2962 | Consumes `_l1_root_cause` field, maps NAV_NOT_TRIGGERED → L1_VERIFY_FAILED | No change (consumer of L1 output) |
| 2 | OrchestratorStepExecutor.cs | 2986 | Writes L1_VERIFY_FAILED to DebugInfo | No change |

### 2.2 MCP Python (Producers)

| # | File | Line | Returns `navigated` field | Notes |
|---|------|------|--------------------------|-------|
| 1 | oneforma/page_template.py.tpl | 1994, 2001, 2014, 2031, 2035, 2043, 2047 | `{"navigated": {"menu_path"\|"url"\|"text"}}` | All navigation success paths |
| 2 | ups/page_template.py.tpl | 2147, 2154, 2167, 2187, 2191, 2202, 2206 | same | All navigation success paths |
| 3 | flow/page_template.py.tpl | 1843 | `{"navigated": {"menu_path": ...}}` | Navigation success |
| 4 | centrifuge_pricing/page_template.py.tpl | 211, 219 | `{"navigated": {"url"\|"menu"}}` | Navigation success |

### 2.3 L1 Verify Logic (Modification Target)

| # | File | Line | Current | Target |
|---|------|------|---------|--------|
| 1 | playwright_manager.py | 676-686 | Checks `via`, `clicked` fields | Add `navigated` field check |
| 2 | playwright_manager.py | 698-706 | NAV_NOT_TRIGGERED condition (6 clauses) | Add `navigated` + `dom_changed` exemptions |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | (new) test_l1_verify_nav_not_triggered.py | Cover: navigated field exempts NAV_NOT_TRIGGERED; dom_changed exempts NAV_NOT_TRIGGERED |

---

## 3. Phased Migration Plan

### Phase P1: NAV_NOT_TRIGGERED Exemption Expansion (P0)

**Goal**: Honor `navigated` field and `dom_changed` signal in NAV_NOT_TRIGGERED judgment
to eliminate false positives when script reports navigation success.

**Changes**:

| File | Change |
|------|--------|
| `src/playwright_server/playwright_manager.py` | Add `_script_navigated_ok` check for `navigated` field (parallel to existing `_script_clicked_ok`); add `not _l1_dom_changed` to NAV_NOT_TRIGGERED condition |

**Detailed diff** (L683-706):

```python
# BEFORE (L683-686):
_script_clicked_ok = (
    isinstance(_result_for_l1, dict)
    and bool(_result_for_l1.get("clicked"))
)

# AFTER (L683-690):
_script_clicked_ok = (
    isinstance(_result_for_l1, dict)
    and bool(_result_for_l1.get("clicked"))
)
# P-Fix-NavigatedField: script returns navigated field when navigation action
# executed (menu_path/url/text). Honor it to avoid NAV_NOT_TRIGGERED false
# positive when target page == current page (URL unchanged, already there).
_script_navigated_ok = (
    isinstance(_result_for_l1, dict)
    and bool(_result_for_l1.get("navigated"))
)
```

```python
# BEFORE (L698-706):
elif (
    _l1_wait_navigation
    and not _l1_url_changed
    and not _l1_page_count_changed
    and not _via_navigate_menu
    and not _l1_title_changed
    and not _script_clicked_ok
):
    _l1_root_cause = "NAV_NOT_TRIGGERED"

# AFTER (L698-708):
elif (
    _l1_wait_navigation
    and not _l1_url_changed
    and not _l1_page_count_changed
    and not _via_navigate_menu
    and not _l1_title_changed
    and not _script_clicked_ok
    and not _script_navigated_ok      # NEW: script reported navigation success
    and not _l1_dom_changed           # NEW: DOM significantly changed (SPA content switch)
):
    _l1_root_cause = "NAV_NOT_TRIGGERED"
```

**Verification**:

- [ ] Re-run case runGuid=e7e6fb46 scenario: Step1 "Click navigation link for PROJECT > Dashboard" on already-Dashboard page → Step1 PASSES (script returned `navigated` field)
- [ ] NAV_NOT_TRIGGERED still triggers for genuine failures: click menu item, URL/title/DOM all unchanged, script returns no `navigated`/`clicked` field
- [ ] L1 verify log shows: when `navigated` field present, no `NAV_NOT_TRIGGERED` in root_cause
- [ ] L1 verify log shows: when `dom_changed=True`, no `NAV_NOT_TRIGGERED` in root_cause
- [ ] Existing Step15 (toggle checkbox) still passes — no regression

**Rollback**: Revert single edit to `playwright_manager.py` L683-706 (restore original
6-clause condition, remove `_script_navigated_ok` variable).

**RunFromStart Impact**: ✅ None — change only relaxes false-positive condition, never
adds new failure paths. Steps that previously passed still pass.

---

## 4. Execution Order & Dependencies

```
Phase P1 (single phase, no dependencies)
```

Single-phase migration. No parallel work needed.

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | False negative: genuine nav failure now passes because script lied about `navigated` | Script `navigated` field is only set after actual click execution in page_template — cannot be spoofed by LLM (template-controlled, not LLM-controlled) | Revert single edit | 🟢 |

**Risk analysis**:
- `navigated` field is produced by page_template.py.tpl (trusted code), not by LLM-generated
  script. LLM cannot inject `navigated` field to bypass verification.
- `dom_changed` exemption: threshold is `abs(delta) > 100` chars (existing), which already
  filters noise. Significant DOM change indicates real content switch.

---

## 6. Verification Checklist

### Phase P1 Verification

- [ ] Code change applied: `_script_navigated_ok` variable added
- [ ] Code change applied: `not _script_navigated_ok` added to NAV_NOT_TRIGGERED condition
- [ ] Code change applied: `not _l1_dom_changed` added to NAV_NOT_TRIGGERED condition
- [ ] MCP Server restarted
- [ ] Re-run failed case (testCaseId=954734562208915456): Step1 passes
- [ ] Backend log confirms: no `NAV_NOT_TRIGGERED` when script returns `navigated`
- [ ] Backend log confirms: no `NAV_NOT_TRIGGERED` when `dom_changed=True`
- [ ] No regression: Step15 toggle checkbox case still passes

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `src/playwright_server/playwright_manager.py` | P1 | Add 2 exemption clauses to NAV_NOT_TRIGGERED condition |

### Deleted

| File | Phase |
|------|-------|
| (none) | - |

### Created

| File | Phase |
|------|-------|
| (test file, optional) | P1 |

---

*End of Document — Status: Draft*
