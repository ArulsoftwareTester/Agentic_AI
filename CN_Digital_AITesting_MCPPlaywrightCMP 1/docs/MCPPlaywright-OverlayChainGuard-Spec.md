# MCPPlaywright — Overlay Chain Guard Spec

> Version: 4.0 | Date: 2026-07-02 | Status: Ready

---

## 1. Context & Problem

### 1.1 Current State

**承上启下逻辑缺失**：每个业务步骤（`structured_intent_executor`）执行前，**没有**检查上一步遗留的选择辅助浮层。

现有清理机制：
| 机制 | 位置 | 覆盖范围 | 缺口 |
|------|------|---------|------|
| `_dismiss_popups` | `playwright_manager.py:810` execute_script 入口 | modal/notification/alert | ❌ 不覆盖 select/datePicker 等选择浮层 |
| `_dismiss_open_dropdown` | `form_template.py.tpl:1292` select_option 内部 | 仅 select-dropdown | ❌ 只在 select 步骤内调，跨步骤遗留不处理 |

**真正的承上启下入口**：`structured_intent_executor`（[nl_tools_registry.py:287](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L287)）— 每个业务步骤必经，intent 解析后能拿到 `context`/`action`/`target.type`。

### 1.2 Why Change

**Project Name case 失败链路**（2026-07-02 18:23-18:25 log）：

```
18:23:57  Step select_option Status=Delivered  → passed
          ↓ _dismiss_open_dropdown 调用，但 modal 安全分支只等待 1.5s，
            dropdown 在某些时序下未真正关闭 → 遗留
18:24:09  Step click "Document Translation"    → passed（但 dropdown 遮挡）
18:24:14  Step click icon                      → failed: "Icon '' not found"
          ↓ 遗留 dropdown 挡住目标元素 / 点击被拦截
```

**根因**：select 步骤结束后选择浮层没关干净，下一步在遮挡下操作失败。

### 1.3 Target State

**承上启下的选择浮层清扫模块**：在 `structured_intent_executor` 解析完 intent、dispatch 到 executor 之前，**每步都清扫**遗留的选择辅助浮层（不做关联性判断）。

```
[Step N]                              [Step N+1: structured_intent_executor]
  │                                            │
  ↓                                    intent 解析 → dispatch 前
  执行（可能遗留浮层）                          │
                                    _cleanup_leftover_select_overlays(page)
                                      │
                                      └─ 清扫 4 类选择浮层（modal 安全）
                                          ├─ Select Dropdown
                                          ├─ DatePicker/TimePicker
                                          ├─ Cascader
                                          └─ TreeSelect
```

**核心原则**：
- **入口正确**：放 `structured_intent_executor`，每步业务必经
- **只管该管的**：只清扫 4 类选择辅助浮层
- **每步都清扫**：不做关联性判断（理由见 §3）
- **modal 安全**：modal 开着时不按 Escape，只等待自然关闭

---

## 2. Managed Overlay Inventory（纳入管理的浮层）

只纳入"管得了 + 该管"的选择辅助浮层：

| # | 浮层类型 | 选择器 | 关闭方式 | 纳入理由 |
|---|---------|--------|---------|---------|
| 1 | Select Dropdown | `.ant-select-dropdown:visible, .el-select-dropdown:visible, [role='listbox']:visible` | Escape / toggle | 最常见遗留，Project Name case 根因 |
| 2 | DatePicker/TimePicker | `.ant-picker-dropdown:visible, .el-picker-panel:visible` | Escape | 选完日期未关，挡后续 |
| 3 | Cascader 级联 | `.ant-cascader-menus:visible, .el-cascader-menu:visible` | Escape | 多级选择中途卡住 |
| 4 | TreeSelect 树选择 | `.ant-select-tree-dropdown:visible, .ant-tree-select-dropdown:visible` | Escape | 树展开后未收 |

### 排除清单（不纳入管理）

| 类型 | 排除理由 |
|------|---------|
| Tooltip / Menu Submenu（hover 遗留） | hover 走开自然消失，Escape 对 ant-tooltip 无效 |
| ColorPicker | Flow/OneForma 当前无此组件，YAGNI |
| Message/Notification/Alert | 自动消失（3-5s），_dismiss_popups 已管 |
| Dropdown Menu（按钮触发） | 业务确认菜单，关了可能丢操作意图 |
| Popover 气泡 | 业务信息展示，关了用户看不到 |
| Popper.js 通用浮层 | 太通用，误判风险高 |
| Modal/Drawer/Popconfirm | 业务容器，不可关 |

---

## 3. 为什么不做关联性判断（每步都清扫）

### 3.1 原方案：select→select 保留

原 V3.0 方案设计了 `_should_preserve_overlay`，规则：上一步 select + 当前 select → 保留浮层（多选连续）。

### 3.2 放弃的理由

**关键发现**：select_option 工具内部已有 already_open 检测（[form_template.py.tpl:492-502](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/form_template.py.tpl#L492)）：

```python
# Check if dropdown is already open (multi-select scenario)
_dropdown_already_open = False
if await _visible_dd.is_visible(timeout=500):
    _dropdown_already_open = True

# Click to open dropdown (only if not already open)
if not _dropdown_already_open:
    await select_el.click(...)
```

**两种策略下 select_option 工具的行为**：

| 场景 | 保留 dropdown | 清扫 dropdown |
|------|--------------|--------------|
| 同一控件多选（选 TM1 后选 TM2） | 工具检测 already_open=True → 跳过 click → 选 option ✅ | 工具检测 already_open=False → click 重开 → 已选值保留（ant-design state 在组件内）→ 选 option ✅ |
| 不同控件连续单选（选 Status 后选 Priority） | 旧 dropdown 保留 → 依赖框架自动关 ⚠️ | 旧 dropdown 关掉 → click 新触发器 → 打开新 dropdown ✅（确定性） |
| 下一步描述模糊（直接说"选 Delivered"） | 靠 action 判断，可能误判 ⚠️ | 不需要判断 ✅ |

### 3.3 结论

- **多选场景安全**：ant-design 多选 Select 的选中值存在组件 state（tags 显示在 select 内），不在 dropdown DOM。关掉 dropdown 只是隐藏浮层，不清空已选值。
- **不同控件更安全**：不依赖"框架自动关闭旧 dropdown"的行为假设，确定性更高。
- **不怕描述模糊**：LLM 路由到 select_option 后，工具自己处理 dropdown 开关。
- **逻辑更简单**：不需要 _last_step_cache + _should_preserve_overlay。

---

## 4. Call Site Inventory

### 4.1 接入点

| # | File | Line | Usage | Migration |
|---|------|------|-------|-----------|
| 1 | [nl_tools_registry.py:287](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L287) | `structured_intent_executor` 入口 | 每个业务步骤必经，intent 解析后 | **新增** `_cleanup_leftover_select_overlays` 调用 |

### 4.2 不受影响

| File | Reason |
|------|--------|
| playwright_manager.py | execute_script 是脚本执行层，login/audit_dom 也走它，不是业务步骤入口 |
| form_template.py.tpl | select_option 内的 `_dismiss_open_dropdown` 保留，作为步骤内尽力而为清理 |
| C# Orchestrator | 步骤编排不变，纯 MCP 端改造 |

---

## 5. Phased Migration Plan

### Phase P1: 新增清扫模块 + 接入 structured_intent_executor（High）

**Goal**: 在每个业务步骤执行前，清扫遗留的选择浮层。

**新增模块** `src/mcp_server/overlay_chain_guard.py`：

```python
"""Overlay Chain Guard — 承上启下的选择浮层清扫模块。

在 structured_intent_executor 解析完 intent 后、dispatch 到 executor 前，
清扫上一步遗留的选择辅助浮层。

设计决策（V4.0）：
  每步都清扫，不做关联性判断。理由：
  1. select_option 工具内部已有 already_open 检测，外部保留 dropdown 无意义
  2. ant-design 多选已选值在组件 state，关 dropdown 不清空已选
  3. 不依赖"框架自动关旧行为"的不确定假设
  4. 不怕自然语言描述模糊

只管 4 类浮层（管得了 + 该管）：
  Select Dropdown / DatePicker / Cascader / TreeSelect
"""
import asyncio
from loguru import logger

# === 纳入管理的选择浮层（4 类）===
_OVERLAY_SELECTORS = [
    # 1. Select Dropdown
    ".ant-select-dropdown:visible",
    ".el-select-dropdown:visible",
    "[role='listbox']:visible",
    # 2. DatePicker/TimePicker
    ".ant-picker-dropdown:visible",
    ".el-picker-panel:visible",
    # 3. Cascader
    ".ant-cascader-menus:visible",
    ".el-cascader-menu:visible",
    # 4. TreeSelect
    ".ant-select-tree-dropdown:visible",
    ".ant-tree-select-dropdown:visible",
]

# 合并为单查询字符串（减少 round-trip）
_OVERLAY_QUERY = ", ".join(_OVERLAY_SELECTORS)

# modal 容器选择器（用于 modal 安全判断）
_MODAL_QUERY = ".ant-modal-content:visible, .el-dialog:visible"


async def _cleanup_leftover_select_overlays(page):
    """承上启下清扫：检查并关闭上一步遗留的选择浮层。

    策略：
    1. 检测是否有遗留浮层（合并查询，无遗留时快速返回）
    2. modal 安全：modal 开着时不按 Escape，只等待自然关闭（1s）
    3. modal 没开：Escape + 等待 detached
    """
    # 检测是否有遗留浮层
    try:
        _overlay = page.locator(_OVERLAY_QUERY).first
        if not await _overlay.is_visible(timeout=200):
            return  # 无遗留，快速返回
    except Exception:
        return

    # 检测 modal 是否打开
    _modal_open = False
    try:
        if await page.locator(_MODAL_QUERY).first.is_visible(timeout=200):
            _modal_open = True
    except Exception:
        pass

    _cleaned = []

    if _modal_open:
        # modal 开着：只等待自然关闭（1s），不按 Escape（避免关 modal）
        for _ in range(10):
            try:
                if not await _overlay.is_visible(timeout=100):
                    _cleaned.append("natural_close")
                    break
            except Exception:
                break
            await asyncio.sleep(0.1)
    else:
        # modal 没开：Escape + 等待 detached
        try:
            await page.keyboard.press("Escape")
            await _overlay.wait_for(state="detached", timeout=1000)
            _cleaned.append("escape")
        except Exception:
            pass

    if _cleaned:
        logger.info(f"[OverlayGuard] cleaned leftover select overlays: {_cleaned}")
```

**接入 structured_intent_executor**（[nl_tools_registry.py:287](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L287) 内，dispatch 前）：

```python
# === Overlay Chain Guard: 承上启下清扫 ===
from .overlay_chain_guard import _cleanup_leftover_select_overlays

_page = None
try:
    from .playwright_tools import playwright_controller
    for _sess in playwright_controller.session_pool.values():
        if _sess.page and not _sess.page.is_closed():
            _page = _sess.page
            break
except Exception:
    pass

if _page:
    try:
        await _cleanup_leftover_select_overlays(page=_page)
    except Exception as _e:
        logger.debug(f"[OverlayGuard] cleanup skipped: {_e}")

# ... executor dispatch 逻辑 ...
```

**Verification**:
- [ ] select 后接 click 的 case 重跑通过（Project Name case）
- [ ] 多选场景：选 TM1 后选 TM2，TM2 步骤能重新打开 dropdown 选到值
- [ ] modal 场景下不误关 modal
- [ ] datePicker 遗留被清扫
- [ ] 非选择步骤后无遗留浮层

**Rollback**: 删除 `overlay_chain_guard.py` + 移除 structured_intent_executor 的调用

**RunFromStart Impact**: ✅ None — 纯增强，不改变现有 executor 流程

---

## 6. Risk Matrix

| Risk | Mitigation | Rollback | Complexity |
|------|------------|----------|------------|
| 多选场景被误关 | select_option 工具内部 already_open 检测 + ant-design state 保留已选值 | 删除模块 | 🟢 |
| modal 场景误关 modal | modal 开着时不按 Escape，只等待自然关闭 | 同上 | 🟡 |
| 性能开销 | 合并查询 + 200ms is_visible 快速返回 | 同上 | 🟢 |
| session 获取失败 | 默认不清扫（安全降级） | 同上 | 🟢 |

---

## 7. Verification Checklist

- [ ] Project Name case 重跑：select Status=Delivered 后 click Document Translation 成功
- [ ] 多选场景：选 TM1 后选 TM2，TM2 步骤重新打开 dropdown 选到值
- [ ] modal 场景：Create Project modal 内 select，modal 不被关闭
- [ ] datePicker 遗留：选 Due Date 后下一步 fill，datePicker 被清扫
- [ ] 非选择步骤后无遗留浮层（audit_dom 确认 :visible 计数为 0）

---

## 8. Files Changed Summary

### Created
| File | Phase |
|------|-------|
| `src/mcp_server/overlay_chain_guard.py` | P1 |

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| [nl_tools_registry.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py) | P1 | structured_intent_executor 内新增清扫调用 |

---

*End of Document — Status: Ready*
