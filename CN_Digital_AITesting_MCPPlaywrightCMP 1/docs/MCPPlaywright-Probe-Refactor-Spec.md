# MCPPlaywright Executor & SelectorProvider Refactor Spec

> Version: 3.0 | Date: 2026-06-29 | Status: Draft (Composite Pattern + Priority Chain)

---

## 0. 调试心得总结（2026-06-28 全天复盘）

### 0.1 一天做了什么

| 时段 | 任务 | 结果 |
|------|------|------|
| 上午 | 修复 Step8 菜单点击失败（Delete not found） | ✅ 真正解决 |
| 下午 | 优化 _select_option 卡顿（误判 target language） | ⚠️ 方向错误 |
| 晚间 | 修复 Step11 Upload Files 按钮找不到 | ✅ 真正根因（form→page fallback） |
| 晚间 | 重构 probe 机制 | ⚠️ 只改了 1/7 函数 |

### 0.2 核心认知错误

**最大错误：花半天修 "target language 卡顿"，但 target language 根本不在测试用例里。**

证据链：
- 测试用例 14 步无 target language（[后端日志:18844-18858](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/bin/Debug/net8.0/logs/2026-06-28.log#L18844)）
- "target language" 是误读日志产生的幻觉判断

**教训：先看步骤定义，再看日志。**

### 0.3 Step11 真正根因

| 证据 | 含义 |
|------|------|
| LLM route `context="form"` | 搜索范围限制在 form 内 |
| `reverse_probe_label found=0` | form 内无候选 |
| `_locate_button` 只对 modal fallback | 普通 form 不 fallback 到 page |

**修复：[form_executor.py:1697](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py#L1697) 添加 form→page fallback。**

### 0.4 核心目标如何彻底实现

1. **executor 按操作类型分**（不按框架分）← V3 核心改动
2. **SelectorProvider 组合模式**（一个项目可多个 Provider）← V3 核心改动
3. **优先级链 + ARIA 兜底**（万无一失）← V3 核心改动
4. **所有 probe 函数显式传 page**（消除 __globals__ 依赖）
5. **fallback 最多 2 层**（精确选择器 + 文本兜底）
6. **诊断功能独立**（失败时才调用）

---

## 1. Context & Problem

### 1.1 Current State — 两大反模式

**反模式 1：_find_icon "万能查找器"**

[probes.py:155-244](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py#L155) 硬编码了 Ant Design / Element UI / OneForma / 原生 / ARIA 全部选择器，单一技术栈项目遍历 5+ 无关选择器。

**反模式 2：executor 平铺 + probe 内嵌**

当前 3 个 executor（form_executor / table_executor / page_executor）平铺在 `src/mcp_server/`，probe 函数通过 PROBES_CODE 字符串注入到 exec() 环境，依赖 `__globals__.page` hack。

### 1.2 Why Change — 框架拆分 executor 的悖论

**用户提出**：executor 按框架拆分（antd/element/原生 二级文件夹）

**悖论**：一个项目 = 框架组件 + 业务自定义组件，无法单一归属：

| 真实场景 | 框架拆分 executor 的问题 |
|---------|------------------------|
| OneForma = Element UI 表格 + OneForma 自定义 ellipsis | Step7 点 OneForma ellipsis → Step8 点 Element UI 菜单项，同一 case 跨框架 |
| Flow = Ant Design + Flow 自定义 | 同样问题 |
| 任何项目 = 框架 + 业务自定义 | 这是常态 |

**量化影响**：

| 问题 | 当前 | 风险 |
|------|------|------|
| 硬编码选择器覆盖所有框架 | 2 个函数 | 单一技术栈冗余遍历 |
| 依赖 __globals__.page | 5 个函数 | 代码拆分后 NameError（已发生 1 次） |
| 选择器副本 | 2 个文件各 1 份 | 修复遗漏（已发生 1 次，Step8 失败） |
| inject hack | 1 处 | 全局缓存被每次 execute_script 修改 |

### 1.3 Target State — 组合模式 + 优先级链

```
executors/                          ← 按操作类型分（不按框架）
├── base_executor.py               ← 抽象基类（显式传 page）
├── click_executor.py              ← 只关心"点击"语义
├── fill_executor.py
├── select_executor.py
├── table_action_executor.py
└── verify_executor.py

selector_providers/                 ← 按项目+框架组合（一个项目可多个）
├── base_provider.py
├── aria_provider.py               ← 通用 ARIA（所有项目兜底，W3C 标准）
├── native_provider.py             ← 通用原生 HTML（<button>/<a>/<input>）
├── frameworks/                    ← 框架通用选择器
│   ├── antd/
│   │   ├── antd_icon.py            ← .anticon-{icon}
│   │   ├── antd_dropdown.py        ← .ant-dropdown-menu
│   │   └── antd_menu.py            ← .ant-dropdown-menu-item
│   └── element/
│       ├── element_icon.py         ← .el-icon-{icon}
│       ├── element_dropdown.py     ← .el-select-dropdown
│       └── element_menu.py         ← .el-dropdown-menu__item
└── projects/                      ← 项目自定义（业务专属）
    ├── oneforma/
    │   ├── oneforma_table_actions.py  ← table-actions__wrap / table-actions__icon
    │   └── oneforma_omit_btn.py       ← omit-btn / more-bg
    └── flow/
        └── flow_document_header.py   ← document-header-switch

project_registry.py                 ← 项目注册中心
  detect_project(page) → 返回 Provider 链（按优先级）
  OneForma = [oneforma_table_actions, oneforma_omit_btn, element_*, aria_provider]
  Flow     = [flow_document_header, antd_*, aria_provider]
```

### 1.4 万无一失的 3 道防线

| 防线 | Provider | 何时命中 | 风险 |
|------|---------|---------|------|
| 1️⃣ 项目自定义 | `projects/oneforma/*` | 业务专属组件 | 零风险（精确匹配） |
| 2️⃣ 框架通用 | `frameworks/antd/*` | Ant Design / Element UI 标准组件 | 低风险（框架稳定） |
| 3️⃣ ARIA 兜底 | `aria_provider.py` | 任何遵循 ARIA 的组件 | 万无一失（W3C 标准） |

**为什么 ARIA 兜底万无一失？**

W3C ARIA 是无障碍标准，所有现代 UI 框架都遵循：
- `role="button"` / `role="menuitem"` / `role="img"`
- `aria-label="ellipsis"` / `aria-label="more"`

即使完全自定义组件，只要写了 `aria-label`（无障碍要求），ARIA Provider 就能兜底命中。

**关键澄清**：
- "原生" = 原生 HTML 标签（`<button>`/`<a>`/`<input>`），不是"自定义"
- "项目自定义" = 业务专属组件（如 OneForma table-actions__wrap），归 `projects/{project}/`
- 一个项目 = 框架通用 + 项目自定义 + ARIA 兜底（组合，不是单一归属）

---

## 2. Call Site Inventory

### 2.1 Executor 调用点

当前 3 个 executor 文件，未来按操作类型拆分到 `executors/` 文件夹：

| 当前文件 | 当前职责 | 未来归属 | 调用 probe |
|---------|---------|---------|-----------|
| [form_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py) | fill/select/click/submit/verify | `executors/fill_executor.py` + `select_executor.py` + `click_executor.py` + `verify_executor.py` | _probe_actual_label × 5, _click_blank × 4, _extract_dom_signature × 5 |
| [table_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py) | table row action | `executors/table_action_executor.py` | _is_dropdown_menu_open × 2, _find_icon × 6, _open_ellipsis × 2, _probes_click_menu_item × 3, _click_blank × 8 |
| [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/page_executor.py) | navigate/click | `executors/click_executor.py` + `navigate_executor.py` | _is_element_disabled × 1, _click_blank × 2 |

### 2.2 probe 函数调用点（详细）

见 V2 spec 第 2.1-2.3 节，共 32 处调用点，按 Provider 链迁移。

### 2.3 Backend Consumers / API / Frontend

probe 是 MCP Server 内部实现，后端/前端/API 无需改动。

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `tests/test_selector_provider_chain.py` | 验证优先级链 |
| 2 | `tests/test_aria_provider_fallback.py` | 验证 ARIA 兜底 |
| 3 | `tests/test_project_registry.py` | 验证项目注册 |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: 创建 SelectorProvider 基础设施 (P0 Critical)

**Goal**: 建立 `selector_providers/` 文件夹 + 基类 + ARIA/Native 通用 Provider。

**Changes**:

| File | Change |
|------|--------|
| 创建 `src/mcp_server/selector_providers/__init__.py` | 包初始化 |
| 创建 `src/mcp_server/selector_providers/base_provider.py` | 抽象基类 `SelectorProvider` |
| 创建 `src/mcp_server/selector_providers/aria_provider.py` | ARIA 通用 Provider（兜底） |
| 创建 `src/mcp_server/selector_providers/native_provider.py` | 原生 HTML Provider |

**base_provider.py 结构**：

```python
from abc import ABC, abstractmethod

class SelectorProvider(ABC):
    """选择器提供者基类。

    一个项目可注册多个 Provider，按优先级链调用。
    Provider 只负责"提供选择器"，不负责执行操作。
    """
    priority: int = 100  # 数字越小优先级越高

    @abstractmethod
    def get_icon_selectors(self, icon_name: str) -> list[str]:
        """返回图标选择器列表（{icon} 占位符已替换）"""

    @abstractmethod
    def get_dropdown_open_selectors(self) -> list[str]:
        """返回下拉菜单打开状态选择器"""

    @abstractmethod
    def get_menu_item_selectors(self) -> list[str]:
        """返回菜单项选择器"""

    def matches(self, element_context: dict) -> bool:
        """判断此 Provider 是否适用于当前元素上下文"""
        return True  # 默认适用
```

**aria_provider.py 结构**：

```python
class AriaProvider(SelectorProvider):
    """ARIA 通用 Provider — W3C 标准，所有框架兜底。"""
    priority = 1000  # 最低优先级（最后兜底）

    def get_icon_selectors(self, icon_name: str) -> list[str]:
        return [
            f"span[aria-label='{icon_name}']",
            f"[role='img'][aria-label='{icon_name}']",
            f"button[aria-label='{icon_name}']",
        ]

    def get_dropdown_open_selectors(self) -> list[str]:
        return ["[role='menu']:visible", "[role='menuitem']:visible"]

    def get_menu_item_selectors(self) -> list[str]:
        return ["[role='menuitem']:visible"]
```

**Verification**:
- [ ] `selector_providers/` 文件夹创建
- [ ] `from selector_providers import AriaProvider, NativeProvider` 可导入
- [ ] AriaProvider 返回的选择器覆盖 ARIA 标准

**Rollback**: 删除 `selector_providers/` 文件夹（不影响现有代码）

**RunFromStart Impact**: ✅ None（新文件，不影响现有代码）

---

### Phase P2: 框架通用 Provider（antd + element）(P0 Critical)

**Goal**: 实现 Ant Design 和 Element UI 的框架通用 Provider。

**Changes**:

| File | Change |
|------|--------|
| 创建 `selector_providers/frameworks/__init__.py` | 包初始化 |
| 创建 `selector_providers/frameworks/antd/antd_icon.py` | AntD 图标选择器 |
| 创建 `selector_providers/frameworks/antd/antd_dropdown.py` | AntD 下拉菜单 |
| 创建 `selector_providers/frameworks/antd/antd_menu.py` | AntD 菜单项 |
| 创建 `selector_providers/frameworks/element/element_icon.py` | Element UI 图标 |
| 创建 `selector_providers/frameworks/element/element_dropdown.py` | Element UI 下拉菜单 |
| 创建 `selector_providers/frameworks/element/element_menu.py` | Element UI 菜单项 |

**antd_icon.py 示例**：

```python
from ..base_provider import SelectorProvider

class AntdIconProvider(SelectorProvider):
    """Ant Design 图标 Provider。"""
    priority = 500  # 框架通用优先级

    def get_icon_selectors(self, icon_name: str) -> list[str]:
        return [
            f"span.anticon-{icon_name}",
            f"i.anticon-{icon_name}",
            f".anticon-{icon_name}",
        ]

    def get_dropdown_open_selectors(self) -> list[str]:
        return [
            ".ant-dropdown-menu:visible",
            ".ant-dropdown:visible:not(.ant-dropdown-menu)",
        ]

    def get_menu_item_selectors(self) -> list[str]:
        return [
            ".ant-dropdown-menu-item:visible",
            ".ant-dropdown-menu-title-content:visible",
        ]
```

**Verification**:
- [ ] AntD Provider 选择器覆盖当前硬编码
- [ ] Element UI Provider 选择器覆盖当前硬编码
- [ ] 单元测试通过

**Rollback**: 删除 `frameworks/` 文件夹

**RunFromStart Impact**: ✅ None（新文件）

---

### Phase P3: 项目自定义 Provider（oneforma + flow）(P0 Critical)

**Goal**: 实现项目自定义 Provider，处理业务专属组件。

**Changes**:

| File | Change |
|------|--------|
| 创建 `selector_providers/projects/__init__.py` | 包初始化 |
| 创建 `selector_providers/projects/oneforma/oneforma_table_actions.py` | OneForma table-actions__wrap |
| 创建 `selector_providers/projects/oneforma/oneforma_omit_btn.py` | OneForma omit-btn / more-bg |
| 创建 `selector_providers/projects/flow/flow_document_header.py` | Flow document-header-switch |

**oneforma_table_actions.py 示例**：

```python
from ..base_provider import SelectorProvider

class OneFormaTableActionsProvider(SelectorProvider):
    """OneForma 表格行操作图标 Provider。

    业务专属组件，精确匹配，零风险。
    """
    priority = 100  # 项目自定义优先级最高

    def get_icon_selectors(self, icon_name: str) -> list[str]:
        if icon_name != "ellipsis":
            return []
        return [
            ".omit-btn span.anticon-ellipsis",
            ".more-bg span.anticon-ellipsis",
            ".omit-btn",
            ".more-bg",
            "i.table-actions__icon:not(.table-actions__icon--preview)",
            ".table-actions__icon:not(.table-actions__icon--preview)",
            ".table-actions__wrap > i.table-actions__icon:first-child",
            "[data-e2e='column-active-ellipsis']",
        ]

    def get_dropdown_open_selectors(self) -> list[str]:
        return [
            ".ofmain-dropdown-menu:visible",
            ".el-popper:visible .ofmain-dropdown-menu",
        ]

    def get_menu_item_selectors(self) -> list[str]:
        return [".ofmain-dropdown-menu__item:visible"]

    def matches(self, element_context: dict) -> bool:
        # 只在 OneForma 项目生效
        return element_context.get("project") == "oneforma"
```

**Verification**:
- [ ] OneForma Provider 覆盖 table-actions__wrap / omit-btn / more-bg
- [ ] Flow Provider 覆盖 document-header-switch
- [ ] matches() 方法正确判断项目

**Rollback**: 删除 `projects/` 文件夹

**RunFromStart Impact**: ✅ None（新文件）

---

### Phase P4: 项目注册中心 + Provider 链 (P0 Critical)

**Goal**: 实现 `project_registry.py`，根据 detect_project 返回 Provider 链。

**Changes**:

| File | Change |
|------|--------|
| 创建 `src/mcp_server/selector_providers/project_registry.py` | 项目注册中心 |
| 修改 `src/mcp_server/selector_providers/__init__.py` | 导出 get_provider_chain |

**project_registry.py 结构**：

```python
from functools import lru_cache
from .aria_provider import AriaProvider
from .native_provider import NativeProvider
from .frameworks.antd.antd_icon import AntdIconProvider
from .frameworks.antd.antd_dropdown import AntdDropdownProvider
from .frameworks.element.element_icon import ElementIconProvider
from .frameworks.element.element_dropdown import ElementDropdownProvider
from .projects.oneforma.oneforma_table_actions import OneFormaTableActionsProvider
from .projects.oneforma.oneforma_omit_btn import OneFormaOmitBtnProvider
from .projects.flow.flow_document_header import FlowDocumentHeaderProvider

# 项目 → Provider 链映射（按优先级排序）
_PROJECT_PROVIDERS = {
    "oneforma": [
        OneFormaTableActionsProvider(),   # priority=100 项目自定义
        OneFormaOmitBtnProvider(),        # priority=100 项目自定义
        ElementIconProvider(),            # priority=500 框架通用
        ElementDropdownProvider(),        # priority=500 框架通用
        AriaProvider(),                   # priority=1000 ARIA 兜底
    ],
    "flow": [
        FlowDocumentHeaderProvider(),     # priority=100 项目自定义
        AntdIconProvider(),              # priority=500 框架通用
        AntdDropdownProvider(),          # priority=500 框架通用
        AriaProvider(),                   # priority=1000 ARIA 兜底
    ],
    "intune": [
        # Fluent UI Provider（未来扩展）
        AriaProvider(),
    ],
    "default": [
        AriaProvider(),
        NativeProvider(),
    ],
}

@lru_cache(maxsize=8)
def get_provider_chain(project: str = "default") -> list[SelectorProvider]:
    """返回项目的 Provider 链（按 priority 排序）。"""
    providers = _PROJECT_PROVIDERS.get(project, _PROJECT_PROVIDERS["default"])
    return sorted(providers, key=lambda p: p.priority)

def get_icon_selectors(project: str, icon_name: str) -> list[str]:
    """聚合所有 Provider 的图标选择器（按优先级顺序）。"""
    selectors = []
    for provider in get_provider_chain(project):
        sels = provider.get_icon_selectors(icon_name)
        for s in sels:
            if s not in selectors:  # 去重
                selectors.append(s)
    return selectors

def get_dropdown_open_selectors(project: str) -> list[str]:
    """聚合所有 Provider 的下拉菜单选择器。"""
    selectors = []
    for provider in get_provider_chain(project):
        sels = provider.get_dropdown_open_selectors()
        for s in sels:
            if s not in selectors:
                selectors.append(s)
    return selectors

def get_menu_item_selectors(project: str) -> list[str]:
    """聚合所有 Provider 的菜单项选择器。"""
    selectors = []
    for provider in get_provider_chain(project):
        sels = provider.get_menu_item_selectors()
        for s in sels:
            if s not in selectors:
                selectors.append(s)
    return selectors
```

**Verification**:
- [ ] `get_provider_chain("oneforma")` 返回 5 个 Provider（2 项目 + 2 框架 + 1 ARIA）
- [ ] `get_provider_chain("flow")` 返回 4 个 Provider（1 项目 + 2 框架 + 1 ARIA）
- [ ] `get_icon_selectors("oneforma", "ellipsis")` 返回项目自定义 + Element + ARIA 选择器
- [ ] lru_cache 生效

**Rollback**: 删除 project_registry.py

**RunFromStart Impact**: ✅ None（新文件）

---

### Phase P5: probe 函数接收 Provider 链 (P1 High)

**Goal**: probe 函数改为接收 selectors 参数（从 Provider 链获取），不再硬编码。

**Changes**:

| File | Line | Change |
|------|------|--------|
| [probes.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py) | 155 | `_find_icon(scope, icon_name)` → `_probes_find_icon(page, scope, icon_name, icon_selectors)` |
| [probes.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py) | 246 | `_is_dropdown_menu_open(timeout)` → `_probes_is_dropdown_open(page, dropdown_selectors, timeout)` |
| [playwright_manager.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/playwright_server/playwright_manager.py) | 774 | 注入 selectors 到 exec() 环境 |
| [table_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py) | 505, 512, 518, 530, 541, 603, 604 | 调用点传 selectors |

**selectors 注入机制**：

```python
# playwright_manager.py
from selector_providers.project_registry import (
    get_icon_selectors, get_dropdown_open_selectors, get_menu_item_selectors
)

async def _execute_script_on_page(self, script, runGuid):
    page = session.page
    project = detect_project(page=page)

    loc = {
        "page": page,
        "_icon_selectors": get_icon_selectors(project, "ellipsis"),  # 按需替换 icon_name
        "_dropdown_selectors": get_dropdown_open_selectors(project),
        "_menu_item_selectors": get_menu_item_selectors(project),
        # ... probe 函数
    }
    exec(script, loc)
```

**Verification**:
- [ ] probes.py 无硬编码选择器列表
- [ ] RunFromStart Step7-Step8 通过

**Rollback**: 恢复硬编码

**RunFromStart Impact**: ⚠️ Step7-Step8 需验证

---

### Phase P6: 所有 probe 函数显式传 page (P1 High)

**Goal**: 消除所有 probe 函数对 __globals__.page 的依赖。

**Changes**:

| File | Line | Function | Change |
|------|------|----------|--------|
| [probes.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py) | 33 | `_click_blank_to_dismiss()` | → `_click_blank_to_dismiss(page)` |
| [probes.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py) | ~240 | `_open_ellipsis_dropdown(icon, scope)` | → `_open_ellipsis_dropdown(page, icon, scope)` |
| [probes.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py) | ~430 | `_probe_actual_label(root, label, ctx)` | → `_probe_actual_label(page, root, label, ctx)` |
| [table_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py) | 8 处 | `_click_blank_to_dismiss()` | 传 page |
| [form_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py) | 4+5 处 | `_click_blank_to_dismiss` + `_probe_actual_label` | 传 page |
| [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/page_executor.py) | 2 处 | `_click_blank_to_dismiss` | 传 page |

**Verification**:
- [ ] grep `_click_blank_to_dismiss()` 返回 0 结果
- [ ] grep `_probe_actual_label(_root` 返回 0 结果
- [ ] RunFromStart 全流程通过

**Rollback**: 恢复签名

**RunFromStart Impact**: ✅ None（行为不变）

---

### Phase P7: 删除 inject hack (P2 Medium)

**Goal**: 删除 `inject_probes_to_exec_env` 中注入 page 到 probe_globals 的 hack。

**前提**: P5+P6 全部完成。

**Changes**:

| File | Line | Change |
|------|------|--------|
| [probes.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py) | 702-708 | 删除 page 注入循环 |

**Verification**:
- [ ] probe_globals 不含 page 键
- [ ] RunFromStart 全流程通过

**Rollback**: 恢复 hack

**RunFromStart Impact**: ✅ None

---

### Phase P8: Executor 文件夹化（可选，P3 Low）(Future)

**Goal**: 将 executor 按操作类型拆分到 `executors/` 文件夹。

**说明**: 此阶段为未来演进方向，当前 spec 优先完成 P1-P7 的 SelectorProvider 重构。Executor 文件夹化是独立的代码组织优化，不阻塞 probe 重构。

---

## 4. Execution Order & Dependencies

```
Phase P1 ──→ Phase P2 ──→ Phase P3 ──→ Phase P4 ──→ Phase P5 ──→ Phase P6 ──→ Phase P7
(base)      (frameworks)  (projects)   (registry)   (传sels)     (传page)      (del hack)
   │            │             │            │            │            │
   └────────────┴─────────────┴────────────┴────────────┴────────────┘
                                  │
                                  ▼
                    All probes: explicit page + Provider chain
                                  │
                                  ▼
                            Phase P7 (delete hack)

Phase P8 (executor 文件夹化) — 可独立执行，不阻塞
```

**依赖关系**：
- P1-P4 可串行（基础设施搭建）
- P5 依赖 P4（需要 Provider 链）
- P6 可与 P5 并行
- P7 必须在 P5+P6 完成后
- P8 独立，可后置

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | 基类设计不当 | 抽象方法最小化 | 删除文件夹 | 🟢 |
| P2 | 框架选择器遗漏 | 对比当前硬编码 | 删除 frameworks | 🟢 |
| P3 | 项目自定义选择器遗漏 | 对比当前 OneForma/Flow 硬编码 | 删除 projects | 🟢 |
| P4 | Provider 链顺序错误 | priority 字段 + 单元测试 | 恢复默认链 | 🟡 |
| P5 | selectors 注入失败 | fallback 到硬编码 | 恢复硬编码 | 🟡 |
| P6 | 32 处调用点遗漏 | grep 验证 | 恢复签名 | 🟡 |
| P7 | probe 找不到 page | P5-P6 已保证 | 恢复 hack | 🟢 |
| P8 | executor 拆分破坏现有逻辑 | 保留旧文件转发 | 恢复文件 | 🔴 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] `selector_providers/` 文件夹创建
- [ ] `SelectorProvider` 基类定义 3 个抽象方法
- [ ] `AriaProvider` + `NativeProvider` 实现

### Phase P2 Verification
- [ ] AntD Provider 选择器覆盖当前硬编码（对比 probes.py:155-244）
- [ ] Element UI Provider 选择器覆盖当前硬编码

### Phase P3 Verification
- [ ] OneForma Provider 覆盖 table-actions__wrap / omit-btn / more-bg
- [ ] Flow Provider 覆盖 document-header-switch
- [ ] matches() 方法判断项目

### Phase P4 Verification
- [ ] `get_provider_chain("oneforma")` 返回 5 个 Provider
- [ ] `get_provider_chain("flow")` 返回 4 个 Provider
- [ ] `get_icon_selectors("oneforma", "ellipsis")` 聚合选择器
- [ ] lru_cache 生效

### Phase P5 Verification
- [ ] probes.py 无硬编码选择器
- [ ] table_executor.py 7 处调用传 selectors
- [ ] RunFromStart Step7-Step8 通过

### Phase P6 Verification
- [ ] grep `_click_blank_to_dismiss()` 返回 0
- [ ] grep `_probe_actual_label(_root` 返回 0
- [ ] RunFromStart 全流程通过

### Phase P7 Verification
- [ ] inject hack 代码已删除
- [ ] probe_globals 不含 page 键

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| [probes.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/probes.py) | P5-P7 | 函数签名 + 删除 hack |
| [table_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py) | P5-P6 | 调用点传参 |
| [form_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py) | P6 | 调用点传参 |
| [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/page_executor.py) | P6 | 调用点传参 |
| [playwright_manager.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/playwright_server/playwright_manager.py) | P5 | selectors 注入 |

### Created

| File | Phase |
|------|-------|
| `src/mcp_server/selector_providers/__init__.py` | P1 |
| `src/mcp_server/selector_providers/base_provider.py` | P1 |
| `src/mcp_server/selector_providers/aria_provider.py` | P1 |
| `src/mcp_server/selector_providers/native_provider.py` | P1 |
| `src/mcp_server/selector_providers/frameworks/antd/*.py` | P2 |
| `src/mcp_server/selector_providers/frameworks/element/*.py` | P2 |
| `src/mcp_server/selector_providers/projects/oneforma/*.py` | P3 |
| `src/mcp_server/selector_providers/projects/flow/*.py` | P3 |
| `src/mcp_server/selector_providers/project_registry.py` | P4 |
| `tests/test_selector_provider_chain.py` | P4 |
| `tests/test_aria_provider_fallback.py` | P4 |

### Deleted

无文件删除（P8 executor 文件夹化为可选未来演进）。

---

## 8. 15-Expert Review Panel

| # | 专家角色 | 关注点 | 预期反馈 |
|---|---------|--------|---------|
| 1 | 架构师 | 组合模式 vs 继承、Provider 链设计、SSoT | 组合是否优于继承？Provider 链顺序？ |
| 2 | Playwright 专家 | locator API、selectors 性能、auto-waiting | selectors 传递是否影响 auto-waiting？ |
| 3 | Ant Design 专家 | AntD 选择器完整性、版本兼容性 | anticon-{icon} 是否覆盖 AntD 5.x？ |
| 4 | Element UI 专家 | ElementUI 选择器、el-popper | el-select-dropdown z-index？ |
| 5 | OneForma 业务专家 | table-actions__wrap 稳定性 | 自定义选择器是否随版本变化？ |
| 6 | Flow 业务专家 | document-header-switch | Flow 是否有更多自定义组件？ |
| 7 | Python 性能专家 | lru_cache、Provider 链开销 | Provider 链遍历开销？ |
| 8 | 配置管理专家 | Provider 注册方式、热加载 | 是否应该用 YAML 注册 Provider？ |
| 9 | 测试专家 | Provider 可测试性、mock | 如何测试 Provider 链？ |
| 10 | DevOps 专家 | 部署影响、回滚 | 新增文件夹对部署影响？ |
| 11 | LLM 路由专家 | selectors 变化影响路由 | LLM 是否需要知道 Provider？ |
| 12 | 后端 C# 专家 | 跨语言一致性 | auditClue 是否也用 Provider？ |
| 13 | 前端专家 | CSS 选择器稳定性、CSS Modules | 选择器是否受 CSS Modules 影响？ |
| 14 | 安全专家 | 选择器注入 | icon_name 参数是否可注入？ |
| 15 | 代码审查专家 | 命名规范、注释 | _probes_ 前缀一致性？ |

### 8.1 关键争议点

1. **组合 vs 继承**：Provider 用组合（链）还是继承（多态）？（架构师）
2. **ARIA 兜底是否足够**：完全无 ARIA 的组件怎么办？（Playwright + 业务专家）
3. **Provider 注册方式**：Python 字典 vs YAML 配置？（配置管理 + DevOps）
4. **matches() 方法**：是否需要元素上下文判断？（架构师）
5. **P8 executor 文件夹化时机**：现在做还是后置？（架构师 + DevOps）

### 8.2 Review 议程

| 时段 | 议题 | 主导专家 |
|------|------|---------|
| 19:00-19:15 | P1-P4 架构评审（组合模式 + Provider 链） | 架构师 + 配置管理 |
| 19:15-19:30 | P5 selectors 注入机制 | 架构师 + Python 性能 |
| 19:30-19:45 | P6-P7 显式传 page + 删 hack | Playwright + 业务专家 |
| 19:45-20:00 | ARIA 兜底可靠性 | 前端 + Playwright |
| 20:00-20:15 | 跨平台选择器完整性 | 4 个业务专家 |
| 20:15-20:30 | 争议点决议 + 行动项 | 架构师 |

---

## 9. 核心目标达成标准

### 9.1 "probe 越搞越乱"彻底解决

| 标准 | 验证方法 | 当前状态 |
|------|---------|---------|
| 所有 probe 函数显式传 page | grep `await _\w+\(page` | 1/7 完成 |
| 选择器从 Provider 链获取 | probes.py 无硬编码 | 0/2 完成 |
| Provider 组合模式 | 一个项目可注册多个 Provider | 0/1 完成 |
| ARIA 兜底 | AriaProvider 在链尾 | 0/1 完成 |
| fallback 最多 2 层 | 代码审查 | 1/2 完成 |
| inject hack 删除 | grep `for key in ('page'` 返回 0 | 未完成 |

### 9.2 RunFromStart 不失败保证

- 每个 Phase 部署后运行 RunFromStart 验证
- 保留旧函数名别名（向后兼容）
- grep 验证调用点全部更新
- 失败时立即回滚

### 9.3 万无一失保证

3 道防线确保任何组件都能被定位：
1. 项目自定义 Provider（业务专属，精确匹配）
2. 框架通用 Provider（AntD/Element，标准组件）
3. ARIA Provider（W3C 标准，无障碍兜底）

**即使项目有完全无 ARIA 的自定义组件**，只要在 `projects/{project}/` 注册了 Provider，就能命中。这是"万无一失"的双重保险。

---

*End of Document — Status: Draft (Pending 15-Expert Review)*
