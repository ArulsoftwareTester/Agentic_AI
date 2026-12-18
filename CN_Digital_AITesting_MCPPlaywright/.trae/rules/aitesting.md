---
alwaysApply: false
description: 代码注释规范、审查八法、架构总览与调试 SOP（按需加载，在 review、写注释、调试或架构相关任务时使用）
---

# 一、代码注释规范

## 1.1 文件/类级注释
```csharp
/// <summary>
/// [类名] - [一句话功能描述]
///
/// 【设计目的】[解决什么问题]
/// 【业务目标】1. [目标1] 2. [目标2]
/// 【核心功能】- [功能1] - [功能2]
/// 【使用场景】- [场景1] - [场景2]
/// </summary>
```

## 1.2 接口注释
```csharp
/// <summary>
/// [接口名]
/// 【设计目的】[核心职责]
/// 【实现要求】- [要求1] - [要求2]
/// </summary>
```

## 1.3 方法/属性注释
- 公共方法：XML 文档注释（参数说明 + 返回值 + 异常）
- 公共属性：业务含义 + 取值范围 + 默认值

## 1.4 禁止事项
- 注释与代码不一致
- 无意义注释（如 `// 初始化变量`）
- 过度注释（每行都注释）
- 模糊词汇（"可能"、"大概"）

# 二、代码审查八法（review 时必须全部执行）

| # | 方法 | 核心思路 | 擅长发现 |
|---|------|---------|---------|
| 1 | 端到端场景推演 | 跟踪数据流经每个方法直到输出 | 数据丢失、调用链断裂 |
| 2 | 变量生命周期追踪 | 追踪关键变量从创建到销毁的值变化 | 语义漂移、字段混用 |
| 3 | 替换顺序验证 | 验证多种替换的顺序是否正确 | 替换顺序错误、复合变量处理不当 |
| 4 | 跨模块依赖分析 | 分析模块间数据依赖和缓存一致性 | 接口契约不一致、并发竞态 |
| 5 | 边界与异常路径 | 测试边界条件和异常路径 | 空指针、异常吞没、半成功状态 |
| 6 | 对称性验证 | Forward 后再 Reverse 是否恢复原始 | Forward/Reverse 不对称 |
| 7 | 多角色视角 | 产品/业务/架构/测试/开发 5 角度审视 | 业务逻辑错误、架构缺陷 |
| 8 | 变更影响分析 | 分析变更对现有功能的影响 | 向后兼容性破坏、遗漏更新 |

严重程度：Critical（数据损坏/崩溃）> High（功能错误）> Medium（设计缺陷）> Low（代码风格）> Info（建议）

# 三、当前架构总览（2026-08-23 更新）

## 3.1 两大层：Harness Pipeline（生成层）+ Execution Engine（执行层）

系统分为两个独立但协调的层：

| 层 | 职责 | 核心组件 | 产出 |
|----|------|---------|------|
| **Harness Pipeline** | 从源码/PRD 蒸馏测试用例 | semantic_harness/ (Python) | cases + IntentHints + selectors |
| **Execution Engine** | 在浏览器中执行测试用例 | Orchestrator/ (C#) + MCP Server (Python) | Pass/Fail + evidence |

**核心原则**：Harness 说"可执行" = Execution 真的能执行。一致性由数十个 checkpoint 保证。

## 3.2 Harness Pipeline 八阶段

```
Source Probe → Ontology → CQ Seed → Case Generator → Standardize → Validation → Precheck → Import
                                                                        ↑              ↑
                                                                  Circuit Breaker  Circuit Breaker
```

1. **Source Probe** (`_10_static_probe`, `_30_runtime_probe`): 扫描代码/DOM，提取元素和业务流
2. **Ontology** (`_05_ontology`): 推理领域模型（entities, pages, cross-object flows）
3. **CQ Seed** (`_30_probe/cq_generator`): 生成 52 个 Competency Questions（硬编码种子 + 质量门禁 R1-R5）
4. **Case Generator** (`_60_generator/case_matrix_generators`): DomainCQ + DomainN 生成 case stubs
5. **Standardize** (`_70_standardize`): 字段标准化（page_name, step_no 自增, IntentHints 格式）
6. **Validation** (`_65_dryrun`): dry-run 检查 + Circuit Breaker 高维度失败检测
7. **Precheck** (`_80_precheck`): 运行时可执行性预检（TrimSafety, B4 安全检查, 模板编译）
8. **Import** (`_90_pipeline/case_importer`): 写入 DB + IntentHints + pre_sediment

## 3.3 Execution Engine 流程

```
Dequeue → IntentDirect → Script Gen → B4 Safety → Playwright → AutoHealer → SideEffect → Report
```

- **IntentDirect**: 优先使用 Harness 生成的 IntentHint → DNA 策略链，避免 LLM 调用
- **B4 Safety**: 拦截危险脚本模式（`subprocess`, `eval(`, `exec(`, ` open(`）
- **AutoHealer**: 定位失败时自动修复 selector
- **AutoJob**: 队列调度 + 双层并发控制（2026-09 更新）：
  - Tier 1: `MaxHoldingSlots`（浏览器密集阶段：login/navigate）
  - Tier 2: `MaxConcurrentSlots`（整体 Running 上限，按项目配置于 ProjectEntity）
  - **P-Fix-LockForward 决策即占位**：run lock 在发射决策点同步获取（DirectRun 的 `TryDirectRunOrchestratorAsync` + AutoJob 调度循环），而非 `ExecuteCaseAsync` 深处；`ExecuteCaseAsync` 通过 `inputs["_runLockPreAcquired"]` 幂等接管。消灭 TOCTOU 超发（修复前 6/3，修复后实测 3/3 封顶）
  - 活性检测：per-step 心跳（LastStepTime）+ Ghost/Zombie 清理（详见前端 Documentation 页 "Per-Step Heartbeat Mechanism"）

## 3.4 Circuit Breaker — 高维度失败检测

当 ≥50% case 失败且 Top-1 错误模式占比 ≥60% 时，根因在**生成层**而非执行层。
Circuit Breaker 自动检测此模式并发出 rewind alert，避免在执行层"打转"。

集成点：Validation 阶段 + Precheck 阶段 + Import 阶段。

## 3.5 四大进化（参考 PPTX）

1. **Execution Engine** → Can Run（Playwright + MCP + AutoHealer + AutoJob）
2. **Semantic Layer** → Can Generate（Source distillation → 307 cases auto-generated）
3. **Consistency Standards** → Can Execute（6+ checkpoints aligned, failure 39% → <15%）
4. **Experience Feedback** → Can Predict（Failures → rules → 70% pre-intercepted）

## 3.6 LLM 使用点总览（CQ Pipeline + 其他）

项目所有 LLM 调用点按 category 分类如下（前端 Home Tab 4 "LLM Usage" 可视化同步）：

| Category | Context Tag | File | 用途 | 输入 → 输出 |
|----------|-------------|------|------|------------|
| Ontology Inference | `ontology_inference` | `_05_ontology/ontology_inference.py` | PRD → 领域模型推理 | PRD/user-story text → cross_object_flows + core_flows JSON |
| Static Probe | `selector_enhancement` | `_10_static_probe/llm_static_probe.py` | 源码 → 选择器增强 | Source code context + element hints → Enhanced CSS/XPath selectors |
| Business Flow Probe | `business_flow_extraction` | `_30_runtime_probe/business_flow_probe.py` | PRD/DOM → 业务流提取 | PRD text + runtime DOM snapshot → business_flows_llm.json (domains A-J) |
| CQ Generation | (upstream) | `_30_probe/cq_generator.py` | CQ 种子生成（核心无 LLM） | Hardcoded _CQ_SEED + domain/page → cq_inventory.json (52 CQs after R1-R5 gate) |
| CQ Generation | (upstream) | `_50_scenarios/cq_to_scenario_mapper.py` | CQ → 场景映射（keyword 匹配） | CQ question text → Case stubs per (CQ, scenario) pair |
| Case Generation (L3) | `l3_case_augmentation` | `_60_generator/case_generator_v2.py` | Ontology + rules → 增强测试用例 | Ontology + intent_hints + element_registry + existing cases → generated_cases_v2.json |
| Failure Analysis | `fix_suggestion` | `_70_closed_loop/fix_suggester.py` | 失败上下文 → 可执行修复建议 | Failure context + canonical files → Fix suggestion (rule / template / selector) |

**核心原则**：CQ 核心流程（seed → scenario map → case stub）是 keyword + template 驱动的，**不直接调 LLM**。LLM 只在上游（ontology、business flow）提供种子数据，以及通过下方 3 个方案（始终在规则引擎外环）增强 CQ pipeline。

## 3.7 CQ 生成 LLM 增强三方案（LLM 始终在规则引擎外环）

> **核心原则**：LLM 提供输入、审查或反馈；**规则引擎**（keyword match + templates + R1-R5 quality gates）做最终决定；LLM **绝不直接控制**生成逻辑。

实现位置：`semantic_harness/_30_probe/cq_llm_augment.py`（单元测试：`tests/semantic_harness/_30_probe/test_cq_llm_augment.py`）。

### 方案 1：Reference（生成时辅助）

| 项 | 说明 |
|----|------|
| **触发时机** | CQ seed 生成前（Stage 3 "CQ Seed" 之前） |
| **LLM 角色** | 读 PRD/user-stories，提议 CQ 候选问题，**扩展输入池** |
| **规则门禁** | R1-R5 quality gate（has verb, has noun, executable, non-duplicate, length 10-100）过滤候选 |
| **数据流** | `existing_cqs + prd_text → LLM → candidates (source="llm_reference") → R1-R5 gate → cq_inventory` |
| **函数签名** | `augment_cq_candidates_reference(existing_cqs, prd_text, llm_client=None, max_candidates=20) -> List[Dict]` |
| **不直接修改** | 返回的 candidates 必须由 caller 再过 R1-R5 门禁；LLM 不写入 cq_inventory.json |
| **降级** | `llm_client is None` 或 `not is_configured()` → 返回空列表（no-op） |

### 方案 2：Review（生成后审查）

| 项 | 说明 |
|----|------|
| **触发时机** | CQ case stubs 生成后（Stage 4 "Case Generator" 之后） |
| **LLM 角色** | 审查每个 case 的 step 序列与 CQ 问题的语义一致性 |
| **输出** | `pass / suggest_enhancement / reject` + reason，写入 `cq_review_report.json` |
| **数据流** | `cq_cases + cq_inventory → LLM (batch_size=5) → verdicts → cq_review_report.json` |
| **函数签名** | `review_cq_cases(cq_cases, cq_inventory, llm_client=None) -> Dict` |
| **不直接修改** | LLM **不修改 case**；suggestions 由规则引擎在下一轮生成时消费 |
| **降级** | LLM 未配置 → 返回 `{"total_reviewed": 0, "skipped": True}` |

### 方案 3：Feedback（执行后反馈）

| 项 | 说明 |
|----|------|
| **触发时机** | CQ cases 执行失败后（Execution Engine 产出失败结果后） |
| **LLM 角色** | 分析失败模式，建议 CQ → scenario 映射规则调整 |
| **输出** | pattern clusters + mapping adjustments，写入 `cq_feedback_report.json` |
| **数据流** | `failed_cases (limit 50) + cq_inventory → LLM → pattern_clusters + mapping_adjustments → cq_feedback_report.json` |
| **函数签名** | `analyze_cq_failures_feedback(failed_cases, cq_inventory, llm_client=None) -> Dict` |
| **不直接修改** | LLM 建议必须经人或自动验证后，才由规则引擎应用 |
| **降级** | LLM 未配置 → 返回 `{"total_failures": N, "skipped": True}` |

### 激活条件（三方案统一）

所有 LLM 增强方案默认 **OFF**，仅在以下条件同时满足时激活：

1. `AzureOpenAIClient.is_configured()` 返回 `True`（环境变量已配置）
2. Caller 显式传入 `llm_client` 或 `llm_augment=True / review=True / feedback=True`

**安全保证**：`AzureOpenAIClient` 永不抛异常 — 失败时返回空字符串（per spec §4 Principle 6）。

### 输出文件（三方案产物）

| 文件 | 写入函数 | 位置 | 消费方 |
|------|---------|------|-------|
| `cq_review_report.json` | `write_review_report(report, output_dir)` | `notes/{project}/harness/` | 规则引擎下一轮生成 |
| `cq_feedback_report.json` | `write_feedback_report(report, output_dir)` | `notes/{project}/harness/` | CQ → scenario 映射规则更新 |

# 四、调试 SOP（Harness 时代）

## 4.1 高维度判断优先 — 不要在执行层打转

当 batch run 出现大量失败时，**第一步永远是 Circuit Breaker 分析**：

```python
from semantic_harness._00_common.circuit_breaker import analyze_results
verdict = analyze_results(results, min_total=20, fail_rate_threshold=0.50, top1_share_threshold=0.60)
if verdict.triggered:
    # 根因在生成层，rewind 到 verdict.suggested_stage
    # 不要继续调试执行层！
```

## 4.2 单 Case 调试流程

1. **确认 case 在 DB 中**：`SELECT * FROM TestCaseEntity WHERE CaseId = @case_id`
2. **检查 IntentHint**：`SELECT IntentHint FROM TestCaseEntity WHERE CaseId = @case_id`
   - 如果 IntentHint 为 null → 问题在 `InferIntentHintFromAction` (C# backend)
   - 如果 IntentHint 存在 → 走 IntentDirect 路径，检查 DNA 策略
3. **检查 precheck_result**：`SELECT PrecheckResult FROM TestCaseEntity WHERE CaseId = @case_id`
   - `failed` → 问题在生成层（模板/HEADER_BASE/常量剥离）
   - `passed` → 问题在执行层（selector/timeout/业务逻辑）
4. **查看 step 脚本**：`SELECT TestStepComplete FROM TestCaseEntity WHERE CaseId = @case_id`
   - 检查是否包含 `import os`（B4 会拦截）
   - 检查是否有 `await` outside function（HEADER_BASE 编译错误）
5. **查看执行日志**：`SELECT * FROM TestCaseRunHistoryEntity WHERE CaseId = @case_id ORDER BY Id DESC`
   - `RunResult=2` (Failed) → 查看错误信息
   - `RunResult=4` (Blocked) → precheck 失败，回溯生成层

## 4.3 Batch 调试流程

1. **运行 pipeline**：`python -m semantic_harness._90_pipeline.run_pipeline --project testing_coworker`
2. **检查 pipeline report**：`notes/testing_coworker/harness/pipeline_run_report.json`
   - 查看 `funnel` 各阶段 input/output/dropped
   - 查看 `circuit_breaker` 是否 triggered
3. **导入 DB 后 batch run**：通过前端或 `CreateTestCaseRunBatch` API（与 UI 同款端点）
4. **监控执行（日志法，2026-09 起首选）**：后端日志 `YiSha.Web/YiSha.Admin.WebApi/bin/Debug/net8.0/logs/YYYY-MM-DD.log`
   - 定位批次起点：`Select-String "RunBatchGuid=<guid>"` 取行号，后续分析基于该行之后
   - 锁健康：`run lock acquired` 与 `run lock released` 计数应相等（零泄漏）
   - 并发峰值：`Active=N/<cap>` / `MemoryLock=N` 不应超过 cap（超发回归检测）
   - 成败统计：`isSuccess=True/False` 计数
   - 错误分布：`"error": "..."` 正则提取后 `Group-Object` 聚合，Top 错误即主要失败模式
5. **失败归因**：按 4.4 判定法区分 harness 漂移 vs 用例质量；失败率 >50% 且错误集中 → Circuit Breaker 触发 → 回溯生成层

## 4.4 失败归因判定法：Harness 漂移 vs 用例质量（2026-09 新增）

> 背景：batch 全失败时（如 2026-09-01 实测 0/20），盲目 re-harness 成本高且常无效。
> 核心思路：**查用例的名称与目标页面**，用"锚点批次 + 错误类型 + 跨批次一致性"三问定位根因层。

### Step 1 — 提取失败用例清单
从批次日志提取失败 runGuid/TestCaseId；用 API 批量查询用例名称（按 TestCaseIds 过滤）：

```powershell
$h = @{ Authorization = "Bearer <token>" }
$body = @{ ProjectId = "<pid>"; Page = 1; Rows = 50; TestCaseIds = @("<id1>","<id2>") } | ConvertTo-Json
Invoke-RestMethod -Uri "http://localhost:5001/TestCase/GetTestCasePageList" -Method Post -Headers $h -ContentType "application/json" -Body $body
```

### Step 2 — 按目标页面分组，找锚点
用例名称通常编码了 domain/page（如 `verify_capability_insights_*` on `/capability-insights`）。
找出**近期在同页面 100% 通过的批次**作为锚点（如 08:29 批次 8/8 通过）。

### Step 3 — 三问判定

| 问题 | 看什么 | 判定 |
|------|--------|------|
| Q1 元素找到了吗？ | 错误类型：`Text mismatch`/`Text not found`（verify 步骤）= 元素在、**期望值错** → 用例质量；`Element not found`/`Menu item not found`/`Timeout` = 元素不在 → 可能 harness | mismatch 类 → 用例质量 |
| Q2 锚点批次还通过吗？ | 同页面锚点批次近期结果：通过 → 选择器未漂移 → 用例质量；失败 → harness 漂移 → re-harness | 锚点通过 → 用例质量 |
| Q3 跨批次一致吗？ | 同 TestCaseId 在历史批次的 runGuid 结果对比：一致失败 → 存量问题（旧 prompt 生成的弱期望值用例）；新失败 → 环境回归（查重启/页面变更） | 一致失败 → 用例质量 |

辅助证据：MCP 启动日志 `FingerprintCheck` 应 5/5 MATCH；semantic snapshot 版本新鲜度。

### Step 4 — 判定 → 行动

| 判定结果 | 行动 |
|---------|------|
| 用例质量（最常见：期望值是占位文本、UI 不会显示的校验消息、元素名与页面真实 label 不符） | 用最新 01-StandardizeTestSteps prompt 对失败分组**重新标准化/重新生成用例**。**NOT re-harness** |
| Harness 漂移（锚点批次也失败、FingerprintCheck 不 MATCH、selector 大面积失效） | Re-harness：重新 probe/standardize 该页面 |
| 环境回归（跨批次由好变坏，时间点与重启/变更重合） | 检查服务重启、start_url 可达性、账号有效性 |

### 实战案例（2026-09-01，20 条全失败归因）
- 错误分布：Text mismatch ×29 + Text not found ×20（verify 步骤，元素都在）→ Q1 指向用例质量
- 锚点：同页面 08:29 批次 8/8 通过 → Q2 排除 harness 漂移
- 一致性：4 条重叠用例与 07:15 批次失败模式完全一致 → Q3 排除环境回归
- 结论：标准化 prompt 修复前生成的存量弱期望值用例 → 重新标准化，无需 re-harness

## 4.5 常见错误模式 → 根因映射

| 错误模式 | 根因层 | 修复方向 |
|---------|--------|---------|
| `TrimSafety P1: unexpected indent` | 生成层 | `base_executor.build_header_base` 常量剥离 bug |
| `B4 safety: import os` | 生成层 | `nl_tools_registry` 模板包含危险 import |
| `NameError: name 'os' is not defined` | 生成层 | 脚本使用 os 但未 import，或常量剥离过度 |
| `IntentHint is null` | 生成层 | `StepActionSemantics.InferIntentHintFromAction` 缺少模式 |
| `Text mismatch` / `Text not found`（verify 步骤） | 用例质量 | 期望值为占位文本或 UI 不存在的消息 → 重新标准化用例（见 4.4） |
| `Input not found: 'X'`（X 与页面真实 label 不符） | 用例质量 | 用例元素命名与页面实际 label 不匹配 → 重新标准化用例（见 4.4） |
| `Unsupported action for page context` | 用例质量 | 动作与页面上下文不匹配（如 verify_visible 传非元素参数）→ 重新标准化 |
| `Menu item 'X' not found` | 执行层 | selector 失效或页面结构变化（若锚点批次也失败 → harness 漂移） |
| `TimeoutError` | 执行层 | start_url 不可达或账号失效 |

## 4.6 三服务重启（2026-09 更新：实际启动命令）

代码修改后必须重启所有三个服务。停止：`Stop-Process -Id <pid> -Force`（MCP 为父子进程，需一并停止）。

| 服务 | 端口 | 启动命令 | 工作目录 |
|------|------|---------|---------|
| Backend | 5001 | `dotnet YiSha.Admin.WebApi.dll --urls http://0.0.0.0:5001` | `YiSha.Web/YiSha.Admin.WebApi/bin/Debug/net8.0/` |
| MCP Server | 8002 | `& "D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP\.venv\Scripts\python.exe" -B main.py` | `CN_Digital_AITesting_MCPPlaywrightCMP/` |
| Frontend | 5173 | `npm run dev` | `CN_Digital_AITesting_MCPPlaywrightWeb/` |

重启后验证（全部通过才算成功）：
1. 端口监听：`Get-NetTCPConnection -LocalPort 5001,8002,5173 -State Listen`
2. 后端版本：确认 dll LastWriteTime 为最新构建时间（旧进程可能仍跑旧代码）
3. MCP 健康：启动日志 `FingerprintCheck` 5/5 MATCH + helpers 加载条数
4. 登录链路：`GET/POST http://localhost:5001/User/Login?userName=admin&password=123456` 返回 token
