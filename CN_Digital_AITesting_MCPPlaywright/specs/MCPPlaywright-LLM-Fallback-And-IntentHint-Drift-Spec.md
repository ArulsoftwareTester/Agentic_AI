# MCPPlaywright LLM Fallback 与 IntentHint 漂移诊断 Spec

> 版本: 1.1 | 日期: 2026-08-12 | 状态: 草案（仅分析 — 未实施任何修复）

---

## 1. 上下文与问题

### 1.1 当前状态

2026-08-12 12:46:18 提交 100 个 case 的 BatchRun，触发了反复出现的级联失败模式（用户原话"8000 遍了还没修好"）。用户识别出两个独立问题：

1. **"Select 'Testing Coworker' in project navigator" 步骤在 13 个 case 中产生 4 种不同的 IntentHint 形态**（select dropdown / select menu_item / navigate menu_item / context=page vs menu）
2. **每个步骤执行时都 fallback 到 LLM**，即使 harness 已经有 semantic_snapshot + script builder 可用，导致 LLM 429 限流雪崩和步骤超时

### 1.2 为什么需要改（量化影响）

**2026-08-12 12:46:18-12:49:30 batch run 的证据：**

| 时间 | 事件 | 影响 |
|------|------|------|
| 12:46:18 | BatchRun 提交 100 个 case | — |
| 12:46:22.504 | DirectRun 启动 Case 1 (09aaa845) Active=0→1 | — |
| 12:46:22.795 | DirectRun 启动 Case 2 (d5ffcf1d) Active=1→2 | — |
| 12:46:46 | Step1 FastPath SKIP (template_hash mismatch 'e8bd3660...') | 缓存全部失效 |
| 12:46:51-12:47:33 | 60 秒窗口内累积 10 次 LLM 调用 | Quota 10/10 占满 |
| 12:47:36 | **第一次 429** — `Quota exhausted for deployment 'gpt-5.2': 10/10 calls in last 60s` | 步骤开始等待 |
| 12:47:36-12:47:48 | 12 秒轮询等待 slot | 步骤超时窗口被消耗 |
| 12:49:23 | Case 09aaa845 Step5 失败（60s 超时） | Case 终止 |

**两个独立的根因（都必须解决）：**

1. **IntentHint 漂移**：P-DefSed 机制在每次步骤成功后用 LLM 路由生成的 hintJson 覆盖原 IntentHint，导致同一个步骤文本在不同 case/运行中产生不同 IntentHint
2. **FastPath 在 template_hash mismatch 时全部失效**：模板代码变更后（P-Fix 系列 / v8 共享模板重构），所有 FastPath 缓存条目被过滤掉 → 每个步骤都 fallback 到 LLM → LLM 调用密度爆炸 → 429 雪崩 → 步骤超时

### 1.3 目标状态

- 同一个步骤文本在所有 case 中产生**稳定的 IntentHint**（由 Standardize 阶段决定，不被 P-DefSed 覆盖）
- FastPath 缓存命中率在模板变更后首次运行后恢复到 **>80%**
- 2 case 并行执行时 LLM 调用密度 **< 5 次/60s**（远低于 10/60s 配额）
- 因等待 LLM slot 导致的步骤超时失败**被消除**

---

## 2. 当前执行流程分析

### 2.1 Case 执行优先级链路

每步脚本生成优先级（来自 [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs)）：

```
Step N 执行开始
    │
    ├─ 1. LockedStepScript（如果存在且 runMode != "start"）
    │     └─ [L3617-L3641] RunFromStart 模式忽略锁定脚本（防御性）
    │
    ├─ 2. FastPath 缓存查找
    │     ├─ HIT + hash 匹配 + label 匹配 → 使用缓存的 MCP 工具
    │     ├─ HIT + template_hash mismatch → SKIP，fallback
    │     │     └─ [L3589-L3605] "template_hash mismatch: cached records were filtered"
    │     └─ MISS → fallback
    │
    ├─ 3. PrefetchLayer1（2s 超时）
    │     ├─ [L1842] "layer1 wait timeout (2s), proceeding with normal generation"
    │     └─ 并行预运行 LLM 路由
    │
    ├─ 4. PrefetchLayer2（5s 超时）
    │     ├─ [L1944] "layer2 wait timeout (5s), proceeding with normal generation"
    │     └─ 并行预运行 MCP 工具执行
    │
    ├─ 5. LLM Agent 路由（OpenAI Function Calling）
    │     ├─ [L3653] 调用 OrchestratorToolRouter（带 CouldMatchTool 过滤）
    │     ├─ [LlmRateLimitCoordinator.cs#L29-L32] RPM 配额 = 10/60s（默认）
    │     ├─ [OrchestratorOpenAiService.cs#L327-L341] TryAcquireWithWaitAsync（最多 30s）
    │     └─ 429 时：抛 InvalidOperationException → 步骤失败
    │
    └─ 6. DNA 策略（最终 fallback）
          ├─ [L449-L510] DnaId/DnaSuggestedId 来自 IntentHint
          └─ [L1172-L1173] 只有 hint.DnaId 非空时才触发
```

### 2.2 为什么要 fallback 到 LLM？（用户的核心问题）

**用户原话**："Case 开始时标准化已经调过一次 LLM 了，每个步骤执行时我们有'足够的资本'——语义层 + script builder——为什么还要 fallback 到 LLM？"

**回答**：当前设计存在关键缺口：

1. **semantic_snapshot 只在 MCP 端脚本生成时被消费** — 通过 `__SEMANTIC_SNAPSHOT_JSON__` 占位符注入到模板渲染的脚本中（在 LLM 路由选择工具之后）

2. **script builder（FastPath 缓存）只在第 2 步被查询** — FastPath miss 时，C# 端不会尝试从 semantic_snapshot + intent_hint 直接生成脚本，而是 fallback 到 LLM 路由

3. **DNA 策略存在但不是 LLM 之前的 fallback** — DNA 只作为参数注入到 LLM 路由调用中（`dna_id` 参数），不作为独立脚本生成器。FastPath miss 且 DNA 可用时，仍然先调 LLM

**这是架构缺口**：我们有 semantic_snapshot + DNA + intent_hint（即用户说的"足够的资本"），但没有用它们直接生成脚本。每次都先付 LLM 税。

### 2.3 IntentHint 漂移根因

**P-DefSed（延迟沉淀）机制** 位于 [OrchestratorStepExecutor.cs#L2134-L2175](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs#L2134-L2175)：

```csharp
// P-DefSed (P-Fix-DeferredSediment): defer sedimentation to case completion.
// ...
// 步骤成功时，把 LLM 路由生成的 hintJson 作为新的 IntentHint 记录到 DB，
// 覆盖 Standardize 阶段生成的原始 IntentHint
```

**漂移机制**：
1. Standardize 阶段写入 IntentHint A（如 `select dropdown context=menu`）
2. Step N 执行 → FastPath miss → LLM 路由
3. LLM 生成 hintJson B（如 `select menu_item context=menu`）— LLM 输出非确定性，不同运行产生不同 B
4. Step N 通过 → P-DefSed 把 hintJson B 写回 DB，覆盖 A
5. 下次运行，IntentHint 变成了 B（或其他变体 C）

**这解释了观察到的 4 种 IntentHint 形态**：
- 3 个 case：首次运行的 LLM 输出恰好是 `select dropdown context=menu`
- 8 个 case：LLM 输出是 `select menu_item context=menu`（最常见）
- 1 个 case：LLM 输出是 `navigate menu_item context=menu`（LLM 幻觉）
- 1 个 case：LLM 输出是 `select dropdown context=page`（LLM 幻觉）

**关键洞察**：IntentHint 漂移是**症状**，不是根因。根因是 P-DefSed 盲目信任 LLM 输出作为新的真相来源，加上 FastPath 全部失效迫使每个步骤都走 LLM（在 LLM 中生成非确定性输出）。

### 2.4 LLM Fallback 成功率真相（用户判断的修正）

**用户判断**："LLM fallback 基本没成功过"

**证据修正**：

| 指标 | 日志数据 | 说明 |
|------|---------|------|
| "LLM Agent 路由成功" | 80+ 次 | 路由调用本身几乎 100% 成功 |
| "LLM Agent 路由失败" | 0 次 | 路由本身从不失败 |
| LLM 路由输出 | hintJson={action,target_type,context,label,value} | **与 IntentHint 字段完全相同** |
| LLM 真正的失败模式 | 429 → 等待 slot → step timeout | 不是路由失败，是 rate limit 失败 |

**核心结论**（用户判断对的部分）：
- LLM 路由"成功"是指"调用成功了"，但**它做的事完全是重复劳动**
- LLM 路由的输出 hintJson 跟 Standardize 阶段的 IntentHint 字段**完全相同**（都是 action/target_type/context/label/value）
- LLM 路由相当于"把已经知道答案的问题再问一遍 LLM"，得到基本相同（但有时不同 → 漂移）的答案
- 然后用 P-DefSed 把这个"重复劳动的结果"覆盖原 IntentHint，引入非确定性

**所以"限制 LLM fallback"是正确方向**：有了正确的 IntentHint，完全不需要 LLM 路由重新生成 hintJson。

---

## 3. 调用点清单

### 3.1 后端消费者

| # | 文件 | 行 | 用途类别 | 问题 |
|---|------|-----|---------|------|
| 1 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | L3589-L3605 | FastPath 缓存过滤 | template_hash mismatch → 全部失效 |
| 2 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | L1842 | PrefetchLayer1 超时 | 2s 对 LLM 路由太短 |
| 3 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | L1944 | PrefetchLayer2 超时 | 5s，依赖 LLM 路由 |
| 4 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | L2134-L2175 | P-DefSed 沉淀 | 用 LLM 输出覆盖 IntentHint |
| 5 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | L449-L510 | DNA 注入 | 只注入到 LLM 调用，不独立使用 |
| 6 | [OrchestratorStepExecutor.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs) | L1172-L1173 | DNA fallback 门控 | 只有 DnaId 非空才触发 |
| 7 | [LlmRateLimitCoordinator.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/LlmRateLimitCoordinator.cs) | L29-L32 | RPM 配额 | 默认 10/60s |
| 8 | [OrchestratorOpenAiService.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorOpenAiService.cs) | L327-L341 | LLM 调用门控 | TryAcquireWithWaitAsync 最多 30s |
| 9 | [PrefetchLayer1Router.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/PrefetchLayer1Router.cs) | L33 | Layer1 路由器 | 并行预运行 LLM 路由 |

### 3.2 测试文件

| # | 文件 | 动作 |
|---|------|------|
| 1 | [LlmRateLimitCoordinatorWaitTests.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Test/YiSha.BusinessTest/AIMCPPlaywright/Orchestrator/LlmRateLimitCoordinatorWaitTests.cs) | 已有 — 验证 rate limit 等待行为 |
| 2 | [test_llm_rate_limit_coordinator.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Test/YiSha.BusinessTest/AIMCPPlaywright/Orchestrator/test_llm_rate_limit_coordinator.cs) | 已有 — 验证 rate limit 核心 |
| 3 | [PrefetchLayer1RouterTests.cs](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Test/YiSha.BusinessTest/AIMCPPlaywright/Orchestrator/PrefetchLayer1RouterTests.cs) | 已有 — 验证 Layer1 路由器 |
| 4 | [test_p_nav_selector_intent_hint.py](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/tests/test_p_nav_selector_intent_hint.py) | 今日创建 — P-NavSelector prompt 规则（需要重新评估：不是正确的修复） |

---

## 4. 根因结论（未实施任何修复）

### 结论 1：IntentHint 漂移 — P-DefSed 盲目覆盖

**根因**：P-DefSed 在 L2134-L2175 每次步骤成功时盲目把 LLM 路由生成的 hintJson 记录为新 IntentHint。由于 LLM 输出非确定性，同一步骤文本在不同运行中产生不同 IntentHint，P-DefSed 把这种非确定性持久化到 DB。

**为什么出现 4 种 IntentHint 形态**：
- 13 个 case × ~3 次运行 = ~39 次 Step1 的 LLM 路由调用
- LLM 非确定性产生 4 种不同的 hintJson 输出
- P-DefSed 把每个变体都持久化，碎片化缓存

**修复方向（未实施）**：
- P-DefSed 不应该覆盖 Standardize 阶段来的 IntentHint 字段（action, target_type, context, label, value）
- P-DefSed 应该只记录执行相关字段（dna_id, dna_suggested_id）
- 或者：P-DefSed 在记录前先验证 LLM 输出是否符合 Standardize IntentHint schema（拒绝 action/target_type/context 变化）

### 结论 2：FastPath 全部失效 — template_hash mismatch

**根因**：FastPath 在 L3589-L3605 当当前 template_hash 不匹配存储的 hash 时，过滤掉所有缓存记录。这是严格的缓存失效策略：任何模板编辑 → 所有缓存条目被过滤 → 每个步骤 fallback 到 LLM。

**为什么导致 429 雪崩**：
- 2 个 case × ~5 步 × 每步 1 次 LLM 调用 = 60s 内 10 次调用
- LLM_RPM_QUOTA = 10/60s → 配额占满 → 429
- RateLimiter 等待 slot → 步骤超时窗口被消耗 → 步骤失败

**修复方向（未实施）**：
- 选项 A：template_hash mismatch 后，**立即重新沉淀**第一个 case 的结果，让后续 case 受益于新缓存（当前是 per-case 沉淀，太慢）
- 选项 B：template_hash mismatch 且 DNA 可用时，**直接用 DNA 策略**，不 fallback 到 LLM（DNA 不需要 LLM，是基于模板的脚本生成器）
- 选项 C：**不按 template_hash 过滤缓存记录** — 改为尝试执行缓存脚本，只在实际执行失败时失效（懒失效 vs 主动失效）

### 结论 3：LLM Fallback 缺口 — semantic_snapshot + DNA 未被直接使用

**根因**：当前优先级链路在 FastPath miss 时总是 fallback 到 LLM 路由。semantic_snapshot + DNA + intent_hint 可用但未被直接用于生成脚本：
- semantic_snapshot 只在 LLM 路由后的 MCP 调用中被注入
- DNA 只作为参数注入到 LLM 路由调用中
- 两者都不作为 LLM 之前的独立脚本生成器

**用户的关键洞察**："我们有足够的资本（semantic_snapshot + script builder），为什么 fallback 到 LLM？"

**证据支持用户判断**：
- 日志显示 LLM 路由输出 `hintJson={action,target_type,context,label,value}` 与 IntentHint 字段完全相同
- LLM 路由做的事是"重新解析 step.Action 文本为 IntentHint 字段"——但 Standardize 阶段**已经做过了**
- 这是"重复劳动"：把已经知道答案的问题再问一遍 LLM，得到基本相同（但有时不同 → 漂移）的答案

**修复方向（未实施）**：
- 在 FastPath 和 LLM 路由之间插入新优先级层：**"DNA + semantic_snapshot 直接脚本生成"**
- 如果 intent_hint 有 dna_id 且项目有 semantic_snapshot，直接从 DNA 模板 + semantic_snapshot 生成脚本（不需要 LLM 调用）
- 只在 DNA + semantic_snapshot 生成失败时才 fallback 到 LLM

### 结论 4：PrefetchLayer1/Layer2 无效

**根因**：PrefetchLayer1（2s 超时）和 PrefetchLayer2（5s 超时）设计为并行预运行 LLM 路由。但是：
- LLM 路由本身耗时 2-6 秒（超过 2s 超时）
- LLM 配额耗尽时，PrefetchLayer1 也必须等待 → 超时
- 预取结果很少在步骤需要时准备好

**修复方向（未实施）**：
- 提高 PrefetchLayer1 超时到 10s（覆盖大多数 LLM 路由延迟）
- 或：让 PrefetchLayer1 使用 DNA 策略（不需要 LLM 调用，即时）
- 或：LLM 配额低时禁用 PrefetchLayer（避免在可能用不上的预取上浪费配额）

### 结论 5：P-NavSelector Prompt 规则（今日创建）— 错误的修复

**今日做了什么**：在 [01-StandardizeTestSteps-System.txt](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/Prompts/01-StandardizeTestSteps-System.txt) 添加 P-NavSelector 规则，固化 "Select X in Y navigator" 步骤为单一 IntentHint 形态。

**为什么这是错误的修复**：
- Standardize 阶段已经产生稳定的 IntentHint（规则对 Standardize 是冗余的）
- 漂移发生在 P-DefSed（结论 1），不在 Standardize
- P-NavSelector 不解决 FastPath 失效（结论 2）或 LLM fallback 缺口（结论 3）
- 添加的 10 个 unit test 作为 prompt 契约测试有价值，但 prompt 规则本身在修复 P-DefSed 后应重新评估

**动作**：保留 unit test（它们文档化了预期 IntentHint 形态），但 P-DefSed 修复实施后重新评估 prompt 规则是否需要保留。

---

## 5. 分阶段修复计划（仅方向 — 未实施）

> 按用户指示："先要结论 不忙 解决"（结论优先，不急于修复）。
> 以下阶段仅是方向。每个阶段实施前需要用户批准。

### Phase P1：修复 P-DefSed IntentHint 覆盖（优先级：高）

**目标**：阻止 P-DefSed 用非确定性 LLM 输出覆盖 Standardize 阶段的 IntentHint 字段。

**变更**：
| 文件 | 变更 |
|------|------|
| OrchestratorStepExecutor.cs L2134-L2175 | P-DefSed 只记录 dna_id, dna_suggested_id，不记录 action/target_type/context/label/value |

**验证**：
- [ ] 同一步骤文本在 10 次 case 运行中产生相同 IntentHint
- [ ] P-DefSed 仍然记录执行相关字段（dna_id 等）
- [ ] FastPath 缓存命中率提升（稳定 IntentHint → 稳定缓存键）

**回滚**：把 L2134-L2175 恢复到原始行为

**RunFromStart 影响**：⚠️ 可能影响依赖 P-DefSed 纠正错误 Standardize IntentHint 的 case（需要先验证 Standardize 可靠性）

### Phase P2：DNA 直接脚本生成（优先级：高）

**目标**：FastPath miss 且 DNA 可用时，直接从 DNA + semantic_snapshot 生成脚本，不调用 LLM。

**变更**：
| 文件 | 变更 |
|------|------|
| OrchestratorStepExecutor.cs L3589-L3605 | template_hash mismatch 后，检查 DNA 是否可用；可用则直接用 DNA 策略 |
| OrchestratorStepExecutor.cs L3653 | LLM 路由只在 DNA 策略失败或不可用时触发 |

**验证**：
- [ ] 有 dna_id 的步骤 LLM 调用数下降 >50%
- [ ] 步骤执行时间下降（无 LLM 路由延迟）
- [ ] 2 case 并行执行时无 429 错误

**回滚**：恢复 DNA 直接生成为 fallback 到 LLM

**RunFromStart 影响**：✅ 无（DNA 策略已经可用，只是没作为 LLM 前的 fallback 使用）

### Phase P3：FastPath 懒失效（优先级：中）

**目标**：不主动按 template_hash 过滤缓存记录。改为尝试执行缓存脚本，只在实际执行失败时失效。

**变更**：
| 文件 | 变更 |
|------|------|
| OrchestratorStepExecutor.cs L3589-L3605 | 移除 template_hash 过滤；添加 try-catch 包裹缓存脚本执行 |

**验证**：
- [ ] 模板变更后首次运行后 FastPath 命中率 >80%
- [ ] 失败的缓存脚本被正确失效并重新沉淀

**回滚**：恢复 template_hash 过滤

**RunFromStart 影响**：⚠️ 可能执行过时脚本（如果模板变更引入破坏性变更）— 需要验证回滚安全性

### Phase P4：PrefetchLayer1 基于 DNA（优先级：低）

**目标**：PrefetchLayer1 应使用 DNA 策略（即时）而不是 LLM 路由（2-6s）进行预取。

**变更**：
| 文件 | 变更 |
|------|------|
| PrefetchLayer1Router.cs | 添加基于 DNA 的预取路径（无 LLM 调用） |

**验证**：
- [ ] PrefetchLayer1 超时率下降到 <10%
- [ ] 步骤延迟因预取结果就绪而降低

**回滚**：恢复基于 LLM 的预取

**RunFromStart 影响**：✅ 无（附加优化）

---

## 6. 风险矩阵

| 阶段 | 风险 | 缓解 | 回滚 | 复杂度 |
|------|------|------|------|--------|
| P1 | Standardize IntentHint 可能错误 | 先验证 Standardize 可靠性 | 恢复 L2134-L2175 | 🟡 |
| P2 | DNA 策略可能不覆盖所有步骤类型 | DNA 失败时保留 LLM fallback | 恢复 DNA 直接生成 | 🟡 |
| P3 | 过时脚本可能执行 | 添加执行失败 → 失效 + 重新沉淀 | 恢复 hash 过滤 | 🔴 |
| P4 | 预取可能浪费资源 | 只在 DNA 可用时预取 | 恢复 LLM 预取 | 🟢 |

---

## 7. 验证清单（汇总）

### Phase P1 验证
- [ ] 10 次 case 运行 "Select 'Testing Coworker' in project navigator" 产生相同 IntentHint（无漂移）
- [ ] P-DefSed 仍然记录 dna_id / dna_suggested_id
- [ ] FastPath 缓存键稳定性提升

### Phase P2 验证
- [ ] 2 case 并行执行时 LLM 调用数 < 5/60s
- [ ] 10 个 case 的 batch run 无 429 错误
- [ ] DNA 可用步骤的执行时间降低

### Phase P3 验证
- [ ] 模板变更后首次运行后 FastPath 命中率 >80%
- [ ] 过时脚本执行失败触发正确失效

### Phase P4 验证
- [ ] PrefetchLayer1 超时率 <10%
- [ ] 步骤延迟改善可测量

---

## 8. 待决问题（需要用户决策）

1. **P-DefSed 范围**：P-DefSed 应该什么都不记录（纯延迟沉淀），还是只记录执行相关字段（dna_id 等）？
   - 选项 A：什么都不记录 → 只依赖 Standardize + DNA
   - 选项 B：只记录 dna_id / dna_suggested_id（推荐）

2. **DNA 覆盖率**：当前有多少百分比的步骤 IntentHint 中有 dna_id？如果 <50%，Phase P2 帮不到大多数步骤。
   - 需要查询 DB：`SELECT COUNT(*) FROM TestCaseStepIntentHint WHERE DnaId IS NOT NULL`

3. **Standardize 可靠性**：Standardize 阶段的 IntentHint 是否可靠到可以信任而不需要 P-DefSed 纠正？
   - 如果是 → P1 安全
   - 如果否 → 需要先修复 Standardize（P-NavSelector 规则可能仍需要，但作为 Standardize 改进，不是 P-DefSed 修复）

4. **LLM_RPM_QUOTA**：10/60s 是 Azure 实际配额还是可以提升？
   - 如果提升到 30/60s → 2 case 并行执行不会触发 429
   - 但不解决根因（FastPath 失效）

5. **并发限制**：AutoJob 并发应该保持 2/2 还是降到 1/1？
   - 1/1 消除并行 LLM 争用，但吞吐量减半
   - 更好的做法是修复根因（FastPath 失效）并保持 2/2

---

## 9. 文件变更汇总

### 修改（仅方向 — 未实施）

| 文件 | 阶段 | 变更类型 |
|------|------|---------|
| OrchestratorStepExecutor.cs L2134-L2175 | P1 | P-DefSed 范围缩减 |
| OrchestratorStepExecutor.cs L3589-L3605 | P2, P3 | DNA 直接生成 + 懒失效 |
| OrchestratorStepExecutor.cs L3653 | P2 | 只在 DNA 失败时 LLM 路由 |
| PrefetchLayer1Router.cs | P4 | 基于 DNA 的预取路径 |
| 01-StandardizeTestSteps-System.txt | 重新评估 | P1 实施后 P-NavSelector 规则可能移除 |

### 创建（今日 — 需要修订）

| 文件 | 状态 | 问题 |
|------|------|------|
| test_p_nav_selector_intent_hint.py | 作为 prompt 契约测试保留 | 不修复根因 |
| 01-StandardizeTestSteps-System.txt 中的 P-NavSelector 规则 | P1 实施后重新评估 | 可能冗余 |

---

*文档结束 — 状态：草案（仅分析 — 等待用户对 Phase P1-P4 的决策）*
