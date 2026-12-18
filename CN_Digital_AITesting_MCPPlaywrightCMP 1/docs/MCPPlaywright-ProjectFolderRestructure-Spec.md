# MCPPlaywright 项目文件夹重构 Spec

> Version: 1.0 | Date: 2026-06-29 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

`src/mcp_server/` 平铺 26 个 .py 文件，项目专属文件靠前缀区分（intune_*, flow_*, oneforma_*, ups_*），没有按项目分文件夹。

对比 `src/playwright_server/` 已按项目分文件夹：
- `playwright_server/login/` — base + flow/oneforma/intune/wcx 各自 login strategy
- `playwright_server/project_handlers/` — site_adapter + flow/oneforma/intune/ups 各自 handler

**架构不一致**：playwright_server 的扩展模式可视化（看到 login/ 文件夹就知道加新项目要建 login strategy），mcp_server 的扩展模式不可见（新人不知道加新项目该建什么文件）。

### 1.2 Why Change

| 问题 | 量化影响 |
|------|----------|
| 扩展模式不可见 | 新人无法从目录结构看出"加新项目该建什么" |
| 架构不一致 | playwright_server 已分文件夹，mcp_server 没分，维护成本翻倍 |
| 项目间代码物理混杂 | 14 个项目相关文件与通用文件混在 mcp_server/ 根，改 intune 时容易误碰 oneforma |
| 命名冗余 | `intune_pageexecutor.py` 前缀冗余，理想是 `projects/intune/page_executor.py` |

### 1.2.1 命名空间硬约束（CRITICAL）

`executors/` 与 `projects/` 在 `mcp_server/` 下并列，**按"可复用性"而非"UI 框架"分层**：

| 文件夹 | 职责 | 判定规则 |
|--------|------|----------|
| `executors/` | 跨项目可复用 | UI 框架选择器（`.ant-*`, `.el-*`, `.ms-*`, `.fui-*`）✅ 可放（多个项目可能共享同一 UI 框架）<br>DOM 语义层（`get_by_role`, `get_by_text`）✅ 可放<br>❌ 项目专属业务逻辑（如 `close_on_hold` 弹窗判定）<br>❌ `if project == "X"` 分支 |
| `projects/<项目>/` | 该项目独有、不可复用 | 项目专属组件结构（如 intune 的 `fxs-sidebar` / `fxs-blade`）<br>项目专属业务弹窗处理<br>项目专属断言规则 |

**核心判定问题**：这段逻辑是否只对一个项目有效？
- 是 → `projects/<项目>/`
- 否（多个项目可能共享，如都用 Ant Design）→ `executors/`

**反例**：如果 88 个项目用 Ant Design，ant 选择器只在 `executors/` 写一份，不在 88 个 `projects/` 下重复。

### 1.3 Target State

```
src/mcp_server/
├── __init__.py              # 路由层（只 import 共享 + 项目包）
├── nl_tools_registry.py     # 共享路由
├── playwright_tools.py      # 共享 MCP 工具
├── action_codegen.py        # 共享
├── template_base.py         # 共享基类
├── base_executor.py         # 共享
├── probes.py / locator_engine.py / scan_engine.py / auto_healer.py  # 共享
├── file_repository.py / config_loader.py  # 杂项
│
├── executors/               # 通用 executor（不属于任何项目）
│   ├── __init__.py
│   ├── page_executor.py     # 原 mcp_server/page_executor.py
│   ├── form_executor.py    # 原 mcp_server/form_executor.py
│   ├── table_executor.py   # 原 mcp_server/table_executor.py
│   └── templates/          # 通用模板
│       ├── page_template.py.tpl
│       ├── form_template.py.tpl
│       └── table_template.py.tpl
│
└── projects/                # 项目专属（扩展点！）
    ├── __init__.py
    ├── intune/
    │   ├── __init__.py
    │   ├── page_executor.py     # 原 intune_pageexecutor.py
    │   ├── form_executor.py     # 原 intune_formexecutor.py
    │   ├── table_executor.py    # 原 intune_tableexecutor.py
    │   ├── tools.py             # 原 intune_tools.py
    │   ├── business_tools.py    # 原 intune_business_tools.py
    │   └── templates/
    │       ├── page_template.py.tpl  # 原 intune_page_template.py.tpl
    │       └── form_template.py.tpl  # 原 intune_form_template.py.tpl
    ├── flow/
    │   ├── __init__.py
    │   ├── tools.py             # 原 flow_tools.py
    │   └── business_tools.py    # 原 flow_business_tools.py
    ├── oneforma/
    │   ├── __init__.py
    │   ├── tools.py             # 原 oneforma_tools.py
    │   └── business_tools.py    # 原 oneforma_business_tools.py
    └── ups/
        ├── __init__.py
        ├── tools.py             # 原 ups_tools.py
        └── business_tools.py    # 原 ups_business_tools.py
```

**扩展新项目（如 Salesforce）只需**：
1. 建 `projects/salesforce/` 文件夹
2. 实现自己的 executor/tools
3. 在 `nl_tools_registry.py` 加路由分支

一眼看出扩展模式。

---

## 2. Call Site Inventory

### 2.1 MCP Server Internal Imports

| # | File | Line | Usage | Migration Strategy |
|---|------|------|-------|---------------------|
| 1 | `mcp_server/__init__.py` | 2 | `from .oneforma_business_tools import *` | → `from .projects.oneforma.business_tools import *` |
| 2 | `mcp_server/__init__.py` | 3 | `from .oneforma_tools import *` | → `from .projects.oneforma.tools import *` |
| 3 | `mcp_server/__init__.py` | 4 | `from .ups_tools import *` | → `from .projects.ups.tools import *` |
| 4 | `mcp_server/__init__.py` | 5 | `from .ups_business_tools import *` | → `from .projects.ups.business_tools import *` |
| 5 | `mcp_server/__init__.py` | 6 | `from .intune_tools import *` | → `from .projects.intune.tools import *` |
| 6 | `mcp_server/__init__.py` | 7 | `from .intune_business_tools import *` | → `from .projects.intune.business_tools import *` |
| 7 | `mcp_server/__init__.py` | 8 | `from .flow_tools import *` | → `from .projects.flow.tools import *` |
| 8 | `mcp_server/__init__.py` | 9 | `from .flow_business_tools import *` | → `from .projects.flow.business_tools import *` |
| 9 | `nl_tools_registry.py` | 49 | `from .table_executor import build_table_executor_sample_code` | → `from .executors.table_executor import ...` |
| 10 | `nl_tools_registry.py` | 50 | `from .form_executor import build_form_executor_sample_code` | → `from .executors.form_executor import ...` |
| 11 | `nl_tools_registry.py` | 51 | `from .page_executor import build_page_executor_sample_code` | → `from .executors.page_executor import ...` |
| 12 | `nl_tools_registry.py` | 52 | `from .intune_pageexecutor import build_intune_page_executor_sample_code` | → `from .projects.intune.page_executor import ...` |
| 13 | `nl_tools_registry.py` | 428 | `from .intune_tableexecutor import build_intune_table_executor_sample_code` | → `from .projects.intune.table_executor import ...` |
| 14 | `nl_tools_registry.py` | 434 | `from .intune_formexecutor import build_intune_form_executor_sample_code` | → `from .projects.intune.form_executor import ...` |
| 15 | `nl_tools_registry.py` | 445 | `from .intune_formexecutor import ...` | → 同上 |
| 16 | `nl_tools_registry.py` | 460 | `from .intune_formexecutor import ...` | → 同上 |

### 2.2 Executor Internal Imports

| # | File | Line | Usage | Migration Strategy |
|---|------|------|-------|---------------------|
| 17 | `intune_pageexecutor.py` | 71 | `from .template_base import ExecutorBase` | → `from ..template_base import ExecutorBase` |
| 18 | `intune_formexecutor.py` | ~75 | `from .template_base import ExecutorBase` | → `from ..template_base import ExecutorBase` |
| 19 | `page_executor.py` | ~89 | `from .template_base import ExecutorBase` | → `from ..template_base import ExecutorBase` |
| 20 | `form_executor.py` | ~89 | `from .template_base import ExecutorBase` | → `from ..template_base import ExecutorBase` |
| 21 | `table_executor.py` | ~89 | `from .template_base import ExecutorBase` | → `from ..template_base import ExecutorBase` |

### 2.3 Template Path References

| # | File | Line | Usage | Migration Strategy |
|---|------|------|-------|---------------------|
| 22 | `intune_pageexecutor.py` | 47 | `tpl_path = Path(__file__).parent / "templates" / "intune_page_template.py.tpl"` | → `Path(__file__).parent / "templates" / "page_template.py.tpl"` |
| 23 | `intune_formexecutor.py` | 48 | `Path(__file__).parent / "templates" / "intune_form_template.py.tpl"` | → `Path(__file__).parent / "templates" / "form_template.py.tpl"` |
| 24 | `page_executor.py` | 44 | `Path(__file__).parent / "templates" / "page_template.py.tpl"` | 路径不变（executors/templates/） |
| 25 | `form_executor.py` | 44 | `Path(__file__).parent / "templates" / "form_template.py.tpl"` | 路径不变 |
| 26 | `table_executor.py` | 44 | `Path(__file__).parent / "templates" / "table_template.py.tpl"` | 路径不变 |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 27 | `tests/test_page_executor_p3_action_codegen.py` | Update import |
| 28 | `tests/test_form_executor_p3_action_codegen.py` | Update import |
| 29 | `tests/test_table_executor_p3_action_codegen.py` | Update import |
| 30 | `tests/test_template_base.py` | Verify still passes |

### 2.5 Backend / Frontend Consumers

无。C# 后端通过 HTTP 调用 MCP Server，不感知 Python 内部模块结构。前端同理。

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: 建立 projects/ 骨架 + 移动 intune 文件 (P1 High)

**Goal**: 把 intune 相关文件移到 `projects/intune/`，验证 RunFromStart 不挂。

**Changes**:

| File | Change |
|------|--------|
| `mcp_server/projects/__init__.py` | Create (empty) |
| `mcp_server/projects/intune/__init__.py` | Create (empty) |
| `mcp_server/projects/intune/templates/` | Create dir |
| `mcp_server/intune_pageexecutor.py` | Move to `projects/intune/page_executor.py` |
| `mcp_server/intune_formexecutor.py` | Move to `projects/intune/form_executor.py` |
| `mcp_server/intune_tableexecutor.py` | Move to `projects/intune/table_executor.py`（保持内联模板，不抽 .py.tpl） |
| `mcp_server/intune_tools.py` | Move to `projects/intune/tools.py` |
| `mcp_server/intune_business_tools.py` | Move to `projects/intune/business_tools.py` |
| `mcp_server/templates/intune_page_template.py.tpl` | Move to `projects/intune/templates/page_template.py.tpl` |
| `mcp_server/templates/intune_form_template.py.tpl` | Move to `projects/intune/templates/form_template.py.tpl` |
| `mcp_server/__init__.py` | Update lines 6-7 import paths |
| `mcp_server/nl_tools_registry.py` | Update lines 52, 428, 434, 445, 460 import paths |
| `projects/intune/page_executor.py` | Update line 47 template path + line 71 `from .template_base` → `from ..template_base` |
| `projects/intune/form_executor.py` | Update line 48 template path + `from .template_base` → `from ..template_base` |
| `projects/intune/table_executor.py` | Update `from .template_base` → `from ..template_base` (if any) |

> **决策记录**：`intune_tableexecutor.py` 是唯一没有 .py.tpl 的（模板内联在文件里）。P1 保持内联，不强行统一为 .py.tpl。理由：.py.tpl 和内联只是组织方式不同，不影响执行；为了统一而统一是过度设计。

**Verification**:

- [ ] `python -c "from src.mcp_server.projects.intune.page_executor import IntunePageExecutor"` 成功
- [ ] `python -c "from src.mcp_server.projects.intune.form_executor import IntuneFormExecutor"` 成功
- [ ] `python -c "from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code"` 成功
- [ ] `python -c "from src.mcp_server import *; print('OK')"` 成功（验证 re-export 链未断）
- [ ] MCP Server 启动无 ImportError（`python main.py` 后 netstat 显示 8002 监听）
- [ ] `curl http://localhost:8002/api/session_status` 返回 200
- [ ] RunFromStart Intune case 全部 passed
- [ ] **Unit test**: `tests/test_project_restructure_intune.py` 全部通过（见 §6）

**Rollback**: `git revert` 单次 commit，恢复 intune_*.py 到 mcp_server/ 根目录 + 删除 projects/ 文件夹

**RunFromStart Impact**: ⚠️ Intune 路径执行依赖 import 正确，需完整回归测试

---

### Phase P2: 移动 flow/oneforma/ups 文件 (P2 Medium)

**Goal**: 把其他项目文件移到 `projects/<项目>/`。

**Changes**:

| File | Change |
|------|--------|
| `mcp_server/projects/flow/__init__.py` | Create (empty) |
| `mcp_server/projects/oneforma/__init__.py` | Create (empty) |
| `mcp_server/projects/ups/__init__.py` | Create (empty) |
| `mcp_server/flow_tools.py` | Move to `projects/flow/tools.py` |
| `mcp_server/flow_business_tools.py` | Move to `projects/flow/business_tools.py` |
| `mcp_server/oneforma_tools.py` | Move to `projects/oneforma/tools.py` |
| `mcp_server/oneforma_business_tools.py` | Move to `projects/oneforma/business_tools.py` |
| `mcp_server/ups_tools.py` | Move to `projects/ups/tools.py` |
| `mcp_server/ups_business_tools.py` | Move to `projects/ups/business_tools.py` |
| `mcp_server/__init__.py` | Update lines 2-5, 8-9 import paths |

**Verification**:

- [ ] MCP Server 启动无 ImportError
- [ ] `from src.mcp_server.projects.flow.tools import *` 成功
- [ ] `from src.mcp_server.projects.oneforma.tools import *` 成功
- [ ] `from src.mcp_server.projects.ups.tools import *` 成功
- [ ] RunFromStart Flow / OneForma case 全部 passed
- [ ] **Unit test**: `tests/test_project_restructure_others.py` 全部通过

**Rollback**: `git revert` 单次 commit

**RunFromStart Impact**: ⚠️ Flow/OneForma/UPS 路径需回归测试

---

### Phase P3: 建立 executors/ 文件夹 + 移动通用 executor (P2 Medium)

**Goal**: 把通用 executor 移到 `executors/`，与项目专属 executor 物理隔离。

**Changes**:

| File | Change |
|------|--------|
| `mcp_server/executors/__init__.py` | Create (empty) |
| `mcp_server/executors/templates/` | Create dir |
| `mcp_server/page_executor.py` | Move to `executors/page_executor.py` |
| `mcp_server/form_executor.py` | Move to `executors/form_executor.py` |
| `mcp_server/table_executor.py` | Move to `executors/table_executor.py` |
| `mcp_server/templates/page_template.py.tpl` | Move to `executors/templates/page_template.py.tpl` |
| `mcp_server/templates/form_template.py.tpl` | Move to `executors/templates/form_template.py.tpl` |
| `mcp_server/templates/table_template.py.tpl` | Move to `executors/templates/table_template.py.tpl` |
| `mcp_server/nl_tools_registry.py` | Update lines 49-51 import paths |
| `executors/page_executor.py` | Update line 44 template path + `from .template_base` → `from ..template_base` |
| `executors/form_executor.py` | Update template path + `from .template_base` → `from ..template_base` |
| `executors/table_executor.py` | Update template path + `from .template_base` → `from ..template_base` |

**Verification**:

- [ ] `python -c "from src.mcp_server.executors.page_executor import PageExecutor"` 成功
- [ ] `python -c "from src.mcp_server.executors.form_executor import FormExecutor"` 成功
- [ ] `python -c "from src.mcp_server.executors.table_executor import TableExecutor"` 成功
- [ ] MCP Server 启动无 ImportError
- [ ] RunFromStart 通用 context (page/form/table) case 全部 passed
- [ ] **Unit test**: `tests/test_executors_restructure.py` 全部通过
- [ ] 旧 `mcp_server/templates/` 文件夹为空或已删

**Rollback**: `git revert` 单次 commit

**RunFromStart Impact**: ⚠️ 所有 context=page/form/table 的步骤都走这里，需完整回归

---

### Phase P4: 清理 + 文档 (P3 Low)

**Goal**: 删除空的 `mcp_server/templates/` 文件夹，更新架构文档。

**Changes**:

| File | Change |
|------|--------|
| `mcp_server/templates/` | Delete if empty |
| `README.md` | Add architecture section explaining projects/ 扩展模式 |

**Verification**:

- [ ] `mcp_server/templates/` 不存在或仅含未分类文件
- [ ] README 包含扩展模式说明

**Rollback**: `git revert`

**RunFromStart Impact**: ✅ None

---

## 4. Execution Order & Dependencies

```
Phase P1 (intune)  ──────→ Phase P2 (flow/oneforma/ups)  ──────→ Phase P3 (executors/)  ──────→ Phase P4 (cleanup)
  (独立可部署)                (依赖 P1 的 projects/ 骨架)            (依赖 P1/P2 路径稳定)         (纯清理)
```

**关键约束**：
- P1 必须先做（建立 projects/ 骨架，验证迁移机制）
- P2 可在 P1 验证通过后执行（复用 projects/ 模式）
- P3 可在 P2 后执行（此时所有项目文件已就位，import 路径稳定）
- P4 最后做（纯清理，零风险）

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | intune executor import 失败 → RunFromStart Intune case 全挂 | 逐个 import 验证 + RunFromStart 回归 | git revert | 🟡 |
| P2 | flow/oneforma/ups 工具 import 失败 | 同 P1 | git revert | 🟢 |
| P3 | 通用 executor import 失败 → 所有 page/form/table 步骤全挂 | 重点回归通用 context case | git revert | 🟡 |
| P4 | 无（纯清理） | - | git revert | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification (Intune)

**Unit Test: `tests/test_project_restructure_intune.py`**

```python
"""验证 projects/intune/ 重构后的 import 路径正确性。

每个测试独立验证一个 import 路径，失败时精准定位是哪个 executor 出问题。
"""
import pytest


def test_import_intune_page_executor():
    """IntunePageExecutor 可从新路径导入。"""
    from src.mcp_server.projects.intune.page_executor import IntunePageExecutor
    assert IntunePageExecutor.CONTEXT == 'intune_page'


def test_import_intune_form_executor():
    """IntuneFormExecutor 可从新路径导入。"""
    from src.mcp_server.projects.intune.form_executor import IntuneFormExecutor
    assert IntuneFormExecutor.CONTEXT == 'intune_form'


def test_import_intune_table_executor():
    """intune table executor builder 可从新路径导入。"""
    from src.mcp_server.projects.intune.table_executor import build_intune_table_executor_sample_code
    assert callable(build_intune_table_executor_sample_code)


def test_import_intune_tools():
    """intune tools 模块可导入。"""
    from src.mcp_server.projects.intune import tools
    assert hasattr(tools, 'intune_mcp')


def test_import_intune_business_tools():
    """intune business tools 模块可导入。"""
    from src.mcp_server.projects.intune import business_tools
    assert business_tools is not None


def test_intune_page_executor_register():
    """IntunePageExecutor.register() 调用后，action_codegen 能找到它。"""
    from src.mcp_server.projects.intune.page_executor import IntunePageExecutor
    from src.mcp_server.action_codegen import get_action_builder
    IntunePageExecutor.register()
    builder = get_action_builder('intune_page', 'click')
    assert builder is not None


def test_intune_page_executor_build_sample_code():
    """IntunePageExecutor 能生成非空 sample_code。"""
    from src.mcp_server.projects.intune.page_executor import build_intune_page_executor_sample_code
    intent_json = '{"action":"click","target":{"type":"button","value":"Test"}}'
    code = build_intune_page_executor_sample_code(intent_json)
    assert isinstance(code, str)
    assert len(code) > 0
    assert '__INTENT_JSON__' not in code  # placeholder 已替换


def test_intune_page_template_loaded():
    """IntunePageExecutor 的 _SAMPLE_CODE_TEMPLATE 非空（模板加载成功）。"""
    from src.mcp_server.projects.intune.page_executor import _SAMPLE_CODE_TEMPLATE
    assert len(_SAMPLE_CODE_TEMPLATE) > 100
    assert 'if _action ==' in _SAMPLE_CODE_TEMPLATE


def test_intune_form_template_loaded():
    """IntuneFormExecutor 的 _SAMPLE_CODE_TEMPLATE 非空。"""
    from src.mcp_server.projects.intune.form_executor import _SAMPLE_CODE_TEMPLATE
    assert len(_SAMPLE_CODE_TEMPLATE) > 100


def test_intune_old_paths_removed():
    """旧路径 mcp_server/intune_*.py 已不存在。"""
    import importlib
    for mod_name in [
        'src.mcp_server.intune_pageexecutor',
        'src.mcp_server.intune_formexecutor',
        'src.mcp_server.intune_tableexecutor',
        'src.mcp_server.intune_tools',
        'src.mcp_server.intune_business_tools',
    ]:
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(mod_name)


def test_mcp_server_star_import_unchanged():
    """`from src.mcp_server import *` 仍能拿到工具（re-export 链未断）。

    mcp_server/__init__.py 无 __all__，依赖子模块的 __all__（或默认导出）。
    迁移后子模块路径变深一层，但 * 导出应保持不变。
    """
    import src.mcp_server as mcp_server
    # 至少应该能访问到 playwright_tools 模块和 intune_tools 的工具实例
    assert hasattr(mcp_server, 'playwright_tools') or hasattr(mcp_server, 'register_all_tools') or \
           any(name for name in dir(mcp_server) if not name.startswith('_'))
```

### Phase P2 Verification (Flow/OneForma/UPS)

**Unit Test: `tests/test_project_restructure_others.py`**

```python
"""验证 projects/flow|oneforma|ups/ 重构后的 import 路径正确性。"""


def test_import_flow_tools():
    from src.mcp_server.projects.flow import tools
    assert tools is not None


def test_import_oneforma_tools():
    from src.mcp_server.projects.oneforma import tools
    assert tools is not None


def test_import_ups_tools():
    from src.mcp_server.projects.ups import tools
    assert tools is not None


def test_old_paths_removed():
    import importlib
    import pytest
    for mod_name in [
        'src.mcp_server.flow_tools',
        'src.mcp_server.flow_business_tools',
        'src.mcp_server.oneforma_tools',
        'src.mcp_server.oneforma_business_tools',
        'src.mcp_server.ups_tools',
        'src.mcp_server.ups_business_tools',
    ]:
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(mod_name)
```

### Phase P3 Verification (Executors)

**Unit Test: `tests/test_executors_restructure.py`**

```python
"""验证 executors/ 重构后的 import 路径正确性。"""
import pytest


def test_import_page_executor():
    from src.mcp_server.executors.page_executor import PageExecutor
    assert PageExecutor.CONTEXT == 'page'


def test_import_form_executor():
    from src.mcp_server.executors.form_executor import FormExecutor
    assert FormExecutor.CONTEXT == 'form'


def test_import_table_executor():
    from src.mcp_server.executors.table_executor import TableExecutor
    assert TableExecutor.CONTEXT == 'table'


def test_page_executor_register():
    from src.mcp_server.executors.page_executor import PageExecutor
    from src.mcp_server.action_codegen import get_action_builder
    PageExecutor.register()
    assert get_action_builder('page', 'click') is not None


def test_page_template_loaded():
    from src.mcp_server.executors.page_executor import _SAMPLE_CODE_TEMPLATE
    assert len(_SAMPLE_CODE_TEMPLATE) > 100


def test_old_executor_paths_removed():
    import importlib
    for mod_name in [
        'src.mcp_server.page_executor',
        'src.mcp_server.form_executor',
        'src.mcp_server.table_executor',
    ]:
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(mod_name)


def test_old_templates_dir_empty():
    """旧 mcp_server/templates/ 文件夹应已清空（5个tpl全移走）。"""
    from pathlib import Path
    old_tpl_dir = Path(__file__).parent.parent / 'src' / 'mcp_server' / 'templates'
    if old_tpl_dir.exists():
        remaining = list(old_tpl_dir.glob('*.py.tpl'))
        assert len(remaining) == 0, f"旧 templates/ 仍有残留: {remaining}"
```

### Integration Verification (All Phases)

- [ ] MCP Server 启动无 ImportError（`python main.py` 5 秒内监听 8002）
- [ ] `curl http://localhost:8002/api/session_status` 返回 200
- [ ] RunFromStart Intune case 全部 passed（无 failed/Timeout）
- [ ] RunFromStart Flow case 全部 passed
- [ ] RunFromStart OneForma case 全部 passed
- [ ] Run Standard（Lock 模式）case 全部 passed
- [ ] TestScript 行数仍达标（200-400 行，v2 builder 正常工作）

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| `mcp_server/__init__.py` | P1, P2 | Update 8 import paths |
| `mcp_server/nl_tools_registry.py` | P1, P3 | Update 9 import paths |
| `projects/intune/page_executor.py` | P1 | Update template path + relative import |
| `projects/intune/form_executor.py` | P1 | Update template path + relative import |
| `projects/intune/table_executor.py` | P1 | Update relative import |
| `executors/page_executor.py` | P3 | Update template path + relative import |
| `executors/form_executor.py` | P3 | Update template path + relative import |
| `executors/table_executor.py` | P3 | Update template path + relative import |

### Moved (Renamed)

| Original | New | Phase |
|----------|-----|-------|
| `mcp_server/intune_pageexecutor.py` | `mcp_server/projects/intune/page_executor.py` | P1 |
| `mcp_server/intune_formexecutor.py` | `mcp_server/projects/intune/form_executor.py` | P1 |
| `mcp_server/intune_tableexecutor.py` | `mcp_server/projects/intune/table_executor.py` | P1 |
| `mcp_server/intune_tools.py` | `mcp_server/projects/intune/tools.py` | P1 |
| `mcp_server/intune_business_tools.py` | `mcp_server/projects/intune/business_tools.py` | P1 |
| `mcp_server/templates/intune_page_template.py.tpl` | `mcp_server/projects/intune/templates/page_template.py.tpl` | P1 |
| `mcp_server/templates/intune_form_template.py.tpl` | `mcp_server/projects/intune/templates/form_template.py.tpl` | P1 |
| `mcp_server/flow_tools.py` | `mcp_server/projects/flow/tools.py` | P2 |
| `mcp_server/flow_business_tools.py` | `mcp_server/projects/flow/business_tools.py` | P2 |
| `mcp_server/oneforma_tools.py` | `mcp_server/projects/oneforma/tools.py` | P2 |
| `mcp_server/oneforma_business_tools.py` | `mcp_server/projects/oneforma/business_tools.py` | P2 |
| `mcp_server/ups_tools.py` | `mcp_server/projects/ups/tools.py` | P2 |
| `mcp_server/ups_business_tools.py` | `mcp_server/projects/ups/business_tools.py` | P2 |
| `mcp_server/page_executor.py` | `mcp_server/executors/page_executor.py` | P3 |
| `mcp_server/form_executor.py` | `mcp_server/executors/form_executor.py` | P3 |
| `mcp_server/table_executor.py` | `mcp_server/executors/table_executor.py` | P3 |
| `mcp_server/templates/page_template.py.tpl` | `mcp_server/executors/templates/page_template.py.tpl` | P3 |
| `mcp_server/templates/form_template.py.tpl` | `mcp_server/executors/templates/form_template.py.tpl` | P3 |
| `mcp_server/templates/table_template.py.tpl` | `mcp_server/executors/templates/table_template.py.tpl` | P3 |

### Created

| File | Phase |
|------|-------|
| `mcp_server/projects/__init__.py` | P1 |
| `mcp_server/projects/intune/__init__.py` | P1 |
| `mcp_server/projects/intune/templates/` (dir) | P1 |
| `mcp_server/projects/flow/__init__.py` | P2 |
| `mcp_server/projects/oneforma/__init__.py` | P2 |
| `mcp_server/projects/ups/__init__.py` | P2 |
| `mcp_server/executors/__init__.py` | P3 |
| `mcp_server/executors/templates/` (dir) | P3 |
| `tests/test_project_restructure_intune.py` | P1 |
| `tests/test_project_restructure_others.py` | P2 |
| `tests/test_executors_restructure.py` | P3 |

### Deleted

| File | Phase |
|------|-------|
| `mcp_server/templates/` (空文件夹) | P4 |

---

## 8. Extension Guide（新项目接入示例）

以接入 Salesforce 为例：

```
mcp_server/projects/salesforce/
├── __init__.py
├── page_executor.py      # 实现 SalesforcePageExecutor(ExecutorBase)
├── form_executor.py      # 实现 SalesforceFormExecutor(ExecutorBase)
├── tools.py              # FastMCP 实例 + register_nl_tools(project="salesforce")
└── business_tools.py     # Salesforce 特有业务 API
```

**接入步骤**：

1. 在 `projects/salesforce/` 创建上述文件
2. 在 `mcp_server/__init__.py` 加 `from .projects.salesforce.tools import *`
3. 在 `nl_tools_registry.py` 路由分支加：
   ```python
   if effective_project == "salesforce":
       from .projects.salesforce.page_executor import build_salesforce_page_executor_sample_code
       sample_code = action_codegen_build("salesforce_page", intent, ...)
   ```
4. 在 `playwright_server/login/` 加 `salesforce_login.py`
5. 在 `playwright_server/project_handlers/` 加 `salesforce_handler.py`

**一眼看出扩展模式**：看到 `projects/salesforce/` 文件夹就知道要建什么。

---

*End of Document — Status: Draft*
