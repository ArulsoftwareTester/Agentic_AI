# Intune Tool Migration Spec

> Version: 0.2 | Date: 2026-06-22 | Status: P1-P5 Implemented

---

## 1. Context & Problem

### 1.1 Current State

Intune 工具实现分散在两个文件中：

| File | Lines | Tools | Pattern |
|------|-------|-------|---------|
| `intune_tools.py` | 2304 | 20 (19 shared + 1 custom) | Old-style `sample_code` + `encode_custom_code()` + `str.replace()` |
| `intune_business_tools.py` | 136 | 3 (1 ping + 2 weather demo) | Direct async, no browser |

**Critical Architecture Issues:**

1. **UI Framework Mismatch**: `intune_tools.py` 中的 `sample_code` 混用了 3 套 UI 框架选择器：
   - Microsoft Fluent UI (`ms-Dropdown`, `ms-DetailsList`, `ms-Callout`, `ms-ContextualMenu`)
   - Element Plus (`el-tabs__nav`, `el-select`, `el-popover`)
   - Ant Design (`ant-dropdown-menu`, `ant-select`)
   
   但 Intune 前端 **100% 使用 Microsoft Portal Framework (FxDashboard + Fluent UI)**，audit-dom 数据证实：
   ```json
   "selectors": {
     "el-select": 0, "ant-select": 0, "el-table": 0, "ant-table": 0,
     "el-form-item": 0, "ant-form-item": 0, "el-checkbox": 0, "ant-checkbox": 0
   }
   ```
   所有 Element/Ant Design 选择器计数为 **0**。

2. **No YAML Profile**: `config_loader.py` 的 `_PROJECT_URL_PATTERNS` 未注册 `intune`，导致 `detect_project()` 永远返回 `"default"`，Intune 特有的 DOM 结构（`fxs-sidebar`, `fxs-blade`, `ms-DetailsList`）无法被扫描/定位引擎识别。

3. **No StructuredIntent Executor**: `intune_tools.py` 仍使用旧式 `sample_code` + `str.replace()` 模式，未接入 `form_executor.py` / `page_executor.py` / `table_executor.py` 的 StructuredIntent 架构。

4. **iframe Detection Pattern**: 几乎每个工具都重复相同的 iframe 检测代码（~15行），但 Intune 的 blade 架构中 iframe 使用方式与 OneForma/Flow 不同。

5. **intune_handler.py**: `dialog_selectors` 仍使用 Element UI 选择器（`.el-message-box`, `.el-dialog`），未适配 Fluent UI。

### 1.2 Why Change

| Issue | Impact | Severity |
|-------|--------|----------|
| UI framework mismatch | Element/Ant 选择器在 Intune 页面全部失败，定位成功率 < 30% | 🔴 Critical |
| No YAML profile | `scan_engine` / `locator_engine` 无法识别 Intune DOM 结构 | 🔴 Critical |
| Old-style sample_code | 缩进 bug 频发（unexpected indent），维护成本高 | 🟡 High |
| Repeated iframe code | DRY 违规，每次修改需同步 20+ 处 | 🟡 High |
| Fluent UI dialog missing | 弹窗自动关闭失败，可能阻塞后续操作 | 🟠 Medium |

### 1.3 Target State

```
┌─────────────────────────────────────────────────────────────┐
│                    Intune Tool Architecture                  │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  intune.yaml (locator_profile)                              │
│  ├── icon_strategies: fxs-topbar-button, fxs-blade-button  │
│  ├── button_strategies: fui-Button, fxs-dropmenu-button    │
│  ├── link_strategies: fxs-sidebar-item-link                │
│  └── nav_strategies: fxs-sidebar, azc-listView             │
│                                                              │
│  intune.yaml (scan_profile)                                 │
│  ├── categories: fxs_sidebar_items, fxs_blade_actions,     │
│  │              ms_details_list, ms_dropdown, fluent_ui     │
│  └── selector_counts: fxs-*, ms-*, fui-*                   │
│                                                              │
│  intune_formexecutor.py (extends form_executor.py)          │
│  ├── Fluent UI Dropdown (ms-Dropdown)                      │
│  ├── Fluent UI TextField (ms-TextField)                    │
│  ├── Fluent UI Toggle (ms-Toggle)                          │
│  └── Fluent UI ChoiceGroup (ms-ChoiceGroup)                │
│                                                              │
│  intune_pageexecutor.py (extends page_executor.py)          │
│  ├── Sidebar navigation (fxs-sidebar-item-link)            │
│  ├── Blade navigation (fxs-blade, #blade/xxx)              │
│  ├── Command bar click (azc-toolbarButton)                 │
│  └── Contextual menu (ms-ContextualMenu)                    │
│                                                              │
│  intune_tableexecutor.py (extends table_executor.py)        │
│  ├── ms-DetailsList header/cell/row                        │
│  ├── Column sort (ms-DetailsHeader)                        │
│  ├── Row action (ms-DetailsRow-cell → i/a/button)          │
│  └── Pagination (fxs-blade-content)                        │
│                                                              │
│  intune_tools.py (refactored)                               │
│  ├── register_nl_tools() → 19 shared tools (unchanged)     │
│  ├── intune-specific tools (structured_intent_executor)     │
│  └── Intune-only: wait_for_copilot, verify_kql, etc.      │
│                                                              │
│  intune_handler.py (updated)                                │
│  ├── dialog_selectors: ms-Dialog, ms-Modal, fxs-popup      │
│  └── noise_patterns: Intune-specific tour/cookie/whatsnew  │
│                                                              │
│  config_loader.py (updated)                                 │
│  └── _PROJECT_URL_PATTERNS["intune"] = [...]               │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 2. Call Site Inventory

### 2.1 Intune Tools (intune_tools.py)

| # | Tool Name | Category | UI Framework Used | Migration Strategy |
|---|-----------|----------|-------------------|-------------------|
| 1 | `fill_input_by_label_or_placeholder` | Form | Mixed (ms-Callout + placeholder) | → `intune_formexecutor.py` |
| 2 | `select_option_from_dropdown_or_radio` | Form | Fluent UI (ms-Dropdown) + Ant | → `intune_formexecutor.py` |
| 3 | `click_button_or_text_or_breadcrumb` | Page | Mixed (role + text + title) | → `intune_pageexecutor.py` |
| 4 | `close_current_page` | Page | N/A | Keep as-is |
| 5 | `navigate_hierarchical_menu` | Page | FxDashboard (fxs-sidebar) | → `intune_pageexecutor.py` |
| 6 | `switch_hub_location` | Page | Element UI (el-popover) | → `intune_pageexecutor.py` (rewrite) |
| 7 | `table_navigation_click_by_label` | Table | Element UI (el-tabs__nav) | → `intune_tableexecutor.py` (rewrite) |
| 8 | `table_navigation_select` | Table | Element UI (el-select) | → `intune_tableexecutor.py` (rewrite) |
| 9 | `table_first_row_action_click` | Table | Fluent UI (ms-DetailsList) | → `intune_tableexecutor.py` |
| 10 | `click_icon_async` | Page | Generic class match | → `intune_pageexecutor.py` |
| 11 | `keyboard_input_async` | Page | N/A | Keep as-is |
| 12 | `add_groups_select_group` | Form | Fluent UI (ms-SearchBox, ms-DetailsList) | → `intune_formexecutor.py` |
| 13 | `wait_for_copilot_to_generate_response` | Intune-only | Fluent UI (ms-Spinner) | Keep in intune_tools.py |
| 14 | `add_generated_kql_to_get_response` | Intune-only | Fluent UI (button @aria-label='Run') | Keep in intune_tools.py |
| 15 | `verify_generate_kql` | Intune-only | Monaco editor + ms-DetailsList | Keep in intune_tools.py |
| 16 | `upload_file` | Form | fxs-async-fileupload | → `intune_formexecutor.py` |
| 17 | `check_option` | Form | Generic (text + label) | → `intune_formexecutor.py` |
| 18 | `refresh_the_current_page` | Page | N/A | Keep as-is |
| 19 | `verify_field_exist` | Verify | Generic (text + title) | Keep in intune_tools.py |
| 20 | `add_filters` | Table | Fluent UI (ms-ContextualMenu, FilterAdd) | → `intune_tableexecutor.py` |
| 21 | `verify_field_exist_table` | Verify | Fluent UI (ms-DetailsList) | Keep in intune_tools.py |
| 22 | `select_scope_tags` | Form | Fluent UI (azc-grid) | → `intune_formexecutor.py` |
| 23 | `verify_first_row_column_value_correct` | Verify | Fluent UI (ms-DetailsList) | Keep in intune_tools.py |
| 24 | `click_blank_area` | Page | Fluent UI (ms-Callout) | → `intune_pageexecutor.py` |
| 25 | `verify_pagination_presence_based_on_data` | Verify | Element UI (el-pagination) | → Rewrite for Fluent UI |

### 2.2 Config Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | `config_loader.py` | `_PROJECT_URL_PATTERNS` | URL→project mapping | Add `intune` patterns |
| 2 | `locator_engine.py` | `__init__` | Loads locator profile | Add `intune.yaml` to locator_profiles |
| 3 | `scan_engine.py` | `__init__` | Loads scan profile | Add `intune.yaml` to scan_profiles |
| 4 | `intune_handler.py` | `get_dialog_selectors` | Popup detection | Replace Element UI selectors |

### 2.3 Frontend Consumers

| # | File | Usage | Action |
|---|------|-------|--------|
| 1 | `mcp_server/__init__.py` | Auto-imports intune_tools | No change needed |
| 2 | `main.py` | Mount `/intune` route | No change needed |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: Config Foundation (P0 — Critical)

**Goal**: Add Intune YAML profiles and URL pattern registration so scan/locator engines can recognize Intune pages.

**Changes**:
| File | Change |
|------|--------|
| `config/locator_profiles/intune.yaml` | Create: Intune-specific icon/button/link/nav strategies |
| `config/scan_profiles/intune.yaml` | Create: Intune-specific scan categories |
| `src/mcp_server/config_loader.py` | Add `intune` to `_PROJECT_URL_PATTERNS` |

**Verification**:
- [x] `detect_project(url="https://intune.microsoft.com")` returns `"intune"`
- [x] `get_scan_profile(project="intune")` returns merged default+intune profile
- [x] `get_locator_profile(project="intune")` returns merged default+intune profile
- [ ] audit_dom on Intune page detects `fxs-sidebar`, `ms-DetailsList`, `fui-Button`

**Rollback**: Delete `intune.yaml` files, remove URL pattern entry. System falls back to `default`.

**RunFromStart Impact**: ✅ None (additive only, no existing tool behavior changes)

---

### Phase P2: Intune Handler Update (P1 — High)

**Goal**: Update `intune_handler.py` with Fluent UI dialog selectors and noise patterns.

**Changes**:
| File | Change |
|------|--------|
| `src/playwright_server/project_handlers/intune_handler.py` | Replace `dialog_selectors` with Fluent UI selectors; add Intune-specific noise patterns |

**Verification**:
- [x] `intune_handler.get_dialog_selectors()` returns Fluent UI selectors
- [ ] `_dismiss_popups` on Intune page correctly identifies and closes noise popups
- [ ] Business dialog (with form elements) is NOT auto-closed

**Rollback**: Revert `intune_handler.py` to previous version.

**RunFromStart Impact**: ✅ None (handler only affects popup dismissal, not core tool logic)

---

### Phase P3: Intune PageExecutor (P1 — High)

**Goal**: Create `intune_pageexecutor.py` with Intune-specific navigation and page-level interaction logic.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/intune_pageexecutor.py` | Create: sidebar nav, blade nav, command bar, contextual menu |
| `src/mcp_server/intune_tools.py` | Refactor `navigate_hierarchical_menu` to use `intune_pageexecutor.py` |

**Key Design**:
```python
# intune_pageexecutor.py
def build_intune_page_executor_sample_code(intent_json: str) -> str:
    """Intune-specific page executor.
    
    Handles:
    1. Sidebar navigation (fxs-sidebar-item-link with aria-label)
    2. Blade navigation (#blade/xxx hash-based routing)
    3. Command bar actions (azc-toolbarButton)
    4. Contextual menus (ms-ContextualMenu-Callout)
    5. Collapsed sidebar expansion
    """
```

**Sidebar Navigation Strategy** (from audit-dom analysis):
```python
# Intune sidebar items are <a> tags with:
# - class="fxs-sidebar-item-link"
# - aria-label="Devices" (exact menu name)
# - href="#blade/Microsoft_Intune_DeviceSettings/DevicesMenu"
# - parent: <li class="fxs-sidebar-item">
# - grandparent: <ul class="fxs-sidebar-favorites">
```

**Verification**:
- [ ] `navigate_hierarchical_menu("Devices")` clicks `fxs-sidebar-item-link[aria-label="Devices"]`
- [ ] Collapsed sidebar is auto-expanded before navigation
- [ ] Multi-level navigation: `Devices > By platform` works via `azc-listView-list` items
- [ ] Blade navigation: URL hash changes correctly

**Implementation Status**: ✅ `intune_pageexecutor.py` created with `build_intune_page_executor_sample_code()`

**Rollback**: Revert `intune_tools.py` navigate function, delete `intune_pageexecutor.py`.

**RunFromStart Impact**: ⚠️ `navigate_hierarchical_menu` behavior changes — must verify with existing test cases

---

### Phase P4: Intune FormExecutor (P1 — High)

**Goal**: Create `intune_formexecutor.py` with Fluent UI form component handling.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/intune_formexecutor.py` | Create: Fluent UI Dropdown, TextField, Toggle, ChoiceGroup, file upload |
| `src/mcp_server/intune_tools.py` | Refactor `fill_input_by_label_or_placeholder`, `select_option_from_dropdown_or_radio`, `check_option`, `upload_file` |

**Fluent UI Component Mapping**:
| Component | CSS Class | Locator Strategy |
|-----------|-----------|-----------------|
| Dropdown | `.ms-Dropdown` | `label:has-text()` → parent → `.ms-Dropdown-title` |
| TextField | `.ms-TextField` | `label:has-text()` → parent → `input.ms-TextField-field` |
| Toggle | `.ms-Toggle` | `label:has-text()` → parent → `button.ms-Toggle` |
| ChoiceGroup | `.ms-ChoiceGroup` | `label:has-text()` → parent → `input.ms-ChoiceField-input` |
| SearchBox | `.ms-SearchBox` | `.ms-SearchBox-field` input |
| DatePicker | `.ms-DatePicker` | `input.ms-DatePicker-input` |

**Verification**:
- [ ] `fill_input_by_label_or_placeholder("Name", "TestDevice")` uses Fluent UI TextField
- [ ] `select_option_from_dropdown_or_radio("Platform", "Windows")` uses Fluent UI Dropdown
- [ ] `check_option("Is Recurring", "Yes")` uses Fluent UI Toggle/ChoiceGroup
- [ ] `upload_file("Upload", "test.txt")` uses `fxs-async-fileupload`

**Implementation Status**: ✅ `intune_formexecutor.py` created with `build_intune_form_executor_sample_code()`

**Rollback**: Revert `intune_tools.py` form functions, delete `intune_formexecutor.py`.

**RunFromStart Impact**: ⚠️ Form interaction behavior changes — must verify with existing test cases

---

### Phase P5: Intune TableExecutor (P2 — Medium)

**Goal**: Create `intune_tableexecutor.py` with ms-DetailsList handling.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/intune_tableexecutor.py` | Create: ms-DetailsList header/cell/row, column sort, row action |
| `src/mcp_server/intune_tools.py` | Refactor `table_first_row_action_click`, `add_filters`, `verify_first_row_column_value_correct` |

**ms-DetailsList Structure** (from audit-dom analysis):
```html
<div class="ms-DetailsList">
  <div class="ms-DetailsList-headerWrapper">
    <span class="ms-DetailsHeader-cellName">Name</span>
    <span class="ms-DetailsHeader-cellName">Actions</span>
  </div>
  <div class="ms-DetailsList-contentWrapper">
    <div class="ms-List-cell">
      <div class="ms-DetailsRow-cell" data-automation-key="Name">...</div>
      <div class="ms-DetailsRow-cell" data-automation-key="Actions">
        <i data-icon-name="More"></i>
      </div>
    </div>
  </div>
</div>
```

**Verification**:
- [ ] `table_first_row_action_click("Actions")` finds column index and clicks action icon
- [ ] `add_filters("Platform", "Windows")` uses `ms-ContextualMenu` Filter
- [ ] `verify_first_row_column_value_correct("Name", "TestDevice")` reads cell value

**Implementation Status**: ✅ `intune_tableexecutor.py` created with `build_intune_table_executor_sample_code()`

**Rollback**: Revert `intune_tools.py` table functions, delete `intune_tableexecutor.py`.

**RunFromStart Impact**: ⚠️ Table interaction behavior changes — must verify with existing test cases

---

### Phase P6: Intune Business Tools Enhancement (P3 — Low)

**Goal**: Replace weather demo tools with real Microsoft Graph API integration.

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/intune_business_tools.py` | Replace `get_alerts`/`get_forecast` with Graph API tools |

**Proposed Graph API Tools**:
| Tool | Endpoint | Purpose |
|------|----------|---------|
| `intune_list_devices` | `GET /deviceManagement/managedDevices` | List managed devices |
| `intune_get_device` | `GET /deviceManagement/managedDevices/{id}` | Get device details |
| `intune_list_policies` | `GET /deviceManagement/configurationPolicies` | List config policies |
| `intune_list_apps` | `GET /deviceAppManagement/mobileApps` | List mobile apps |

**Verification**:
- [ ] `intune_list_devices()` returns device list from Graph API
- [ ] Error handling for expired tokens / missing permissions

**Rollback**: Revert `intune_business_tools.py`.

**RunFromStart Impact**: ✅ None (business tools are separate from browser tools)

---

## 4. Execution Order & Dependencies

```
Phase P1 (Config) ──────→ Phase P2 (Handler) ──────→ Phase P3 (PageExecutor)
   (no dependency)           (depends on P1)            (depends on P1+P2)
                                                          │
                                                          ├──→ Phase P4 (FormExecutor)
                                                          │       (depends on P1)
                                                          │
                                                          └──→ Phase P5 (TableExecutor)
                                                                  (depends on P1)

Phase P6 (Business Tools) ──── Independent, can run anytime
```

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | YAML merge conflicts with default | Intune strategies append (list concat), no override | Delete YAML files | 🟢 |
| P2 | Fluent UI popup not detected | Add multiple selector variants | Revert handler | 🟢 |
| P3 | Sidebar nav fails on collapsed state | Auto-expand collapsed sidebar before click | Revert navigate function | 🟡 |
| P3 | Blade navigation URL hash race | Wait for URL hash change after click | Revert navigate function | 🟡 |
| P4 | Fluent UI Dropdown option not found | Fallback to `page.get_by_text()` | Revert form functions | 🟡 |
| P4 | iframe detection differs from OneForma | Intune blades may not use iframes | Revert form functions | 🟡 |
| P5 | ms-DetailsList virtual scroll | Scroll to row before interaction | Revert table functions | 🔴 |
| P6 | Graph API auth token expired | Refresh token flow | Revert business tools | 🟡 |

---

## 6. Verification Checklist

### P1 Verification
- [ ] `detect_project("https://intune.microsoft.com")` → `"intune"`
- [ ] `detect_project("https://endpoint.microsoft.com")` → `"intune"`
- [ ] `get_scan_profile(project="intune")` contains `fxs_sidebar_items` category
- [ ] `get_locator_profile(project="intune")` contains `fxs_sidebar_link` strategy
- [ ] Existing OneForma/Flow tools unaffected

### P2 Verification
- [ ] `intune_handler.get_dialog_selectors()` includes `.ms-Dialog:visible`
- [ ] Noise popup with "what's new" text is auto-closed
- [ ] Business dialog with input fields is NOT auto-closed

### P3 Verification
- [ ] `navigate_hierarchical_menu("Devices")` succeeds
- [ ] `navigate_hierarchical_menu("Devices,By platform")` succeeds
- [ ] Collapsed sidebar auto-expands
- [ ] Blade navigation URL hash updates

### P4 Verification
- [ ] `fill_input_by_label_or_placeholder("Name", "Test")` fills Fluent UI TextField
- [ ] `select_option_from_dropdown_or_radio("Platform", "Windows")` selects Fluent UI Dropdown
- [ ] `check_option("Feature", "Enabled")` toggles Fluent UI Toggle
- [ ] `upload_file("Upload", "test.txt")` uploads via Fx file upload

### P5 Verification
- [ ] `table_first_row_action_click("Actions")` clicks ellipsis icon
- [ ] `add_filters("Platform", "Windows")` adds filter via ContextualMenu
- [ ] `verify_first_row_column_value_correct("Name", "value")` reads cell

### P6 Verification
- [ ] `intune_list_devices()` returns device list
- [ ] Error handling for auth failures

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `src/mcp_server/config_loader.py` | P1 | Add URL pattern |
| `src/playwright_server/project_handlers/intune_handler.py` | P2 | Replace dialog selectors |
| `src/mcp_server/intune_tools.py` | P3/P4/P5 | Refactor to use executors |

### Created
| File | Phase |
|------|-------|
| `config/locator_profiles/intune.yaml` | P1 |
| `config/scan_profiles/intune.yaml` | P1 |
| `src/mcp_server/intune_pageexecutor.py` | P3 |
| `src/mcp_server/intune_formexecutor.py` | P4 |
| `src/mcp_server/intune_tableexecutor.py` | P5 |

### Deleted
| File | Phase |
|------|-------|
| (none) | — |

---

*End of Document — Status: Draft*
