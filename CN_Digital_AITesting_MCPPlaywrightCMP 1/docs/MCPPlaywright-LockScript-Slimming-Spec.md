# MCPPlaywright LockScript Slimming Spec (P3.4)

> Version: 2.0 | Date: 2026-06-29 | Status: Draft (Revised — 不动 TestScript)
>
> Related: MCPPlaywright-Probe-Refactor-Spec.md (P3.4 收尾，不引入技术栈拆分)
>
> **V2.0 修订（重要）**：V1.0 曾错误提议用 ActionKey + IntentJson 替换 TestScript 字段，
> 经用户纠正后撤销 — TestScript 是 GenPhase 动态执行计划的关键产物，不可动。

---

## 0. 用户原诉求与代码事实校准

### 0.1 用户原话

> "lock 后的 testscript 不再是几千行，如同 autogen 出来的一个新 mcp tool"
> "如果所有的技术在一起岂不是还是会一整膨胀，比如 click 我记得没有特别好的简化"
> "我的要求不一定对，你要结合代码给一个最恰当的"

### 0.2 代码事实校准

| 用户印象 | 代码实际 | 文件证据 |
|---------|---------|---------|
| "lock 后几千行" | ❌ **已瘦身** — P3.2/P3.3 已落地，sample_code 从 2454 → 200-400 行 | [action_codegen.py:118-127](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/action_codegen.py#L118) 注释明确预期 |
| "click 没有好的简化" | ❌ **已简化** — `_TABLE_ACTION_CLICK` / `_FORM_ACTION_CLICK` 已拆分并 `register()` | [table_executor.py:1389](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py#L1389), [form_executor.py:2816](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py#L2816) |
| "大部分逻辑已实现" | ✅ **真** — `BaseExecutor` + `ExecutorBase` + `ActionCodegen` 三层已完成 | [base_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/base_executor.py), [template_base.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/template_base.py) |

### 0.3 真实瓶颈（用户"膨胀"直觉的根源）

| 文件 | 行数 | 真实问题 |
|------|------|---------|
| [nl_tools_registry.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py) | 3300+ | 90% 是注释代码（disabled tools，已 replaced by XxxExecutor） |
| [form_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py) | 3000+ | `_SAMPLE_CODE_TEMPLATE` 巨型字符串还在文件里（虽已拆分，但模板本体未抽出） |
| [table_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py) | 1500+ | 同上 |
| Lock 表 `TestScript` 字段 | 200-400 行 | 存的是 sample_code 文本（即使瘦身仍是文本，不是结构化 action_key） |

### 0.4 用户要求校准

| 用户要求 | 是否采纳 | 原因 |
|---------|---------|------|
| "按技术栈拆分 executor" | ❌ 不采纳 | 悖论：OneForma = Element UI 表格 + OneForma 自定义 ellipsis，同一 case 跨框架，executor 无法单一归属。详见 Probe-Refactor-Spec v3.0 §1.2 |
| "lock 脚本不要几千行" | ✅ 采纳 | P3.2/P3.3 已实现（sample_code 已从 2454 → 200-400 行） |
| "如同 autogen mini-tool" | ✅ 采纳 | 本质 = P3.3 的 context × action codegen，**TestScript 存的就是 codegen 后的结果**，不需要替换 TestScript |
| "click 没好的简化" | ⚠️ 记忆偏差 | 已简化，P3.4 只需补 page.click 的 v2 builder |
| "不动 TestScript"（用户纠正） | ✅ 强制采纳 | TestScript 是 GenPhase 动态执行计划的关键产物，存储变量替换后的执行快照，不是膨胀的存储 |

### 0.5 TestScript 角色澄清（V2.0 新增）

**TestScript 与 GenPhase_TestScript 的双字段语义**（来自 [MCPPlaywright-TemplateVariableSafety-Spec.md:264](file:///d:/EDGE/AI/codenew/MCPPlaywright-TemplateVariableSafety-Spec.md#L264)）：

| 字段 | 角色 | 内容 | 何时生成 |
|------|------|------|---------|
| `GenPhase_TestScript` | 模板（含占位符） | LLM 路由生成的定制脚本，含 `{UserVarName}` 占位符 | GenPhase 阶段 |
| `TestScript` | 执行快照（占位符已替换） | `BatchLockProcessor` 调用 `UnifiedExecutionVariableReplacer` 替换占位符后的脚本 | Lock 时 |

**为什么不能动 TestScript**：

1. **它是动态执行计划的产物** — LLM 路由针对当前 case 定制的脚本（非通用模板）
2. **它已是 codegen 后的结果** — P3.3 的 `compose_action_sample_code_v2` 输出，已是"autogen mini-tool"的产物
3. **它存储变量替换后的快照** — Lock 时已替换 `{UserVarName}`，执行时直接用，避免运行时重复替换
4. **P3.2/P3.3 已让它瘦身** — 从 4000 行降到 200-400 行（context × action 裁剪已生效）

**"autogen mini-tool" 的正确实现路径**：

```
GenPhase 阶段：
  LLM 路由 → action_codegen.build(context, intent) → 生成 sample_code
  → 存入 GenPhase_TestScript（含 {UserVarName} 占位符，200-400 行）

Lock 阶段：
  BatchLockProcessor → UnifiedExecutionVariableReplacer 替换占位符
  → 存入 TestScript（已替换的具体值，200-400 行）

RunStandard 执行：
  读取 TestScript → 直接 exec（已是定制快照，无需运行时 codegen）
```

**结论**：TestScript 已经是"autogen mini-tool 的执行快照"，不需要用 ActionKey 替换。

---

## 1. Context & Problem

### 1.1 Current State — P3.3 已落地

**架构已实现三层抽象**：

```
structured_intent_executor (统一入口, [nl_tools_registry.py:3290](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L3290))
    ↓
action_codegen.build_sample_code(context, intent, fallback)  ← P3.1 路由层
    ↓
ExecutorBase.build(action, intent)  ← P3.3 子类契约
    ↓
TableExecutor / FormExecutor  ← 已 register() 激活 v2 builder
    ↓
BaseExecutor.compose_action_sample_code_v2  ← HEADER_BASE + helpers + ACTION_BLOCK + FALLBACK
    ↓
encode_custom_code → __exec__ 模板 → 执行
```

**已拆分的 ACTION_BLOCK**：

| Executor | Actions | 文件证据 |
|----------|---------|---------|
| TableExecutor | click / fill / verify (3 个) | [table_executor.py:1389-1395](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py#L1389) |
| FormExecutor | fill / clear / select / submit / click / toggle / verify / upload / keyboard (9 个) | [form_executor.py:2804-2816](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py#L2804) |
| PageExecutor | (待补 v2 builder) | [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/page_executor.py) |
| IntuneTableExecutor | (待补 v2 builder) | [intune_tableexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_tableexecutor.py) |
| IntuneFormExecutor | (待补 v2 builder) | [intune_formexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_formexecutor.py) |

### 1.2 Why Change — 真实瓶颈

**问题 1：nl_tools_registry.py 3300+ 行，90% 是注释代码**

[line 290](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L290) `# @mcp.tool()  # disabled: replaced by FormExecutor` 起，到 [line 3281](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py#L3281) 共 17 个 disabled tool，约 2900 行注释代码。

**问题 2：executor 文件依然膨胀**

| 文件 | 总行数 | _SAMPLE_CODE_TEMPLATE 占比 | 真实逻辑占比 |
|------|--------|---------------------------|-------------|
| form_executor.py | 3012 | ~2400 行 (80%) | ~600 行 |
| table_executor.py | 1522 | ~1100 行 (72%) | ~420 行 |

模板本体是字符串常量，影响阅读和维护。

**问题 3：~~lock 表存 sample_code 文本~~（V1.0 误判，V2.0 撤销）**

~~[LockVariableReplacementService.cs:99](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs#L99) `lockEntity.TestScript = SecurityHelper.Base64Encoded(replacedScript);` — 即使 P3.3 瘦身到 200-400 行，存的仍是文本，每次变量替换都要 decode → replace → encode。~~

**V2.0 澄清**：TestScript 是动态执行计划的执行快照，存储变量替换后的脚本本身就是设计意图。
变量替换的 decode → replace → encode 开销在 Lock 阶段（一次性），不在执行阶段。
执行阶段直接读 TestScript exec，已是最高效路径。

**"autogen mini-tool" 的正确实现**：P3.3 codegen 已实现，TestScript 存的就是 codegen 后的快照。
真正缺的是 **PageExecutor + Intune 的 v2 builder 未补全** → 这 4 个 executor 仍走全量模板，TestScript 仍是几千行。
P3.4 的核心任务 = 补全 v2 builder，让所有路径都走 P3.3 裁剪。

### 1.3 Target State — P3.4 收尾（V2.0 修订）

```
nl_tools_registry.py     3300+ → ~400 行（清理注释 + 保留 structured_intent_executor）
executors/                                    ← 新文件夹（按 context 拆分）
├── table/
│   ├── table_template.py.tpl               ← _SAMPLE_CODE_TEMPLATE 抽出
│   └── table_executor.py                   ← ~400 行（仅拆分逻辑）
├── form/
│   ├── form_template.py.tpl
│   └── form_executor.py                   ← ~600 行
└── page/
    ├── page_template.py.tpl
    └── page_executor.py                    ← 补全 v2 builder（P3.4 关键）
intune_*executor.py                            ← 补全 v2 builder（P3.4 关键）

lock 表 schema（V2.0：不变）：
  GenPhase_TestScript = base64(LLM codegen 后的模板，含占位符)   ← 不动
  TestScript = base64(变量替换后的执行快照)                      ← 不动
  ↑ P3.4 补全 v2 builder 后，所有路径走 P3.3 裁剪
    → TestScript 自动从几千行降至 200-400 行（无需改 schema）
```

---

## 2. Call Site Inventory

### 2.1 Backend Consumers (C#)

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|---------------|-------------------|
| 1 | [LockVariableReplacementService.cs](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/LockVariableReplacementService.cs) | 32 | 变量替换 | **不动**（V2.0：继续替换 TestScript，这是设计意图） |
| 2 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | - | 步骤执行 | **不动**（V2.0：继续读 TestScript 执行） |
| 3 | [CliRunBLL.cs](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/BLL/CliRunBLL.cs) | - | 批量入口 | **不动** |

**V2.0 关键变更**：C# 后端零改动。TestScript 的瘦身由 MCP 端 P3.3 codegen 自动完成
（GenPhase 阶段调用 `action_codegen.build(context, intent)` 生成的就是裁剪后的脚本）。

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|-----------|--------|
| 1 | /Cli/Run | POST | TestCaseController | 触发 BatchRun |
| 2 | /Cli/Run/{id}/Status | GET | TestCaseController | 查状态 |

### 2.3 Frontend Consumers

无 — lock 表是后端存储，前端只读展示。

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | `tests/test_p3_4_action_key_roundtrip.py` | 新增 — 验证 ActionKey + IntentJson 完整链路 |
| 2 | `tests/test_nl_tools_registry_cleaned.py` | 新增 — 验证清理后无 disabled tool |
| 3 | `tests/test_executor_template_extraction.py` | 新增 — 验证 .py.tpl 抽出后行为等价 |
| 4 | 现有 `test_form_executor_p3_action_codegen.py` | 回归 |
| 5 | 现有 `test_table_executor_p3_action_codegen.py` | 回归 |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P3.4.1: 清理 nl_tools_registry.py 注释代码 (P2 Medium)

**Goal**: 删除 17 个 disabled tool 的注释代码，文件从 3300+ 行降至 ~400 行。

**Changes**:

| File | Change |
|------|--------|
| [nl_tools_registry.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py) | 删除 line 290 - 3281 的 17 个 disabled tool 注释块，保留 `structured_intent_executor` 和工具函数（encode_custom_code / _validate_generated_script / save_text_to_file / upload_file_to_server） |

**保留清单**：

| 行号 | 内容 | 保留原因 |
|------|------|---------|
| 89 | `encode_custom_code` | sample_code 处理核心 |
| 155 | `_validate_generated_script` | 脚本校验 |
| 239 | `save_text_to_file` | 工具函数 |
| 246 | `upload_file_to_server` | 工具函数 |
| 255 | `_encode_and_upload` | 工具函数 |
| 281 | `register_nl_tools` | 入口 |
| 3290 | `structured_intent_executor` | 唯一启用工具 |

**Verification**:
- [ ] `nl_tools_registry.py` 行数 ≤ 500
- [ ] `grep "@mcp.tool()" nl_tools_registry.py` 仅返回 1 行
- [ ] `grep "disabled: replaced by" nl_tools_registry.py` 返回 0
- [ ] MCP Server 启动正常
- [ ] RunFromStart Step1-Step14 全流程通过

**Rollback**: git revert 单次 commit

**RunFromStart Impact**: ✅ None（注释代码本来就不执行）

---

### Phase P3.4.2: 抽出 _SAMPLE_CODE_TEMPLATE 到 .py.tpl 文件 (P2 Medium)

**Goal**: 把 executor 文件中的巨型字符串模板抽到独立 `.py.tpl` 文件，executor 文件只保留拆分逻辑。

**Changes**:

| File | Change |
|------|--------|
| 创建 `executors/__init__.py` | 包初始化 |
| 创建 `executors/table/table_template.py.tpl` | 移入 `_SAMPLE_CODE_TEMPLATE` 内容 |
| 创建 `executors/table/table_executor.py` | 从原 `table_executor.py` 迁移拆分逻辑（约 420 行） |
| 创建 `executors/form/form_template.py.tpl` | 移入 `_SAMPLE_CODE_TEMPLATE` 内容 |
| 创建 `executors/form/form_executor.py` | 从原 `form_executor.py` 迁移拆分逻辑（约 600 行） |
| 创建 `executors/page/page_template.py.tpl` | 移入 PageExecutor 模板 |
| 创建 `executors/page/page_executor.py` | 从原 `page_executor.py` 迁移 |
| 修改原 `table_executor.py` / `form_executor.py` / `page_executor.py` | 改为 re-export shim（向后兼容） |

**模板加载机制**：

```python
# executors/table/table_executor.py
from pathlib import Path

def _load_template() -> str:
    """从 .py.tpl 文件加载 _SAMPLE_CODE_TEMPLATE"""
    tpl_path = Path(__file__).parent / "table_template.py.tpl"
    return tpl_path.read_text(encoding="utf-8")

_SAMPLE_CODE_TEMPLATE = _load_template()
```

**Verification**:
- [ ] 原 `table_executor.py` / `form_executor.py` / `page_executor.py` 保留为 shim
- [ ] `from .table_executor import TableExecutor` 仍可导入
- [ ] `TableExecutor.register()` 调用成功
- [ ] 现有 P3 测试全通过
- [ ] RunFromStart 全流程通过

**Rollback**: 恢复原 executor 文件

**RunFromStart Impact**: ✅ None（行为等价）

---

### Phase P3.4.3: 补 PageExecutor / Intune v2 builder (P1 High)

**Goal**: 补齐 PageExecutor / IntuneTableExecutor / IntuneFormExecutor / IntunePageExecutor 的 v2 builder，确保所有 context × action 走 P3.3 裁剪路径。

**为什么这是 P3.4 的核心**（V2.0 修订）：

| Executor | 当前状态 | TestScript 体积 |
|----------|---------|----------------|
| TableExecutor | ✅ 已注册 v2 builder | 200-400 行（裁剪后） |
| FormExecutor | ✅ 已注册 v2 builder | 200-400 行（裁剪后） |
| PageExecutor | ❌ 仍走全量模板 | **几千行**（未裁剪） |
| IntuneTableExecutor | ❌ 仍走全量模板 | **几千行**（未裁剪） |
| IntuneFormExecutor | ❌ 仍走全量模板 | **几千行**（未裁剪） |
| IntunePageExecutor | ❌ 仍走全量模板 | **几千行**（未裁剪） |

**关键洞察**：用户感觉"lock 脚本几千行"的真实根因 = 这 4 个 executor 仍走全量模板。
补全 v2 builder 后，所有路径走 P3.3 裁剪 → TestScript 自动瘦身到 200-400 行。
**不需要改 TestScript schema，不需要 ActionKey**。

**Changes**:

| File | Change |
|------|--------|
| [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/page_executor.py) | 按 table_executor.py 模式：拆分 _PAGE_ACTION_{CLICK,NAVIGATE,VERIFY,...} + 注册 PageExecutor 子类 |
| [intune_tableexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_tableexecutor.py) | 同上 |
| [intune_formexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_formexecutor.py) | 同上 |
| [intune_pageexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_pageexecutor.py) | 同上 |

**Verification**:
- [ ] `from .page_executor import PageExecutor` + `PageExecutor.register()` 调用成功
- [ ] 4 个 Intune executor 全部注册
- [ ] RunFromStart 全流程通过（含 Flow 项目）
- [ ] sample_code 行数统计：所有路径 ≤ 500 行
- [ ] Lock 后 TestScript 解码后行数 ≤ 500（验证瘦身生效）

**Rollback**: 恢复 fallback 到全量 builder

**RunFromStart Impact**: ⚠️ 需验证 Intune 项目（如有用例）

---

## 4. Execution Order & Dependencies

```
Phase P3.4.1 ──→ Phase P3.4.2 ──→ Phase P3.4.3
(清理注释)       (抽模板)         (补全 v2 builder)
   │                │                 │
   │                │                 │
   └────────────────┴─────────────────┘
                          │
                          ▼
              所有路径走 P3.3 裁剪 → TestScript 自动瘦身
              （无需改 schema，无需 ActionKey）
```

**依赖关系**：
- P3.4.1 独立（清理注释，无依赖）
- P3.4.2 独立（抽模板，无依赖）
- P3.4.1 + P3.4.2 可并行
- P3.4.3 依赖 P3.4.2（需要子类契约 + .py.tpl 已抽出）

**V2.0 关键变更**：
- 删除 P3.4.3 (ActionKey codegen) — 错误方案
- 删除 P3.4.5 (删除 TestScript 字段) — 不应动
- 原 P3.4.4 升级为 P3.4.3（核心任务：补全 v2 builder）
- C# 后端零改动，DB schema 零改动

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P3.4.1 | 误删启用工具 | grep `@mcp.tool()` 验证只剩 1 个 | git revert | 🟢 |
| P3.4.2 | 模板加载路径错误 | 单元测试验证 _load_template | 恢复原文件 | 🟡 |
| P3.4.3 | PageExecutor v2 builder 等价性偏差 | 单元测试对比裁剪前后行为 | 恢复 fallback | 🟡 |
| P3.4.3 | Intune 项目无测试用例 | 仅补 builder，不强制验证 | 恢复 fallback | 🟢 |

**V2.0 风险降低**：
- 删除 DB 迁移风险（P3.4.3 旧版）
- 删除 C# ActionKey 路由风险
- 删除数据不可逆风险（P3.4.5 旧版）

---

## 6. Verification Checklist

### Phase P3.4.1 Verification
- [ ] `wc -l nl_tools_registry.py` ≤ 500
- [ ] `grep -c "@mcp.tool()" nl_tools_registry.py` == 1
- [ ] `grep -c "disabled: replaced by" nl_tools_registry.py` == 0
- [ ] MCP Server 启动正常
- [ ] RunFromStart 全流程通过

### Phase P3.4.2 Verification
- [ ] `executors/{table,form,page}/` 文件夹创建
- [ ] `.py.tpl` 文件存在且内容完整
- [ ] 原 executor 文件保留为 shim
- [ ] `TableExecutor.register()` 调用成功
- [ ] 现有 P3 测试全通过

### Phase P3.4.3 Verification（V2.0 修订）
- [ ] PageExecutor + 3 个 Intune executor 全部 register()
- [ ] 所有 context × action 走 P3.3 裁剪
- [ ] RunFromStart 全流程通过（含 Flow 项目）
- [ ] sample_code 行数 ≤ 500（所有路径）
- [ ] **Lock 后 TestScript 解码行数 ≤ 500**（核心验证 — 瘦身生效）
- [ ] **DB schema 零变更**（TestScript 字段不动）
- [ ] **C# 后端零改动**（LockVariableReplacementService 不动）

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| [nl_tools_registry.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/nl_tools_registry.py) | P3.4.1 | 删除注释代码 |
| [table_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/table_executor.py) | P3.4.2 | 改为 shim |
| [form_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/form_executor.py) | P3.4.2 | 改为 shim |
| [page_executor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/page_executor.py) | P3.4.2 + P3.4.3 | 改为 shim + 补 v2 builder |
| [intune_tableexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_tableexecutor.py) | P3.4.3 | 补 v2 builder |
| [intune_formexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_formexecutor.py) | P3.4.3 | 补 v2 builder |
| [intune_pageexecutor.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/intune_pageexecutor.py) | P3.4.3 | 补 v2 builder |

**V2.0 关键变更**：
- 删除 `action_codegen.py` 修改（不需要 build_by_action_key）
- 删除 `playwright_tools.py` 修改（不需要接收 action_key）
- 删除 `LockVariableReplacementService.cs` 修改（C# 后端零改动）
- 删除 `OrchestratorStepExecutor.cs` 修改（C# 后端零改动）

### Created

| File | Phase |
|------|-------|
| `executors/__init__.py` | P3.4.2 |
| `executors/table/table_template.py.tpl` | P3.4.2 |
| `executors/table/table_executor.py` | P3.4.2 |
| `executors/form/form_template.py.tpl` | P3.4.2 |
| `executors/form/form_executor.py` | P3.4.2 |
| `executors/page/page_template.py.tpl` | P3.4.2 |
| `executors/page/page_executor.py` | P3.4.2 |
| `tests/test_nl_tools_registry_cleaned.py` | P3.4.1 |
| `tests/test_executor_template_extraction.py` | P3.4.2 |
| `tests/test_page_intune_v2_builder_equivalence.py` | P3.4.3 |

**V2.0 关键变更**：删除 `tests/test_p3_4_action_key_roundtrip.py`（不需要 ActionKey 测试）

### Deleted

无文件删除（V2.0：不动 TestScript 字段，不删任何代码）。

---

## 8. 15-Expert Review Panel

| # | 专家角色 | 关注点 | 预期反馈 |
|---|---------|--------|---------|
| 1 | 架构师 | v2 builder 等价性、.py.tpl 抽出 | 裁剪后行为是否完全等价？ |
| 2 | C# 后端专家 | ~~DB Schema 迁移~~ 零改动验证 | C# 端是否真的无需改动？ |
| 3 | DBA | ~~字段类型~~ 不动 TestScript | TestScript 体积下降是否影响索引？ |
| 4 | Python 性能专家 | .py.tpl 加载、v2 builder 开销 | 模板缓存策略？ |
| 5 | Playwright 专家 | sample_code 等价性 | 拆分后行为是否完全一致？ |
| 6 | LLM 路由专家 | ~~ActionKey~~ intent 路由不变 | LLM 路由是否受影响？ |
| 7 | 测试专家 | P3.4 回归测试覆盖 | 边界场景是否覆盖？ |
| 8 | DevOps 专家 | ~~DB 迁移~~ 部署简化 | 零 DB 改动是否降低部署风险？ |
| 9 | 安全专家 | ~~IntentJson 注入~~ TestScript 不动 | 是否有新的注入风险？ |
| 10 | 表格业务专家 | table:click / table:fill 等价性 | Step7-Step8 是否仍通过？ |
| 11 | 表单业务专家 | form:fill / form:select 等价性 | Step11 是否仍通过？ |
| 12 | 页面业务专家 | page:navigate / page:click 等价性 | Step1-Step2 是否仍通过？ |
| 13 | Intune 业务专家 | Intune v2 builder 必要性 | Intune 项目是否在用？ |
| 14 | 代码审查专家 | .py.tpl 命名规范 | 是否用 .py.tpl 还是 .py.tpl.txt？ |
| 15 | 文档专家 | Spec 完整性 | 是否需要补充 ADR？ |

### 8.1 关键争议点

1. **PageExecutor v2 builder 等价性**：裁剪后行为是否与全量模板完全一致？（架构师 + Playwright）
2. **.py.tpl 加载方式**：启动时加载 vs 首次调用加载？（Python 性能）
3. **Intune v2 builder 必要性**：Intune 项目是否在用？无用例是否要做？（Intune 业务）
4. **注释代码删除时机**：是否需要保留作为 reference？（代码审查 + DevOps）
5. **TestScript 体积下降是否影响现有索引**：DBA 评估（DBA）

**V2.0 删除的争议点**：
- ~~ActionKey codegen vs 全量~~ — 方案已撤销
- ~~DB 字段保留期~~ — 不动 schema
- ~~IntentJson 注入风险~~ — 不引入 IntentJson

### 8.2 Review 议程

| 时段 | 议题 | 主导专家 |
|------|------|---------|
| 19:00-19:15 | P3.4.1 清理注释代码评审 | 代码审查 + 测试 |
| 19:15-19:35 | P3.4.2 .py.tpl 抽出方案 | Python 性能 + Playwright |
| 19:35-20:00 | P3.4.3 v2 builder 补全（核心） | 架构师 + 3 个业务专家 |
| 20:00-20:15 | 等价性验证策略 | 测试 + Playwright |
| 20:15-20:30 | 争议点决议 + 行动项 | 架构师 |

---

## 9. 核心目标达成标准

### 9.1 "lock 脚本不再是几千行"彻底解决（V2.0 修订）

| 标准 | 验证方法 | 当前状态 |
|------|---------|---------|
| Table/Form sample_code ≤ 500 行 | `wc -l` | ✅ 已完成（P3.2/P3.3） |
| Page/Intune sample_code ≤ 500 行 | `wc -l` | ❌ 待 P3.4.3（当前几千行） |
| nl_tools_registry.py ≤ 500 行 | `wc -l` | ❌ 待 P3.4.1（当前 3300+） |
| executor 文件 ≤ 800 行 | `wc -l` | ❌ 待 P3.4.2（当前 1500-3000） |
| 所有 context × action 走 v2 builder | `grep register()` | ❌ 待 P3.4.3（Page + Intune 缺失） |
| **TestScript 解码后 ≤ 500 行** | **Lock 后解码验证** | ❌ 待 P3.4.3（核心验证） |
| ~~lock 表存 ActionKey + IntentJson~~ | ~~DB 字段存在~~ | ❌ **V2.0 撤销**（不动 TestScript） |

### 9.2 "如同 autogen mini-tool" 实现（V2.0 修订）

**本质**：P3.3 codegen 已实现"autogen mini-tool"的语义 — `action_codegen.build(context, intent)` 按 action 动态生成 sample_code，**TestScript 存的就是 codegen 后的结果**。

| 阶段 | 操作 | 输出 |
|------|------|------|
| GenPhase | LLM 路由 → `action_codegen.build(context, intent)` | 200-400 行 sample_code（含占位符）→ 存入 GenPhase_TestScript |
| Lock | `UnifiedExecutionVariableReplacer` 替换占位符 | 200-400 行快照 → 存入 TestScript |
| RunStandard | 读 TestScript → exec | 直接执行定制快照 |

**与 V1.0 错误方案的对比**：

| V1.0 错误方案（已撤销） | V2.0 正确方案 |
|----------------------|--------------|
| 用 ActionKey + IntentJson 替换 TestScript | 保持 TestScript 不动 |
| 运行时 codegen（增加开销） | GenPhase 阶段 codegen（一次性） |
| C# 后端 + DB schema 大改 | C# 后端零改动，DB schema 零改动 |
| 破坏动态执行计划语义 | 保留动态执行计划语义 |

### 9.3 RunFromStart 不失败保证

- P3.4.1: 注释代码本来就不执行，删除零风险
- P3.4.2: .py.tpl 抽出后行为等价（单元测试验证）
- P3.4.3: 补 v2 builder 不删 fallback，零风险（失败时回退全量模板）

### 9.4 不引入技术栈拆分（重要约束）

本 spec **不**按技术栈拆分 executor，原因：
1. 已论证框架拆分是悖论（详见 Probe-Refactor-Spec v3.0 §1.2）
2. P3.2/P3.3 的 context × action 二维拆分已解决膨胀
3. 技术栈差异由 SelectorProvider 链处理（详见 Probe-Refactor-Spec v3.0）

### 9.5 不动 TestScript（V2.0 强制约束）

**TestScript 是 GenPhase 动态执行计划的关键产物**：
- GenPhase_TestScript = LLM 路由生成的定制脚本（含占位符）
- TestScript = 变量替换后的执行快照（已替换占位符）

**P3.4 的瘦身路径**：通过补全 v2 builder，让 GenPhase 阶段生成的 sample_code 自动裁剪到 200-400 行，
TestScript 自然继承瘦身结果。**不需要改 schema，不需要 ActionKey**。

---

*End of Document — Status: Draft V2.0 (Pending 15-Expert Review)*
