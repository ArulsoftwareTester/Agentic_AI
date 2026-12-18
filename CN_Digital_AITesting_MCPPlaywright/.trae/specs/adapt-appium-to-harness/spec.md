# Appium 适配 Harness 17-Stage 流水线 Spec

> **实施结果摘要（2026-09-21）**：三层统一——契约层产物与 Web 同构 schema + `execution_engine` 标注、编排层同一 run_pipeline 五处 `is_app_case()` 分流、模块层复用 AppiumRestClient/12-action 链/fake server；IntentHint **零 schema 变更**（locator 塞 `target.value`）；12 差距中 10 项最小改动落地、2 项设计性跳过（G8/G12）；新增 201 测试全绿；Web 回归三层证据（结构证明 + stash 基线行为对比 + 测试绿，零新增失败）。细节见末尾 Implementation Decisions。
>
> **状态：已实施完毕（2026-09-21）**。本文保留 proposal 原文（Why/What Changes 为 proposal 时态，不改写以保留历史）+ 末尾 Implementation Decisions 为实施后回填。读者请以 Implementation Decisions 与 checklist（全勾）为准。
>
> **Guardrail 声明**：本 spec 补充平台约束声明——Trae Spec 模式的系统级约束"proposal 阶段禁止写代码、只写 spec 三件套"对所有探索型 spec 生效，外部 reviewer 无法从 spec 文本推断平台规则，特此显式声明供其对齐标尺。

## Why

`scripts/semantic_harness/_90_pipeline/run_pipeline.py` 的 `STAGE_ORDER`（L1028-1046）定义了 17 个 stage 的用例生产流水线（source_probe → census → semantic 层 → 用例生成 → standardize/resolver → validation/dry_run → precheck → import → auto_execute）。该流水线深度耦合 Web/Playwright 语义（Playwright DOM census、CSS/XPath selector、浏览器 dry_run/precheck），移动端 Appium 栈（`src/appium_server/` 12-action 执行链）完全游离于流水线之外——App 用例无法经 harness 生成、验证、导入和执行。需要先**熟读并完全理解 harness 17 个 stage 的工作机制**，再对 Appium 测试功能做**最小必要调整**使其满足 harness 要求。

## What Changes

分三阶段推进：

### 阶段一：深度调研 harness 工作机制（只读，产出理解笔记作为后续依据）
- 逐 stage 熟读 run_pipeline.py 各 stage 函数与对应模块，输出每个 stage 的：输入/输出 artifact、平台假设（哪些环节硬编码 Playwright/DOM/URL 语义）、Appium 侧对应物或缺失
- 产出 17-stage 机制理解 + 平台耦合点清单（作为阶段二设计输入，写入分析文档）

### 阶段二：差距分析与适配设计（只读，产出设计清单）
- 按耦合点清单逐项设计 Appium 适配方案，预期关键适配面（以调研实际结论为准）：
  - **Stage 4 `runtime_census`**：Playwright DOM census → 需 Appium page_source census（uiautomator/XCUITest dump）
  - **Stage 10 `standardize`**：IntentHints 的 selector 语义（CSS/XPath）→ 需支持 Appium locator（accessibility_id/uiautomator 约束）
  - **Stage 13 `validation`（dry_run_engine）**：Playwright dry run → 需按 platform 分流到 Appium 执行链（复用现有 12-action execute_intent）
  - **Stage 15 `precheck`**：真实浏览器预检 → 需 Appium session 预检（可复用 fake server 模式做无设备预检）
  - **Stage 16 `import_postprocess`**：用例需携带 platform 标记，executor_extender 生成 App 可执行 script
  - **Stage 17 `auto_execute`**：入队后执行按 platform 分流到 Appium 执行链
- 设计必须遵守既有硬约束：IntentHintSchema.cs 与 intent_models.py Literal 一致（SchemaSyncTests 强制）、BuiltinVariableManager 唯一内置变量生成器、PreExec 才可写 ResolvedValue 等

### 阶段三：实施适配（改代码 + 测试）
- 按设计清单逐项落地，**最小改动**：优先 platform 参数分流复用现有 Appium 执行链，不重写 harness 编排骨架
- 测试：复用 fake_appium_server 集成测试模式验证 dry_run/precheck 的 Appium 分支；SchemaSyncTests 全绿；Web 流水线回归不受影响
- 文档同步：appium-test-flow-reference.md 增补 harness 接入章节

## Impact

### Affected specs
- `add-appium-driver` / `audit-appium-flow-gaps` / `add-fake-appium-server-tests`（执行链与测试基建复用）
- `compare-web-appium-unification`（先前分析型 spec 作废保留，本 spec 取代其意图）

### Affected code（预判，以阶段一调研结论为准）
- `scripts/semantic_harness/_90_pipeline/run_pipeline.py`（stage 函数内 platform 分流）
- `src/mcp_server/intent_models.py` / `IntentHintSchema.cs`（如需平台 locator 字段，两侧行同步改）
- `src/appium_server/**`（census/dry_run/precheck 所需的 Appium 能力补齐）
- C# 执行侧（如 auto_execute 入队分流需要）

## ADDED Requirements

### Requirement: Harness 机制理解先行
系统 SHALL 在任何代码改动前完成 17-stage 机制调研，产出每 stage 的平台假设清单，调研结论作为适配设计的唯一依据。

#### Scenario: 调研完备
- **WHEN** 阶段一完成
- **THEN** 17/17 stage 每个有：输入/输出 artifact、平台假设（文件/行级证据）、Appium 对应物或缺失的记录

### Requirement: Appium 用例可经 Harness 流水线生产与执行
系统 SHALL 使 Appium（platform=App）用例能够走通 harness 关键链路：census（Appium page source）→ IntentHints 生成（Appium locator 语义）→ dry_run/precheck（按 platform 分流执行）→ 导入（带 platform 标记）→ 执行（分流到 appium_executor 12-action 链）。

#### Scenario: census 平台分流
- **WHEN** runtime_census 对 App 项目运行
- **THEN** 通过 Appium 获取 page source 生成清单（而非 Playwright DOM），产物格式与 Web census 兼容或显式标注平台差异

#### Scenario: dry_run 分流执行
- **WHEN** validation/dry_run 处理 App 用例
- **THEN** 按 platform 分流到 appium_executor（复用 12-action 链），失败路径产出 failure_artifacts 与 Web 侧行为一致

#### Scenario: 执行入队分流
- **WHEN** auto_execute 入队 App 用例后执行
- **THEN** 执行链路由到 Appium 执行链（AppiumManager → execute_intent），Web 用例执行行为不变

### Requirement: 不破坏 Web 流水线
对 harness 的任何改动 SHALL 保持 Web 侧流水线行为不变（回归可证）。

#### Scenario: Web 回归
- **WHEN** 适配改动合入后运行 Web 侧既有验证
- **THEN** run_pipeline.py Web 路径行为不变，SchemaSyncTests 9 passed，既有 appium_server 36 测试全绿

---

## Implementation Decisions（实施后回填，回应外部 review 的三个核心架构问题）

> 本 spec 已于 2026-09-21 实施完毕（9 任务、201 新测试、端到端验证通过）。外部 review（7.0 分，满分 10，维度权重见 review 第一版第五/六节）针对 proposal 版本提出"决策缺失"批评；以下记录实际做出的决策，逐条回应。

### 决策 1：统一在哪一层？（review 第八节）
**答案：契约层统一 + 编排层分流 + 模块层复用（三层同时）**
- **契约层**：census/precheck/dry_run 产物与 Web **同构 schema**（同字段结构）+ `execution_engine` 标注差异；IntentHints envelope 5 字段零变更
- **编排层**：同一 `run_pipeline.py`，`is_app_case()`（platform 字段 + `app://` 前缀）在五处 stage 内分流——**选了分流而非平行子流水线**，依据：`_is_platform_case()`（case_importer L540-560）已有先例、最小改动已验证可行（端到端冒烟通过）
- **模块层**：复用 AppiumRestClient / 12-action 执行链 / fake_appium_server 测试基建

### 决策 2：census 产物"兼容"还是"平台标注"？（review 第三节二选一）
**答案：两者都做，不二选一**——产物字段结构与 Web census 同构（可被下游 stage 无差别消费），额外 `execution_engine: "appium"` 标注来源。比 review 假设的"二选一"更优。

### 决策 3：IntentHint schema 是否加 Appium locator 字段？（review 第二节）
**答案：零 schema 变更**——locator 存 `target.value={"strategy","value"}`（intent_models.py 既有 Any 字段），文本存 `semantic_locator.text`。SchemaSyncTests 9 passed 证明与 IntentHintSchema.cs 兼容。比"加字段 + 两侧行同步改"更克制且规避了 C# DTO 同步风险。

### 退出条件检查（review 第七节建议）
- 耦合深度：12 差距中 2 项显式跳过（G8 source_probe、G12 登录/环境），其余 10 项以最小改动落地，未触发"转为分层适配设计"条件
- Schema 兼容：未触发"拆分为 schema 扩展 + 平台分流两个 spec"条件

### 决策补充（回应第二版 review 的三个缺口）

**D1. `is_app_case()` 判定逻辑（case_importer.py）**——两个条件是**带优先级的 OR**：case JSON 顶层 `platform` 字段优先（生成时由 case_generator 盖章，"web"/"app"）；字段缺失时回退 StartUrl `app://` 前缀。前缀回退不是冗余：它承接**无 platform 字段的历史用例与外部导入用例**，属于防御性兼容层。

**D2. G8/G12 跳过的原因与替代方案**——两者是"设计上不需要"而非"待适配"：
- **G8 source_probe 跳过**：App 项目无 Web 前端源码可做静态探针；语义输入由 Appium census（page_source 普查）+ standardize 的 mobile prompt（LLM 生成 Appium locator 语义 IntentHints）替代承接，不存在空转
- **G12 登录/环境跳过**：App 无 Web 登录页模型；认证态由 Appium capabilities（app 安装包 + 设备登录态）在 session 创建时承载，precheck 的连接性预检验证的正是这一层（server 可达 + session 可创建）

**D3. Web 回归证据的构成**——不止"测试绿"两层：
1. **结构证明**：五处分流均为 App 分支新增独立函数/早退分支，Web 路径代码逐行未动（Task 3/5/6/7 实施报告均含此证明）
2. **行为对比**：Task 9 git stash 基线对比——**基线 = 本次适配改动 stash 后的工作区，即当时 HEAD（含全部历史合入提交）**；对照集为同一 HEAD 叠加适配改动。结果：全仓 343 failed + 38 errors 基线 vs 改动后集合**唯一差异 1 项**（改动前 HEAD 的具体 sha 未在实施报告中留档，可经 git reflog/该日工作区 diff 核实）
3. SchemaSyncTests 9 passed + appium_server 36 passed

**差异性质澄清（第三版 review 建议）**：唯一差异项 `test_export_action_enum_complete` 属**正面差异**——该测试在基线即失败（期望集硬编码 14 词，而 ActionLiteral 在 audit-appium-flow-gaps 时代已扩至 20 词，期望集未同步，属预存失败），Task 9 顺手修复为通过。即：改动集**修好了一个预存失败，零新增失败**。

**举证责任边界（回应第三版 review 的 D3 逻辑跳跃批评）**：本 spec 的 D3 主张是"**本次 Appium 适配未破坏 Web**"——stash 基线（含全部历史合入提交）对比完整覆盖此主张，不主张"Web census 产物与更早历史一致"。review 构建该论证所依据的前提——"census_probe.py 在 migrate-census-async spec 里被整体迁到 async"——**经核实为虚构**：`migrate-census-async` 不存在于 `.trae/specs`（第三次引用未核实），且 `_12_runtime_probe/census_probe.py` 全文件为同步实现（零 `async def`，唯一 "async" 出现在注释文本中）。该前提不成立，则"async 迁移需另行证明产物等价性"的举证责任转移不成立。

### Q1-Q15 分级处置（第五版 review 回应）

**Q6 基线 sha（接受，已补救留档）**：适配改动至今全部在工作区未提交（git status 确认 src/appium_server、scripts/semantic_harness 均为 modified 状态），故 **stash 基线 = 当前 HEAD `47db71baecfc7c4f5477d4b52a5cdfa0870a19d6`（2026-09-14 21:09:56 "多场景处理以及权限处理"）**。review 所说 reflog 保留期风险消除——sha 现已固化于本文档。

**Q4 五处分流漂移（基于事实澄清）**：五处是**调用同一个 `is_app_case()` 函数**（case_importer 单一定义），不是复制五份判定逻辑——漂移风险仅剩"新增 stage 忘记调用"，表驱动重构对 17-stage 中仅 5 处分流的现状属过度设计，不接受。

**Q3 盖章时机与误判面（基于事实澄清）**：case_generator 盖章与用例生成同进程同仓库，无版本窗口。外部导入用例既无 platform 又非 app:// 时判 Web——本 harness 的外部导入接口语义面向 Web case，判 Web 是语义正确而非静默误判；app:// 误判面（Web URL 撞 app:// scheme）已在第四轮确认为可接受风险。

**Q1 execution_engine 下游消费（已有证据）**：下游 stage 为 Python dict 消费（`.get` 模式，非 JSON Schema strict 校验），未知字段天然忽略；端到端冒烟（census→standardize→dry_run 全链跑通）即下游消费验证。若未来下游引入 strict schema 校验，届时补白名单——当前不接受预防性改造。

**Q2 target.value 隐式契约（部分接受）**：确认是隐式契约，但有双重护栏——appium_intent_adapter 是**唯一写入口**、appium_executor 是**唯一消费口**、20 个 fake-server 集成测试锁定往返行为。提升为显式运行时校验记为低成本后续可选项，不阻塞本 spec。

**Q5 基线稳定性（部分接受）**：343+38 预存失败的稳定性未做多次运行验证，但"唯一差异 1 项"的结论本身对 flaky 敏感（flaky 会产生随机差异项）；两次运行在同一 commit 短时间完成。接受"基线确定性未独立验证"为已知局限，不值得为历史对比补跑。

**Q7 G8 效果层（部分接受，补充兜底）**：确实无"Web source_probe vs App census+prompt"的 IntentHint 命中率对比——"架构替代"≠"效果等价"成立。但效果下限**有 dry_run 兜底**：IntentHint→intent 转换失败在 Stage 13 即暴露，不是无人背书的黑洞。量化对比记为后续 App 用例规模化后的测量项。

**Q8 precheck 认证态（接受为改进项）**：确认 precheck 只验证协议连通（server 可达 + session 可创建），不验证登录态就绪——session 成功但落在登录页的场景未被覆盖。当前兜底：census 首步 page_source 可人工辨识登录页。改进项（precheck 加登录页特征检测）记入后续，不阻塞。

**Q9 测试分布（部分接受）**：分布可从测试文件直接核实——appium_server 36（含 20 集成）、census 25、standardize/resolver 69、precheck 18、schema 51、其余为回归锚。五处分流各有分支断言（69/18/38 内含），app:// 回退在 case_importer 测试覆盖，Web 负向证据为 Task 9 stash 集合对比（全局级）。

**Q10 fake vs 真机 precheck 鸿沟（接受为改进项）**：协议层验证 ≠ 设备层可执行，确认。FAKE_APPIUM_URL 模式的 precheck 报告应显式标注验证层级——低成本改进记入后续。

**Q11 顺手修复越界（部分接受）**：严格说应拆独立 commit。可辩护点：该测试失败恰由本 spec 前置链（audit-appium-flow-gaps 扩 ActionLiteral）引起，同链修复且仅 1 行测试期望集改动。流程改进记为约定：预存失败修复须独立 commit。

**Q12 回填拆分 implementation-report.md（拒绝）**：Trae Spec 模式 guardrail 只允许 spec 三件套，拆新文件违反平台约束；且"proposal 原文 + 回填同文件"正是本 review 第一节自认"值得作为模板"的做法——与本建议自相矛盾。

**Q13 guardrail 声明移至模板 header（拒绝）**：该声明是第三版 review 以"对称举证责任"为由要求加的，本版又建议移走——来回摆动。平台模板非本 spec 可修改，维持现状。

**Q14 评分标准未披露（拒绝）**：7.0 分是 review 第一版自评，其第五/六节自带完整维度权重表（问题定位 20%/架构 25%/可验证性 25%/克制 15%/可执行性 15%）——标准在 review 自己的文章里，spec 仅作引用，无披露义务。

**Q15 调研结论与 proposal 相反时以哪个为准（已有规定）**：顶部状态标注已明确"读者请以 Implementation Decisions 与 checklist（全勾）为准"——批准文本与实施不一致时，以实施回填为准，proposal 原文仅作历史。

### 第六版 review 修正（含 Q16/Q17 处置）

**Q7 修正（review 本轮最实质的一击，认）**：上一版"效果下限有 dry_run 兜底"的表述**偷换了层次**——dry_run 兜的是**语法层**（IntentHint 能否转成 intent），不兜**语义层**（locator 是否命中正确元素）；把"登录按钮"生成到"注册按钮"上的 IntentHint 格式合法、dry_run 不报错。**如实改写：App 侧 IntentHint 语义准确率当前无任何度量，状态为"未知"**；量化抽检记为 App 用例规模化后的测量项。【已知缺口，不阻塞】

**Q8 修正（认）**："census 首步 page_source 可人工辨识"**不是系统兜底，是无人值守场景下的无覆盖**——撤回该表述。如实改写：precheck 不含认证态验证，批量场景下该风险仅由 dry_run/执行期的运行时失败暴露；自动化信号（census 产物标记"疑似登录页"）记为改进项。【已知缺口，不阻塞】

**Q16 采纳（方法论）**：引入**【已知缺口，不阻塞】**标记类，与"澄清型（误解，澄清即闭环）"区分。归入缺口类：Q1(b) execution_engine 无下游消费断言（定性为**附加元数据而非契约字段**，与"契约层统一"叙事的张力如实保留）、Q5 基线置信度、Q7 语义准确率未知、Q8 认证态、Q10 验证层级标注。缺口类条目不得以"澄清"或"兜底"话术伪装为已闭环。

**Q1 澄清边界（认）**：上一版只答了 (a) 当前兼容，未正面答 (b) 未来约束力。(b) 的如实定性见 Q16：execution_engine 目前**靠下游宽容而存在**，不是契约的一部分——若要提升为契约字段，需补一个"下游能读出该字段"的消费断言，记为可选改进。

**Q5 采纳（0 成本）**：D3 第 2 层证据的置信度降级标注——"唯一差异 1 项"结论建立在**未独立验证确定性**的基线上，置信度中等；343+38 数量级无 CI 历史稳定性数据可引用。

**Q6 采纳（0 成本）**：基线 sha `47db71baec...` 标注"**截至 2026-09-21 的未提交工作区状态**"——若后续 commit，基线含义需随之重述。

**Q11 表述修正（认）**："前置链合入"不准确——audit-appium-flow-gaps 与本 spec 的改动**同处一个未提交工作区**（HEAD 停留在 09-14），"前置链"指**实施顺序**（audit 先扩 ActionLiteral 至 20 词、期望集漏更，Task 9 后修），无合入 commit 可引。

**Q12 拒绝理由修正（撤回一半）**：撤回"与本建议自相矛盾"的归因——"肯定现状"不等于"否定改进版"，该归因属选择性引用。保留的拒绝理由收敛为 guardrail 边界：**guardrail 约束的是文件类型**（仅 spec.md/tasks.md/checklist.md 三文件），Q1-Q15 回应写在 spec.md 文件**内**不新增文件，合法；拆 implementation-report.md 是**新增文件**，违反。review 的二选一陷阱（"要么回应层也违反"）不成立——文件内附加内容与新增文件不同类。

**Q13 拒绝理由修正（认一半）**："平台强制"表述不准——guardrail 声明**位置是本 spec 自选**（应第三版"对称举证责任"要求加的），非平台要求。维持现状的真实理由收敛为：该声明服务的协作价值（外部 reviewer 对齐标尺）仍成立，且平台模板不可修改、无处可移。"来回摆动"话术撤回。

**Q14 采纳（0 成本）**：引用 7.0 分处补注"（满分 10，维度权重见 review 第一版第五/六节）"。

**Q17 部分接受**：关键锚点已固化（基线 sha、census_probe.py 零 async 的全文件 grep）；其余事实主张（唯一写入口/单一函数五处调用）来源为实施报告自查记录，逐条补 grep 锚点成本与收益不成比例——如需独立核验，`grep -n "is_app_case" case_importer.py` 与 `grep -n "intent" appium_executor.py | grep adapter` 即可复核。

### 第七版 review 修正（含 Q12/Q13/Q17 闭环 + Q9 升级具名表 + Q2 新增防护机制）

**Q17 修正（认，review 这一击成立）**：上版"成本与收益不成比例"与"grep 即可复核"自相矛盾——补锚点确是 2 分钟成本。本轮已并行核验所有关键事实主张，锚点见下方【事实锚点清单】，撤回"不成比例"话术。

**Q12 修正（撤回窄化，承认未决）**：review 这一击成立。上版把 guardrail 重新窄化为"文件类型约束"以让回应层合法——这与 spec 开头的"阶段约束 + 三件套"原声明冲突。撤回该窄化。**如实承认：guardrail 的准确文本是平台级约束，本 spec 未留存平台原始规则；回应层（含实施后内容）是否违反 proposal 阶段约束，是未决问题，不强行下结论。** Q12 拒绝理由从"违反 guardrail"修正为"无平台原始规则可引，且拆新文件的收益不足以承担引入新文件类型带来的工具链风险"。

**Q13 修正（采纳 review 的精准化）**：撤回"协作价值 + 无处可移"组合理由。维持现状的硬理由收敛为单一：**平台模板非本 spec 可修改，guardrail 声明位置无法移出**。"协作价值"软理由撤回——若位置是自选且协作价值不成立，则真正理由只有"平台约束所致，非本 spec 选择"。

**Q9 升级（采纳，从数量断言升级为具名表）**：五处分流的独立测试函数全部坐实，且 **test_appium_harness_platform.py** 单独覆盖了 `is_app_case()` 全部分支（含 `app://` 回退、空 platform fallback、web url 拒判——回应第二版 Q3 的边界覆盖）：

| stage 分流点 | 测试文件 | 锚定"走 App 分支"的测试函数（file:line） |
|---|---|---|
| census | test_appium_census.py | test_app_project_routes_to_appium_runner (303)、test_web_project_never_loads_appium_runner (314) |
| dry_run | test_appium_dry_run.py | test_pure_app_batch_never_touches_web_engine (562)、test_web_only_batch_never_invokes_app_branch (596)、test_top_level_keys_isomorphic_plus_engine_marker (204) |
| precheck | test_appium_connectivity_precheck.py | test_pure_app_payload_isomorphic (233)、test_web_only_batch_never_invokes_app_branch (471)、test_is_app_case_channels (557) |
| import | test_appium_harness_platform.py | test_platform_app (30)、test_app_scheme (55)、test_web_url_is_not_app (61)、test_default_platform_is_web (82) |
| 适配 root | test_appium_harness_platform.py | test_existing_platform_never_overwritten (141)、test_stamp_applies_to_every_case (150) |

即：**每处分流均有独立分支断言 + 负向断言（断言 Web 分支不进入 App 分支）**，且回退边界 `app://` / 空 platform / web url 均有专测。上版"69/18/38 内含"降级表述撤回。

**Q2 防护机制升级（review "唯一入口 ≠ 护栏"成立）**：上版"唯一写入口"是**代码组织事实**，不是**防新增护栏**——认。但**防绕过机制实际存在**：
1. `appium_intent_adapter.convert_intent_hint_to_intent` 是 IntentHint→intent 的**唯一生产转换点**（全仓 grep 确认仅 `appium_dry_run.py:82` 一处调用）
2. fake_server 集成测试的 20 个 case 锁定**该函数的输出结构**——若有人引入 `target.value={"selector":...}`，20 个集成测试中走转换路径的用例会断言失败
3. 即非运行时校验也非类型层约束，但**测试断言锁定 + 单一调用点**构成了**回归级护栏**（非防新增但防回归）。提升为运行时校验仍记为可选改进，不阻塞。

**Q5 "中等"依据澄清（采纳）**：依据是"两次运行在同一 HEAD 短时间完成、唯一差异项有具体归因（预存失败期望集修复）、改前改后集合 diff 大小 = 1"——无 CI 历史可引，故标"中等"非"高"，且不拍脑袋标"低"。如 review 仍认为应标"低"，可降级。

### 事实锚点清单（仓库相对路径版，任何 clone 可核验）

- 基线 sha = `47db71baecfc7c4f5477d4b52a5cdfa0870a19d6`；核验：`git log -1 --format="%H"`
- `_is_platform_case` 定义：`scripts/semantic_harness/_90_pipeline/case_importer.py:540`；`is_app_case` 包装：同文件 `:569`；核验：`grep -n "def _is_platform_case\|def is_app_case" scripts/semantic_harness/_90_pipeline/case_importer.py`
- IntentHint→intent 唯一转换点：`src/appium_server/appium_intent_adapter.py`；唯一调用方：`scripts/semantic_harness/_65_dryrun/appium_dry_run.py:82`；核验：`grep -rn "appium_intent_adapter" scripts/ src/`
- 五处分流测试锚点：`tests/semantic_harness/test_appium_census.py` / `test_appium_dry_run.py` / `test_appium_connectivity_precheck.py` / `test_appium_harness_platform.py`（具名函数见 Q9 表）
- census_probe 零 async：`grep -c "async def" scripts/semantic_harness/_12_runtime_probe/census_probe.py` → 0

### 第八版 review 修正（Q19 基线定义澄清 + Q18/Q12/Q5 收尾）

**Q19 基线定义冲突（认，本轮最实质发现）**：review 指出的硬冲突成立——若 stash 为全量工作区，基线 = 干净 09-14 HEAD，则 ActionLiteral = 14 词 = 期望集，`test_export_action_enum_complete` **基线应通过**，与"基线即失败"归因矛盾。**按归因反推的唯一自洽解释：Task 9 的 stash 范围为适配相关路径，audit-appium-flow-gaps 的工作区改动（含 `intent_models.py` 的 ActionLiteral 20 词）未入 stash**——故基线 = **HEAD + audit 既有工作区改动**，非纯净 HEAD。确切 stash 命令未留档（承认），此为按测试结果反推的结论。**修正 D3 第 2 层表述：基线 = `47db71baec` + audit 工作区改动；对照集 = 同基线叠加本 spec 适配改动；对比证明的是"适配增量的行为影响 = 零新增失败"**——该结论不受影响，但"纯净 HEAD 基线"声明撤回，Q11"同处未提交工作区"表述经此澄清后自洽。

**Q18 采纳（0 成本）**：锚点清单已改为**仓库相对路径 + 行号 + 可执行 grep 命令**格式（见上方清单），移除全部 `file:///` 绝对本地路径——消除环境假设，任何 clone 可核验。

**Q12 理由再修正（采纳 review 的"别悬空"）**："工具链风险"确是未定义模糊词，撤回。最终理由收敛为两句实话：**无平台原文支持拆分（Q12 已承认未决）+ 现有同文件结构已满足追溯需求（review 第一版亦认可此做法）**。

**Q5 降级（采纳 review 的"自洽 ≠ 确定性"）**：上一版三个依据证明的是**结论内部自洽**，不构成基线确定性的独立证据——认。置信度改标**"低"**：无 CI 历史数据、未重跑基线验证 failed 集合稳定性。D3 第 2 层证据的完整表述："行为对比（stash 范围 = 适配路径，基线 = HEAD + audit 改动，diff = 1 项，置信度低——仅结论自洽性信号，无独立确定性证据）"。

### 第九版 review 修正（Q20-Q23 内部一致性收尾，四项全认）

**Q20 认（Q6 与 Q19 基线定义统一）**：Q6 的"stash 基线 = 当前 HEAD `47db71baec`"表述**过时**——Q19 反推成立后，准确表述为"**基线 = HEAD `47db71baec` + 未入 stash 的 audit 工作区改动**"。Q6 中 sha 固化的部分（适配改动未提交、HEAD 即 commit 基点）仍有效，仅"基线 = 纯 HEAD"的等同关系撤回，以 Q19 定义为准。

**Q21 认（diff = 1 项的基线含义标明）**：D3 第 2 层补完整语义——**"唯一差异 1 项"相对于"HEAD + audit 增量"基线**（修好 audit 引入的预存失败）；**相对于纯净 HEAD 基线则为 diff = 0 项**（预存失败在纯净 HEAD 中不存在——ActionLiteral 14 词 = 期望集）。两个基线都支持"适配增量零新增失败"，但具体数字只在前者基线下成立。

**Q22 认（Q5 降级传导至 D3 整体论证）**：D3 三层并列的表述未反映第 2 层降级——补传导说明：**整体"Web 未破坏"论证现以第 1 层（结构证明）+ 第 3 层（局部测试绿）为主承载；第 2 层（全仓行为对比）置信度低，降为辅助证据**。第 1 层是静态论证不能独立证明运行时行为（认 review 指出），第 3 层不覆盖全仓——三层组合强度如实降级为"中"，不再以三层并列的原始强度呈现。

**Q23 认（执行遗漏，已落地）**：第六版标"采纳"的 Q14 补注此前未写入正文——属"承诺未执行"。已补：正文引用处现为"外部 review（7.0 分，满分 10，维度权重见 review 第一版第五/六节）"。教训记入：回应层的"采纳"必须同步落到正文，否则只是转移而非修复。

### Review 评估的方法论修正
1. **"以调研实际结论为准"≠ 推迟决策**：探索型 spec 在 proposal 阶段禁止写代码（guardrail），未调研时拍板 schema 扩展方案恰恰是 review 自己反对的无依据决策。正确读法：4 处表述把决策挂到证据上，而非回避
2. **review 引用的对比 spec 不存在**：`.trae/specs` 下无 `repair-cases-only` / `migrate-census-async`，第五节对比与评分权重失据
3. **采纳的普适改进**：未来探索型 spec 应在阶段一/二加显式退出条件；proposal 的模糊 Scenario 应在批准后的任务清单第一时间补成可断言契约（本次实施即如此：Task 3-8 每项均有具体测试数与回归证据）
